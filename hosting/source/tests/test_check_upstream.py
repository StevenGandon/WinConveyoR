import sys
from os.path import abspath, dirname, join

import pytest

sys.path.insert(0, abspath(join(dirname(__file__), "..")))

import check_upstream
from wcrsource import SourceError, load_recipes

URL = "https://github.com/owner/tool/releases/download/v1.0.0/tool-linux.zip"

@pytest.fixture
def upstream(tmp_path, monkeypatch):
    lists: dict = {}
    monkeypatch.setattr(check_upstream, "read_text", lambda url: lists.get(url.rsplit("/", 1)[1], "").lower())
    path = tmp_path / "tool-linux.zip"
    path.write_bytes(b"binary")
    return (lists, path)

def test_every_file_of_the_source_was_checked():
    rows = check_upstream.read_checks()
    for recipe in load_recipes():
        for version, platform, expected in recipe.variants():
            if (platform == "any"):
                continue
            row = rows.get((recipe.name, version, platform))
            assert row and row["sha256"] == expected, f"run check_upstream.py {recipe.name}"
            assert row["antivirus"].endswith(": OK"), f"{recipe.name}: remove the package"

@pytest.mark.parametrize("name", ["checksums.txt", "tool-linux.zip.sha256", "tool_1.0.0_checksums.txt"])
def test_checksum_of_the_author(upstream, name):
    lists, path = upstream
    lists[name] = "9a3a45d01531a20e89ac6ae10b0b0beb0492acd7216a368aa062d1a5fecaf9cd  tool-linux.zip"
    assert check_upstream.author_checksum("tool", "1.0.0", URL, path).endswith(f"/{name}")

def test_other_checksum_is_refused(upstream):
    lists, path = upstream
    lists["checksums.txt"] = f"{'0' * 64}  tool-linux.zip"
    with pytest.raises(SourceError):
        check_upstream.author_checksum("tool", "1.0.0", URL, path)

def test_no_checksum(upstream):
    lists, path = upstream
    lists["checksums.txt"] = f"{'0' * 64}  tool-windows.zip"
    assert check_upstream.author_checksum("tool", "1.0.0", URL, path) == ""

@pytest.mark.parametrize("second,expected", [(set(), "OK"), ({"Heuristics.Limits.Exceeded.MaxScanTime"}, "partial"),
                                             ({"Win.Test"}, None)])
def test_too_large_archive_is_scanned_file_by_file(tmp_path, monkeypatch, second, expected):
    path, results = tmp_path / "tool", [{"Heuristics.Limits.Exceeded.MaxScanSize"}, second]
    path.write_bytes(b"binary")
    monkeypatch.setattr(check_upstream, "clamscan", lambda target: results.pop(0))

    if (expected):
        assert check_upstream.scan(path, "https://example.org/tool") == expected
    else:
        with pytest.raises(SourceError, match="Win.Test"):
            check_upstream.scan(path, "https://example.org/tool")
    assert not results
