"""The links of the documentation: a file or a title that has moved is found before the readers do."""
from pathlib import Path
from re import MULTILINE, S, sub
from re import compile as regex
from subprocess import PIPE, run
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]
VENDORED = ("doc/doxygen/",)
FILES = [ROOT / name for name in run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.md"], cwd=ROOT, stdout=PIPE,
                                     text=True, check=True).stdout.splitlines() if not name.startswith(VENDORED)]
LINK = regex(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?[^)]*\)|(?:src|href)=\"([^\"]+)\"")
TITLE = regex(r"^#{1,6}\s+(.+?)\s*#*$", MULTILINE)
CODE = regex(r"^( *)(```|~~~).*?^\1\2\s*$|`[^`\n]*`", MULTILINE | S)


def anchors(text: str) -> set:
    """the ones GitHub gives to the titles"""
    found, counts = set(), {}
    text = sub(r"^( *)(```|~~~).*?^\1\2\s*$", "", text, flags=MULTILINE | S)

    for title in TITLE.findall(text):
        title = sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
        name = sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        count = counts.get(name, 0)
        counts[name] = count + 1
        found.add(f"{name}-{count}" if count else name)
    return found | set(regex(r"(?:id|name)=\"([^\"]+)\"").findall(text))


@pytest.mark.parametrize("path", FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_links(path):
    text = path.read_text(encoding="utf-8")
    broken = []

    for match in LINK.findall(CODE.sub("", text)):
        link = unquote(next(filter(None, match)))
        if "://" in link or link.startswith("mailto:"):
            continue
        name, _, anchor = link.partition("#")
        target = (ROOT / name.lstrip("/") if name.startswith("/") else path.parent / name) if name else path
        if not target.exists():
            broken.append(f"{link}: no such file")
        elif anchor and target.suffix == ".md" and anchor not in anchors(target.read_text(encoding="utf-8")):
            broken.append(f"{link}: no such title")
    assert not broken, "\n".join(broken)
