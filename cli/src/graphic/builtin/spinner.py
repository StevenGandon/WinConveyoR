from time import monotonic

from ..pattern.builder import PatternBuilder
from ..terminal import human_time
from .graphic_object import GraphicObject


class Spinner(GraphicObject):
    """What is going on, when nobody knows how long it takes."""
    # a short wait needs no clock
    SHOW_TIME_AFTER = 2

    def __init__(self, text: str = "", frames: str = "|/-\\"):
        super().__init__()
        self.pattern = PatternBuilder(Spinner._pattern)
        self.text = text
        self.frames = frames
        self.start = monotonic()
        self.frame = 0

    def update(self, display):
        elapsed = monotonic() - self.start
        time = human_time(elapsed) if elapsed >= Spinner.SHOW_TIME_AFTER else ""
        room = max(display.size[0] - display.MARGIN - len(time) - 4, 1)

        self.computed_string = self.pattern.build(
            oframe=self.frames[self.frame % len(self.frames)], otext=self.text[:room], oclock=time
        )
        self.frame += 1
        self.updated = True
