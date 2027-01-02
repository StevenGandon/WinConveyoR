from time import monotonic

from ..pattern.builder import PatternBuilder
from ..terminal import human_size, human_time
from .graphic_object import GraphicObject


class LoadingBar(GraphicObject):
    """A download: name, bar, percentage, size, then speed and time left if there is room."""
    NAME_WIDTH = 24
    BAR_MAX = 40
    BAR_MIN = 10
    # the first bytes say nothing about the speed
    SPEED_AFTER = 0.3

    def __init__(self, name: str = "", total: int = 0):
        super().__init__()
        self.pattern = PatternBuilder(LoadingBar._pattern)
        self.name = name
        self.total = total
        self.done = 0
        self.start = monotonic()

    def set_progress(self, done: int, total: int):
        self.done, self.total = done, total

    def _amount(self) -> str:
        return (f"{human_size(self.done)} / {human_size(self.total)}")

    def _rate(self) -> str:
        elapsed = monotonic() - self.start

        if (elapsed < LoadingBar.SPEED_AFTER or not self.done):
            return ("")
        speed = self.done / elapsed
        return (f"{human_size(round(speed))}/s  {human_time((self.total - self.done) / speed)}")

    def update(self, display):
        room = display.size[0] - display.MARGIN
        name = self.name
        if (len(name) > LoadingBar.NAME_WIDTH):
            name = name[:LoadingBar.NAME_WIDTH - 3] + "..."
        ratio = min(self.done / self.total, 1) if self.total else 0
        fields = [f"{int(ratio * 100):3}%", self._amount().rjust(19), self._rate().rjust(16)]

        while (fields and room - len(name) - sum(len(field) + 2 for field in fields) - 4 < LoadingBar.BAR_MIN):
            fields.pop()
        size = max(min(room - len(name) - sum(len(field) + 2 for field in fields) - 4, LoadingBar.BAR_MAX), 1)
        filled = round(size * ratio)

        self.computed_string = self.pattern.build(
            oname=name[:max(room - 5, 1)],
            ofill=LoadingBar._const.get("filler-space", '#') * filled,
            orest=LoadingBar._const.get("anti-space", '-') * (size - filled),
            odetails=''.join(f"  {field}" for field in fields)
        ).rstrip()
        self.updated = True
