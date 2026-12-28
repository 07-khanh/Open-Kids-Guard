"""Supported LAN server launcher: TLS is mandatory, including on localhost."""
import argparse
import asyncio
import getpass
import os
import sqlite3
import ssl
import sys
from pathlib import Path

import uvicorn


def _ensure_valid_stdio() -> None:
    """Prevent Uvicorn/logging failures when frozen with console=False and None stdio."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w', encoding='utf-8')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w', encoding='utf-8')


def _v1_db_provisioned() -> bool:
    """Return True if the configured SQLite database already has v1 accounts."""
    db_path = Path(
        os.getenv('MMT_DB_PATH') or (Path(__file__).resolve().parent / 'app.db')
    ).resolve()
    if not db_path.is_file():
        return False
    try:
        conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=2.0)
        try:
            row = conn.execute('SELECT 1 FROM v1_accounts LIMIT 1').fetchone()
            return row is not None
        finally:
            conn.close()
    except sqlite3.Error:
        return False


class TLSConfig(uvicorn.Config):
    def get_loop_factory(self):
        if sys.platform == 'win32':
            # Avoid CPython ProactorEventLoop _ProactorBasePipeTransport._call_connection_lost
            # WinError 10054 callback floods on abrupt browser TLS resets under Windows.
            return asyncio.SelectorEventLoop
        return super().get_loop_factory()

    def load(self):
        _ensure_valid_stdio()
        super().load()
        if self.ssl is None:
            raise ValueError('TLS certificate and private key are required')
        self.ssl.minimum_version = ssl.TLSVersion.TLSv1_2


def configuration(cert, key, *, host='0.0.0.0', port=8008):
    if not cert or not key or not Path(cert).is_file() or not Path(key).is_file():
        raise ValueError('Provision TLS first: python -m backend.scripts.lab_tls --help')
    return TLSConfig(
        'backend.app.main:app',
        host=host,
        port=port,
        ssl_certfile=str(cert),
        ssl_keyfile=str(key),
        ssl_version=ssl.PROTOCOL_TLS_SERVER,
        proxy_headers=False,
        use_colors=False,
        timeout_keep_alive=30,
    )


def main(argv=None):
    _ensure_valid_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cert', default=os.getenv('MMT_TLS_CERT'))
    parser.add_argument('--key', default=os.getenv('MMT_TLS_KEY'))
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8008)
    args = parser.parse_args(argv)
    try:
        config = configuration(args.cert, args.key, host=args.host, port=args.port)
    except ValueError as exc:
        parser.error(str(exc))
    # Validate TLS before importing the application (which initializes legacy DB
    # state). Preserve parent credential provisioning before that initialization.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(args.cert, args.key)
    if not os.getenv('MMT_PARENT_PASSWORD') and not _v1_db_provisioned():
        password = getpass.getpass('Parent password (minimum ten characters): ')
        if len(password) < 10:
            parser.error('Parent password requires at least ten characters')
        os.environ['MMT_PARENT_PASSWORD'] = password
    uvicorn.Server(config).run()


if __name__ == '__main__':
    main()
