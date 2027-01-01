#!/usr/bin/env python3
"""Makes the certificates of an HTTPS source without a public domain name, and those of its clients.

    wcrgencert server packages.lan 192.168.1.20     ca.pem, server.pem and server.key
    wcrgencert client ann                           ann.pem and ann.key

The authority (ca.pem, ca.key) is made the first time and used again afterwards. Users of the
source need ca.pem, and their own certificate when the server asks for one. ca.key and server.key
never leave the server."""
import re
import sys
from argparse import ArgumentParser, RawDescriptionHelpFormatter
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from os import O_CREAT, O_TRUNC, O_WRONLY, makedirs
from os import open as open_fd
from os.path import exists, join

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

AUTHORITY = "ca"
SERVER = "server"
AUTHORITY_DAYS = 3650
DEFAULT_DAYS = 825              # Apple refuses more
CLIENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
START_MARGIN = timedelta(hours=1)       # clocks that are a little late

class CertificateError(Exception):
    pass

def _write(path: str, content: bytes, private: bool):
    with open(open_fd(path, O_WRONLY | O_CREAT | O_TRUNC, 0o600 if private else 0o644), 'wb') as fp:
        fp.write(content)

def _save(folder: str, name: str, certificate, key):
    _write(join(folder, f"{name}.key"), key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), True)
    _write(join(folder, f"{name}.pem"), certificate.public_bytes(serialization.Encoding.PEM), False)

def _builder(name: str, issuer: x509.Name, key, issuer_key, days: int, authority: bool):
    now = datetime.now(timezone.utc)
    return (x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name[:64])]))
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - START_MARGIN)
        .not_valid_after(now + timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=authority, path_length=0 if authority else None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=not authority, key_cert_sign=authority, crl_sign=authority, content_commitment=False,
            key_encipherment=False, data_encipherment=False, key_agreement=False, encipher_only=False,
            decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False))

def get_authority(folder: str) -> tuple:
    """the one of the folder, made if there is none"""
    certificate_path, key_path = (join(folder, f"{AUTHORITY}.{suffix}") for suffix in ("pem", "key"))

    if (exists(certificate_path) != exists(key_path)):
        raise CertificateError(f"{AUTHORITY}.pem and {AUTHORITY}.key must be together in '{folder}'")
    if (exists(certificate_path)):
        with open(certificate_path, 'rb') as certificate_file, open(key_path, 'rb') as key_file:
            try:
                return (x509.load_pem_x509_certificate(certificate_file.read()),
                        serialization.load_pem_private_key(key_file.read(), None))
            except (ValueError, TypeError) as e:
                raise CertificateError(f"cannot read the authority of '{folder}': {e}") from e

    key = ec.generate_private_key(ec.SECP256R1())
    name = "WinConveyoR source authority"
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    certificate = _builder(name, issuer, key, key, AUTHORITY_DAYS, True).sign(key, hashes.SHA256())
    _save(folder, AUTHORITY, certificate, key)
    return (certificate, key)

def _host(name: str):
    try:
        return (x509.IPAddress(ip_address(name)))
    except ValueError:
        pass
    try:
        return (x509.DNSName(name))
    except ValueError:
        raise CertificateError(f"'{name}' is not a host name") from None

def make_certificate(folder: str, name: str, days: int = DEFAULT_DAYS, hosts: list = None):
    """for a server when it has hosts, for a client otherwise"""
    authority, authority_key = get_authority(folder)
    key = ec.generate_private_key(ec.SECP256R1())
    builder = _builder(hosts[0] if hosts else name, authority.subject, key, authority_key, days, False)
    usage = ExtendedKeyUsageOID.SERVER_AUTH if hosts else ExtendedKeyUsageOID.CLIENT_AUTH

    builder = builder.add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
    if (hosts):
        builder = builder.add_extension(x509.SubjectAlternativeName([_host(host) for host in hosts]), critical=False)
    _save(folder, name, builder.sign(authority_key, hashes.SHA256()), key)

def main() -> int:
    parser = ArgumentParser(prog="wcrgencert", description=__doc__, formatter_class=RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=("server", "client"))
    parser.add_argument(
        "names", nargs="+", metavar="name", help="server: its names and addresses; client: one name for each user"
    )
    parser.add_argument("--folder", default=".", help="where the authority and the certificates are (default: here)")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help=f"validity (default: {DEFAULT_DAYS})")
    args = parser.parse_args()

    try:
        if (not 0 < args.days <= AUTHORITY_DAYS):
            raise CertificateError(f"--days must be between 1 and {AUTHORITY_DAYS}")
        for name in args.names if args.kind == "client" else ():
            if (not CLIENT_NAME.fullmatch(name) or name in (AUTHORITY, SERVER)):
                raise CertificateError(f"'{name}' cannot be the name of a client")
        hosts = args.names if args.kind == "server" else None
        for host in hosts or ():
            _host(host)

        makedirs(args.folder, exist_ok=True)
        for name in [SERVER] if hosts else args.names:
            make_certificate(args.folder, name, args.days, hosts)
            print(f"{join(args.folder, name)}.pem and .key written, valid {args.days} days")
    except (CertificateError, OSError) as e:
        print(f"wcrgencert: {e}", file=sys.stderr)
        return (1)
    print(f"Users of the source need {join(args.folder, AUTHORITY)}.pem.")
    return (0)

if (__name__ == "__main__"):
    sys.exit(main())
