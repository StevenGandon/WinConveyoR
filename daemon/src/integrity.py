from .state import open_state

NOT_CACHED = -1
MISMATCH = 0

def _verify(state, spec: str) -> dict | None:
    """First source that knows this version of the package."""
    for src in state.get_sources():
        result = state.verify_cached_package(src["proto"], src["url"], spec)
        if (result is not None):
            return (result)
    return (None)

def _describe(result: dict | None) -> str:
    if (result is None):
        return ("cannot verify, no source offers this version")
    if (result["match"] == NOT_CACHED):
        return ("archive not in cache")
    if (result["match"] == MISMATCH):
        return (f"MISMATCH (expected={result['expected']}, actual={result['actual']})")
    return ("OK")

def verify_installed_packages(output):
    with open_state() as state:
        if (not state):
            output.write("[integrity] no WCR state found, skipping.\n")
            return
        if (not state.get_sources()):
            output.write("[integrity] no sources configured, skipping.\n")
            return

        packages = state.list_installed()
        if (not packages):
            output.write("[integrity] no packages installed.\n")
            return

        output.write(f"[integrity] checking {len(packages)} package(s)...\n")
        for pkg in packages:
            spec = f"{pkg['name']}:{pkg['version']}"
            output.write(f"[integrity] {spec}: {_describe(_verify(state, spec))}\n")
        output.write("[integrity] check complete.\n")
