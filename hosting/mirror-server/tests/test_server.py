from contextlib import closing
from socket import create_connection
from time import monotonic, sleep

import pytest
from conftest import ARCHIVE, ask, login
from src.network import JSONMessage, Message
from src.network.client import Client


def test_wrong_passwords_are_refused(client):
    assert ask(client, "connect", password="reader")["data"]["msg"] == "invalid_password"
    assert ask(client, "user", password="nope")["data"]["msg"] == "invalid_password"

def test_reader_cannot_edit(client):
    session = login(client)
    assert ask(client, "new_package", session_id=session, package_name="x")["data"]["msg"] == "permission_not_match"
    assert ask(client, "write", session_id=session)["code"] == 1

def test_every_variant_is_listed_and_downloads_whole(client):
    session = login(client)
    client.write(
        JSONMessage({"action": "get_package_listing", "data": {"session_id": session, "package_name": "tool"}})
    )
    lines = client.read().content.split("\r\n")
    assert sorted(line.split()[2] for line in lines) == ["linux", "windows"]

    client.write(
        JSONMessage(
            {
                "action": "get_file",
                "data": {"session_id": session, "package_name": "tool", "location_hash": lines[0].split()[3]},
            }
        )
    )
    header = Client._recv_exact(client._socket, 14)
    assert int.from_bytes(header[6:], "big") == len(ARCHIVE)
    assert Client._recv_exact(client._socket, len(ARCHIVE)) == ARCHIVE

def test_unknown_package_is_an_error(client):
    answer = ask(client, "get_package_listing", session_id=login(client), package_name="missing")
    assert answer["code"] == 1 and answer["data"]["msg"] == "not_found"

def test_stalled_client_does_not_block_the_others(server, client):
    with closing(create_connection(("127.0.0.1", server), 10)) as stalled:
        stalled.sendall(Message.MAGIC.to_bytes(4, "big"))
        sleep(0.3)
        started = monotonic()
        assert ask(client, "hello")["code"] == 0
        assert monotonic() - started < 2

def test_large_message_without_session_is_refused(client):
    client._socket.sendall(Message.MAGIC.to_bytes(4, "big") + bytes(2) + (1 << 30).to_bytes(8, "big"))
    assert JSONMessage.from_message(client.read()).content["code"] == 1
    with pytest.raises(ConnectionError):
        client.read()

def test_garbage_closes_only_this_client(server, client):
    with closing(create_connection(("127.0.0.1", server), 10)) as other:
        other.sendall(b"GET / HTTP/1.1\r\n\r\n")
        assert ask(client, "hello")["code"] == 0
