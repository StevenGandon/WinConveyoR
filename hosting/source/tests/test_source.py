import sys
from io import BytesIO
from os.path import abspath, dirname, join
from pathlib import Path
from subprocess import run
from tarfile import TarInfo
from tarfile import open as open_tar
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, abspath(join(dirname(__file__), "..")))

import wcrsource
from src.package import MirrorServer

RECIPE = """\
name: {name}
description: "Test tool"
homepage: https://example.org
license: "MIT"
license_url: {folder}/LICENSE
layout: bin
commands:
  - {name}
urls:
  windows: {folder}/{name}.exe
  linux: {folder}/{name}
versions:
  "{version}":
    windows: ""
    linux: ""
"""

@pytest.fixture
def source(tmp_path, monkeypatch):
    upstream, packages = tmp_path / "upstream", tmp_path / "packages"
    for path in (upstream, packages):
        path.mkdir()
    (upstream / "LICENSE").write_text("MIT")
    monkeypatch.setattr(wcrsource, "RECIPES", packages)
    monkeypatch.setenv("WCR_SOURCE_CACHE", str(tmp_path / "cache"))

    def add(name, version="1.0.0", content=b"binary"):
        (upstream / name).write_bytes(content)
        (upstream / f"{name}.exe").write_bytes(content + b"exe")
        (packages / f"{name}.yaml").write_text(RECIPE.format(name=name, version=version, folder=upstream.as_uri()))
        call("lock", name)
    return (add)

def call(*args) -> int:
    sys.argv = ["wcrsource", *map(str, args)]
    return (wcrsource.main())

def state(path) -> dict:
    return ({p.relative_to(path).as_posix(): p.read_bytes() for p in Path(path).rglob("*.gz")})

def test_repository_recipes_are_complete():
    recipes = wcrsource.load_recipes()
    assert len(recipes) >= 40
    for recipe in recipes:
        for version, platform, expected in recipe.variants():
            assert platform == "any" or len(expected) == 64, f"{recipe.name} {version} {platform}"
            if (platform != "any"):
                assert recipe.url(version, platform).startswith("https://")

def test_build_is_reproducible(source, tmp_path):
    source("tool")
    assert call("build", tmp_path / "a") == 0
    assert call("build", tmp_path / "b") == 0
    assert state(tmp_path / "a") and state(tmp_path / "a") == state(tmp_path / "b")
    assert (tmp_path / "a/pkgs.list").read_bytes() == (tmp_path / "b/pkgs.list").read_bytes()

def test_altered_upstream_file_is_refused(source, tmp_path):
    source("tool")
    for path in (tmp_path / "cache").iterdir():
        path.write_bytes(b"altered")
    assert call("build", tmp_path / "out") == 1
    assert not (tmp_path / "out/pkgs.list").exists()

def test_publish_keeps_what_is_already_there(source, tmp_path):
    live = tmp_path / "live"
    source("tool")
    call("build", tmp_path / "v1")
    assert call("publish", tmp_path / "v1", live) == 0

    (tmp_path / "manual.tar.gz").write_bytes(b"added with wcrmgr")
    mirror = MirrorServer(str(live), load=True)
    mirror.add_package_register("manual").add_package_listing({"version": "1.0.0"}, str(tmp_path / "manual.tar.gz"))
    mirror.write()

    source("tool", "1.1.0", b"newer")
    call("build", tmp_path / "v2")
    assert call("publish", tmp_path / "v2", live) == 0

    mirror = MirrorServer(str(live), load=True, recursive_load=True)
    assert sorted(mirror.packages) == ["manual", "tool"]
    assert mirror.packages["tool"].latest == "1.1.0" and len(mirror.packages["tool"].listing) == 4

    before = (live / "pkgs.list").read_bytes(), mirror.list_backups()
    assert call("publish", tmp_path / "v2", live) == 0
    assert before == ((live / "pkgs.list").read_bytes(), MirrorServer(str(live), load=True).list_backups())

