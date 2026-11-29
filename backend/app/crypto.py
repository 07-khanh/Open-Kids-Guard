"""Field encryption and externally provisioned, purpose-separated keys."""
import base64
import os
import secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy.types import TypeDecorator, Text


def key(name):
    try:
        raw = base64.b64decode(os.environ[name], validate=True)
        if len(raw) != 32:
            raise ValueError()
        return raw
    except (KeyError, ValueError) as exc:
        raise RuntimeError(f'{name} must contain a base64-encoded 32-byte key') from exc


def signing_key():
    encryption = key('MMT_DATA_KEY')
    signing = key('MMT_SIGNING_KEY')
    if encryption == signing:
        raise RuntimeError('Encryption and signing keys must differ')
    return Ed25519PrivateKey.from_private_bytes(signing)


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        nonce = secrets.token_bytes(12)
        kid = os.environ.get('MMT_DATA_KEY_ID', 'data-v1')
        ciphertext = AESGCM(key('MMT_DATA_KEY')).encrypt(nonce, value.encode(), kid.encode())
        return kid + ':' + base64.b64encode(nonce + ciphertext).decode()

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        kid, encoded = value.split(':', 1)
        if kid != os.environ.get('MMT_DATA_KEY_ID', 'data-v1'):
            raise RuntimeError('Unknown encryption key ID; rotate data explicitly')
        raw = base64.b64decode(encoded, validate=True)
        return AESGCM(key('MMT_DATA_KEY')).decrypt(raw[:12], raw[12:], kid.encode()).decode()
