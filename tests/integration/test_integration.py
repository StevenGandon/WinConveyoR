"""F33 and F34: what packages register in the system, on Linux."""
import sys
from subprocess import PIPE, run

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux session files")


def login_shell(client, command: str) -> str:
    env = {"HOME": str(client.home), "PATH": "/usr/bin:/bin"}
    return run(["sh", "-c", f'. "$HOME/.profile"; {command}'], env=env, stdout=PIPE, text=True, check=True).stdout.strip()


def test_variables_and_path(http_client):
    http_client.run("install", "integration_demo:1.0.0")
    data = http_client.prefix / "share/integration_demo"
    assert login_shell(http_client, "echo $WCR_DEMO_HOME") == str(data)
    assert login_shell(http_client, "integration-demo").splitlines() == ["integration-demo 1.0.0", f"WCR_DEMO_HOME={data}"]

    http_client.run("uninstall", "integration_demo")
    assert login_shell(http_client, "echo -$WCR_DEMO_HOME") == "-"
    assert str(http_client.prefix) not in login_shell(http_client, "echo $PATH")


def test_shell_files_are_kept(http_client):
    profile = http_client.home / ".profile"
    profile.write_text("export MINE=1\n")
    http_client.run("install", "integration_demo:1.0.0")
    http_client.run("uninstall", "integration_demo")
    http_client.run("install", "integration_demo:1.0.0")
    assert profile.read_text().startswith("export MINE=1\n")
    assert profile.read_text().count("wcr/env.sh") == 2      # one line, that names the file twice


def test_shortcuts(http_client):
    config = http_client.home / ".config"
    config.mkdir(exist_ok=True)
    (config / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Bureau"\n')
    http_client.run("install", "integration_demo:1.0.0")
    entries = [http_client.home / ".local/share/applications/wcr-WinConveyoR-Demo.desktop",
               http_client.home / "Bureau/wcr-WinConveyoR-Demo.desktop"]
    for entry in entries:
        assert f'Exec="{http_client.prefix}/bin/integration-demo"' in entry.read_text()
    http_client.run("uninstall", "integration_demo")
    assert not any(entry.exists() for entry in entries)


def test_second_version_keeps_the_first_one_active(http_client):
    http_client.run("install", "integration_demo:1.0.0")
    http_client.run("install", "integration_demo:2.0.0")
    assert "already belongs" in http_client.errors
    assert login_shell(http_client, "integration-demo").startswith("integration-demo 1.0.0")
    assert login_shell(http_client, "integration-demo-2.0.0").startswith("integration-demo 2.0.0")
    http_client.run("uninstall", "integration_demo:2.0.0")
    assert login_shell(http_client, "integration-demo").startswith("integration-demo 1.0.0")
    http_client.run("uninstall", "integration_demo")
    assert http_client.json("integrations") == []


def test_integrations_command(http_client):
    http_client.run("install", "integration_demo:1.0.0")
    kinds = [entry["kind"] for entry in http_client.json("integrations", "integration_demo")]
    assert kinds == ["env", "path", "shortcut", "shortcut", "watch"]


def test_service_unit(http_client):
    http_client.run("install", "service_demo")
    service, = http_client.json("integrations", "service_demo")
    assert service["name"] == "wcr-service-demo"
    http_client.run("uninstall", "service_demo")
    assert http_client.json("integrations") == []
