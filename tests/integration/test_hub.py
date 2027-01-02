"""The hub and its users: an account created with the client, a package shared, then installed from the hub.
Needs the requirements of api/ (skipped otherwise) and a POSIX terminal for the password questions."""
import json
import stat
import sys
from os import close, environ, read, write
from select import select
from subprocess import DEVNULL, Popen
from time import monotonic
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest
from conftest import CLI_TIMEOUT, ROOT, Client, _free_port, _wait_port, make_client

if (sys.platform.startswith("win")):
    pytest.skip("needs a POSIX terminal", allow_module_level=True)
for module in ("fastapi", "uvicorn", "slowapi", "sqlalchemy", "bcrypt", "jwt", "multipart"):
    pytest.importorskip(module, reason="needs the requirements of api/")

from pty import openpty  # noqa: E402

PASSWORD = "a long enough password"


@pytest.fixture(scope="module")
def hub(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hub")
    port = _free_port()
    env = {**environ, "DATABASE_URL": f"sqlite:///{folder}/hub.db", "STORAGE_DIR": str(folder / "files"),
           "SECRET_KEY": "only for the tests"}
    server = Popen([sys.executable, "-m", "uvicorn", "api.main:app", f"--port={port}"], cwd=ROOT, env=env,
                   stdout=DEVNULL, stderr=DEVNULL)
    try:
        _wait_port(port)
        yield f"http://127.0.0.1:{port}/api/v1"
    finally:
        server.terminate()
        server.wait(CLI_TIMEOUT)


@pytest.fixture
def user(hub, tmp_path) -> Client:
    client = Client(tmp_path / "home")
    client.env["WCR_API_URL"] = hub
    return client


def answer(client: Client, command: str, *answers) -> tuple:
    """runs a command in a terminal, answers its questions one after the other"""
    terminal, side = openpty()
    process = Popen([*client.command, command], env=client.env, cwd=client.home, stdin=side, stdout=side, stderr=side,
                    start_new_session=True)
    close(side)
    waiting = list(answers)
    output = unread = ""
    limit = monotonic() + CLI_TIMEOUT

    try:
        while monotonic() < limit:
            if (not select([terminal], [], [], 0.1)[0]):
                if (process.poll() is not None):
                    break
                continue
            try:
                text = read(terminal, 65536).decode(errors="replace")
            except OSError:             # Linux: the program has closed the terminal
                break
            if (not text):
                break
            output += text
            unread += text
            if (waiting and unread.rstrip().endswith(":")):
                write(terminal, f"{waiting.pop(0)}\n".encode())
                unread = ""
        return process.wait(CLI_TIMEOUT), output
    finally:
        if (process.poll() is None):
            process.kill()
        close(terminal)


def register(client: Client, name: str, email: str = None, password: str = PASSWORD, again: str = None) -> tuple:
    return answer(client, "register", name, email or f"{name}@example.com", password, again or password, "")


def upload(hub: str, token: str, archive: bytes, infos: bytes) -> dict:
    boundary = uuid4().hex
    body = b"".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n\r\n'.encode() + content + b"\r\n"
        for field, name, content in (("archive", "package.tar.gz", archive), ("config", "package.json", infos))
    ) + f"--{boundary}--\r\n".encode()
    request = Request(f"{hub}/packages", data=body, headers={
        "Authorization": f"Bearer {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urlopen(request) as response:
        return json.load(response)


def test_from_the_account_to_the_installed_package(hub, user, mirror, tmp_path):
    assert register(user, "sharer")[0] == 0
    status, output = answer(user, "login", "sharer@example.com", PASSWORD)
    assert status == 0, output
    assert PASSWORD not in output

    token = user.home / ".config" / "wcr" / "token"
    assert stat.S_IMODE(token.stat().st_mode) & 0o077 == 0, "other users can read the token"

    infos, = mirror.folder.glob("pkgs/library*.json")
    package = upload(hub, token.read_text(), mirror.archive("library").read_bytes(), infos.read_bytes())

    visitor = make_client(tmp_path / "visitor", f"{hub}/packages/{package['id']}/source")
    visitor.run("install", "library", "--yes")
    assert visitor.installed() == {"library:1.0.0"}


def test_mistakes_are_explained(user):
    assert register(user, "careful")[0] == 0

    for answers, message in (
        (("careful",), "already"),
        (("other", "careful@example.com"), "already"),
        (("x",), "between 3 and 50"),
        (("other", "no address"), "email"),
        (("other", None, "short"), "at least 8"),
        (("other", None, PASSWORD, "something else"), "do not match"),
    ):
        status, output = register(user, *answers)
        assert status != 0 and message in output, output
        assert "Traceback" not in output

    status, output = answer(user, "login", "careful@example.com", "wrong password")
    assert status != 0 and "Traceback" not in output


def test_hub_that_does_not_answer(user):
    user.env["WCR_API_URL"] = f"http://127.0.0.1:{_free_port()}/api/v1"
    status, output = answer(user, "login", "someone@example.com", PASSWORD)
    assert status != 0 and "cannot reach" in output.lower() and "Traceback" not in output


def test_too_many_attempts(user):
    """the hub answers this one with a plain text"""
    for _ in range(12):
        status, output = answer(user, "login", "nobody@example.com", PASSWORD)
        assert status != 0 and "Traceback" not in output, output
    assert "oo many" in output
