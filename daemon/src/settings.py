from json import JSONDecodeError, load
from math import isfinite

MIN_INTERVAL = 1.0

class SettingsError(Exception):
    pass

class Settings:
    """Content of daemon.conf, a JSON object. Every key is optional."""

    def __init__(self):
        self.interval = 60.0            # seconds between two runs of the jobs
        self.auto_verify = True         # integrity of the installed packages
        self.auto_update = False        # refresh the lists and upgrade the packages
        self.auto_clean = False         # delete the downloaded archives
        self.auto_watch = True          # run the command of the watched folders
        self.watch_interval = 2.0       # seconds between two looks at the watched folders

    @staticmethod
    def from_file(file_path: str):
        S = Settings()

        try:
            with open(file_path, encoding="utf-8-sig") as fp:
                content = load(fp)
        except (OSError, UnicodeDecodeError, JSONDecodeError) as e:
            raise SettingsError(f"{file_path}: {e}") from e
        if (not isinstance(content, dict)):
            raise SettingsError(f"{file_path}: expected a JSON object")

        for name, value in content.items():
            S._set(file_path, name, value)
        return (S)

    def _set(self, file_path: str, name: str, value):
        if (name not in vars(self)):
            raise SettingsError(f"{file_path}: unknown setting '{name}' (known: {', '.join(vars(self))})")
        if (isinstance(getattr(self, name), bool)):
            if (not isinstance(value, bool)):
                raise SettingsError(f"{file_path}: '{name}' must be true or false")
            setattr(self, name, value)
            return
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not isfinite(value)
            or value < MIN_INTERVAL
        ):
            raise SettingsError(f"{file_path}: '{name}' must be a number of seconds, {MIN_INTERVAL:.0f} or more")
        setattr(self, name, float(value))
