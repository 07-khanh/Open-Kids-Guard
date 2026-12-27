"""Generate a local lab certificate and print public trust material only."""
import argparse
import base64
import hashlib
import ipaddress
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def public_trust(certificate):
    spki = certificate.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    return {'tls_pins': ['sha256/' + base64.b64encode(hashlib.sha256(spki).digest()).decode()],
            'certificate_sha256': certificate.fingerprint(hashes.SHA256()).hex()}


def generate(directory, hosts, *, common_name='OpenGuard Kids Family Server'):
    directory = Path(directory)
    names = []
    for host in hosts:
        try:
            names.append(x509.IPAddress(ipaddress.ip_address(host)))
        except ValueError:
            names.append(x509.DNSName(host))
    if not names:
        raise ValueError('At least one LAN hostname or IP is required')
    private = ec.generate_private_key(ec.SECP256R1())
    cn_value = (common_name or '').strip() or hosts[0]
    subject = x509.Name([
        x509.NameAttribute(x509.NameOID.COMMON_NAME, cn_value),
        x509.NameAttribute(x509.NameOID.ORGANIZATION_NAME, 'OpenGuard Kids'),
    ])
    now = datetime.now(timezone.utc)
    pub = private.public_key()
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(pub)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(pub), critical=False)
        .sign(private, hashes.SHA256())
    )
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    path = directory / 'key.pem'
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
        stream.write(private.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (directory / 'cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    trust = public_trust(cert)
    (directory / 'trust.json').write_text(json.dumps(trust, indent=2), encoding='utf-8')
    return trust


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='New protected directory')
    parser.add_argument('--host', action='append', required=True, help='Repeat for each LAN DNS name/IP')
    parser.add_argument('--include-signing-keys', action='store_true', help='Export public keys from server environment')
    args = parser.parse_args()
    public = {}
    if args.include_signing_keys:
        from backend.app.crypto import signing_key
        names = json.loads(os.environ['MMT_SIGNING_KEYS']).keys() if 'MMT_SIGNING_KEYS' in os.environ else [
            os.environ.get('MMT_SIGNING_KEY_ID', 'sign-v1')]
        public = {name: base64.b64encode(signing_key(name).public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode() for name in names}
    trust = generate(args.out, args.host)
    if public:
        trust['signing_keys'] = public
        (args.out / 'trust.json').write_text(json.dumps(trust, indent=2), encoding='utf-8')
    print(json.dumps(trust, indent=2))


if __name__ == '__main__':
    main()
