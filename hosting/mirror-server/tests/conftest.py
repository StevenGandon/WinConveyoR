"""A running wcrmirror with one package, and a client of its protocol."""
import sys
from contextlib import closing, contextmanager
from os import environ
from os.path import abspath, dirname, join
from socket import create_connection, socket
from subprocess import Popen
from time import monotonic, sleep

import pytest

sys.path.insert(0, abspath(join(dirname(__file__), "..")))

from src.network import JSONMessage  # noqa: E402
from src.network.client import Client  # noqa: E402
from src.package import MirrorServer  # noqa: E402

SERVER = abspath(join(dirname(__file__), "..", "wcrmirror.py"))
START_TIMEOUT = 15
# larger than the socket buffers: a partial send would truncate it
ARCHIVE = bytes(range(256)) * 4096 * 24

def free_port() -> int:
    with closing(socket()) as probe:
        probe.bind(("127.0.0.1", 0))
        return (probe.getsockname()[1])

@pytest.fixture(scope="module")
def mirror_folder(tmp_path_factory):
    return (tmp_path_factory.mktemp("server") / "mirror")

@contextmanager
def run_server(mirror_folder, **settings):
    port = free_port()
    process = Popen(
        [sys.executable, SERVER, "--host", "127.0.0.1", "--port", str(port)],
        cwd=mirror_folder.parent,
        env={**environ, "WCR_DIR": str(mirror_folder), "WCR_PASSWORD": "admin", "WCR_ACCESS": "reader", **settings},
    )
    limit = monotonic() + START_TIMEOUT
    try:
        while True:
            try:
                create_connection(("127.0.0.1", port), 1).close()
                break
            except OSError:
                assert process.poll() is None and monotonic() < limit, "the server did not start"
                sleep(0.1)
        yield port
    finally:
        process.terminate()
        process.wait(START_TIMEOUT)

@pytest.fixture(scope="session")
def start_server():
    return (run_server)

@pytest.fixture(scope="module")
def server(mirror_folder):
    archive = mirror_folder.parent / "tool.tar.gz"
    archive.write_bytes(ARCHIVE)
    mirror = MirrorServer(str(mirror_folder), load=True)
    for machine in ("windows", "linux"):
        mirror.add_package_register("tool").add_package_listing(
            {"version": "1.0.0", "architecture": "x64", "machine": machine}, str(archive)
        )
    mirror.write()

    with run_server(mirror_folder) as port:
        yield port

@pytest.fixture
def client(server):
    with closing(Client(create_connection(("127.0.0.1", server), 10))) as connection:
        yield connection

def ask(client, action, **data):
    client.write(JSONMessage({"action": action, "data": data}))
    return (JSONMessage.from_message(client.read()).content)

def login(client):
    return (ask(client, "user", password="reader")["data"]["session_id"])
