import sys
from os import get_terminal_size
from re import compile as compile_regex

MODE_DISPLAY_NO_ANIMATION = 0
MODE_DISPLAY_SIMPLE = 1
DEFAULT_COLUMNS = 80    # some terminals do not tell their size

ANSI_COLORS = compile_regex(r"\x1b\[[0-9;]+m")
ANSI_CODE = compile_regex(r'(?:\x1B[@-Z\\-_]|[\x80-\x9A\x9C-\x9F]|(?:\x1B\[|\x9B)[0-?]*[ -/]*[@-~])')

class GraphicSettings:
    def __init__(self, ansi: bool = True, color: bool = True, mode = MODE_DISPLAY_SIMPLE):
        self.ansi = ansi
        self.color = color
        self.mode = mode

class Graphic:
    # columns left empty at the end of the line, for the ^C that the terminal adds
    MARGIN = 3

    def __init__(self, settings: GraphicSettings = GraphicSettings()):
        self._settings: GraphicSettings = settings
        self._shown = False
        self.size = (0, 0)

    @staticmethod
    def remove_color(text):
        return (ANSI_COLORS.sub('', text))

    @staticmethod
    def remove_ansi(text):
        return (ANSI_CODE.sub('', text))

    def _lex_string(self, text):
        if (not self._settings.ansi):
            return (Graphic.remove_ansi(text))
        if (not self._settings.color):
            return (Graphic.remove_color(text))
        return (text)

    def show(self, element):
        """replaces the last line of the terminal by this element"""
        columns, lines = get_terminal_size(sys.stdout.fileno())
        self.size = (columns or DEFAULT_COLUMNS, lines)
        element.update(self)
        self._write(f"\r{self._lex_string(element.build())}\033[0K")
        self._shown = True

    def clear(self):
        """removes that line, the cursor goes back to its start"""
        if (self._shown):
            self._write("\r\033[0K")
            self._shown = False

    def _write(self, text: str):
        sys.stdout.write(text)
        sys.stdout.flush()
