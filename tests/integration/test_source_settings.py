"""The protection of a source as the user sets it: password, trusted certificate, client certificate."""
import ssl
from base64 import b64encode
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import ThreadingHTTPServer
from ipaddress import ip_address
from subprocess import run
from threading import Thread

import pytest
from conftest import CLI_TIMEOUT, Client, QuietHandler
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from test_daemon import Service

KEY = "p@ss: wörd"


class Authority:
    def __init__(self, folder, name: str):
        self.folder = folder
        self.name = name
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.file = folder / f"{name}.pem"
        self.certificate = self._sign(name, self.key, None, authority=True)
        self.file.write_bytes(self.certificate.public_bytes(serialization.Encoding.PEM))

    def _sign(self, name, key, address, authority=False, client=False):
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        now = datetime.now(timezone.utc)
        builder = (x509.CertificateBuilder().subject_name(subject).public_key(key.public_key())
                   .issuer_name(subject if authority else self.certificate.subject).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
                   .add_extension(x509.BasicConstraints(authority, None), critical=True))
        if (address):
            builder = builder.add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address(address))]), critical=False)
        return builder.sign(self.key, hashes.SHA256())

    def issue(self, name: str, address: str = None, password: bytes = None) -> tuple:
        """(certificate file, key file)"""
        key = ec.generate_private_key(ec.SECP256R1())
        files = self.folder / f"{name}.crt", self.folder / f"{name}.key"
        protection = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()

        files[0].write_bytes(self._sign(name, key, address).public_bytes(serialization.Encoding.PEM))
        files[1].write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, protection))
        return files


class ProtectedHandler(QuietHandler):
    def __init__(self, *args, user="wcr", redirect=None, seen=None, **kwargs):
        self.expected = f"Basic {b64encode(f'{user}:{KEY}'.encode()).decode()}" if user else None
        self.redirect = redirect
        self.seen = seen
        super().__init__(*args, **kwargs)

    def do_GET(self):
        given = self.headers.get("Authorization")

        if (self.seen is not None):
            self.seen.append(given)
        if (self.expected and given != self.expected):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="packages"')
            self.end_headers()
        elif (self.redirect):
            self.send_response(302)
            self.send_header("Location", self.redirect + self.path)
            self.end_headers()
        else:
            super().do_GET()


@contextmanager
def protected_server(mirror, certificate=None, client_authority=None, host="127.0.0.1", **settings):
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(ProtectedHandler, directory=str(mirror.folder), **settings))
    if (certificate):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*certificate)
        if (client_authority):
            context.load_verify_locations(client_authority)
            context.verify_mode = ssl.CERT_REQUIRED
        # the handshake belongs to the thread of the request: a refused client does not block the others
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        server.handle_error = lambda *_: None
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"{'https' if certificate else 'http'}://{host}:{server.server_port}"
    finally:
        server.shutdown()


@pytest.fixture(scope="module")
def authority(tmp_path_factory):
    return Authority(tmp_path_factory.mktemp("certificates"), "authority")


@pytest.fixture
def user(tmp_path) -> Client:
    client = Client(tmp_path)
    for src in client.json("source"):
        client.run("source", "remove", src["url"])
    return client


def test_https_with_password_and_certificates(mirror, authority, user):
    certificate, key = authority.issue("alice")
    with protected_server(mirror, authority.issue("server", "127.0.0.1"), authority.file) as address:
        user.run("source", "add", address, f"--key={KEY}", f"--ca={authority.file}", f"--cert={certificate}", f"--cert-key={key}")
        user.run("update")
        user.run("install", "app", "--yes")
        assert user.installed() == {"app:1.0.0", "library:1.0.0"}

        # each protection counts
        user.run("source", "set", address, "--key=wrong")
        user.run("update", status=1)
        assert "access refused (HTTP status 401)" in user.errors
        user.run("source", "set", address, f"--key={KEY}", "--cert=", "--cert-key=")
        user.run("update", status=1)
        user.run("source", "set", address, f"--cert={certificate}", f"--cert-key={key}", "--ca=")
        user.run("update", status=1)
        assert "not trusted" in user.errors
        user.run("source", "set", address, f"--ca={authority.file}")
        user.run("update")

    [source] = user.json("source")
    assert source == {"url": address, "proto": "http", "protected": True, "encrypted": False, "user": None, "pubkey": None,
                      "ca": str(authority.file), "cert": str(certificate), "cert_key": str(key)}


