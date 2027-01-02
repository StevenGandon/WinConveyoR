import pathlib
import sys
from io import StringIO

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.append(str(ROOT / "cli"))

from src.graphic import *  # noqa: E402,F403

COPIES = ("cli/src/graphic/terminal.py", "hosting/mirror-server/src/common/terminal.py")
PATTERNS = PatternLoader(str(ROOT / "assets/cli/graphic/patterns/pattern_loading.xml"))


class Terminal(StringIO):
    """what the user sees at the end, for one line at a time"""
    encoding = "utf-8"

    def isatty(self):
        return True

    def fileno(self):
        return 1

    def lines(self):
        return [line.split("\r\033[0K")[-1] for line in self.getvalue().split("\n")]


class Display:
    MARGIN = Graphic.MARGIN

    def __init__(self, columns):
        self.size = (columns, 24)


@pytest.fixture(params=[("16color", "utf8"), ("colorless", "utf8"), ("256color", "ascii"), ("colorless", "ascii")])
def patterns(request):
    PATTERNS.deploy(*request.param, _globals=globals(), _locals={})


def test_both_programs_have_the_same_file():
    first, second = ((ROOT / copy).read_bytes() for copy in COPIES)
    assert first == second


def test_style_without_color_has_no_escape_sequence():
    style = Style(color=False)
    text = "\n".join(
        (style.ok("a"), style.error("b"), style.warning("c"), style.bar(0.5, 10), style.table(("H",), [("x",)]))
    )
    assert "\033" not in text and text.isascii()


def test_style_of_a_file_is_plain():
    assert Style.detect(StringIO()).ok("done") == "+ done"


def test_no_color_is_obeyed(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert "\033" not in Style.detect(Terminal()).ok("done")


def test_table_aligns_colors_and_wide_letters():
    style = Style(color=True, charset="utf8")
    lines = style.table(("NAME", "VERSION"), [(style.green("ab"), "1"), ("日本語", "2"), ("abcdefg", "3")]).split("\n")
    assert [
        text_width(line[: line.rindex(mark)]) for line, mark in zip(lines, ("VERSION", "1", "2", "3"), strict=False)
    ] == [9, 9, 9, 9]


def test_fields_leave_out_empty_values():
    assert Style().fields((("Name", "x"), ("Depends", ""), ("Size", 3))) == "Name  x\nSize  3"


@pytest.mark.parametrize(
    "count, text", [(0, "0 B"), (1023, "1023 B"), (1536, "1.5 KB"), (12_000_000, "11.4 MB"), (5 * 1024**4, "5.0 TB")]
)
def test_human_size(count, text):
    assert human_size(count) == text


@pytest.mark.parametrize("seconds, text", [(0.4, "0s"), (59.9, "59s"), (61, "1m01s")])
def test_human_time(seconds, text):
    assert human_time(seconds) == text


@pytest.mark.parametrize("columns", [1, 20, 40, 60, 80, 200])
@pytest.mark.parametrize("done", [0, 1, 6_000_000, 12_000_000])
def test_bar_stays_on_one_line(patterns, columns, done):
    bar = LoadingBar("a-package-with-quite-a-long-name", 12_000_000)
    bar.start -= 3600
    bar.set_progress(done, 12_000_000)
    bar.update(Display(columns))
    line = bar.build()
    assert "\n" not in line and "$" not in line
    assert text_width(line) <= max(columns - Graphic.MARGIN, 10)


def test_bar_shows_percentage_and_size(patterns):
    bar = LoadingBar("gcc", 2048)
    bar.set_progress(1024, 2048)
    bar.update(Display(100))
    assert "gcc" in bar.build() and " 50%" in bar.build() and "1.0 KB / 2.0 KB" in bar.build()


@pytest.mark.parametrize("columns", [20, 80])
def test_spinner_stays_on_one_line(patterns, columns):
    spinner = Spinner("x" * 300)
    spinner.start -= 100
    spinner.update(Display(columns))
    assert text_width(spinner.build()) <= columns - Graphic.MARGIN


def test_live_line_leaves_nothing_behind(patterns, monkeypatch):
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)
    monkeypatch.setattr(sys.modules["src.graphic.graphic"], "get_terminal_size", lambda _: (80, 24))
    live = LiveLine(Graphic(), Style())

    live.start("Working")
    live._graphic.show(live._spinner)
    live.set_progress("gcc", 1, 2)
    assert live.downloading
    live._graphic.show(live._bar)
    with live.paused():
        terminal.write("a message\n")
    live._graphic.show(live._bar)
    live.set_progress("gcc", 2, 2)
    assert not live.downloading
    live.stop()

    assert "50%" in terminal.getvalue()
    assert terminal.lines() == ["a message", ""]
