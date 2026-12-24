"""Explicit local administrator trust updates; never fetched from discovery."""
import argparse
import base64
import json
import os
import ssl
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def validate_trust(config):
    pins = config['tls_pins']
    if not isinstance(pins, list) or not pins or len(pins) != len(set(pins)):
        raise ValueError('Nonempty unique TLS pins required')
    for pin in pins:
        if not pin.startswith('sha256/') or len(base64.b64decode(pin[7:], validate=True)) != 32:
            raise ValueError('Invalid SPKI pin')
    keys = config['signing_keys']
    if not isinstance(keys, dict) or not keys:
        raise ValueError('Nonempty signing key map required')
    from shared.contracts.base import Code
    from pydantic import TypeAdapter
    for name in keys:
        TypeAdapter(Code).validate_python(name)
    return {name: Ed25519PublicKey.from_public_bytes(base64.b64decode(value, validate=True))
            for name, value in keys.items()}


def update(config, bundle, *, replace=False):
    validate_trust(config)
    validate_trust(bundle)
    for name in config['signing_keys'].keys() & bundle['signing_keys'].keys():
        if config['signing_keys'][name] != bundle['signing_keys'][name]:
            raise ValueError('A key ID cannot be rebound; use a new ID')
    return {**config,
        'tls_pins': bundle['tls_pins'] if replace else sorted(set(config['tls_pins'] + bundle['tls_pins'])),
        'signing_keys': bundle['signing_keys'] if replace else {**config['signing_keys'], **bundle['signing_keys']}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--bundle', type=Path, required=True, help='Locally verified public trust JSON')
    parser.add_argument('--replace', action='store_true', help='Retire all entries absent from the bundle')
    parser.add_argument('--ca-file', type=Path, help='Verified CA bundle (old and next during overlap)')
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding='utf-8'))
    bundle = json.loads(args.bundle.read_text(encoding='utf-8'))
    value = update(config, bundle, replace=args.replace)
    if args.ca_file:
        ssl.create_default_context(cafile=str(args.ca_file))
        from agent.enroll import _persist_ca_certificate
        persisted_ca = _persist_ca_certificate(args.ca_file.resolve(), args.config.parent.resolve())
        value['ca_file'] = str(persisted_ca)
    descriptor, name = tempfile.mkstemp(dir=args.config.parent, prefix='.trust-')
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, args.config)
    finally:
        Path(name).unlink(missing_ok=True)


if __name__ == '__main__':
    main()
