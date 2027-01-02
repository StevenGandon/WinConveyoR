"""The background service, on packages installed with the command line client."""
import sys
from json import dumps
from os import environ
from pathlib import Path
from shlex import split
from subprocess import PIPE, STDOUT, Popen, run
from time import monotonic, sleep

import pytest
from conftest import WINDOWS

DAEMON = split(environ["WCR_DAEMON"]) if "WCR_DAEMON" in environ else [
    sys.executable, str(Path(__file__).resolve().parents[2] / "daemon" / "main.py")]
WAIT_TIMEOUT = 20


class Service:
    def __init__(self, client):
        self.client = client
        self.config = client.home / "daemon.conf"
        self.process = None

    def configure(self, **settings):
        disabled = {"auto_verify": False, "auto_watch": False}
        self.config.write_text(dumps({**disabled, **settings}))

    def once(self, status: int = 0) -> str:
        result = run([*DAEMON, f"--config={self.config}", "--once"], env=self.client.env, stdout=PIPE, stderr=STDOUT, text=True, timeout=60)
        assert result.returncode == status, result.stdout
        return result.stdout

    def start(self):
        self.process = Popen([*DAEMON, f"--config={self.config}"], env=self.client.env, stdout=PIPE, stderr=STDOUT)

    def log(self) -> str:
        path = self.client.cache / "daemon.log"
        return path.read_text() if path.exists() else ""

    def wait_log(self, text: str, count: int = 1):
        deadline = monotonic() + WAIT_TIMEOUT
        while self.log().count(text) < count:
            assert monotonic() < deadline, f"{text!r} not found in:\n{self.log()}"
            sleep(0.05)

    def terminate(self):
        if WINDOWS:     # nothing softer than killing it, with the process started by the executable
            run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], stdout=PIPE, stderr=STDOUT)
        else:
            self.process.terminate()

    def stop(self):
        self.terminate()
        self.process.communicate(timeout=WAIT_TIMEOUT)
        assert WINDOWS or self.process.returncode == 0


@pytest.fixture
def service(http_client):
    service = Service(http_client)
    yield service
    if service.process and service.process.poll() is None:
        service.terminate()
        service.process.communicate()


def test_integrity(service):
    service.client.run("install", "tool")
    service.configure(auto_verify=True)
    assert "tool:1.10.0: OK" in service.once()

    archive, = service.client.cache.glob("tool_*.gz")
    archive.write_bytes(b"altered")
    assert "tool:1.10.0: MISMATCH" in service.once()


def test_update(service):
    service.client.run("install", "tool:1.9.0")
    service.configure(auto_update=True)
    output = service.once()
    assert "tool 1.9.0 -> 1.10.0" in output and "1 upgraded" in output
    assert service.client.installed() == {"tool:1.10.0"}
    assert "0 upgraded, 1 up to date" in service.once()


def test_update_and_cleanup_together(service):
    service.client.run("install", "tool:1.9.0")
    service.configure(auto_update=True, auto_clean=True)
    assert "1 upgraded" in service.once()
    assert not list(service.client.cache.glob("*.gz"))
    assert service.client.execute("tool") == "tool 1.10.0"


def test_without_state(service, tmp_path):
    (tmp_path / ".config/wcr/config").unlink()
    service.configure(auto_verify=True, auto_update=True, auto_clean=True)
    assert service.once().count("no WCR state found") == 3


@pytest.mark.parametrize("content, message", [
    ("{", "Expecting"), ("[]", "JSON object"), ('{"interval": 0}', "'interval'"),
    ('{"auto_clean": "no"}', "'auto_clean'"), ('{"auto_cleanup": true}', "unknown setting")])
def test_bad_configuration(service, content, message):
    service.config.write_text(content)
    assert message in service.once(status=1)


def test_jobs_are_repeated_and_stop_is_clean(service):
    service.client.run("install", "tool")
    service.configure(auto_verify=True, interval=1)
    service.start()
    service.wait_log("check complete", 2)
    assert service.log().count("tool:1.10.0: OK") in (2, 3)
    service.stop()
    assert WINDOWS or "stopped" in service.log()


@pytest.mark.xdist_group("registry")
def test_watched_folder(service):
    client = service.client
    service.configure(auto_watch=True, watch_interval=1)
    service.start()
    client.run("install", "integration_demo:1.0.0")     # while the daemon runs
    inbox = client.prefix / "share/integration_demo/inbox"
    service.wait_log("watching")
    (inbox / "report.txt").write_text("1")
    service.wait_log("added report.txt")
    service.wait_log("integration-demo 1.0.0")
    service.wait_log("status 0")
    service.stop()

    (inbox / "report.txt").unlink()                     # while it is stopped
    service.start()
    service.wait_log("deleted report.txt")
    client.run("uninstall", "integration_demo")
    service.wait_log("no longer watching")
    service.stop()
