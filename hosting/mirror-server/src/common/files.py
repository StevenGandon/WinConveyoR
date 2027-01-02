from os import replace
from re import fullmatch, split
from shutil import copyfile

_TOKEN_REGEX = r"[A-Za-z0-9_][A-Za-z0-9_.+-]*"

def replace_file(path: str, content: bytes) -> str:
    """Write next to the target then swap: a client never reads a half written file."""
    temp = path + ".tmp"

    with open(temp, "wb") as fp:
        fp.write(content)
    replace(temp, path)
    return (path)

def copy_replace(source: str, path: str) -> str:
    temp = path + ".tmp"

    copyfile(source, temp)
    replace(temp, path)
    return (path)

def check_token(field: str, value) -> str:
    """Names, versions... end up in file names and in comma separated lists."""
    if (not isinstance(value, str) or not fullmatch(_TOKEN_REGEX, value)):
        raise ValueError(f"invalid {field} '{value}'")
    return (value)

def version_key(version: str) -> tuple:
    """1.10.0 > 1.9.0, and 1.2.0 > 1.2.0-rc1."""
    release, _, suffix = str(version).partition('-')

    return (
        tuple((1, int(item), "") if item.isdigit() else (0, 0, item) for item in split(r"[.+]", release)),
        suffix == "",
        tuple((1, int(item), "") if item.isdigit() else (0, 0, item) for item in split(r"[.+-]", suffix))
    )
