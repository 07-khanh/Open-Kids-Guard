"""Supported LAN server launcher: TLS is mandatory, including on localhost."""
import argparse
import getpass
import os
import ssl
from pathlib import Path

import uvicorn


class TLSConfig(uvicorn.Config):
    def load(self):
        super().load()
        if self.ssl is None:
            raise ValueError('TLS certificate and private key are required')
        self.ssl.minimum_version = ssl.TLSVersion.TLSv1_2


def configuration(cert, key, *, host='0.0.0.0', port=8008):
    if not cert or not key or not Path(cert).is_file() or not Path(key).is_file():
        raise ValueError('Provision TLS first: python -m backend.scripts.lab_tls --help')
    return TLSConfig('backend.app.main:app', host=host, port=port,
        ssl_certfile=str(cert), ssl_keyfile=str(key), ssl_version=ssl.PROTOCOL_TLS_SERVER,
        proxy_headers=False)


def main(argv=None):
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
    if not os.getenv('MMT_PARENT_PASSWORD'):
        password = getpass.getpass('Parent password (minimum ten characters): ')
        if len(password) < 10:
            parser.error('Parent password requires at least ten characters')
        os.environ['MMT_PARENT_PASSWORD'] = password
    uvicorn.Server(config).run()


if __name__ == '__main__':
    main()
