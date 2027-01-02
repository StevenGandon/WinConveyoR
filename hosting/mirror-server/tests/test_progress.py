"""The progress of the long steps: packing and sending a package."""
from contextlib import closing
from io import StringIO
from socket import socketpair
from threading import Thread

from src.builder.package_builder import pack_directory
from src.common import ProgressLine, Style
from src.network import Message
from src.network.client import Client

TIMEOUT = 30

class Terminal(StringIO):
    def isatty(self):
        return (True)

def test_progress_line_is_removed(monkeypatch):
    terminal = Terminal()
    monkeypatch.setattr(ProgressLine, "INTERVAL", 0)
    with ProgressLine("Sending", Style(), terminal) as progress:
        progress(512, 1024)
    assert " 50%  512 B / 1.0 KB" in terminal.getvalue() and terminal.getvalue().endswith("\r\033[K")

def test_progress_line_is_silent_in_a_file(monkeypatch):
    output = StringIO()
    monkeypatch.setattr(ProgressLine, "INTERVAL", 0)
    with ProgressLine("Sending", Style(), output) as progress:
        progress(512, 1024)
    assert output.getvalue() == ""

def test_pack_reports_its_progress(tmp_path):
    assets, steps = tmp_path / "assets", []
    assets.mkdir()
    (assets / "data").write_bytes(b"a" * 1_000_000)
    pack_directory(str(assets), str(tmp_path / "quiet"))
    pack_directory(str(assets), str(tmp_path / "followed"), on_progress=lambda *step: steps.append(step))
    assert (tmp_path / "quiet").read_bytes() == (tmp_path / "followed").read_bytes()
    assert steps == sorted(steps) and steps[-1][0] >= steps[-1][1] == 1_000_000

def test_send_reports_its_progress():
    content, steps, received = "x" * (Client.SEND_CHUNK * 2), [], []
    left, right = socketpair()
    with closing(Client(left)) as sender, closing(Client(right)) as receiver:
        reader = Thread(target=lambda: received.append(receiver.read().content))
        reader.start()
        sender.write(Message(Message.MAGIC, 0, content), on_progress=lambda *step: steps.append(step))
        reader.join(TIMEOUT)
    assert received == [content]
    assert len(steps) == 3 and steps[-1][0] == steps[-1][1]
