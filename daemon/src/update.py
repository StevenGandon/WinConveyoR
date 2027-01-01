from .state import open_state

PREFIX = "[update] "

def _sync(state, output) -> bool:
    """False when no source could be reached."""
    reached = False

    for src in state.get_sources():
        output.write(f"{PREFIX}syncing from {src['url']}...\n")
        if (state.sync_package_list(src["proto"], src["url"]) == 0):
            reached = True
        else:
            output.write(f"{PREFIX}sync failed for {src['url']}.\n")
    return (reached)

def update_packages(output):
    """Refreshes the package lists, then upgrades the most recent version of each package."""
    with open_state(output, PREFIX) as state:
        if (not state):
            output.write(f"{PREFIX}no WCR state found, skipping.\n")
            return
        if (not state.get_sources()):
            output.write(f"{PREFIX}no sources configured.\n")
            return
        if (not _sync(state, output)):
            output.write(f"{PREFIX}all sources failed.\n")
            return

        results = {"upgraded": 0, "up to date": 0, "not found": 0, "failed": 0}
        for pkg in state.latest_installed():
            result = state.upgrade_package(
                pkg, lambda version, pkg=pkg: output.write(f"{PREFIX}{pkg['name']} {pkg['version']} -> {version}\n"))
            output.write(f"{PREFIX}{pkg['name']}: {result}.\n")
            results[result] += 1
        output.write(f"{PREFIX}{', '.join(f'{count} {result}' for result, count in results.items())}.\n")
