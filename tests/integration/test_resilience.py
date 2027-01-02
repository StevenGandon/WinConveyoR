"""What must not break an installation: failures, interruptions, several commands at once."""
from json import dumps, loads
from pathlib import Path
from shutil import copytree
from signal import SIGINT
from subprocess import DEVNULL, PIPE, Popen
from threading import Event
from time import monotonic, sleep

import pytest
from conftest import BROKEN_STEPS, WINDOWS, Mirror, QuietHandler, make_client, serve

MANY = 40
AT_ONCE = 6


@pytest.fixture(scope="module")
def own_mirror(tmp_path_factory) -> Mirror:
    """packages that would disturb the other tests"""
    mirror = Mirror(tmp_path_factory.mktemp("resilience"))
    mirror.add_tool("fragile", "1.0.0")
    mirror.add_tool("fragile", "2.0.0", extra=BROKEN_STEPS)
    mirror.add_tool("base", "1.0.0")
    mirror.add_tool("middle", "1.0.0", deps=["base"])
    mirror.add_tool("top", "1.0.0", deps=["middle"])
    for i in range(AT_ONCE):
        mirror.add_tool(f"part{i}", "1.0.0")
    return mirror


@pytest.fixture
def client(own_mirror, tmp_path):
    with serve(own_mirror) as address:
        yield make_client(tmp_path, address)


def _start(client, *args) -> Popen:
    return Popen([*client.command, *args], env=client.env, cwd=client.home, text=True,
                 stdout=PIPE, stderr=PIPE, stdin=DEVNULL)


def test_failed_upgrade_keeps_the_old_version(client):
    prefix = client.home / "elsewhere"
    client.run("install", "fragile:1.0.0", f"--prefix={prefix}", "--set=GREETING=bonjour")
    client.run("upgrade", status=1)
    assert client.installed() == {"fragile:1.0.0"}
    assert client.execute("fragile", prefix) == "fragile 1.0.0"
    assert (prefix / "etc/fragile.conf").read_text() == "bonjour\n"
    assert [path.name for path in client.cache.glob("packages/*")] == ["fragile@1.0.0"]

    client.run("uninstall", "fragile")
    assert not client.program("fragile", prefix).exists()


def test_long_dependency_chain(tmp_path):
    mirror = Mirror(tmp_path)
    for i in range(MANY):
        mirror.add_tool(f"link{i}", "1.0.0", deps=[f"link{i + 1}"] if i + 1 < MANY else [])
    with serve(mirror) as address:
        client = make_client(tmp_path / "home", address)
        client.run("install", "link0")
    assert len(client.installed()) == MANY


def test_several_commands_at_once(client):
    running = [_start(client, "install", f"part{i}") for i in range(AT_ONCE)]
    for process in running:
        output = process.communicate(timeout=60)
        assert process.returncode == 0, output
    assert client.installed() == {f"part{i}:1.0.0" for i in range(AT_ONCE)}


class SlowHandler(QuietHandler):
    sending = Event()

    def copyfile(self, source, outputfile):
        content = source.read()
        if (not self.path.endswith(".gz")):
            outputfile.write(content)
            return
        outputfile.write(content[:10])
        outputfile.flush()
        SlowHandler.sending.set()
        sleep(20)


@pytest.mark.skipif(WINDOWS, reason="Ctrl+C cannot be sent to one process on Windows")
def test_interrupted_download(own_mirror, tmp_path):
    from functools import partial
    from http.server import ThreadingHTTPServer
    from threading import Thread

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SlowHandler, directory=str(own_mirror.folder)))
    server.daemon_threads = True
    Thread(target=server.serve_forever, daemon=True).start()
    client = make_client(tmp_path, f"http://127.0.0.1:{server.server_port}")

    process = _start(client, "install", "base")
    assert SlowHandler.sending.wait(20)
    start = monotonic()
    process.send_signal(SIGINT)
    _, errors = process.communicate(timeout=15)
    assert process.returncode == 130 and "Traceback" not in errors
    assert monotonic() - start < 5
    assert client.installed() == set()
    assert not list(client.cache.glob("packages/*")) and not list(client.cache.glob("*.gz"))
    server.shutdown()


@pytest.mark.skipif(WINDOWS, reason="the profile folder is already private")
def test_configuration_is_private(client):
    client.run("source", "add", "localhost:1", "--key=secret")
    assert (client.home / ".config/wcr/config").stat().st_mode & 0o077 == 0


def test_several_packages(client):
    client.run("install", "base", "nothing", "part0", status=1)
    assert "1 of 3 packages failed" in client.errors
    assert client.installed() == {"base:1.0.0", "part0:1.0.0"}
    client.run("install", "base", "part0", "--set=GREETING=x", status=1)
    client.run("uninstall", "base", "part0")
    assert client.installed() == set()
    client.run("list", "extra", status=1)
    assert "unexpected argument 'extra'" in client.errors


def test_dependencies_no_longer_needed(client):
    client.run("install", "top", "part0")
    client.run("uninstall", "base")
    assert "'base' is still needed by middle" in client.errors
    client.run("install", "top")        # brings it back
    client.run("uninstall", "top")
    assert "2 packages" in client.errors and "wcr autoremove" in client.errors
    client.run("autoremove")
    assert client.installed() == {"part0:1.0.0"}
    assert "Nothing to remove" in client.run("autoremove")


def test_clean(client):
    client.run("install", "base")
    assert list(client.cache.glob("*.gz"))
    client.run("clean")
    assert not list(client.cache.glob("*.gz"))
    assert client.execute("base") == "base 1.0.0"
    client.run("uninstall", "base")


def test_search_ignores_the_case(client):
    assert [pkg["name"] for pkg in client.json("search", "FRAG")] == ["fragile"]


def test_upgrade_skips_what_no_source_offers(client):
    client.run("install", "base")
    client.run("source", "remove", client.json("source")[0]["url"])
    client.run("source", "add", "http://127.0.0.1:1")
    assert "1 skipped" in client.run("upgrade")
    client.run("upgrade", "base", status=1)


def test_address_out_of_the_cache_is_refused(own_mirror, tmp_path):
    copy = Path(copytree(own_mirror.folder, tmp_path / "hostile"))
    for path in copy.glob("pkgs/*"):
        if (path.suffix == ".gz"):
            continue
        content = loads(path.read_text())
        content["address"] = "/pkgs/..\\..\\evil.tar.gz"
        path.write_text(dumps(content))
    hostile = Mirror.__new__(Mirror)
    hostile.folder = copy
    with serve(hostile) as address:
        client = make_client(tmp_path / "home", address)
        client.run("install", "base", status=1)
    assert "invalid archive address" in client.errors
