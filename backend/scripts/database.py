"""Explicit clean-schema setup and local account administration.

python -m backend.scripts.database init-household
python -m backend.scripts.database seed [--reset --confirm-reset]
python -m backend.scripts.database create-schema
python -m backend.scripts.database reset-password USERNAME
python -m backend.scripts.database add-account USERNAME --role admin
Passwords are read from MMT_SEED_PASSWORD or getpass; keys come from env.
"""
import argparse
import getpass
import os
from uuid import UUID
from sqlalchemy import inspect
from backend.app import database, models, core_models as m
from backend.app.crypto import signing_key
from backend.app.services.core_auth import hash_password

HOUSEHOLD_ID = '00000000-0000-4000-8000-000000000001'
PARENT_ID = '00000000-0000-4000-8000-000000000002'
CHILD_ID = '00000000-0000-4000-8000-000000000003'


def init_household(db, password):
    """Clean production household initialization: parent account only (0 children, 0 devices)."""
    if db.query(m.Account).first():
        raise ValueError('Already provisioned; refusing to overwrite existing household accounts')
    db.add(m.Household(id=HOUSEHOLD_ID))
    db.flush()
    db.add(m.Account(id=PARENT_ID, username='parent', password_hash=hash_password(password),
                     role='parent', household_id=HOUSEHOLD_ID))
    db.flush()


def seed(db, password):
    """Stable demo identities; ciphertext, password salts and keys stay random."""
    init_household(db, password)
    db.add(m.Child(id=CHILD_ID, parent_id=PARENT_ID, name='Demo child'))
    db.flush()
    # Two unpaired device records demonstrate cardinality without seeding secrets.
    for suffix in (4, 5):
        db.add(m.Device(id=f'00000000-0000-4000-8000-{suffix:012d}',
                        child_id=CHILD_ID, parent_id=PARENT_ID))


def reset_password(db, username, password):
    account = db.query(m.Account).filter_by(username=username).one()
    account.password_hash = hash_password(password)
    account.failures, account.locked_until = 0, 0
    db.query(m.Session).filter_by(account_id=account.id).delete()
    from backend.app.services.core import audit
    from shared.contracts.events import AuditSnapshot
    if account.role == 'parent':
        children = db.query(m.Child).filter_by(parent_id=account.id).all()
        if children:
            for child in children:
                audit(db, account, child, '127.0.0.1', 'credentials_reset',
                      after=AuditSnapshot(enabled=True))
        else:
            audit(db, account, None, '127.0.0.1', 'credentials_reset',
                  after=AuditSnapshot(enabled=True), parent_id=account.id)
    elif account.role == 'admin':
        audit(db, account, None, '127.0.0.1', 'credentials_reset',
              after=AuditSnapshot(role='admin', enabled=True), parent_id=account.id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['init-household', 'seed', 'create-schema', 'reset-password', 'add-account'])
    parser.add_argument('username', nargs='?')
    parser.add_argument('--reset', action='store_true')
    parser.add_argument('--confirm-reset', action='store_true')
    parser.add_argument('--role', choices=['admin', 'child-view'])
    parser.add_argument('--child-id')
    args = parser.parse_args()
    if args.reset and (args.command != 'seed' or not args.confirm_reset):
        parser.error('--reset requires seed --confirm-reset; stop the server first')
    signing_key()  # Validate both separate keys before any destructive action.
    if args.command == 'create-schema':
        # Explicit additive DDL only; no ALTER, migration, reset or demo seed.
        models.Base.metadata.create_all(database.engine)
        print(f'Clean schema tables ensured for {database.DB_PATH}; existing data preserved')
        return
    password = os.environ.get('MMT_SEED_PASSWORD') or getpass.getpass('Account password: ')
    hash_password(password)  # Validate password before resetting anything.
    tables = inspect(database.engine).get_table_names()
    if args.command in {'init-household', 'seed'}:
        if tables and not args.reset:
            parser.error('Database exists; choose an empty MMT_DB_PATH or explicit --reset --confirm-reset')
        if args.reset:
            models.Base.metadata.drop_all(database.engine)
        models.Base.metadata.create_all(database.engine)
    with database.SessionLocal.begin() as db:
        if args.command == 'init-household':
            init_household(db, password)
        elif args.command == 'seed':
            seed(db, password)
        elif args.command == 'reset-password':
            if not args.username:
                parser.error('username is required')
            reset_password(db, args.username, password)
        else:
            if not args.username or not args.role:
                parser.error('username and --role are required')
            if args.role == 'child-view':
                if not args.child_id:
                    parser.error('--child-id is required')
                child = db.get(m.Child, str(UUID(args.child_id)))
                if child is None:
                    parser.error('Unknown child')
                db.add(m.Account(username=args.username, password_hash=hash_password(password), role=args.role,
                                 parent_id=child.parent_id, child_id=child.id))
            else:
                db.add(m.Account(username=args.username, password_hash=hash_password(password), role=args.role))
    print(f'{args.command} complete for {database.DB_PATH}')


if __name__ == '__main__':
    main()
