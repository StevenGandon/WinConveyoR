"""The administration console, used the way an administrator does: typed in a terminal."""
import re
import sys
from json import dumps
from os import close, read, write
from os.path import abspath, dirname, join
from select import select
from subprocess import PIPE, Popen, run
from time import monotonic

import pytest

if (sys.platform.startswith("win")):
    pytest.skip("needs a POSIX terminal", allow_module_level=True)

from pty import openpty  # noqa: E402

CONSOLE = abspath(join(dirname(__file__), "..", "wcrmgr.py"))
ANSWER_TIMEOUT = 15
COLORS = re.compile(r"\x1b\[[0-9;]*m")
# the prompt is drawn again at each key: "\r[1f]>>> what is typed", end of line erased, cursor moved back
REDRAW = re.compile(r"\r(\[[0-9a-f]+\])?>>> [^\r\n\x1b]*(\x1b\[K(\x1b\[\d+D)?)?")

def _visible(output: str) -> str:
    return (REDRAW.sub("", COLORS.sub("", output)))

class Console:
    def __init__(self, port: int, *options):
        self._terminal, side = openpty()
        self.process = Popen(
            [sys.executable, CONSOLE, "127.0.0.1", f"--port={port}", *options], stdin=side, stdout=side, stderr=side
        )
        close(side)
        self._output = ""

    def wait(self, text: str) -> str:
        """what the console displayed until this text"""
        limit = monotonic() + ANSWER_TIMEOUT
        while True:
            shown = _visible(self._output)
            if (text in shown):
                self._output = ""
                return (shown)
            assert monotonic() < limit, f"{text!r} not displayed: {shown!r}"
            if (select([self._terminal], [], [], 0.1)[0]):
                try:
                    self._output += read(self._terminal, 65536).decode(errors="replace")
                except OSError:                 # Linux: the program has closed the terminal
                    assert text in _visible(self._output), f"closed before {text!r}: {self._output!r}"

    def type(self, keys: str):
        write(self._terminal, keys.encode())

    def ask(self, command: str, expected: str) -> str:
        self.type(f"{command}\n")
        return (self.wait(expected))

    def stop(self):
        if (self.process.poll() is None):
            self.process.terminate()
        self.process.wait(ANSWER_TIMEOUT)
        close(self._terminal)

@pytest.fixture
def console(server):
    console = Console(server)
    console.wait("wcr source server")
    yield console
    console.stop()

def test_publish_and_remove(console, tmp_path, mirror_folder):
    infos, archive = tmp_path / "infos", tmp_path / "typed.tar.gz"
    infos.write_text(
        dumps({"package": "typed", "version": "1.0", "architecture": "any", "machine": "any", "depends": []})
    )
    archive.write_bytes(b"content")

    console.ask("list_packages", "needs a session")
    console.ask("connect wrong", "invalid password")
    console.type("connect admin\n")
    console.ask(f"add_pkg {infos} {archive}", "ok")
    console.ask("write", "written")
    assert "typed" in console.ask("list_packages", "2 packages.")
    assert "typed,1.0," in (mirror_folder / "pkgs.list").read_text()

    assert re.search(
        r"VERSION +ARCHITECTURE +MACHINE +HASH\s+1\.0 +any +any ",
        console.ask("get_pkg_listing typed", "1.0      any           any "),
    )
    console.ask("purge_pkg typed", "ok")
    console.ask("undo", "undone")
    console.ask("redo", "redone")
    console.ask("write", "written")
    assert "typed" not in (mirror_folder / "pkgs.list").read_text()

def test_mistakes_are_explained(console):
    console.ask("nonsense", "command not found 'nonsense'")
    console.ask("connect", "usage: connect <password>")
    console.ask("connect a b", "usage: connect <password>")
    console.type("connect admin\n")
    console.ask("add_pkg /missing /missing", "package_data: '/missing' is not a valid file")

def test_line_editing(console):
    console.type("nonsenze\x1b[D\x7fs\n")                # left, delete the z, type s
    console.wait("command not found 'nonsense'")
    console.ask("\x1b[A", "command not found 'nonsense'")   # up: the previous command again

def test_help(console):
    assert "add_pkg <package_data> <package_archive>" in console.ask("help", "Go back to one of them")

def test_completion(console):
    console.ask("list_s\t", "no session.")
    console.ask("list_\t", "list_sessions  list_packages  list_backups")

def test_quit(console):
    console.type("quit\n")
    assert console.process.wait(ANSWER_TIMEOUT) == 0

def test_no_server():
    terminal, side = openpty()
    result = run(
        [sys.executable, CONSOLE, "127.0.0.1", "--port=1"],
        stdin=side,
        capture_output=True,
        text=True,
        timeout=ANSWER_TIMEOUT,
    )
    close(side)
    close(terminal)
    assert result.returncode == 1 and "failed to connect" in result.stdout

def test_encrypted_console(tmp_path_factory, start_server):
    folder = tmp_path_factory.mktemp("keys")
    run([sys.executable, join(dirname(CONSOLE), "wcrgenkey.py"), "secret"], cwd=folder, check=True)
    with start_server(folder / "mirror", WCR_RSA=str(folder / "private.pem"), WCR_RSA_PASS="secret") as port:
        console = Console(port, f"--key={folder / 'public.pem'}", "--secure")
        try:
            console.wait("wcr source server")
            console.type("connect admin\n")
            console.ask("new_pkg secret_tool", "ok")
            assert "secret_tool" in console.ask("list_packages", "1 package.")
        finally:
            console.stop()
