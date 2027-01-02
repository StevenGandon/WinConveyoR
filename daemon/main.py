#!/usr/bin/env python3
from argparse import ArgumentParser
from logging import INFO, Formatter, StreamHandler, getLogger
from logging.handlers import RotatingFileHandler
from os import environ, makedirs
from os.path import expandvars, isfile, join
from signal import SIGINT, SIGTERM, signal
from sys import exit, platform, stderr, stdout
from time import monotonic, sleep

from libwconr import add_dll_registry_path, init, restore_library_path
from src import *

DAEMON_NAME = "wcr-daemon"
WIZARD_ASSETS = "assets/wizard"
ASSETS_ENV = "WCR_ASSETS_PATH"
# from sources: where scripts/lib puts the library, or the folder in WCR_LIB
LIBRARY_DIRS = ("dist/linux-amd64/lib", "dist/macos-arm64/lib", "dist/windows-amd64/lib", "lib/libwconr/build")

WINDOWS = platform.startswith("win")
CONFIG = expandvars("%APPDATA%\\wcr\\daemon.conf" if WINDOWS else "/etc/wcr.d/daemon.conf")
DATA_DIR = expandvars("%LOCALAPPDATA%\\cache\\wcr" if WINDOWS else "${HOME}/.cache/wcr")
CACHE_FILE = "daemon.cache"
LOG_FILE = "daemon.log"
LOG_MAX_BYTES = 1_000_000
LOG_BACKUPS = 3

TICK = 0.2      # seconds, how fast the daemon answers to a stop request

logger = getLogger(DAEMON_NAME)

class Daemon:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.running: bool = False

        # one job at a time: the cleanup must not delete what the update downloads
        self.pool = Pool([], concurrent_threads=1)
        self.task_scheduler = TaskScheduler(settings.interval)
        self.cache_service = CacheService()
        self.watcher = Watcher(self.cache_service, logger.info) if settings.auto_watch else None
        self._load_cache()

        for name, callback, enabled in (
            ("integrity-check", verify_installed_packages, settings.auto_verify),
            ("update", update_packages, settings.auto_update),
            ("cleanup", clean_packages, settings.auto_clean)
        ):
            if (enabled):
                self.task_scheduler.add_task(Task(task_callback=callback, name=name, pool=self.pool, max_instances=1))

    def _load_cache(self):
        try:
            self.cache_service.load(join(DATA_DIR, CACHE_FILE))
        except (OSError, RuntimeError) as e:
            logger.warning(f"[daemon] {CACHE_FILE} ignored: {e}")

    def _save_cache(self):
        self.cache_service.save(join(DATA_DIR, CACHE_FILE))

    def _update_jobs(self):
        self.pool.update_pool()
        while (self.pool.fetch_finish()):
            pass
        for task in self.task_scheduler.tasks:
            while (task.logs):
                for line in task.logs.pop(0).splitlines():
                    logger.info(line)

    def _watch(self):
        try:
            # saved at once: at shutdown, Windows kills the daemon without a warning
            if (self.watcher.poll()):
                self._save_cache()
        except OSError as e:
            logger.error(f"[watch] {e}")

    def run(self):
        next_jobs = next_watch = monotonic()

        self.running = True
        signal(SIGINT, self.stop)
        signal(SIGTERM, self.stop)
        logger.info(f"[daemon] started, running jobs every {self.settings.interval:g}s.")
        while (self.running):
            now = monotonic()
            if (now >= next_jobs):
                self.task_scheduler.tick(False)
                next_jobs = now + self.settings.interval
            if (self.watcher and now >= next_watch):
                self._watch()
                next_watch = now + self.settings.watch_interval
            self._update_jobs()
            sleep(TICK)
        self.close()

    def run_once(self):
        """runs every job once, for a scheduler such as cron"""
        self.task_scheduler.tick(False)
        self.pool.run_until_end()
        self._update_jobs()
        self.close()

    def stop(self, *_):
        self.running = False

    def close(self):
        # an upgrade in progress is not interrupted
        self.pool.close()
        self._update_jobs()
        self._save_cache()
        logger.info("[daemon] stopped.")

def _setup_logs():
    formatter = Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S")
    handlers = [
        RotatingFileHandler(join(DATA_DIR, LOG_FILE), maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8")
    ]

    if (stdout):        # None for a Windows program without console
        handlers.append(StreamHandler(stdout))
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(INFO)

def _setup_library():
    if (is_frozen()):
        # the instruction sets of the wizard are bundled with the executable
        environ.setdefault(ASSETS_ENV, get_resource(WIZARD_ASSETS))
        restore_library_path()
    else:
        for directory in (environ["WCR_LIB"],) if "WCR_LIB" in environ else LIBRARY_DIRS:
            add_dll_registry_path(get_resource(directory))
    init()

def _parse_arguments():
    parser = ArgumentParser(
        prog=DAEMON_NAME,
        description="Runs the WinConveyoR background jobs: integrity, update, cleanup and watched folders.",
    )

    parser.add_argument("-v", "--version", action="version", version=f"{DAEMON_NAME} {get_version()}")
    parser.add_argument("--config", metavar="FILE", help=f"configuration file (default: {CONFIG})")
    parser.add_argument("--once", action="store_true", help="run the jobs once and exit")
    return (parser.parse_args())

def main() -> int:
    arguments = _parse_arguments()
    config = arguments.config or CONFIG

    try:
        settings = Settings.from_file(config) if arguments.config or isfile(config) else Settings()
        makedirs(DATA_DIR, exist_ok=True)
        _setup_library()
        _setup_logs()
    except (SettingsError, OSError) as e:
        stderr.write(f"{DAEMON_NAME}: {e}\n")
        return (1)

    daemon = Daemon(settings)
    if (arguments.once):
        daemon.run_once()
    else:
        daemon.run()
    return (0)

if (__name__ == "__main__"):
    exit(main())
