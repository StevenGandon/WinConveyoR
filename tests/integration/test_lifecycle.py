"""Update, install, check, upgrade and uninstall against a local mirror."""
from functools import partial
from http.server import ThreadingHTTPServer
from os.path import lexists
from shutil import copyfile, copytree
from threading import Thread

import pytest
from conftest import OTHER_SYSTEM, Mirror, QuietHandler, make_client, serve


def test_lifecycle(client):
    assert [pkg["name"] for pkg in client.json("search", "tool")] == ["tool"]
    client.run("install", "tool")
    assert client.installed() == {"tool:1.10.0"}
    assert client.execute("tool") == "tool 1.10.0"
    assert "OK" in client.run("check", "tool")
    client.run("uninstall", "tool")
    assert client.installed() == set()
    assert not client.program("tool").exists()
    assert not list(client.cache.glob("packages/*"))


def test_best_build_for_this_machine(client):
    # 3.0.0 only exists for another system, 1.10.0 is more recent than 1.9.0
    client.run("install", "tool")
    assert client.installed() == {"tool:1.10.0"}
    client.run("install", "tool:3.0.0", status=1)
    assert "3.0.0" in client.errors
    assert client.installed() == {"tool:1.10.0"}


def test_dependencies(client):
    client.run("install", "app")
    assert {(p["name"], p["is_dependency"]) for p in client.json("list")} == {("app", False), ("library", True)}
    client.run("install", "library")
    assert {(p["name"], p["is_dependency"]) for p in client.json("list")} == {("app", False), ("library", False)}


def test_versions_side_by_side(client):
    client.run("install", "tool:1.9.0")
    client.run("install", "tool:1.10.0")
    assert client.installed() == {"tool:1.9.0", "tool:1.10.0"}
    assert client.execute("tool") == "tool 1.9.0"
    assert client.execute("tool-1.10.0") == "tool 1.10.0"

    client.run("uninstall", "tool", status=1)
    assert "tool:1.9.0" in client.errors and "tool:1.10.0" in client.errors

    client.run("uninstall", "tool:1.10.0")
    assert client.execute("tool") == "tool 1.9.0"
    assert not lexists(client.program("tool-1.10.0"))
    assert not (client.prefix / "versions").exists()


def test_upgrade_keeps_prefix_and_answers(client):
    prefix = client.home / "elsewhere"
    client.run("install", "tool:1.9.0", f"--prefix={prefix}", "--set=GREETING=bonjour")
    outdated, = client.json("outdated")
    assert (outdated["version"], outdated["available"]) == ("1.9.0", "1.10.0")
    client.run("upgrade")
    assert client.json("outdated") == []
    assert client.installed() == {"tool:1.10.0"}
    assert client.execute("tool", prefix) == "tool 1.10.0"
    assert (prefix / "etc/tool.conf").read_text() == "bonjour\n"
    assert "1 up to date" in client.run("upgrade", "tool")


def test_reinstall_replaces(client):
    client.run("install", "tool")
    client.run("install", "tool", "--set", "GREETING=again,and again")
    assert client.installed() == {"tool:1.10.0"}
    assert (client.prefix / "etc/tool.conf").read_text() == "again,and again\n"


def test_failed_install_leaves_nothing(client):
    client.run("install", "broken", status=1)
    assert client.installed() == set()
    assert not client.program("broken").exists()
    assert not list(client.cache.glob("packages/*"))
    assert not list(client.home.glob(".config/wcr/env.d/*"))


def test_purge_deletes_user_data(client):
    client.run("install", "tool")
    data = client.prefix / "var/tool"
    data.mkdir(parents=True)
    client.run("uninstall", "tool")
    assert data.exists()
    client.run("install", "tool")
    client.run("purge", "tool")
    assert not data.exists()


def test_info_and_listing(client):
    versions = {variant["version"] for variant in client.json("info", "tool")}
    assert versions == {"1.9.0", "1.10.0", "3.0.0"}
    meta = client.json("info", "app:1.0.0")
    assert meta["depends"] == ["library"] and len(meta["SHA256"]) == 64
    assert client.json("update", "tool") == client.json("info", "tool")


def test_unknown_package(client):
    client.run("install", "nothing", status=1)
    client.run("info", "nothing", status=1)
    client.run("uninstall", "nothing", status=1)
    client.run("upgrade", "nothing", status=1)


