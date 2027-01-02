"""The certificates of wcrgencert, used in real TLS connections."""
import sys
from os import stat
from os.path import abspath, dirname, join
from ssl import (
    CERT_REQUIRED,
    PROTOCOL_TLS_CLIENT,
    PROTOCOL_TLS_SERVER,
    MemoryBIO,
    SSLContext,
    SSLError,
    SSLWantReadError,
)
from stat import S_IMODE
from subprocess import PIPE, run

import pytest

TOOL = abspath(join(dirname(__file__), "..", "wcrgencert.py"))

def generate(folder, *arguments, status: int = 0):
    result = run([sys.executable, TOOL, *arguments, f"--folder={folder}"], capture_output=True, text=True)
    assert result.returncode == status, result.stderr
    assert "Traceback" not in result.stderr
    return (result)

def connect(folder, host: str, *, client: str = None, authority: str = None):
    """a TLS exchange in memory, between a server that asks for a certificate and a client"""
    accepting = SSLContext(PROTOCOL_TLS_SERVER)
    accepting.load_cert_chain(folder / "server.pem", folder / "server.key")
    accepting.verify_mode = CERT_REQUIRED
    accepting.load_verify_locations(folder / "ca.pem")
    calling = SSLContext(PROTOCOL_TLS_CLIENT)
    calling.load_verify_locations(authority or folder / "ca.pem")
    if (client):
        calling.load_cert_chain(f"{client}.pem", f"{client}.key")

    to_server, to_client = MemoryBIO(), MemoryBIO()
    sides = [
        calling.wrap_bio(to_client, to_server, server_hostname=host),
        accepting.wrap_bio(to_server, to_client, server_side=True),
    ]
    for _ in range(5):
        for side in sides:
            try:
                side.do_handshake()
            except SSLWantReadError:
                pass

@pytest.fixture
def certificates(tmp_path):
    folder = tmp_path / "certificates"
    generate(folder, "server", "packages.lan", "127.0.0.1", "::1")
    generate(folder, "client", "ann", "bob")
    return (folder)

@pytest.mark.parametrize("host", ["packages.lan", "127.0.0.1", "::1"])
def test_server_and_clients(certificates, host):
    connect(certificates, host, client=certificates / "ann")
    connect(certificates, host, client=certificates / "bob")

def test_refusals(certificates, tmp_path):
    other = tmp_path / "other"
    generate(other, "client", "eve")

    with pytest.raises(SSLError, match="mismatch|not valid for"):
        connect(certificates, "elsewhere.lan", client=certificates / "ann")
    with pytest.raises(SSLError):
        connect(certificates, "packages.lan")                               # no certificate
    with pytest.raises(SSLError):
        connect(certificates, "packages.lan", client=other / "eve")         # of another authority
    with pytest.raises(SSLError):
        connect(certificates, "packages.lan", client=certificates / "server")
    with pytest.raises(SSLError):
        connect(certificates, "packages.lan", client=certificates / "ann", authority=other / "ca.pem")

def test_renewal_keeps_the_authority(certificates):
    before = (certificates / "ca.pem").read_bytes(), (certificates / "server.pem").read_bytes()
    generate(certificates, "server", "packages.lan")
    assert (certificates / "ca.pem").read_bytes() == before[0]
    assert (certificates / "server.pem").read_bytes() != before[1]
    connect(certificates, "packages.lan", client=certificates / "ann")

@pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX permissions")
def test_keys_are_private(certificates):
    for name in ("ca", "server", "ann"):
        assert S_IMODE(stat(certificates / f"{name}.key").st_mode) == 0o600

@pytest.mark.parametrize("arguments", [
    ("client", "../ann"), ("client", "ca"), ("client", "server"), ("client", ""), ("server", "é.lan"),
    ("server", "a", "--days=0"), ("client", "a", "--days=99999")])
def test_mistakes(tmp_path, arguments):
    assert "wcrgencert: " in generate(tmp_path / "new", *arguments, status=1).stderr
    assert not (tmp_path / "new").exists()

def test_incomplete_authority(certificates):
    (certificates / "ca.key").unlink()
    assert "must be together" in generate(certificates, "client", "zoe", status=1).stderr
    (certificates / "ca.key").write_text("nonsense")
    assert "cannot read" in generate(certificates, "client", "zoe", status=1).stderr
