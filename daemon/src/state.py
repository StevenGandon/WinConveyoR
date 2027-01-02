from contextlib import contextmanager

from libwconr import WCRState, wcr_event_type

STATE_PATH = "~/.config/wcr/config"
REPORTED_EVENTS = (wcr_event_type.WCR_EVENT_WARNING, wcr_event_type.WCR_EVENT_ERROR)

@contextmanager
def open_state(output=None, prefix: str = ""):
    """The state shared with the command line client, None as long as wcr has never been used.
    The problems met by the library go to the output of the task."""
    state = WCRState.load(STATE_PATH)

    def report(event_type, message, *_):
        if (event_type in REPORTED_EVENTS):
            output.write(f"{prefix}{message.strip()}\n")

    if (not state):
        yield None
        return
    if (output):
        state.set_event_callback(report)
    try:
        yield state
    finally:
        state.close()
