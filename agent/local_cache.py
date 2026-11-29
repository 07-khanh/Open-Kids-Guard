"""Service-owned SQLite cache. Payloads are AES-GCM sealed; keys use DPAPI.

No import-time I/O. The host must create a protected directory before opening
SQLite (including its WAL/SHM files). Never pass this database to the companion.
"""
import json
import hashlib
import os
import sqlite3
import threading
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from shared.contracts.events import ActivityBatch, DeliveredEvent, BatchReceipt


class QueuePressure(RuntimeError):
    pass


class LocalCache:
    def __init__(self, directory, protection, *, max_bytes=100 * 1024 * 1024):
        directory = Path(directory)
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
        self.db = sqlite3.connect(directory / 'agent.sqlite3', check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, value BLOB NOT NULL);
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
        data = self.seal(delivery_id, value)
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM state WHERE key='wiped'").fetchone():
                raise ValueError('wiped cache rejects queued data')
            existing = self.db.execute('SELECT value FROM outbox WHERE id=?', (delivery_id,)).fetchone()
            if existing:
                if self.open(delivery_id, existing[0]) != value:
                    raise ValueError('delivery ID conflict')
                return delivery_id
            size = self.db.execute('SELECT coalesce(sum(length(value)),0) FROM outbox').fetchone()[0]
            if size + len(data) > self.max_bytes:
                # Preserve existing events/counters. Surface degradation; never
                # silently evict critical events to make space for another query.
                self.db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',
                                ('queue_pressure', self.seal('queue_pressure', True)))
                self.db.commit()
                raise QueuePressure('local queue full; collection must stop visibly')
            self.db.execute('INSERT INTO outbox VALUES (?,?,?)', (delivery_id, kind, data))
        return delivery_id

    def rows(self, kind, limit=500):
        with self.lock:
            rows = self.db.execute('SELECT id,value FROM outbox WHERE kind=? ORDER BY rowid LIMIT ?',
                                   (kind, limit)).fetchall()
            return [(key, self.open(key, value)) for key, value in rows]

    def discard(self, ids):
        with self.lock, self.db:
            self.db.executemany('DELETE FROM outbox WHERE id=?', [(str(key),) for key in ids])

    def activity(self, event):
        return self.enqueue('activity', event.model_dump(mode='json'))

    def batch(self, device_id, child_id):
        rows = self.rows('activity')
        if not rows:
            return None
        return ActivityBatch(batch_id=uuid4(), device_id=device_id, child_id=child_id,
            events=tuple(DeliveredEvent(idempotency_key=key, event=value) for key, value in rows))

    def receipt(self, batch, value):
        receipt = BatchReceipt.model_validate(value)
        expected = {item.idempotency_key for item in batch.events}
        received = [item.idempotency_key for item in receipt.receipts]
        if receipt.batch_id != batch.batch_id or len(set(received)) != len(received) or set(received) != expected:
            raise ValueError('batch receipt mismatch')
        # Conflicts/deleted profiles require intervention; do not silently lose them.
        self.discard(item.idempotency_key for item in receipt.receipts if item.status in {'accepted', 'duplicate'})
        if any(item.status not in {'accepted', 'duplicate'} for item in receipt.receipts):
            raise ValueError('batch quarantined by server')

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
