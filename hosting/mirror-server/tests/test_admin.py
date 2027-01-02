"""What an administrator does over the protocol: publish, remove, undo, restore."""
from base64 import b64encode
from hashlib import sha256

import pytest
from conftest import ask
from src.network import JSONMessage
from src.package import MirrorServer

INFOS = {
    "package": "new_tool",
    "version": "2.0.0",
    "architecture": "any",
    "machine": "any",
    "depends": [],
    "description": "new",
}
CONTENT = b"archive of the new tool"

@pytest.fixture
def admin(client):
    session = ask(client, "connect", password="admin")["data"]["session_id"]
    return (lambda action, **data: ask(client, action, session_id=session, **data))

@pytest.fixture
def published(admin):
    assert admin("add_package", package_data=INFOS, package_archive=b64encode(CONTENT).decode())["code"] == 0
    assert admin("write")["code"] == 0
    yield
    if (INFOS["package"] in admin("list_packages")["data"]["packages"]):
        assert admin("purge_package", package_name=INFOS["package"])["code"] == 0
        assert admin("write")["code"] == 0

def location_hash(root, name: str) -> str:
    package = MirrorServer(str(root), load=True).packages[name]
    package.load()
    listing, = package.listing.values()
    return (sha256(str(listing.location).encode()).hexdigest())

def test_published_package_is_on_disk(admin, published, mirror_folder):
    archive, = mirror_folder.glob("pkgs/new_tool*.gz")
    assert archive.read_bytes() == CONTENT
    assert "new_tool,2.0.0," in (mirror_folder / "pkgs.list").read_text()
    assert (mirror_folder / "checksum.hsh").read_text() == sha256(
        (mirror_folder / "pkgs.list").read_bytes()
    ).hexdigest()


def test_binary_upload(client, mirror_folder):
    session = ask(client, "connect", password="admin")["data"]["session_id"]
    data = {"session_id": session, "package_data": {**INFOS, "package": "binary_tool"}, "archive_size": len(CONTENT)}

    assert ask(client, "add_package_binary", **data)["data"]["msg"] == "ready"
    client._socket.sendall(CONTENT)
    assert JSONMessage.from_message(client.read()).content["code"] == 0
    assert ask(client, "write", session_id=session)["code"] == 0
    archive, = mirror_folder.glob("pkgs/binary_tool*.gz")
    assert archive.read_bytes() == CONTENT

def test_remove_one_variant(admin, published, mirror_folder):
    assert (
        admin("remove_package", package_name="new_tool", package_hash="0" * 64)["data"]["msg"]
        == "package_listing_not_found"
    )
    assert admin("remove_package", package_name="missing", package_hash="0")["data"]["msg"] == "package_not_found"
    assert (
        admin("remove_package", package_name="new_tool", package_hash=location_hash(mirror_folder, "new_tool"))["code"]
        == 0
    )
    assert admin("write")["code"] == 0
    assert "Location:" not in (mirror_folder / "register" / "new_tool.list").read_text()

def test_undo_and_redo(admin):
    assert admin("undo")["data"]["msg"] == "nothing to undo."
    admin("new_package", package_name="draft")
    assert "draft" in admin("list_packages")["data"]["packages"]
    assert admin("undo")["data"]["msg"].startswith("undone ")
    assert "draft" not in admin("list_packages")["data"]["packages"]
    assert admin("redo")["data"]["msg"].startswith("redone ")
    assert "draft" in admin("list_packages")["data"]["packages"]
    assert admin("redo")["data"]["msg"] == "nothing to redo."

def test_restore_a_backup(admin, published, mirror_folder):
    before = (mirror_folder / "pkgs.list").read_bytes()
    known = set(admin("list_backups")["data"]["msg"])

    assert admin("purge_package", package_name="new_tool")["code"] == 0
    assert admin("write")["code"] == 0
    assert (mirror_folder / "pkgs.list").read_bytes() != before

    backup, = set(admin("list_backups")["data"]["msg"]) - known
    assert admin("restore_backup", backup_name="missing")["data"]["msg"] == "not_found"
    assert admin("restore_backup", backup_name=backup)["code"] == 0
    assert (mirror_folder / "pkgs.list").read_bytes() == before

@pytest.mark.parametrize(
    "action", ["add_package", "add_package_binary", "new_package", "purge_package", "remove_package", "restore_backup"]
)
def test_incomplete_requests_are_refused(admin, action):
    assert admin(action) == {"action": action, "data": {"msg": "ko"}, "code": 1}

@pytest.mark.parametrize("name", ["../outside", "a/b", "a,b", ""])
def test_unsafe_names_are_refused(admin, mirror_folder, name):
    answer = admin("add_package", package_data={**INFOS, "package": name}, package_archive=b64encode(CONTENT).decode())
    assert answer["code"] != 0
    assert not list(mirror_folder.parent.glob("outside*"))

def test_a_closed_session_is_refused(admin):
    assert admin("disconnect")["code"] == 0
    assert admin("list_packages")["code"] != 0
