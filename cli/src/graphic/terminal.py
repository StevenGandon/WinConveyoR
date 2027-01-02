"""What a terminal can show, and the few shapes every command uses: colours, symbols, tables.

The same file is in cli/src/graphic and in hosting/mirror-server/src/common, because the two
programs are shipped apart. Change both: cli/src/tests/test_terminal.py compares them."""
import sys
from os import environ
from re import compile as compile_regex
from unicodedata import combining, east_asian_width

WINDOWS = sys.platform.startswith("win")
STD_OUTPUT_HANDLE = -11
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004

SGR = compile_regex(r"\x1b\[[0-9;]*m")
SIZE_UNITS = ("B", "KB", "MB", "GB", "TB")

# the fonts of the old Windows console have neither the check marks nor the braille dots
GLYPHS = {
    "utf8": {
        "ok": "√" if WINDOWS else "✓", "error": "×" if WINDOWS else "✗", "warning": "!", "ask": "?",
        "arrow": "→", "more": "…", "fill": "█", "rest": "░",
        "spinner": "|/-\\" if WINDOWS else "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    },
    "ascii": {
        "ok": "+", "error": "x", "warning": "!", "ask": "?",
        "arrow": "->", "more": "...", "fill": "#", "rest": "-", "spinner": "|/-\\"
    }
}

def is_terminal(stream) -> bool:
    return (hasattr(stream, "isatty") and stream.isatty())

def enable_ansi() -> bool:
    """The Windows console only obeys the escape sequences once asked to."""
    if (sys.platform == "win32"):
        from ctypes import byref, c_ulong, c_void_p, windll

        kernel32 = windll.kernel32
        kernel32.GetStdHandle.restype = c_void_p
        handle, mode = c_void_p(kernel32.GetStdHandle(STD_OUTPUT_HANDLE)), c_ulong()

        if (not kernel32.GetConsoleMode(handle, byref(mode))):
            return (False)
        return (bool(kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING)))
    return (True)

def supports_unicode(stream) -> bool:
    return ((getattr(stream, "encoding", None) or "").lower().replace("-", "") == "utf8")

def text_width(text: str) -> int:
    """columns taken on the screen: colours take none, some letters take two"""
    return (sum(0 if combining(char) else 2 if east_asian_width(char) in "WF" else 1 for char in SGR.sub("", text)))

def pad(text: str, width: int) -> str:
    return (text + " " * (width - text_width(text)))

def human_size(count: int) -> str:
    size, unit = float(count), 0

    while (size >= 1024 and unit < len(SIZE_UNITS) - 1):
        size /= 1024
        unit += 1
    return (f"{size:.1f} {SIZE_UNITS[unit]}" if unit else f"{count} B")

def human_time(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)

    return (f"{minutes}m{seconds:02}s" if minutes else f"{seconds}s")

def plural(count: int, name: str) -> str:
    return (f"{count} {name}{'' if count == 1 else 's'}")

class Style:
    """Text for the terminal; without colour or without Unicode it stays readable."""

    def __init__(self, color: bool = False, charset: str = "ascii"):
        self.color = color
        self.glyphs = GLYPHS[charset]

    @classmethod
    def detect(cls, stream):
        """for the programs without display options"""
        color = is_terminal(stream) and "NO_COLOR" not in environ and environ.get("TERM") != "dumb" and enable_ansi()

        return (cls(color, "utf8" if supports_unicode(stream) else "ascii"))

    def _paint(self, code: int, text: str) -> str:
        return (f"\033[{code}m{text}\033[0m" if self.color and text else text)

    def bold(self, text: str) -> str:
        return (self._paint(1, text))

    def dim(self, text: str) -> str:
        return (self._paint(2, text))

    def red(self, text: str) -> str:
        return (self._paint(31, text))

    def green(self, text: str) -> str:
        return (self._paint(32, text))

    def yellow(self, text: str) -> str:
        return (self._paint(33, text))

    def cyan(self, text: str) -> str:
        return (self._paint(36, text))

    # ── Lines ──

    def ok(self, text: str) -> str:
        return (f"{self.green(self.glyphs['ok'])} {text}")

    def error(self, text: str) -> str:
        return (f"{self.red(self.glyphs['error'])} {text}")

    def warning(self, text: str) -> str:
        return (f"{self.yellow(self.glyphs['warning'])} {text}")

    def ask(self, text: str) -> str:
        return (f"{self.cyan(self.glyphs['ask'])} {text}")

    def bar(self, ratio: float, width: int) -> str:
        filled = round(width * min(max(ratio, 0), 1))

        return (self.green(self.glyphs["fill"] * filled) + self.dim(self.glyphs["rest"] * (width - filled)))

    # ── Blocks ──

    def table(self, headers: tuple, rows: list) -> str:
        """The columns are as wide as their longest cell. Nothing is cut: a path or a
        checksum must stay whole to be copied."""
        rows = [[str(cell) for cell in row] for row in rows]
        widths = [max(map(text_width, column)) for column in zip(headers, *rows, strict=False)]
        lines = [self.dim("  ".join(map(pad, headers, widths)).rstrip())]

        lines.extend("  ".join(map(pad, row, widths)).rstrip() for row in rows)
        return ("\n".join(lines))

    def fields(self, items, indent: str = "") -> str:
        """label and value, one per line; an empty value is left out"""
        items = [(label, str(value)) for label, value in items if value]
        width = max((text_width(label) for label, _ in items), default=0)

        return ("\n".join(f"{indent}{self.dim(pad(label, width))}  {value}" for label, value in items))
