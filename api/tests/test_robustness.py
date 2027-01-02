"""Accounts of the hub, and answers to unusual requests: a mistake of the caller is never a server error."""
from datetime import datetime, timedelta, timezone
from json import dumps
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from api.core.config import get_settings
from api.main import app

# the errors of the server are answered as they are in production
client = TestClient(app, raise_server_exceptions=False)
ROOT = "/api/v1"
INFOS = {"package": "robust_tool", "version": "1.0", "architecture": "any", "machine": "any"}


class Account:
    def __init__(self):
        self.name = f"user{uuid4().hex[:12]}"
        self.email = f"{self.name}@example.com"
        self.password = "securepass"
        self.id = register(self.name, self.email, self.password).json()["id"]
        token = login(self.email, self.password).json()["access_token"]
        self.headers = {"Authorization": f"Bearer {token}"}


def register(name: str, email: str, password: str):
    return client.post(f"{ROOT}/auth/register", json={"username": name, "email": email, "password": password})


def login(email: str, password: str):
    return client.post(f"{ROOT}/auth/login", json={"email": email, "password": password})


def upload(account: Account, config, name: str = "package.json", archive: tuple = ("tool.zip", b"archive")):
    config = config if isinstance(config, bytes) else dumps(config).encode()
    return client.post(
        f"{ROOT}/packages", headers=account.headers, files={"archive": archive, "config": (name, config)}
    )


@pytest.fixture
def account() -> Account:
    return Account()


def test_profile_is_changed_by_its_owner_only(account):
    profile = {"username": f"{account.name}x", "email": account.email, "full_name": "New Name"}

    assert client.put(f"{ROOT}/users/{account.id}", json=profile, headers=Account().headers).status_code == 403
    assert client.put(f"{ROOT}/users/{account.id}", json=profile).status_code in (401, 403)
    changed = client.put(f"{ROOT}/users/{account.id}", json=profile, headers=account.headers)
    assert changed.status_code == 200 and changed.json()["full_name"] == "New Name"
    assert client.get(f"{ROOT}/users/{account.id}").json()["username"] == f"{account.name}x"


@pytest.mark.parametrize("field", ["username", "email"])
def test_profile_cannot_take_the_identity_of_another(account, field):
    other = Account()
    profile = {"username": account.name, "email": account.email}
    profile[field] = {"username": other.name, "email": other.email}[field]

    assert client.put(f"{ROOT}/users/{account.id}", json=profile, headers=account.headers).status_code == 409
    assert client.get(f"{ROOT}/users/me", headers=account.headers).json()["username"] == account.name


def test_account_is_deleted_by_its_owner_only(account):
    assert client.delete(f"{ROOT}/users/{account.id}", headers=Account().headers).status_code == 403
    assert client.delete(f"{ROOT}/users/{account.id}", headers=account.headers).status_code == 204
    assert client.get(f"{ROOT}/users/{account.id}").status_code == 404
    # its token and its password are worth nothing any more
    assert client.get(f"{ROOT}/users/me", headers=account.headers).status_code == 401
    assert login(account.email, account.password).status_code == 401


def test_deleted_account_takes_its_packages_with_it(account):
    storage = Path(get_settings().STORAGE_DIR)
    before = set(storage.glob("*"))
    package = upload(account, INFOS).json()["id"]
    assert set(storage.glob("*")) != before

    assert client.delete(f"{ROOT}/users/{account.id}", headers=account.headers).status_code == 204
    assert client.get(f"{ROOT}/packages/{package}").status_code == 404
    assert set(storage.glob("*")) == before


@pytest.mark.parametrize(
    "token",
    [
        "nonsense",
        jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, "another key", "HS256"),
        jwt.encode(
            {"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(hours=1)}, get_settings().SECRET_KEY, "HS256"
        ),
        jwt.encode({"exp": datetime.now(timezone.utc) + timedelta(hours=1)}, get_settings().SECRET_KEY, "HS256"),
        jwt.encode(
            {"sub": "root", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, get_settings().SECRET_KEY, "HS256"
        ),
    ],
    ids=["nonsense", "other key", "expired", "no user", "not a number"],
)
def test_false_tokens_are_refused(token):
    assert client.get(f"{ROOT}/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_password_is_never_answered(account):
    for answer in (client.get(f"{ROOT}/users/me", headers=account.headers), client.get(f"{ROOT}/users/{account.id}")):
        assert "password" not in answer.text


@pytest.mark.parametrize("password", ["é" * 40, "x" * 200])
def test_long_password(password):
    """bcrypt reads 72 bytes at most: longer passwords either work or are refused clearly"""
    email = f"{uuid4().hex}@example.com"
    status = register(uuid4().hex, email, password).status_code
    assert status in (201, 422)
    assert login(email, password).status_code == (200 if status == 201 else 401)


def test_registration_mistakes():
    assert register("ab", "short@example.com", "securepass").status_code == 422
    assert register("x" * 51, "long@example.com", "securepass").status_code == 422
    assert register("no_mail", "not an address", "securepass").status_code == 422
    assert register("short_password", "sp@example.com", "1234567").status_code == 422


@pytest.mark.parametrize("name, content", [
    ("package.json", b"\xff\xfe\x00"),
    ("package.json", b"[]"),
    ("package.json", dumps({**INFOS, "depends": 3}).encode()),
    ("package.json", dumps({**INFOS, "depends": [{"name": "x"}]}).encode()),
    ("package.json", dumps({**INFOS, "description": ["x"]}).encode()),
    ("package.json", dumps({**INFOS, "package": "x" * 101}).encode()),
    ("package.json", dumps({**INFOS, "version": "1" * 51}).encode()),
    ("package.yml", b"\xff\xfe\x00"),
    ("package.yml", b"wizard: [1, 2]"),
    ("package.yml", b"a: [1"),
    ("package.yml", b"wizard: {metadata: {name: x}}"),
    ("package.txt", b"{}"),
], ids=["not text", "list", "depends number", "depends objects", "description list", "long name", "long version",
        "yaml not text", "yaml list", "yaml syntax", "yaml incomplete", "extension"])
def test_wrong_descriptions_are_refused(account, name, content):
    assert upload(account, content, name).status_code in (400, 422)
    # nothing is left that would break the list for everyone
    assert client.get(f"{ROOT}/packages").status_code == 200


def test_yaml_version_that_looks_like_a_number(account):
    answer = upload(
        account, b"wizard: {metadata: {name: numbered, version: 1.5, architecture: any, machine: any}}", "package.yml"
    )
    assert answer.status_code == 201 and answer.json()["version"] == "1.5"


def test_archive_mistakes(account):
    assert upload(account, INFOS, archive=("tool.zip", b"")).status_code == 400
    assert upload(account, INFOS, archive=(f"{'x' * 300}.zip", b"archive")).status_code < 500


def test_archive_name_cannot_leave_the_storage(account):
    answer = upload(account, INFOS, archive=("../../escaped.zip", b"archive"))
    assert answer.status_code == 201 and answer.json()["archive_filename"] == "escaped.zip"
    assert client.get(f"{ROOT}/packages/{answer.json()['id']}/download").content == b"archive"


def test_unknown_things():
    for path in ("packages/999999", "packages/999999/download", "packages/999999/source/pkgs.list", "users/999999"):
        assert client.get(f"{ROOT}/{path}").status_code == 404


def test_logins_are_limited(account):
    answers = [login(account.email, "wrong password").status_code for _ in range(12)]
    assert answers[0] == 401 and answers[-1] == 429
