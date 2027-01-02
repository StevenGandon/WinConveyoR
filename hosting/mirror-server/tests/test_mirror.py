from hashlib import sha256
from json import loads

import pytest
from src.common import version_key
from src.package import MirrorServer


@pytest.fixture
def mirror(tmp_path):
    return (MirrorServer(str(tmp_path / "mirror"), load=True))

def add(mirror, tmp_path, name="tool", version="1.0.0", machine="linux", content=b"data", **metadata):
    archive = tmp_path / "archive.tar.gz"
    archive.write_bytes(content)
    return (mirror.add_package_register(name).add_package_listing(
        {"version": version, "architecture": "x64", "machine": machine, **metadata}, str(archive)))

def reload(mirror):
    fresh = MirrorServer(mirror.location, load=True)
    for package in fresh.packages.values():
        package.load()
    return (fresh)

def variants(package):
    return ([(item.version, item.machine) for item in package._sorted_listing()])

@pytest.mark.parametrize("older, newer", [
    ("1.0.10", "1.1.0"), ("1.9.0", "1.10.0"), ("1.2.0-rc1", "1.2.0"), ("1.2", "1.2.1"), ("9.1p1", "10.0")
])
def test_version_order(older, newer):
    assert version_key(older) < version_key(newer)

def test_variants_with_the_same_version_survive_a_reload(mirror, tmp_path):
    add(mirror, tmp_path, machine="windows", content=b"w")
    add(mirror, tmp_path, machine="linux", content=b"l")
    mirror.write()

    fresh = reload(mirror)
    assert sorted(variants(fresh.packages["tool"])) == [("1.0.0", "linux"), ("1.0.0", "windows")]

    add(fresh, tmp_path, version="1.1.0", content=b"new")
    fresh.write()
    assert len(reload(fresh).packages["tool"].listing) == 3

def test_register_lists_the_newest_version_first(mirror, tmp_path):
    for version in ("1.9.0", "1.10.0", "1.2.0"):
        add(mirror, tmp_path, version=version, content=version.encode())
    mirror.write()

    fresh = reload(mirror)
    assert [version for version, _ in variants(fresh.packages["tool"])] == ["1.10.0", "1.9.0", "1.2.0"]
    assert fresh.packages["tool"].latest == "1.10.0"
    assert open(f"{mirror.location}/register/tool.list").read().index("1.10.0") < open(
        f"{mirror.location}/register/tool.list"
    ).read().index("1.9.0")


def test_removing_the_newest_version_updates_latest(mirror, tmp_path):
    add(mirror, tmp_path, version="1.0.0", content=b"1")
    newest = add(mirror, tmp_path, version="2.0.0", content=b"2").package_data["SHA256"]
    mirror.write()

    fresh = reload(mirror)
    fresh.packages["tool"].remove_package_listing(newest)
    assert fresh.packages["tool"].latest == "1.0.0"
    fresh.undo()
    assert fresh.packages["tool"].latest == "2.0.0"

def test_same_variant_is_replaced_and_can_be_undone(mirror, tmp_path):
    first = add(mirror, tmp_path, content=b"first")
    second = add(mirror, tmp_path, content=b"second")
    package = mirror.packages["tool"]

    assert list(package.listing.values()) == [second]
    mirror.undo()
    assert list(package.listing.values()) == [first]

def test_platforms_can_share_the_same_archive(mirror, tmp_path):
    add(mirror, tmp_path, machine="windows")
    add(mirror, tmp_path, machine="linux")
    mirror.write()
    assert len(reload(mirror).packages["tool"].listing) == 2

@pytest.mark.parametrize("field", ["deps", "depends"])
def test_dependencies_are_kept(mirror, tmp_path, field):
    assert add(mirror, tmp_path, **{field: ["libc"]}).package_data["depends"] == ["libc"]

@pytest.mark.parametrize("name", ["../evil", "a,b", "a b", "", "/etc", ".hidden"])
def test_unsafe_names_are_refused(mirror, name):
    with pytest.raises(ValueError):
        mirror.add_package_register(name)

def test_unsafe_version_is_refused(mirror, tmp_path):
    with pytest.raises(ValueError):
        add(mirror, tmp_path, version="../../1")

def test_hashes_match_the_files(mirror, tmp_path):
    add(mirror, tmp_path, content=b"content")
    mirror.write()
    root = tmp_path / "mirror"

    assert (root / "checksum.hsh").read_text() == sha256((root / "pkgs.list").read_bytes()).hexdigest()
    _, _, register, digest = (root / "pkgs.list").read_text().split(",")
    assert sha256((root / register.lstrip("/")).read_bytes()).hexdigest() == digest
    metadata = loads(next((root / "pkgs").glob("*.json")).read_text())
    assert metadata["SHA256"] == sha256(b"content").hexdigest() and metadata["size"] == 7

def test_restore_brings_back_the_previous_state(mirror, tmp_path):
    add(mirror, tmp_path, version="1.0.0", content=b"1")
    mirror.write()
    fresh = reload(mirror)
    add(fresh, tmp_path, version="2.0.0", content=b"2")
    backup = fresh.write()

    fresh.restore(backup)
    assert fresh.packages["tool"].latest == "1.0.0"