def test_other_authority_is_refused(mirror, authority, user):
    other = Authority(authority.folder, "other")
    with protected_server(mirror, authority.issue("server2", "127.0.0.1"), user=None) as address:
        user.run("source", "add", address, f"--ca={other.file}")
        user.run("update", status=1)
        assert "not trusted" in user.errors


def test_certificate_of_another_address_is_refused(mirror, authority, user):
    with protected_server(mirror, authority.issue("server3", "127.0.0.2"), user=None) as address:
        user.run("source", "add", address, f"--ca={authority.file}")
        user.run("update", status=1)


def test_protected_client_key_fails_without_asking(mirror, authority, user):
    certificate, key = authority.issue("bob", password=b"secret")
    with protected_server(mirror, authority.issue("server4", "127.0.0.1"), authority.file, user=None) as address:
        user.run("source", "add", address, f"--ca={authority.file}", f"--cert={certificate}", f"--cert-key={key}")
        user.run("update", status=1)


def test_user_name_and_key_from_the_input(mirror, user):
    with protected_server(mirror, user="alice") as address:
        result = run([*user.command, "source", "add", address, "--user=alice", "--key=-"], input=f"{KEY}\n".encode(),
                     env={**user.env, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}, capture_output=True, timeout=CLI_TIMEOUT, check=True)
        assert b"anyone on the network can read" in result.stderr
        user.run("update")
        # adding it again changes what is given and keeps the rest
        user.run("source", "add", address, "--user=bob")
        user.run("update", status=1)
        user.run("source", "add", address, "--user=alice")
        user.run("update")


def test_password_stays_with_its_source(mirror, user):
    seen = []
    with protected_server(mirror, user=None, seen=seen) as other:
        with protected_server(mirror, redirect=other.replace("127.0.0.1", "localhost")) as address:
            user.run("source", "add", address, f"--key={KEY}")
            user.run("update")
    assert seen and set(seen) == {None}


def test_every_command_and_the_daemon_use_the_protection(mirror, authority, user):
    service = Service(user)
    with protected_server(mirror, authority.issue("server5", "127.0.0.1")) as address:
        user.run("source", "add", address, f"--key={KEY}", f"--ca={authority.file}")
        user.run("update")
        user.run("check")
        assert user.json("search", "tool") and user.json("info", "tool") and user.json("options", "tool") is not None
        user.run("install", "tool:1.9.0", "--yes", f"--source={address}")
        assert [pkg["name"] for pkg in user.json("outdated")] == ["tool"]

        service.configure(auto_update=True, auto_verify=True)
        assert "tool 1.9.0 -> 1.10.0" in service.once()


@pytest.mark.parametrize("arguments, message", [
    (("add", "127.0.0.1:1674", "--ca=server.pem"), "--ca is for HTTPS sources"),
    (("add", "127.0.0.1:1674", "--user=me"), "--user is for HTTPS sources"),
    (("add", "https://example.org", "--pubkey=server.pem"), "--pubkey is for wcr sources"),
    (("add", "http://example.org", "--ca=server.pem"), "--ca needs an https:// address"),
    (("add", "https://example.org", "--ca=missing.pem"), "missing.pem' not found"),
    (("add", "https://example.org", "--cert-key=server.pem"), "--cert-key goes with --cert"),
    (("set", "https://example.org", "--key=x"), "not a configured source"),
])
def test_wrong_settings(user, arguments, message):
    (user.home / "server.pem").touch()
    user.run("source", *arguments, status=1)
    assert message in user.errors
    assert user.json("source") == []
