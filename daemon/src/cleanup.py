from .state import open_state

PREFIX = "[cleanup] "

def clean_packages(output):
    """Deletes the downloaded archives. Installed packages do not need them any more."""
    with open_state(output, PREFIX) as state:
        if (not state):
            output.write(f"{PREFIX}no WCR state found, skipping.\n")
            return
        size = state.clean_cache()

    output.write(f"{PREFIX}failed.\n" if size < 0 else f"{PREFIX}done, {size / 1_000_000:.1f} MB freed.\n")
