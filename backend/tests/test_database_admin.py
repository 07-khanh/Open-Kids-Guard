"""Exercise the explicit CLI against a throwaway database, never the real DB."""
import base64
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys


def test_explicit_seed_reset_and_recovery(tmp_path):
    path = tmp_path / 'seed.db'
    env = {**os.environ, 'MMT_DB_PATH': str(path), 'MMT_DATA_KEY': base64.b64encode(b'd'*32).decode(),
           'MMT_SIGNING_KEY': base64.b64encode(b's'*32).decode(), 'MMT_SEED_PASSWORD': 'seed-password-123'}
    root = Path(__file__).resolve().parents[2]
    def run(*args):
        return subprocess.run([sys.executable, '-m', 'backend.scripts.database', *args], env=env,
                              cwd=root, text=True, capture_output=True)
    def snapshot():
        with closing(sqlite3.connect(path)) as db:
            return (db.execute('SELECT id, username, role FROM v1_accounts ORDER BY id').fetchall(),
                    db.execute('SELECT id, parent_id FROM v1_children ORDER BY id').fetchall(),
                    db.execute('SELECT id, child_id, parent_id FROM v1_devices ORDER BY id').fetchall())
    result = run('seed')
    assert result.returncode == 0, result.stderr
    first = snapshot()
    assert len(first[2]) == 2
    assert run('seed').returncode != 0
    assert run('seed', '--reset').returncode != 0
    assert snapshot() == first
    assert run('seed', '--reset', '--confirm-reset').returncode == 0
    assert snapshot() == first
    with closing(sqlite3.connect(path)) as db, db:
        parent_id, = db.execute("SELECT id FROM v1_accounts WHERE username='parent'").fetchone()
        db.execute('INSERT INTO v1_sessions (digest,account_id,csrf_digest,expires) VALUES (?,?,?,?)',
                   ('test-session', parent_id, 'test-csrf', 3000000000))
        db.execute('UPDATE v1_accounts SET failures=5,locked_until=3000000000 WHERE id=?', (parent_id,))
    assert run('reset-password', 'parent').returncode == 0
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT count(*) FROM v1_sessions').fetchone()[0] == 0
        assert db.execute('SELECT failures,locked_until FROM v1_accounts').fetchone() == (0, 0)
        assert db.execute('SELECT count(*) FROM v1_audit').fetchone()[0] == 1
        assert 'Demo child' not in db.execute('SELECT name FROM v1_children').fetchone()[0]
    assert run('add-account', 'installer', '--role', 'admin').returncode == 0
    # F-P2-03(3): CLI reset-password for admin writes a credentials_reset audit record (child_id=None).
    env['MMT_SEED_PASSWORD'] = 'AdminResetPassword99'
    assert run('reset-password', 'installer').returncode == 0
    with closing(sqlite3.connect(path)) as db:
        admin_id = db.execute("SELECT id FROM v1_accounts WHERE username='installer'").fetchone()[0]
        audits = db.execute('SELECT child_id, document FROM v1_audit WHERE parent_id=?', (admin_id,)).fetchall()
        assert len(audits) == 1 and audits[0][0] is None and 'credentials_reset' in audits[0][1]
        # F-P2-08: Verify composite SQLite indexes exist on hot query tables.
        indexes = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        for expected_idx in (
            'ix_v1_activity_child_ts',
            'ix_v1_activity_device_ts',
            'ix_v1_commands_device_status_seq',
            'ix_v1_requests_child',
        ):
            assert expected_idx in indexes, f'Missing composite index: {expected_idx}'


