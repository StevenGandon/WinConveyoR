from uuid import uuid4

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)

def new_name() -> str:
    """The accounts stay in the database: a second run must not find those of the first."""
    return (f"user-{uuid4().hex[:12]}")

def test_register_and_login():
    name = new_name()
    r = client.post("/api/v1/auth/register", json={
        "username": name,
        "email": f"{name}@example.com",
        "password": "securepass",
        "full_name": "Grace Hopper",
    })
    assert r.status_code == 201
    data = r.json()
    assert data["username"] == name
    assert data["email"] == f"{name}@example.com"
    user_id = data["id"]

    r = client.post("/api/v1/auth/login", json={
        "email": f"{name}@example.com",
        "password": "securepass",
    })
    assert r.status_code == 200
    token = r.json()["access_token"]
    assert token

    r = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == name
    assert body["id"] == user_id

def test_register_duplicate_email():
    name = new_name()
    client.post("/api/v1/auth/register", json={
        "username": name,
        "email": f"{name}@example.com",
        "password": "securepass",
    })
    r = client.post("/api/v1/auth/register", json={
        "username": new_name(),
        "email": f"{name}@example.com",
        "password": "securepass",
    })
    assert r.status_code == 409

def test_login_wrong_password():
    name = new_name()
    client.post("/api/v1/auth/register", json={
        "username": name,
        "email": f"{name}@example.com",
        "password": "securepass",
    })
    r = client.post("/api/v1/auth/login", json={
        "email": f"{name}@example.com",
        "password": "wrongpass",
    })
    assert r.status_code == 401

def test_read_user_by_id():
    name = new_name()
    r = client.post("/api/v1/auth/register", json={
        "username": name,
        "email": f"{name}@example.com",
        "password": "securepass",
    })
    user_id = r.json()["id"]

    r = client.get(f"/api/v1/users/{user_id}")
    assert r.status_code == 200
    assert r.json()["username"] == name
