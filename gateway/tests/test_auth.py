import pytest

from neermithran.auth import Auth, AuthError, check_password, hash_password, required_role
from neermithran.db import Database
from tests.test_api import client  # noqa: F401  (fixture)


def test_password_hash_roundtrip_and_salt():
    a, b = hash_password("pump123"), hash_password("pump123")
    assert a != b
    assert check_password("pump123", a)
    assert not check_password("pump124", a)
    assert not check_password("pump123", "garbage")


def test_rules_and_lockout():
    auth = Auth(Database(":memory:"))
    with pytest.raises(AuthError):
        auth.create_user("ab", "secret1")
    with pytest.raises(AuthError):
        auth.create_user("farmer", "123")
    auth.create_user("Farmer", "secret1", "admin")
    with pytest.raises(AuthError):
        auth.create_user("farmer", "secret2")
    user, token = auth.login("FARMER", "secret1")
    assert user.username == "farmer" and auth.session_user(token).username == "farmer"
    for _ in range(5):
        with pytest.raises(AuthError):
            auth.login("farmer", "wrong!")
    with pytest.raises(AuthError, match="Too many"):
        auth.login("farmer", "secret1")
    with pytest.raises(AuthError, match="admin"):
        auth.delete_user("farmer")  # the last admin stays


def test_password_change_logs_out_other_sessions():
    auth = Auth(Database(":memory:"))
    auth.create_user("amma", "secret1")
    _, phone = auth.login("amma", "secret1")
    _, laptop = auth.login("amma", "secret1")
    auth.set_password("amma", "newpass1", keep_token=laptop)
    assert auth.session_user(phone) is None
    assert auth.session_user(laptop) is not None


def test_access_rules():
    assert required_role("GET", "/api/auth/status") is None
    assert required_role("GET", "/api/overview") == "user"
    assert required_role("POST", "/api/zones/Z1/pump") == "user"
    assert required_role("PUT", "/api/settings/location") == "admin"
    assert required_role("DELETE", "/api/nodes/N01") == "admin"
    assert required_role("GET", "/api/users") == "admin"


def test_login_flow_and_roles(client):  # noqa: F811
    # The fixture is logged in as admin; create a normal user.
    assert client.post("/api/users", json={"username": "amma", "password": "secret1", "role": "user"}).status_code == 201
    assert client.post("/api/auth/setup", json={"username": "x", "password": "secret1"}).status_code == 409

    client.post("/api/auth/logout")
    assert client.get("/api/overview").status_code == 401
    assert client.get("/api/auth/status").json() == {"setup_needed": False, "user": None}
    assert client.post("/api/auth/login", json={"username": "amma", "password": "nope"}).status_code == 401

    me = client.post("/api/auth/login", json={"username": "amma", "password": "secret1"}).json()
    assert me["role"] == "user" and me["prefs"]["mode"] == "simple"
    assert client.get("/api/overview").status_code == 200
    # Users may run pumps and switch Auto/Manual ...
    assert client.post("/api/zones/SIM/pump", json={"on": True, "minutes": 1}).status_code == 200
    assert client.patch("/api/zones/SIM", json={"mode": "auto"}).status_code == 200
    # ... but not change settings, zones or accounts.
    assert client.patch("/api/zones/SIM", json={"crop": "tomato"}).status_code == 403
    assert client.put("/api/settings/location", json={"name": "X", "latitude": 1, "longitude": 2}).status_code == 403
    assert client.get("/api/users").status_code == 403
    assert client.put("/api/auth/prefs", json={"mode": "advanced"}).json()["prefs"]["mode"] == "advanced"

    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"]


def test_websocket_needs_login(client):  # noqa: F811
    from starlette.websockets import WebSocketDisconnect

    client.post("/api/auth/logout")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()
