from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.domain.catalog import CatalogSatellite, Country, Place
from app.infrastructure.db.catalog_repository import SqlAlchemyPlaceCatalog, SqlAlchemySatelliteCatalog
from app.infrastructure.db.session import get_session
from app.main import app

EPOCH = datetime(2026, 10, 1, tzinfo=UTC)


def sat(norad, name, lon, inc=0.05, drift=0.001):
    return CatalogSatellite(norad_id=norad, name=name, longitude_deg=lon, inclination_deg=inc, drift_deg_per_day=drift, epoch=EPOCH)


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def satellites(db_session):
    SqlAlchemySatelliteCatalog(db_session).replace_all(
        [
            sat(3, "ALPHA 3", 51.5),
            sat(1, "Alpha 1", -10.0),
            sat(2, "BETA 2", 30.0),
            sat(4, "DRIFTER", 77.0, drift=0.4),
            sat(5, "OLD INCLINED", 12.0, inc=7.0),
        ]
    )


@pytest.fixture
def places(db_session):
    SqlAlchemyPlaceCatalog(db_session).replace_all(
        [Country("RU", "Россия", "Russia", "EU"), Country("KE", "Кения", "Kenya", "AF")],
        [
            Place(1, "RU", "Москва", "Moscow", 55.75, 37.62, 151.0, 10_000_000),
            Place(2, "RU", "Санкт-Петербург", "Saint Petersburg", 59.93, 30.31, None, 5_000_000),
            Place(3, "KE", "Найроби", "Nairobi", -1.28, 36.82, 1661.0, 2_700_000),
        ],
    )


class TestSatellites:
    def test_ordered_by_longitude_and_only_station_kept_by_default(self, client, satellites):
        body = client.get("/api/v1/satellites").json()
        assert [s["name"] for s in body] == ["Alpha 1", "BETA 2", "ALPHA 3"]
        assert all(s["station_kept"] for s in body)

    def test_all_includes_drifting_and_inclined(self, client, satellites):
        body = client.get("/api/v1/satellites", params={"all": True}).json()
        assert len(body) == 5
        assert {s["name"]: s["station_kept"] for s in body}["DRIFTER"] is False

    def test_search_by_name_ignores_case(self, client, satellites):
        assert [s["name"] for s in client.get("/api/v1/satellites", params={"q": "alpha"}).json()] == ["Alpha 1", "ALPHA 3"]

    def test_search_treats_wildcards_literally(self, client, satellites):
        assert client.get("/api/v1/satellites", params={"q": "%"}).json() == []

    def test_empty_catalog_is_an_empty_list(self, client):
        assert client.get("/api/v1/satellites").json() == []

    def test_replace_all_replaces(self, client, satellites, db_session):
        SqlAlchemySatelliteCatalog(db_session).replace_all([sat(9, "ONLY", 0.0)])
        assert [s["name"] for s in client.get("/api/v1/satellites").json()] == ["ONLY"]


class TestPlaces:
    def test_countries(self, client, places):
        body = client.get("/api/v1/countries").json()
        assert [c["iso"] for c in body] == ["KE", "RU"]  # по названию: Кения, Россия
        assert body[1] == {"iso": "RU", "name": "Россия", "name_en": "Russia", "continent": "EU"}

    def test_cities_of_a_country_with_coordinates(self, client, places):
        body = client.get("/api/v1/countries/RU/places").json()
        assert [p["name"] for p in body] == ["Москва", "Санкт-Петербург"]
        assert body[0]["latitude_deg"] == 55.75 and body[0]["longitude_deg"] == 37.62 and body[0]["elevation_m"] == 151.0
        assert body[1]["elevation_m"] is None

    def test_country_code_is_case_insensitive(self, client, places):
        assert len(client.get("/api/v1/countries/ru/places").json()) == 2

    def test_search_in_russian_and_english(self, client, places):
        assert [p["name"] for p in client.get("/api/v1/countries/RU/places", params={"q": "моск"}).json()] == ["Москва"]
        assert [p["name"] for p in client.get("/api/v1/countries/RU/places", params={"q": "petersb"}).json()] == ["Санкт-Петербург"]

    def test_other_country_cities_are_not_mixed_in(self, client, places):
        assert [p["name_en"] for p in client.get("/api/v1/countries/KE/places").json()] == ["Nairobi"]

    def test_unknown_country_is_empty(self, client, places):
        assert client.get("/api/v1/countries/ZZ/places").json() == []

    def test_bad_country_code_is_422(self, client, places):
        assert client.get("/api/v1/countries/RUS/places").status_code == 422
