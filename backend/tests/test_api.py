import pytest
from fastapi.testclient import TestClient

from app.main import app, get_db, get_now
from tests.test_queries import at


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_now] = lambda: at(2026, 12, 30, 7, 55)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_arama_ve_yaklasan_seferler(client):
    station = client.get("/api/stations", params={"q": "konak"}).json()[0]
    departures = client.get(f"/api/stations/{station['id']}/departures?minutes=10").json()
    assert [(d["route"], d["departs_at"]) for d in departures] == [
        ("10", "2026-12-30T08:00:00+03:00")
    ]


def test_olmayan_durak_ve_hat_404(client):
    assert client.get("/api/stations/999999").status_code == 404
    assert client.get("/api/routes/999999").status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/api/stations?q=", "/api/stations?q=%00", "/api/stations/abc",
     "/api/stations/1/departures?minutes=0",
     "/api/stations/1/departures?minutes=999999"],
)
def test_gecersiz_istek_422(client, path):
    assert client.get(path).status_code == 422
