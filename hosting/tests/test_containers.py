"""The servers of docker-compose.yaml, open or protected, called the way the clients do.
Needs Docker; CONTAINERS_WITHOUT_BUILD=1 uses the images already built."""
import sys
from base64 import b64encode
from contextlib import contextmanager
from os import environ, getgid, getuid
from pathlib import Path
from shutil import copytree, which
from socket import socket
from ssl import SSLError, create_default_context
from subprocess import DEVNULL, PIPE, STDOUT, run
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

import pytest

HOSTING = Path(__file__).resolve().parents[1]
KEY = "pass:word & 'more'"
START_TIMEOUT = 60

if (not which("docker") or run(["docker", "info"], stdout=DEVNULL, stderr=DEVNULL).returncode != 0):
    pytest.skip("needs Docker", allow_module_level=True)

# free ports, instead of the ones of a real server
PORTS = """\
services:
  http-server:
    ports: !override ["127.0.0.1:{http}:80"]
  custom-server:
    ports: !override ["127.0.0.1:{wcr}:1674"]
  https-server:
    ports: !override ["127.0.0.1:{https}:443"]
"""

class Hosting:
    def __init__(self, folder: Path):
        self.folder = Path(
            copytree(HOSTING, folder / "hosting", ignore=lambda *_: ("source", "mirror", ".env", "server.env", "keys"))
        )
        self.certificates = self.folder / "keys" / "https"
        self.certificates.mkdir(parents=True)
        self.ports = {}
        self.opened = []
        for name in ("http", "wcr", "https"):
            sock = socket()
            sock.bind(("127.0.0.1", 0))
            self.ports[name] = sock.getsockname()[1]
            self.opened.append(sock)
        for sock in self.opened:
            sock.close()
        (self.folder / "ports.yaml").write_text(PORTS.format(**self.ports))

    def certificate(self, *arguments):
        run(
            [sys.executable, HOSTING / "mirror-server" / "wcrgencert.py", *arguments, f"--folder={self.certificates}"],
            check=True,
            stdout=DEVNULL,
        )

    def compose(self, *arguments):
        result = run(
            [
                "docker",
                "compose",
                "-p",
                self.folder.parent.name.replace("_", "-").lower(),
                "-f",
                "docker-compose.yaml",
                "-f",
                "ports.yaml",
                *arguments,
            ],
            cwd=self.folder,
            stdout=PIPE,
            stderr=STDOUT,
            text=True,
        )
        assert result.returncode == 0, result.stdout
        return (result.stdout)

    def get(self, path: str, *, https: bool = False, key: str = None, user: str = "wcr", client: str = None) -> tuple:
        """(status, content)"""
        handlers = [ProxyHandler({})]
        if (https):
            context = create_default_context(cafile=self.certificates / "ca.pem")
            if (client):
                context.load_cert_chain(self.certificates / f"{client}.pem", self.certificates / f"{client}.key")
            handlers.append(HTTPSHandler(context=context))
        scheme = "https" if https else "http"
        request = Request(f"{scheme}://127.0.0.1:{self.ports[scheme]}{path}")
        if (key is not None):
            request.add_header("Authorization", f"Basic {b64encode(f'{user}:{key}'.encode()).decode()}")
        try:
            with build_opener(*handlers).open(request, timeout=10) as response:
                return (response.status, response.read())
        except HTTPError as e:
            return (e.code, e.read())