def test_verify_detects_an_altered_archive(source, tmp_path):
    source("tool")
    call("build", tmp_path / "out")
    next((tmp_path / "out/pkgs").glob("*.gz")).write_bytes(b"altered")
    assert call("verify", tmp_path / "out") == 1

def test_build_only_what_a_source_lacks(source, tmp_path, capsys):
    source("tool")
    source("other")
    call("build", tmp_path / "live", "tool")
    assert call("build", tmp_path / "out", "--missing-from", tmp_path / "live") == 0
    assert list(MirrorServer(str(tmp_path / "out"), load=True).packages) == ["other"]

    meta = tmp_path / "packages/both.yaml"
    meta.write_text("name: both\ndescription: d\nhomepage: h\nlicense: MIT\nlayout: meta\n"
                    "depends: [tool, other]\nversions:\n  '1.0.0': {}\n")
    call("build", tmp_path / "live2", "tool", "other")
    assert call("build", tmp_path / "out2", "--missing-from", tmp_path / "live2") == 0
    assert list(MirrorServer(str(tmp_path / "out2"), load=True).packages) == ["both"]

    call("build", tmp_path / "all")
    capsys.readouterr()
    assert call("build", tmp_path / "out3", "--missing-from", tmp_path / "all") == 0
    assert "nothing to build" in capsys.readouterr().out

def test_select_changed_recipes(source, tmp_path, monkeypatch, capsys):
    def git(*args):
        run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args], cwd=tmp_path, check=True)

    monkeypatch.setattr(wcrsource, "HERE", str(tmp_path))
    source("old")
    git("init", "-q")
    git("add", "packages")
    git("commit", "-qm", "old")
    for name in ("a", "b", "c"):
        source(name)
    git("add", "packages")
    git("commit", "-qm", "new")
    capsys.readouterr()

    assert call("select", "HEAD~1") == 0
    assert capsys.readouterr().out == "a b c\n"
    assert call("select", "HEAD~1", "--part", "1/2") == 0
    assert capsys.readouterr().out == "a c\n"

def test_values_of_a_version_in_the_url(source, tmp_path):
    source("tool", "3.1.0")
    path = tmp_path / "packages/tool.yaml"
    path.write_text(path.read_text().replace("/tool\n", "/{file}\n").replace('"3.1.0":', '"3.1.0":\n    file: tool'))
    assert call("lock", "--force", "tool") == 0
    assert call("build", tmp_path / "out", "--platform", "linux") == 0

@pytest.mark.parametrize("extension", [".zip", ".tbz", ".gz", ".bz2", ""])
def test_unpack(tmp_path, extension):
    archive = tmp_path / f"upstream{extension}"
    if (extension == ".zip"):
        with ZipFile(archive, "w") as fp:
            for name, mode, content in (("top/tool", 0o100755, "binary"), ("top/link", 0o120777, "tool")):
                item = ZipInfo(name)
                item.external_attr = mode << 16
                fp.writestr(item, content)
    elif (extension == ".tbz"):
        with open_tar(archive, "w:bz2") as fp:
            item = TarInfo("top/tool")
            item.size, item.mode = 6, 0o755
            fp.addfile(item, BytesIO(b"binary"))
    else:
        opener = {".gz": wcrsource.open_gzip, ".bz2": wcrsource.open_bz2, "": open}[extension]
        with opener(archive, "wb") as fp:
            fp.write(b"binary")

    folder = wcrsource.unpack(archive, archive.name, tmp_path / "content", "tool")
    assert (folder / "tool").read_bytes() == b"binary"
    if (extension == ".zip" and sys.platform != "win32"):
        assert (folder / "tool").stat().st_mode & 0o111
        assert (folder / "link").is_symlink()

@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need a privilege")
def test_link_out_of_the_archive_is_refused(tmp_path):
    archive = tmp_path / "upstream.zip"
    with ZipFile(archive, "w") as fp:
        item = ZipInfo("link")
        item.external_attr = 0o120777 << 16
        fp.writestr(item, "../../outside")
    with pytest.raises(wcrsource.SourceError):
        wcrsource.unpack(archive, archive.name, tmp_path / "content", "tool")
