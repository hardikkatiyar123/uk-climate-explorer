import pytest


@pytest.mark.django_db
def test_reference_data_is_seeded(client):
    assert len(client.get("/api/regions/").json()) == 17
    parameters = client.get("/api/parameters/").json()
    assert {p["code"] for p in parameters} >= {"Tmax", "Tmin", "Tmean", "Rainfall", "Sunshine"}


def test_records_filtering(client, loaded):
    data = client.get("/api/records/?region=UK&parameter=Tmax&year=1885&period=jan,ann").json()
    assert data["count"] == 2
    assert {r["period"]: r["value"] for r in data["results"]} == {"jan": 4.3, "ann": 11.04}


def test_records_year_range_and_has_value(client, loaded):
    data = client.get("/api/records/?region=UK&parameter=Tmax&period=ann&year_from=2025&has_value=true").json()
    assert [r["year"] for r in data["results"]] == [2025]


def test_series(client, loaded):
    data = client.get("/api/series/?region=UK&parameter=Tmax&period=ann").json()
    assert data["parameter"]["unit"] == "°C"
    assert [p["year"] for p in data["series"][0]["points"]] == [1884, 1885, 2025, 2026]


def test_stats(client, loaded):
    stats = client.get("/api/stats/?region=UK&parameter=Tmax&period=ann").json()["stats"]
    assert stats["count"] == 3  # 2026 has no annual value yet
    assert stats["highest"] == {"year": 2025, "value": 14.01}
    assert stats["lowest"] == {"year": 1885, "value": 11.04}


def test_bad_period_is_rejected(client, loaded):
    assert client.get("/api/series/?period=xyz").status_code == 400


def test_unknown_region_is_404(client, loaded):
    assert client.get("/api/series/?region=Atlantis").status_code == 404


def test_health(client, loaded):
    data = client.get("/api/health/").json()
    assert data["data_loaded"] is True and data["records"] == 68 and data["chat_mode"] == "basic"


@pytest.mark.django_db
def test_docs_and_homepage(client):
    assert client.get("/api/schema/").status_code == 200
    assert client.get("/api/docs/").status_code == 200
    assert b"UK Climate Explorer" in client.get("/").content