@pytest.mark.skipif(OTHER_SYSTEM == "linux", reason="the example is a shell script")
def test_procedure_override(client, request):
    procedure = request.config.rootpath / "hosting/mirror-server/examples/wizard_demo/custom_procedure.yaml"
    names = [option["name"] for option in client.json("options", "wizard_demo", f"--procedure={procedure}")]
    assert names == ["APP_DIR"]
    client.run("install", "wizard_demo", f"--procedure={procedure}")
    assert (client.prefix / "opt/wizard_demo/wizard-demo").exists()
    client.run("uninstall", "wizard_demo")
    assert not (client.prefix / "opt/wizard_demo").exists()


@pytest.mark.parametrize("spec", ["../../etc", "a/b", "tool:../x", "", ".hidden"])
def test_hostile_names_are_refused(http_client, spec):
    http_client.run("install", spec, status=1)
    http_client.run("uninstall", spec, status=1)


def test_list_check(http_client):
    client = http_client
    assert "up to date" in client.run("check")
    cached, = client.cache.glob("lists/*.hash")
    cached.write_text("0" * 64)
    assert "outdated" in client.run("check", status=1)
    client.run("update")
    client.run("check")


def _serve(folder) -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(folder)))
    Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


def test_altered_archive_is_refused(mirror, tmp_path):
    copy = tmp_path / "altered"
    copytree(mirror.folder, copy, copy_function=copyfile)
    archive, = copy.glob("pkgs/library_*.gz")
    archive.write_bytes(archive.read_bytes() + b"x")
    home = tmp_path / "home"
    home.mkdir()
    client = make_client(home, _serve(copy))
    client.run("install", "library", status=1)
    assert "SHA256 mismatch" in client.errors
    assert client.installed() == set()

    # another source with the right file takes over
    client.run("source", "add", _serve(mirror.folder))
    client.run("install", "library")
    assert client.installed() == {"library:1.0.0"}


def test_dead_source_does_not_block(http_client):
    http_client.run("source", "add", "http://127.0.0.1:1")
    http_client.run("update")
    http_client.run("install", "tool")
    assert http_client.installed() == {"tool:1.10.0"}


def test_encrypted_source(encrypted_source, tmp_path):
    address, public_key = encrypted_source
    client = make_client(tmp_path, address, f"--pubkey={public_key}")
    source, = client.json("source")
    assert source["encrypted"] and not source["protected"]
    client.run("install", "app")
    assert client.installed() == {"app:1.0.0", "library:1.0.0"}
    assert "OK" in client.run("check", "app")


def test_wrong_credentials(encrypted_source, wcr_source, tmp_path):
    client = make_client(tmp_path, wcr_source, "--key=reader")
    client.run("source", "remove", wcr_source)
    client.run("source", "add", wcr_source, "--key=wrong")
    client.run("update", status=1)
    client.run("source", "remove", wcr_source)
    client.run("source", "add", encrypted_source[0])
    client.run("update", status=1)


def test_download(http_source, http_client):
    http_client.run("download", f"{http_source}/checksum.hsh", http_client.home)
    assert (http_client.home / "checksum.hsh").stat().st_size > 0
    http_client.run("download", f"{http_source}/missing", http_client.home, status=1)
    assert not (http_client.home / "missing").exists()


def test_one_source_for_one_install(http_source, tmp_path):
    client = make_client(tmp_path, "http://127.0.0.1:1", status=1)
    config = tmp_path / ".config" / "wcr" / "config"
    configured = config.read_text()

    client.run("install", "app", f"--source={http_source}")
    assert client.installed() == {"app:1.0.0", "library:1.0.0"}
    assert [option["name"] for option in client.json("options", "tool", f"--source={http_source}")] == ["GREETING"]
    client.run("install", "tool", "--source=http://127.0.0.1:2", status=1)
    assert config.read_text() == configured


def test_dependencies_of_one_source(mirror, http_source, tmp_path):
    """the dependency comes from the configured source when --source does not have it"""
    alone = Mirror(tmp_path)
    alone.add_tool("addon", "1.0.0", deps=["library"])
    client = make_client(tmp_path / "home", http_source)
    with serve(alone) as address:
        client.run("install", "addon", f"--source={address}")
    assert client.installed() == {"addon:1.0.0", "library:1.0.0"}
