"""What the client shows in a real terminal. Everywhere else its output does not change:
the other tests read it."""
import sys
from contextlib import contextmanager
from functools import partial
from http.server import ThreadingHTTPServer
from os import urandom
from re import sub
from threading import Event, Thread
from time import monotonic

import pytest
from conftest import TOOL_CONFIG, QuietHandler, make_client

if (sys.platform.startswith("win")):
    pytest.skip("needs a pseudo terminal", allow_module_level=True)

from fcntl import ioctl  # noqa: E402
from os import (  # noqa: E402
    chdir,
    close,
    environ,
    execvpe,
    kill,
    read,
    waitpid,
    waitstatus_to_exitcode,
    write,
)
from pty import fork  # noqa: E402
from signal import SIGINT  # noqa: E402
from struct import pack  # noqa: E402
from termios import TIOCSWINSZ  # noqa: E402

TIMEOUT = 30
CTRL_C = b"\x03"


class Terminal:
    def __init__(self, client, *args):
        self.output = ""
        self.pid, self.fd = fork()
        if (self.pid == 0):
            chdir(client.home)
            ioctl(0, TIOCSWINSZ, pack("HHHH", 30, 100, 0, 0))
            execvpe(client.command[0], [*client.command, *args], {**client.env, "TERM": "xterm-256color", "PYTHONIOENCODING": "utf-8"})

    def read_until(self, text: str = None):
        """up to this text, or to the end"""
        deadline = monotonic() + TIMEOUT
        while (text is None or text not in self.output):
            assert monotonic() < deadline, self.output
            try:
                data = read(self.fd, 4096)
            except OSError:         # Linux: the program has ended
                data = b""
            if (not data):
                assert text is None, self.output
                return
            self.output += data.decode(errors="replace")

    def type(self, keys: bytes):
        write(self.fd, keys)

    def end(self) -> int:
        self.read_until()
        close(self.fd)
        return waitstatus_to_exitcode(waitpid(self.pid, 0)[1])

    def lines(self) -> list:
        """what stays on the screen: the live line is erased each time it changes"""
        lines = [line.split("\r\033[0K")[-1] for line in self.output.replace("\r\n", "\n").split("\n")]
        return [sub(r"\033\[[0-9;]*m", "", line).rstrip() for line in lines if line]


@pytest.fixture(scope="module")
def big_package(mirror):
    folder = mirror.work / "big"
    folder.mkdir()
    (folder / "data").write_bytes(urandom(3_000_000))
    for name in ("tool.sh", "tool.cmd", "write_conf.cmd"):
        (folder / name).write_text("")
    config = mirror.work / "big.yaml"
    config.write_text(TOOL_CONFIG.format(name="big", version="1.0.0", deps=[], machine="any", extra=""))
    mirror.add(folder, config)
    return "big"


@contextmanager
def slow_server(mirror):
    """stops in the middle of the big archive until told to go on"""
    go_on = Event()

    class Handler(QuietHandler):
        def copyfile(self, source, output):
            content = source.read()
            output.write(content[:len(content) // 2])
            if (len(content) > 1_000_000):
                go_on.wait(TIMEOUT)
            output.write(content[len(content) // 2:])

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(mirror.folder)))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", go_on
    finally:
        go_on.set()
        server.shutdown()


def test_progress_bar_then_one_line(mirror, big_package, tmp_path):
    with slow_server(mirror) as (address, go_on):
        client = make_client(tmp_path, address)
        terminal = Terminal(client, "install", big_package, "--yes")
        terminal.read_until("%")
        go_on.set()
        assert terminal.end() == 0
    assert "MB / 2.9 MB" in terminal.output
    line, = terminal.lines()
    assert line.startswith(f"✓ big 1.0.0 installed from {address}")


def test_ctrl_c_stops_a_download(mirror, big_package, tmp_path):
    with slow_server(mirror) as (address, go_on):
        client = make_client(tmp_path, address)
        terminal = Terminal(client, "install", big_package, "--yes")
        terminal.read_until("%")
        terminal.type(CTRL_C)
        go_on.set()
        assert terminal.end() == 130
        assert terminal.lines()[-1] == "✗ Interrupted."
        assert "Traceback" not in terminal.output
        assert client.installed() == set()
        client.run("install", big_package, "--yes")     # the half archive is not used
        assert client.installed() == {"big:1.0.0"}


def test_ctrl_c_sent_several_times(mirror, big_package, tmp_path):
    """The executable passes on the Ctrl+C that the terminal has already sent: it comes at least twice"""
    with slow_server(mirror) as (address, go_on):
        terminal = Terminal(make_client(tmp_path, address), "install", big_package, "--yes")
        terminal.read_until("%")
        stopped = Event()

        def insist():
            while (not stopped.wait(0.002)):
                kill(terminal.pid, SIGINT)

        thread = Thread(target=insist)
        thread.start()
        try:
            # until the very end, but the small launcher of the executable, which removes its files
            # after our program, does not resist a signal
            terminal.read_until("Interrupted." if "WCR_CLI" in environ else None)
        finally:
            stopped.set()
            thread.join()
        assert terminal.end() == 130
        assert terminal.lines()[-1] == "✗ Interrupted."
        assert "Traceback" not in terminal.output


def test_dependency_and_tables(http_client):
    terminal = Terminal(http_client, "install", "app", "--yes")
    assert terminal.end() == 0
    assert [line.split(" from")[0] for line in terminal.lines()] == ["✓ library 1.0.0 dependency", "✓ app 1.0.0 installed"]

    terminal = Terminal(http_client, "list")
    assert terminal.end() == 0
    assert terminal.lines() == ["NAME     VERSION", "library  1.0.0    (dependency)", "app      1.0.0", "2 packages installed."]


def test_failure_comes_before_its_details(http_client):
    terminal = Terminal(http_client, "uninstall", "nothing")
    assert terminal.end() == 1
    assert terminal.lines() == ["✗ Cannot remove 'nothing'.", "    'nothing' is not installed"]


def test_plain_terminal(http_client):
    terminal = Terminal(http_client, "--no-ansi", "--ascii", "update")
    assert terminal.end() == 0
    assert "\033" not in terminal.output and terminal.output.isascii()
    assert terminal.lines()[-1] == "+ Package lists updated."