@contextmanager
def hosting(folder: Path, services: list, settings: dict, server: dict):
    server_folder = Hosting(folder)
    settings = {
        "MIRROR_DIR": "./mirror-example",
        "KEYS_DIR": "./keys",
        "MIRROR_UID": getuid(),
        "MIRROR_GID": getgid(),
        **settings,
    }
    (server_folder.folder / ".env").write_text("".join(f"{name}={value}\n" for name, value in settings.items()))
    (server_folder.folder / "server.env").write_text(
        "".join(f'{name}="{value}"\n' for name, value in {"WCR_PASSWORD": "administrator", **server}.items())
    )
    server_folder.certificate("server", "127.0.0.1")
    server_folder.certificate("client", "ann")
    build = [] if "CONTAINERS_WITHOUT_BUILD" in environ else ["--build"]

    try:
        server_folder.compose(
            "up", "--detach", *build, "--no-deps", "--wait", "--wait-timeout", str(START_TIMEOUT), *services
        )
        if ("https-server" in services):        # it has no health check
            limit = monotonic() + START_TIMEOUT
            while True:
                try:
                    with socket() as sock:
                        sock.connect(("127.0.0.1", server_folder.ports["https"]))
                    server_folder.get("/", https=True, client="ann")
                    break
                except (OSError, URLError):
                    assert monotonic() < limit, server_folder.compose("logs")
                    sleep(0.2)
        yield server_folder
    finally:
        server_folder.compose("down", "--volumes", "--timeout", "2")

def test_open_source(tmp_path):
    with hosting(tmp_path, ["http-server"], {}, {}) as server:
        status, listing = server.get("/pkgs.list")
        assert status == 200 and listing == (HOSTING / "mirror-example" / "pkgs.list").read_bytes()
        assert server.get("/pkgs.list", key="anything")[0] == 200
        assert server.get("/backups/")[0] == 403

def test_source_with_an_access_key(tmp_path):
    with hosting(tmp_path, ["http-server"], {}, {"WCR_ACCESS": KEY}) as server:
        assert server.get("/pkgs.list")[0] == 401
        assert server.get("/pkgs.list", key="wrong")[0] == 401
        assert server.get("/pkgs.list", key="administrator")[0] == 401
        assert server.get("/pkgs.list", key=KEY, user="other")[0] == 401
        assert server.get("/pkgs.list", key=KEY)[0] == 200
        assert server.get("/server_pubkey.pem")[0] == 404  # public, but this example has none
        assert "administrator" not in server.compose(
            "exec", "http-server", "sh", "-c", "tr '\\0' '\\n' < /proc/1/environ"
        )


def test_https_with_an_own_certificate(tmp_path):
    with hosting(
        tmp_path,
        ["http-server", "https-server"],
        {"COMPOSE_PROFILES": "tls", "DOMAIN": "127.0.0.1", "HTTPS_CERTIFICATE": "own"},
        {"WCR_ACCESS": KEY},
    ) as server:
        assert server.get("/pkgs.list", https=True)[0] == 401
        assert server.get("/pkgs.list", https=True, key=KEY)[0] == 200

def test_https_with_client_certificates(tmp_path):
    with hosting(
        tmp_path,
        ["http-server", "https-server"],
        {"COMPOSE_PROFILES": "tls", "DOMAIN": "127.0.0.1", "HTTPS_CERTIFICATE": "own", "HTTPS_CLIENTS": "certificate"},
        {},
    ) as server:
        assert server.get("/pkgs.list", https=True, client="ann")[0] == 200
        with pytest.raises((SSLError, URLError, OSError)):
            server.get("/pkgs.list", https=True)

@pytest.mark.parametrize("certificate", ["public", "address", "own"])
@pytest.mark.parametrize("clients", ["everyone", "certificate"])
def test_every_https_setting_is_valid(tmp_path, certificate, clients):
    folder = Hosting(tmp_path)
    folder.certificate("server", "packages.example.org")
    result = run(
        [
            "docker",
            "run",
            "--rm",
            "-e",
            "DOMAIN=packages.example.org",
            "-e",
            f"HTTPS_CERTIFICATE={certificate}",
            "-e",
            f"HTTPS_CLIENTS={clients}",
            "-v",
            f"{HOSTING / 'https'}:/etc/caddy:ro",
            "-v",
            f"{folder.certificates}:/certificates:ro",
            "caddy:2-alpine",
            "caddy",
            "validate",
            "--config",
            "/etc/caddy/Caddyfile",
        ],
        stdout=PIPE,
        stderr=STDOUT,
        text=True,
    )
    assert result.returncode == 0, result.stdout
