"""F33 and F34: what packages register in the system, on Windows. These tests write in
HKEY_CURRENT_USER and check that uninstalling restores it."""
import sys
from subprocess import run

import pytest

if not sys.platform.startswith("win"):
    pytest.skip("Windows only", allow_module_level=True)

import winreg  # noqa: E402

# side by side runs share this registry: these tests take turns
pytestmark = pytest.mark.xdist_group("registry")

DEMO_KEY = r"Software\WinConveyoR\Demo"


def user_value(key: str, name: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except FileNotFoundError:
        return None


def same_path(a, b) -> bool:
    return str(a).replace("/", "\\").lower() == str(b).replace("/", "\\").lower()


def user_path() -> list:
    return [entry for entry in (user_value("Environment", "Path") or "").split(";") if entry]


@pytest.fixture
def clean_user():
    before = user_path()
    yield
    assert user_path() == before
    assert user_value("Environment", "WCR_DEMO_HOME") is None
    assert user_value(DEMO_KEY, "Version") is None


def test_variables_path_and_registry(http_client, clean_user):
    http_client.run("install", "integration_demo:1.0.0")
    assert same_path(user_value("Environment", "WCR_DEMO_HOME"), http_client.prefix / "share/integration_demo")
    assert same_path(user_path()[0], http_client.prefix / "bin")
    assert user_value(DEMO_KEY, "Version") == "1.0.0"
    assert user_value(DEMO_KEY, "Enabled") == 1
    http_client.run("uninstall", "integration_demo")


def test_two_versions(http_client, clean_user):
    http_client.run("install", "integration_demo:1.0.0")
    http_client.run("install", "integration_demo:2.0.0")
    assert user_value(DEMO_KEY, "Version") == "1.0.0"
    assert http_client.execute("integration-demo").startswith("integration-demo 1.0.0")
    assert http_client.execute("integration-demo-2.0.0").startswith("integration-demo 2.0.0")
    http_client.run("uninstall", "integration_demo:2.0.0")
    assert http_client.execute("integration-demo").startswith("integration-demo 1.0.0")
    http_client.run("uninstall", "integration_demo")


def test_shortcuts(http_client, clean_user):
    http_client.run("install", "integration_demo:1.0.0")
    messages = http_client.errors
    shortcuts = [entry["path"] for entry in http_client.json("integrations") if entry["kind"] == "shortcut"]
    assert len(shortcuts) == 2, messages
    for path in shortcuts:
        assert path.endswith("WinConveyoR Demo.lnk")
        with open(path, "rb") as fp:
            assert fp.read(4) == b"L\0\0\0"
    http_client.run("uninstall", "integration_demo")
    for path in shortcuts:
        with pytest.raises(FileNotFoundError):
            open(path, "rb")


def test_service(http_client):
    """needs an administrator, like every Windows service"""
    http_client.run("install", "service_demo")
    assert run(["sc", "query", "wcr-service-demo"]).returncode == 0
    http_client.run("uninstall", "service_demo")
    assert run(["sc", "query", "wcr-service-demo"]).returncode != 0
