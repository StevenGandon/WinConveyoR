"""Packages of the hub: upload, search, install source and removal."""
from hashlib import sha256
from json import dumps

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)
ROOT = "/api/v1"
ARCHIVE = b"content of the archive"
INFOS = {"package": "hub_tool", "version": "1.2.0", "architecture": "any", "machine": "any",
         "depends": ["libgmp"], "description": "Tool of the hub"}
YAML = """
wizard:
  metadata: { name: source_tool, version: "1.0", architecture: any, machine: any }
"""


def _account(name: str) -> dict:
    user = {"username": name, "email": f"{name}@example.com", "password": "securepass"}
    client.post(f"{ROOT}/auth/register", json=user)
    token = client.post(f"{ROOT}/auth/login", json=user).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _upload(headers: dict, config: str, name: str = "package.json", archive: str = "tool.tar.gz"):
    return client.post(f"{ROOT}/packages", headers=headers,
                       files={"archive": (archive, ARCHIVE), "config": (name, config)})


def test_built_package_is_a_source():
    headers = _account("packager")
    pkg = _upload(headers, dumps(INFOS)).json()
    source = f"{ROOT}/packages/{pkg['id']}/source"

    listing = client.get(f"{source}/pkgs.list")
    assert client.get(f"{source}/checksum.hsh").text == sha256(listing.content).hexdigest()
    name, version, location, checksum = listing.text.split(",")
    assert (name, version) == ("hub_tool", "1.2.0")

    register = client.get(f"{source}{location}")
    assert sha256(register.content).hexdigest() == checksum
    metadata = client.get(source + register.text.split("Location: ")[1].strip()).json()
    assert metadata["depends"] == ["libgmp"]

    archive = client.get(source + metadata["address"])
    assert archive.content == ARCHIVE
    assert metadata["SHA256"] == sha256(ARCHIVE).hexdigest()
    assert client.get(f"{source}/pkgs/other.tar.gz").status_code == 404

    assert [found["id"] for found in client.get(f"{ROOT}/packages?q=tool of the hub").json()] == [pkg["id"]]
    assert client.delete(f"{ROOT}/packages/{pkg['id']}", headers=_account("visitor")).status_code == 403
    assert client.delete(f"{ROOT}/packages/{pkg['id']}", headers=headers).status_code == 204
    assert client.get(f"{source}/pkgs.list").status_code == 404


def test_unbuilt_package_is_not_a_source():
    pkg = _upload(_account("author"), YAML, "package.yml", "files.zip").json()

    assert pkg["kind"] == "unbuilt"
    assert client.get(f"{ROOT}/packages/{pkg['id']}/source/pkgs.list").status_code == 404


def test_refused_uploads():
    headers = _account("clumsy")

    for field, value in (("package", "--help"), ("package", "a,b"), ("version", "../1"), ("machine", "any\nx")):
        assert _upload(headers, dumps({**INFOS, field: value})).status_code == 400
    assert _upload(headers, "{").status_code == 400
    assert _upload(headers, dumps(INFOS), archive="tool.exe").status_code == 400
    assert _upload({}, dumps(INFOS)).status_code in (401, 403)
