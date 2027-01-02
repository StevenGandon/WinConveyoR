"""Sources protected by a password, by the certificate of the server and by certificates of the
clients, made with wcrgencert. The WCR protocol with a key is in test_integration.py."""
import sys
from base64 import b64encode
from contextlib import contextmanager
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from ssl import CERT_REQUIRED, PROTOCOL_TLS_SERVER, SSLContext
from subprocess import DEVNULL, run
from threading import Thread

import pytest
from conftest import SERVER, Client, QuietHandler

KEY = "pass:word & 'more'"


class PrivateHandler(QuietHandler):
    def __init__(self, *args, user: str, key: str, **options):
        self.expected = f"Basic {b64encode(f'{user}:{key}'.encode()).decode()}" if key else None
        super().__init__(*args, **options)

    def do_GET(self):
        self.server.seen.append(self.headers.get("Authorization"))
        if self.expected and self.headers.get("Authorization") != self.expected:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="test"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        super().do_GET()


class QuietServer(ThreadingHTTPServer):
    def handle_error(self, *_):     # refused connections are expected
        pass


@contextmanager
def private_source(mirror, *, key: str = None, user: str = "wcr", certificates: Path = None, clients: bool = False):
    server = QuietServer(("127.0.0.1", 0), partial(PrivateHandler, directory=str(mirror.folder), user=user, key=key))
    server.seen = []
    if certificates:
        context = SSLContext(PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificates / "server.pem", certificates / "server.key")
        if clients:
            context.verify_mode = CERT_REQUIRED
            context.load_verify_locations(certificates / "ca.pem")
        # the handshake is done by the thread of the connection, not by the one that accepts
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    Thread(target=server.serve_forever, daemon=True).start()
    server.address = f"{'https' if certificates else 'http'}://127.0.0.1:{server.server_port}"
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def certificate(folder: Path, *arguments):
    run([sys.executable, SERVER / "wcrgencert.py", *arguments, f"--folder={folder}"], check=True, stdout=DEVNULL)


@pytest.fixture(scope="module")
def certificates(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("certificates")
    certificate(folder, "server", "127.0.0.1")
    certificate(folder, "client", "ann")
    certificate(folder / "other", "client", "eve")
    return folder


@pytest.fixture
def user(tmp_path) -> Client:
    """a client without any source"""
    client = Client(tmp_path / "home")
    for src in client.json("source"):
        client.run("source", "remove", src["url"])
    return client


def install(client: Client):
    client.run("update")
    client.run("install", "library", "--yes")
    assert client.installed() == {"library:1.0.0"}
    assert client.execute("library") == "library 1.0.0"


def refused(client: Client):
    client.run("update", status=1)
    client.run("install", "library", "--yes", status=1)
    assert client.installed() == set()


@pytest.mark.parametrize("options, name", [((), "wcr"), (("--user=ann",), "ann")])
def test_password(user, mirror, options, name):
    with private_source(mirror, key=KEY, user=name) as server:
        user.run("source", "add", server.address, f"--key={KEY}", *options)
        source, = user.json("source")
        assert source["protected"] and KEY not in str(source)
        install(user)


@pytest.mark.parametrize("options", [(), ("--key=wrong",), (f"--key={KEY}", "--user=other")])
def test_wrong_password(user, mirror, options):
    with private_source(mirror, key=KEY) as server:
        user.run("source", "add", server.address, *options)
        refused(user)


def test_password_changed_on_the_server(user, mirror):
    with private_source(mirror, key=KEY) as server:
        user.run("source", "add", server.address, "--key=old")
        refused(user)
        user.run("source", "set", server.address, f"--key={KEY}")
        install(user)


def test_certificate_of_the_server(user, mirror, certificates):
    with private_source(mirror, certificates=certificates) as server:
        user.run("source", "add", server.address)
        refused(user)               # an unknown authority
        user.run("source", "set", server.address, f"--ca={certificates / 'other' / 'ca.pem'}")
        refused(user)
        user.run("source", "set", server.address, f"--ca={certificates / 'ca.pem'}")
        install(user)


def test_name_of_the_server_is_checked(user, mirror, certificates, tmp_path):
    folder = tmp_path / "elsewhere"
    certificate(folder, "server", "elsewhere.lan")
    with private_source(mirror, certificates=folder) as server:
        user.run("source", "add", server.address, f"--ca={folder / 'ca.pem'}")
        refused(user)


def test_password_and_both_certificates(user, mirror, certificates):
    with private_source(mirror, key=KEY, certificates=certificates, clients=True) as server:
        user.run("source", "add", server.address, f"--key={KEY}", f"--ca={certificates / 'ca.pem'}")
        refused(user)
        eve = certificates / "other" / "eve"
        user.run("source", "set", server.address, f"--cert={eve}.pem", f"--cert-key={eve}.key")
        refused(user)
        ann = certificates / "ann"
        user.run("source", "set", server.address, f"--cert={ann}.pem", f"--cert-key={ann}.key")
        install(user)

        source, = user.json("source")
        assert (source["ca"], source["cert"], source["cert_key"]) == (
            str(certificates / "ca.pem"), f"{ann}.pem", f"{ann}.key")
        user.run("source", "set", server.address, "--key=")
        user.run("update", status=1)


def test_key_stays_with_its_source(user, mirror):
    """another source never receives it"""
    with private_source(mirror, key=KEY) as private, private_source(mirror) as public:
        user.run("source", "add", private.address, f"--key={KEY}")
        user.run("source", "add", public.address)
        install(user)
        assert set(public.seen) <= {None} and any(private.seen)
