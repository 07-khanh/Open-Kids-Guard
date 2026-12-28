"""Service-owned SQLite cache. Payloads are AES-GCM sealed; keys use DPAPI.

No import-time I/O. The host must create a protected directory before opening
SQLite (including its WAL/SHM files). Never pass this database to the companion.
"""
import json
import hashlib
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from shared.contracts.events import ActivityBatch, DeliveredEvent, BatchReceipt


class QueuePressure(RuntimeError):
    pass


class LocalCache:
    def __init__(self, directory, protection, *, max_bytes=100 * 1024 * 1024):
        directory = Path(directory)
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        key_path = directory / 'cache.key'
        if not key_path.exists():
            # Exclusive creation prevents accidentally replacing an existing key.
            with key_path.open('xb') as stream:
                stream.write(protection.protect(AESGCM.generate_key(bit_length=256)))
                stream.flush()
                os.fsync(stream.fileno())
        key = protection.unprotect(key_path.read_bytes())
        self.cipher = AESGCM(key)
        self.key_id = hashlib.sha256(key).hexdigest()[:16]
        self.prefix = b'OGK1:' + self.key_id.encode('ascii') + b':'
        self.lock = threading.RLock()
        self.max_bytes = max_bytes
        self._ages_ready = False
        self._maintained_at = None
        self.db = sqlite3.connect(directory / 'agent.sqlite3', check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.execute('PRAGMA journal_size_limit=4194304')
        self.db.execute('PRAGMA wal_autocheckpoint=256')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, value BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox_age (id TEXT PRIMARY KEY, added REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS queue_size (id INTEGER PRIMARY KEY CHECK(id=1), bytes INTEGER NOT NULL);
            INSERT OR IGNORE INTO queue_size SELECT 1,coalesce(sum(length(value)+length(id)+length(kind)+512),0) FROM outbox;
            CREATE TRIGGER IF NOT EXISTS queue_insert AFTER INSERT ON outbox BEGIN
                UPDATE queue_size SET bytes=bytes+length(new.value)+length(new.id)+length(new.kind)+512 WHERE id=1;
            END;
            CREATE TRIGGER IF NOT EXISTS queue_delete AFTER DELETE ON outbox BEGIN
                UPDATE queue_size SET bytes=bytes-length(old.value)-length(old.id)-length(old.kind)-512 WHERE id=1;
                DELETE FROM outbox_age WHERE id=old.id;
            END;
            CREATE INDEX IF NOT EXISTS outbox_retention ON outbox_age(added);
        ''')

    def seal(self, key, value):
        nonce = os.urandom(12)
        return self.prefix + nonce + self.cipher.encrypt(nonce,
            json.dumps(value, allow_nan=False).encode(), self.prefix + key.encode())

    def open(self, key, value):
        if not value.startswith(self.prefix):
            raise ValueError('unsupported cache format or encryption key ID')
        value = value[len(self.prefix):]
        return json.loads(self.cipher.decrypt(value[:12], value[12:], self.prefix + key.encode()))

    def get(self, key, default=None):
        with self.lock:
            row = self.db.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
            return self.open(key, row[0]) if row else default

    def put(self, key, value):
        self.put_many({key: value})

    def put_many(self, values):
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM state WHERE key='wiped'").fetchone() and any(
                    key not in {'wiped', 'dns_settings'} for key in values):
                raise ValueError('wiped cache rejects child-state resurrection')
            for key, value in values.items():
                self.db.execute('INSERT OR REPLACE INTO state VALUES (?, ?)', (key, self.seal(key, value)))

    def enqueue(self, kind, value, delivery_id=None):
        delivery_id = str(delivery_id or uuid4())
        if kind == 'ack':
            # Protocol receipts are already part of the command journal. Keep
            # them outside bulk collection admission so a full queue cannot
            # break command delivery/heartbeat or erase application evidence.
            key = 'ack:' + delivery_id
            with self.lock:
                if (existing := self.get(key)) is not None and existing != value:
                    raise ValueError('delivery ID conflict')
                self.put(key, value)
            return delivery_id
        data = self.seal(delivery_id, value)
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM state WHERE key='wiped'").fetchone():
                raise ValueError('wiped cache rejects queued data')
            existing = self.db.execute('SELECT value FROM outbox WHERE id=?', (delivery_id,)).fetchone()
            if existing:
                if self.open(delivery_id, existing[0]) != value:
                    raise ValueError('delivery ID conflict')
                return delivery_id
            size = self.db.execute('SELECT bytes FROM queue_size WHERE id=1').fetchone()[0]
            event_payload = value.get('event') if isinstance(value, dict) and isinstance(value.get('event'), dict) else value
            event_type = event_payload.get('type') if isinstance(event_payload, dict) else None
            critical = kind in {'security', 'appeal', 'ack'} or event_type in {
                'blocked_app', 'blocked_domain', 'locked', 'quota_warning'}
            # Reserve 10% for critical events. Never evict existing records to
            # admit another query; counters live outside this admission limit.
            limit = self.max_bytes if critical else int(self.max_bytes * .9)
            if size + len(data) + len(delivery_id) + len(kind) + 512 > limit:
                # Preserve existing events/counters. Surface degradation; never
                # silently evict critical events to make space for another query.
                self.db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',
                                ('queue_pressure', self.seal('queue_pressure', True)))
                self._loss(kind, 'admission', 1, event_type)
                self.db.commit()
                raise QueuePressure('local queue full; collection must stop visibly')
            self.db.execute('INSERT INTO outbox VALUES (?,?,?)', (delivery_id, kind, data))
            self.db.execute('INSERT INTO outbox_age VALUES (?,?)', (delivery_id, self.get('queue_time', 0)))
        return delivery_id

    def _loss(self, kind, reason, count, event_type=None):
        # Bounded, durable aggregate evidence survives payload expiry. No host,
        # free text or credential is retained in this collection-gap record.
        losses = self.get('collection_gaps', {})
        key = kind + ':' + reason
        losses[key] = losses.get(key, 0) + count
        if event_type:
            # Preserve critical-event occurrence evidence after raw retention.
            event_types = {'clock_rollback', 'clock_jump', 'untrusted_reboot_time', 'policy_rejected',
                'tray_unavailable', 'dns_unavailable', 'queue_pressure', 'enforcement_fault', 'local_recovery',
                'blocked_app', 'blocked_domain', 'locked', 'quota_warning'}
            if event_type in event_types:
                name = 'critical:' + event_type + ':' + reason
                losses[name] = losses.get(name, 0) + count
        for name, value in {'collection_gaps': losses, 'queue_pressure': True}.items():
            self.db.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (name, self.seal(name, value)))

    def maintain(self, trusted_time):
        """Thirty elapsed trusted days, including sleep; wall rollback cannot renew.

        Caller supplies TrustedClock.now(). Across an uncertain reboot collection
        is suspended until recovery/reconciliation; it never ages from wall time.
        """
        instant = trusted_time.timestamp()
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM state WHERE key='wiped'").fetchone():
                return
            high = max(instant, self.get('queue_time', instant))
            if self._maintained_at is not None and high - self._maintained_at < 1:
                return
            self.db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',
                            ('queue_time', self.seal('queue_time', high)))
            # Upgrade metadata only; never reset data or counters. Unknown ages
            # start a retention window at the first trusted maintenance instant.
            if not self._ages_ready:
                self.db.execute('INSERT OR IGNORE INTO outbox_age SELECT id,? FROM outbox', (high,))
                self.db.execute('UPDATE outbox_age SET added=? WHERE added=0', (high,))
                self._ages_ready = True
            rows = self.db.execute('SELECT o.id,o.kind,o.value FROM outbox o JOIN outbox_age a ON a.id=o.id '
                "WHERE a.added<=? AND o.kind!='ack'", (high - 30 * 86400,)).fetchall()
            for key, kind, data in rows:
                opened = self.open(key, data)
                ev_type = (opened.get('event') if isinstance(opened, dict) and isinstance(opened.get('event'), dict) else opened).get('type') if isinstance(opened, dict) else None
                self._loss(kind, 'retention', 1, ev_type)
                self.db.execute('DELETE FROM outbox WHERE id=?', (key,))
            if high - self.get('transparency_time', 0) >= 3600:
                for kind in ('events', 'audit', 'requests'):
                    key = 'transparency:' + kind
                    snapshot = self.get(key)
                    if snapshot is None:
                        continue
                    def retained(row):
                        try:
                            value = row.get('created_at') if kind == 'requests' else row.get('ts')
                            timestamp = (datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
                                         if isinstance(value, str) else float(value))
                            return timestamp >= high - 90 * 86400
                        except (AttributeError, TypeError, ValueError):
                            return False
                    self.db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',
                        (key, self.seal(key, [row for row in snapshot if retained(row)])))
                self.db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',
                    ('transparency_time', self.seal('transparency_time', high)))
            self._maintained_at = high

    def rows(self, kind, limit=500):
        with self.lock:
            rows = self.db.execute('SELECT id,value FROM outbox WHERE kind=? ORDER BY rowid LIMIT ?',
                                   (kind, limit)).fetchall()
            result = [(key, self.open(key, value)) for key, value in rows]
            if kind == 'ack' and len(result) < limit:
                result.extend((key[4:], self.open(key, value)) for key, value in self.db.execute(
                    "SELECT key,value FROM state WHERE key LIKE 'ack:%' ORDER BY rowid LIMIT ?", (limit-len(result),)))
            return result

    def discard(self, ids):
        ids = [str(key) for key in ids]
        with self.lock, self.db:
            self.db.executemany('DELETE FROM outbox WHERE id=?', [(key,) for key in ids])
            self.db.executemany('DELETE FROM state WHERE key=?', [('ack:' + key,) for key in ids])

    def activity(self, event):
        return self.enqueue('activity', event.model_dump(mode='json'))

    def batch(self, device_id, child_id):
        rows = self.rows('activity')
        if not rows:
            return None
        return ActivityBatch(batch_id=uuid4(), device_id=device_id, child_id=child_id,
            events=tuple(DeliveredEvent(idempotency_key=key, **value) if 'event' in value else
                         DeliveredEvent(idempotency_key=key, event=value) for key, value in rows))

    def quarantine(self, kind, items):
        """Move rejected/conflicted outbox rows into encrypted quarantine without silent deletion.

        Preserves the original encrypted payload, delivery ID (idempotency), original
        outbox_age timestamp (30-day retention), queue_size accounting, and profile wipe
        coverage, while unblocking subsequent active uploads of `kind`.
        """
        entries = [(str(delivery_id), str(reason)) for delivery_id, reason in items]
        if not entries:
            return []
        q_kind = f'quarantine:{kind}'
        moved = []
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM state WHERE key='wiped'").fetchone():
                return []
            counts = self.get('quarantined_events', {})
            for delivery_id, reason in entries:
                row = self.db.execute(
                    'SELECT value FROM outbox WHERE id=? AND kind=?', (delivery_id, kind)
                ).fetchone()
                if row is None:
                    continue
                age_row = self.db.execute(
                    'SELECT added FROM outbox_age WHERE id=?', (delivery_id,)
                ).fetchone()
                added = age_row[0] if age_row else self.get('queue_time', 0)
                # Delete + re-insert keeps queue_size triggers accurate without schema changes.
                self.db.execute('DELETE FROM outbox WHERE id=?', (delivery_id,))
                self.db.execute('INSERT INTO outbox VALUES (?,?,?)', (delivery_id, q_kind, row[0]))
                self.db.execute('INSERT INTO outbox_age VALUES (?,?)', (delivery_id, added))
                key = f'{kind}:{reason}'
                counts[key] = counts.get(key, 0) + 1
                moved.append((delivery_id, reason))
            if moved:
                self.db.execute(
                    'INSERT OR REPLACE INTO state VALUES (?, ?)',
                    ('quarantined_events', self.seal('quarantined_events', counts)),
                )
        return moved

    def receipt(self, batch, value):
        receipt = BatchReceipt.model_validate(value)
        expected = {item.idempotency_key for item in batch.events}
        received = [item.idempotency_key for item in receipt.receipts]
        if receipt.batch_id != batch.batch_id or len(set(received)) != len(received) or set(received) != expected:
            raise ValueError('batch receipt mismatch')
        accepted = [item.idempotency_key for item in receipt.receipts if item.status in {'accepted', 'duplicate'}]
        quarantined = [item for item in receipt.receipts if item.status not in {'accepted', 'duplicate'}]
        if accepted:
            self.discard(accepted)
        if quarantined:
            # Preserve encrypted payload + idempotency + 30-day retention under
            # quarantine:activity so one invalid row cannot head-of-line block uploads.
            self.quarantine(
                'activity',
                [(str(item.idempotency_key), str(item.status)) for item in quarantined],
            )
        return [(str(item.idempotency_key), str(item.status)) for item in quarantined]

    def wipe(self, tombstone):
        with self.lock, self.db:
            # Network rollback evidence is installation state, not child data.
            # Deleting it before DNS shutdown could strand the resolver at :53.
            journal = self.db.execute("SELECT value FROM state WHERE key='dns_settings'").fetchone()
            self.db.execute('DELETE FROM state')
            self.db.execute('DELETE FROM outbox')
            self.db.execute('INSERT INTO state VALUES (?,?)', ('wiped', self.seal('wiped', tombstone)))
            if journal:
                self.db.execute('INSERT INTO state VALUES (?,?)', ('dns_settings', journal[0]))
        with self.lock:
            self.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            self.db.execute('VACUUM')

    def close(self):
        with self.lock:
            self.db.close()


class SQLiteCounterStore:
    def __init__(self, cache):
        self.cache = cache

    def save(self, state):
        with self.cache.lock:
            usage = self.cache.get('usage', {})
            usage[state.period] = max(usage.get(state.period, 0), int(state.used_seconds))
            self.cache.put_many({'counter': state.dump(), 'usage': usage})

    def load(self):
        from agent.time_enforcer import CounterState
        value = self.cache.get('counter')
        if value is None:
            raise FileNotFoundError('counter not provisioned')
        return CounterState.restore(value)


class SQLiteJournal:
    def __init__(self, cache):
        self.cache = cache

    def read(self):
        return self.cache.get('dns_settings')

    def write(self, value):
        self.cache.put('dns_settings', value)

    def clear(self):
        self.cache.put('dns_settings', None)
