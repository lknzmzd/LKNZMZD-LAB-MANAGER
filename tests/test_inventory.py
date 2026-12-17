from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from lab_manager.api import create_app

BASE = "/api/v1/components"

@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.sqlite3")) as c:
        yield c

def new(client, **extra):
    r = client.post(BASE, json={"name": "ESP32-CAM", "category": "Board", **extra})
    assert r.status_code == 201, r.text
    return r.json()

def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "version": "0.1.0"}

def test_create_edit_search(client):
    c = new(client, location="Drawer A")
    assert c["quantity"] == 0
    assert client.get(BASE + "/" + c["id"]).json() == c
    assert client.patch(BASE + "/" + c["id"], json={"location": "Drawer B"}).json()["location"] == "Drawer B"
    assert client.get(BASE, params={"q": "esp32", "category": "board"}).json()[0]["id"] == c["id"]
    assert client.get(BASE, params={"q": "%"}).json() == []
    assert client.get(BASE, params={"offset": 1}).json() == []

def test_adjustment_history(client):
    path = BASE + "/" + new(client)["id"]
    a = path + "/adjustments"
    assert client.post(a, json={"delta": 5, "reason": "Initial count"}).json()["resulting_quantity"] == 5
    assert client.post(a, json={"delta": -2, "reason": "Used"}).json()["resulting_quantity"] == 3
    assert client.post(a, json={"delta": -4, "reason": "Invalid"}).status_code == 409
    assert client.get(path).json()["quantity"] == 3
    assert [x["delta"] for x in client.get(a).json()] == [-2, 5]
    assert len(client.get(a, params={"limit": 1}).json()) == 1

@pytest.mark.parametrize("data", [
    {"name": " ", "category": "Board"}, {"name": "X", "category": ""},
    {"name": "X", "category": "Board", "quantity": 10},
    {"name": "X", "category": "Board", "notes": "x"*2001},
])
def test_bad_create(client, data):
    assert client.post(BASE, json=data).status_code == 422

@pytest.mark.parametrize("data", [{"quantity": 1}, {"name": None}, {"name": " "}])
def test_bad_patch(client, data):
    assert client.patch(BASE + "/" + new(client)["id"], json=data).status_code == 422

@pytest.mark.parametrize("delta", [0, 1.5, True, "2", 1000000001])
def test_bad_adjustment(client, delta):
    a = BASE + "/" + new(client)["id"] + "/adjustments"
    assert client.post(a, json={"delta": delta, "reason": "Test"}).status_code == 422

def test_missing(client):
    path = BASE + "/missing"
    assert client.get(path).status_code == 404
    assert client.patch(path, json={"name": "x"}).status_code == 404
    assert client.get(path + "/adjustments").status_code == 404
    assert client.post(path + "/adjustments", json={"delta": 1, "reason": "test"}).status_code == 404

def test_persistence(tmp_path):
    db = tmp_path / "persistent.sqlite3"
    with TestClient(create_app(db)) as c:
        path = BASE + "/" + new(c)["id"]
        c.post(path + "/adjustments", json={"delta": 7, "reason": "Count"})
    with TestClient(create_app(db)) as c:
        assert c.get(path).json()["quantity"] == 7
        assert len(c.get(path + "/adjustments").json()) == 1

def test_concurrent_stock(client):
    path = BASE + "/" + new(client)["id"]
    a = path + "/adjustments"
    assert client.post(a, json={"delta": 5, "reason": "Count"}).status_code == 201
    def withdraw(_):
        return client.post(a, json={"delta": -1, "reason": "Use"}).status_code
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(withdraw, range(10)))
    assert results.count(201) == 5
    assert results.count(409) == 5
    assert client.get(path).json()["quantity"] == 0
    assert len(client.get(a).json()) == 6

def test_max_stock(client):
    path = BASE + "/" + new(client)["id"]
    a = path + "/adjustments"
    assert client.post(a, json={"delta": 1000000000, "reason": "Count"}).status_code == 201
    assert client.post(a, json={"delta": 1, "reason": "Overflow"}).status_code == 409
    assert client.get(path).json()["quantity"] == 1000000000
