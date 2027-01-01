import sys
from os import environ, sep, stat, walk
from os.path import join, normpath, relpath
from shlex import split
from subprocess import DEVNULL, STDOUT, Popen
from tempfile import TemporaryFile
from typing import IO

from .cache import Cache, CacheSchema, CacheService
from .state import open_state

PREFIX = "[watch] "
PATH_ENV = "WCR_WATCH_PATH"
CHANGES_ENV = "WCR_WATCH_CHANGES"
MAX_REPORTED_CHANGES = 100      # an environment variable has a size limit

def _snapshot(folder: str) -> dict:
    """relative path -> [modification time, size] of every file under the folder"""
    files = {}

    for root, _, names in walk(folder):
        for name in names:
            path = join(root, name)
            try:
                info = stat(path)
            except OSError:
                continue        # deleted in the meantime, or broken link
            files[relpath(path, folder).replace(sep, "/")] = [info.st_mtime_ns, info.st_size]
    return (files)

def _compare(before: dict, after: dict) -> list:
    changes = [f"{'modified' if name in before else 'added'} {name}"
               for name, state in after.items() if before.get(name) != state]

    changes.extend(f"deleted {name}" for name in before if name not in after)
    return (sorted(changes))

class WatchedFolder:
    """A folder a package asked to watch, and the command to run when its content changes."""

    def __init__(self, package: str, path: str, command: str):
        self.package = package
        self.path = path
        self.command = command
        self.key = f"{package}\t{path}\t{command}"
        self.files: dict | None = None

        self._process: Popen | None = None
        self._output: IO[bytes] | None = None

    def poll(self, log):
        # changes made while the command runs are reported together, once it has ended
        if (self._process and self._output and not self._collect(self._process, self._output, log)):
            return

        files = _snapshot(self.path)
        if (self.files is None):
            self.files = files
            log(f"{PREFIX}{self.package}: watching {self.path}")
            return

        changes = _compare(self.files, files)
        self.files = files
        if (changes):
            self._start(changes, log)

    def _start(self, changes: list, log):
        for change in changes[:MAX_REPORTED_CHANGES]:
            log(f"{PREFIX}{self.package}: {change} in {self.path}")
        if (not self.command):
            return

        env = {**environ, PATH_ENV: self.path, CHANGES_ENV: "\n".join(changes[:MAX_REPORTED_CHANGES])}
        self._output = TemporaryFile()
        try:
            # without a shell: a package that needs one says so in its command
            command = self.command if sys.platform.startswith("win") else split(self.command)
            self._process = Popen(command, stdin=DEVNULL, stdout=self._output, stderr=STDOUT, env=env)
        except (OSError, ValueError) as e:
            log(f"{PREFIX}{self.package}: cannot run {self.command}: {e}")
            self._output.close()

    def _collect(self, process: Popen, output: IO[bytes], log) -> bool:
        """False while the command is running."""
        status = process.poll()

        if (status is None):
            return (False)
        output.seek(0)
        for line in output.read().decode("utf-8", errors="replace").splitlines():
            log(f"{PREFIX}{self.package}: {line}")
        log(f"{PREFIX}{self.package}: command ended with status {status}")
        output.close()
        self._process = None
        return (True)

class Watcher:
    """Runs the `watch` steps of the installed packages. The content of the folders is kept in the
    cache of the daemon, so a change made while it was stopped is not lost."""

    def __init__(self, cache: CacheService, log):
        self.cache = cache
        self.log = log
        self.folders: dict = {}

        cache.register(WatchedFolder, CacheSchema("key", {"files": dict}), Cache({"files": None}))

    def poll(self) -> bool:
        """True when the cache has something new to save"""
        changed = self._refresh_folders()

        for folder in self.folders.values():
            before = folder.files
            folder.poll(self.log)
            if (folder.files != before):
                self.cache.store(folder)
                changed = True
        return (changed)

    def _refresh_folders(self) -> bool:
        """follows the packages installed and removed while the daemon runs"""
        declared = {}
        removed = False

        with open_state() as state:
            for entry in (state.list_integrations() if state else []):
                if (entry["kind"] == "watch"):
                    folder = WatchedFolder(
                        f"{entry['package']}:{entry['version']}", normpath(entry["path"]), entry.get("command", "")
                    )
                    declared[folder.key] = folder

        for key in [key for key in self.folders if key not in declared]:
            self.log(f"{PREFIX}{self.folders[key].package}: no longer watching {self.folders[key].path}")
            del self.folders[key]
            self.cache.forget(WatchedFolder, key)
            removed = True
        for key, folder in declared.items():
            if (key not in self.folders):
                self.cache.apply(folder)
                self.folders[key] = folder
        return (removed)
