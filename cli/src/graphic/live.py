from contextlib import contextmanager
from threading import Event, RLock, Thread
from time import monotonic

from .builtin import LoadingBar, Spinner
from .graphic import MODE_DISPLAY_NO_ANIMATION, Graphic
from .terminal import Style


class LiveLine:
    """The last line of the terminal while a command works: a spinner, or the bar of a download.

    The library blocks the main thread, so another one draws. Everything else that is written
    goes through paused(), which removes the line first: it never stays in the scrollback."""
    INTERVAL = 0.08
    # nothing is shown for a step that ends at once
    DELAY = 0.15

    def __init__(self, graphic: Graphic, style: Style):
        self._graphic = graphic
        self._style = style
        self._lock = RLock()
        self._stopped: Event | None = None
        self._since = 0.0
        self._spinner: Spinner | None = None
        self._bar: LoadingBar | None = None

    @property
    def animated(self) -> bool:
        return (self._graphic._settings.mode != MODE_DISPLAY_NO_ANIMATION)

    def start(self, text: str):
        if (not self.animated):
            return
        with self._lock:
            self._spinner, self._bar = Spinner(text, self._style.glyphs["spinner"]), None
            self._since = monotonic()
        if (self._stopped is None):
            self._stopped = Event()
            Thread(target=self._run, args=(self._stopped,), daemon=True).start()

    def set_text(self, text: str):
        with self._lock:
            if (self._spinner):
                self._spinner.text = text

    def set_progress(self, name: str, done: int, total: int):
        with self._lock:
            if (done >= total):
                self._bar = None
                return
            if (self._bar is None or self._bar.name != name):
                self._bar = LoadingBar(name, total)
            self._bar.set_progress(done, total)

    @property
    def downloading(self) -> bool:
        return (self._bar is not None)

    def stop(self):
        # the thread is not waited for: a signal may come while this one holds the lock
        if (self._stopped):
            self._stopped.set()
            self._stopped = None
        with self._lock:
            self._spinner = self._bar = None
            self._graphic.clear()

    @contextmanager
    def paused(self):
        with self._lock:
            self._graphic.clear()
            yield

    def _run(self, stopped: Event):
        while (not stopped.wait(LiveLine.INTERVAL)):
            with self._lock:
                if (self._spinner is None or monotonic() - self._since < LiveLine.DELAY):
                    continue
                self._graphic.show(self._bar or self._spinner)
