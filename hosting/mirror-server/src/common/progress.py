import sys
from time import monotonic

from .terminal import Style, human_size, is_terminal


class ProgressLine:
    """Progress of a long step on the last line of the terminal: give it as a callback
    (done, total), use it as a context manager so that the line is removed at the end.
    It writes nothing when the output is not a terminal."""
    INTERVAL = 0.08
    BAR_WIDTH = 30

    def __init__(self, label: str, style: Style = None, stream = None):
        self.label = label
        self.stream = stream or sys.stdout
        self.style = style or Style.detect(self.stream)
        self.enabled = is_terminal(self.stream)
        self._last = monotonic()
        self._shown = False

    def __call__(self, done: int, total: int):
        if (not self.enabled or not total or monotonic() - self._last < ProgressLine.INTERVAL):
            return
        self._last = monotonic()
        self._shown = True
        ratio = min(done / total, 1)
        self.stream.write(f"\r  {self.label}  {self.style.bar(ratio, ProgressLine.BAR_WIDTH)}  {int(ratio * 100):3}%"
                          f"  {human_size(min(done, total))} / {human_size(total)}\033[K")
        self.stream.flush()

    def __enter__(self):
        return (self)

    def __exit__(self, *exc):
        if (self._shown):
            self.stream.write("\r\033[K")
            self.stream.flush()
        return (False)
