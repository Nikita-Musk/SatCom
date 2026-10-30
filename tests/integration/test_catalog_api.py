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
        [Country("RU", "Россия", "Russia", "EU"), Country("KE", "Кения", "Kenya", "AF"), Country("GB", "Британия", "United Kingdom", "EU")],
        [
            Place(1, "RU", "Москва", "Moscow", 55.75, 37.62, 151.0, 10_000_000),
            Place(2, "RU", "Санкт-Петербург", "Saint Petersburg", 59.93, 30.31, None, 5_000_000),
            Place(3, "KE", "Найроби", "Nairobi", -1.28, 36.82, 1661.0, 2_700_000),
            Place(4, "RU", "Екатеринбург", "Yekaterinburg", 56.84, 60.61, 237.0, 1_500_000),
            Place(5, "RU", "Солнечногорск", "gorod Solnetchnogorsk", 56.18, 36.98, None, 50_000),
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

    def test_updating_adds_new_satellites_and_keeps_known_ones(self, client, satellites, db_session):
        SqlAlchemySatelliteCatalog(db_session).replace_all([sat(9, "NEW", 0.0)])
        assert [s["name"] for s in client.get("/api/v1/satellites").json()] == ["Alpha 1", "NEW", "BETA 2", "ALPHA 3"]


class TestPlaces:
    def test_countries(self, client, places):
        body = client.get("/api/v1/countries").json()
        assert [c["iso"] for c in body] == ["KE", "RU", "GB"]  # по английскому названию: Kenya, Russia, United Kingdom
        assert body[1] == {"iso": "RU", "name": "Россия", "name_en": "Russia", "continent": "EU"}

    def test_cities_of_a_country_with_coordinates(self, client, places):
        body = client.get("/api/v1/countries/RU/places").json()
        assert [p["name_en"] for p in body] == ["gorod Solnetchnogorsk", "Moscow", "Saint Petersburg", "Yekaterinburg"]  # по английскому, без учёта регистра
        assert body[1]["latitude_deg"] == 55.75 and body[1]["longitude_deg"] == 37.62 and body[1]["elevation_m"] == 151.0
        assert body[2]["elevation_m"] is None

    def test_country_code_is_case_insensitive(self, client, places):
        assert len(client.get("/api/v1/countries/ru/places").json()) == 4

    def test_search_in_russian_and_english(self, client, places):
        assert [p["name"] for p in client.get("/api/v1/countries/RU/places", params={"q": "моск"}).json()] == ["Москва"]
        assert [p["name"] for p in client.get("/api/v1/countries/RU/places", params={"q": "petersb"}).json()] == ["Санкт-Петербург"]

    def test_the_whole_country_comes_by_default_and_a_limit_cuts_the_alphabetical_list(self, client, places):
        assert [p["name_en"] for p in client.get("/api/v1/countries/RU/places", params={"limit": 2}).json()] == ["gorod Solnetchnogorsk", "Moscow"]
        assert len(client.get("/api/v1/countries/RU/places").json()) == 4

    def test_other_country_cities_are_not_mixed_in(self, client, places):
        assert [p["name_en"] for p in client.get("/api/v1/countries/KE/places").json()] == ["Nairobi"]

    def test_unknown_country_is_empty(self, client, places):
        assert client.get("/api/v1/countries/ZZ/places").json() == []

    def test_bad_country_code_is_422(self, client, places):
        assert client.get("/api/v1/countries/RUS/places").status_code == 422


class TestSatelliteProfiles:
    PROFILE = {
        "sfd_reference_dbw_m2": -88.5,
        "g_over_t_uplink_db_k": 1.5,
        "eirp_saturation_dbw": 51.0,
        "bandwidth_mhz": 36.0,
        "transponder_type": "TWTA",
        "note": "тестовые значения",
    }

    def first(self, client):
        return client.get("/api/v1/satellites").json()[0]

    def test_a_satellite_without_a_profile_has_none(self, client, satellites):
        assert self.first(client)["profile"] is None

    def test_a_saved_profile_comes_with_the_satellite(self, client, satellites):
        sat = self.first(client)
        saved = client.put(f"/api/v1/satellites/{sat['id']}/profile", json=self.PROFILE)
        assert saved.status_code == 200 and saved.json()["eirp_saturation_dbw"] == 51.0
        again = self.first(client)
        assert again["profile"]["sfd_reference_dbw_m2"] == -88.5
        assert again["profile"]["transponder_type"] == "TWTA" and again["profile"]["ibo_total_db"] is None
        assert all(s["profile"] is None for s in client.get("/api/v1/satellites").json()[1:])

    def test_saving_again_replaces_the_profile(self, client, satellites):
        sat = self.first(client)
        client.put(f"/api/v1/satellites/{sat['id']}/profile", json=self.PROFILE)
        client.put(f"/api/v1/satellites/{sat['id']}/profile", json={"bandwidth_mhz": 54.0})
        profile = self.first(client)["profile"]
        assert profile["bandwidth_mhz"] == 54.0 and profile["eirp_saturation_dbw"] is None

    def test_unknown_satellite_is_404(self, client, satellites):
        assert client.put("/api/v1/satellites/999/profile", json=self.PROFILE).status_code == 404

    def test_an_ltwta_profile_is_accepted(self, client, satellites):
        sat = self.first(client)
        saved = client.put(f"/api/v1/satellites/{sat['id']}/profile", json={"transponder_type": "LTWTA", "bandwidth_mhz": 36.0})
        assert saved.status_code == 200 and self.first(client)["profile"]["transponder_type"] == "LTWTA"

    def test_bad_values_are_422(self, client, satellites):
        sat = self.first(client)
        assert client.put(f"/api/v1/satellites/{sat['id']}/profile", json={"bandwidth_mhz": -1}).status_code == 422
        assert client.put(f"/api/v1/satellites/{sat['id']}/profile", json={"transponder_type": "KLYSTRON"}).status_code == 422

    def test_delete(self, client, satellites):
        sat = self.first(client)
        client.put(f"/api/v1/satellites/{sat['id']}/profile", json=self.PROFILE)
        assert client.delete(f"/api/v1/satellites/{sat['id']}/profile").status_code == 204
        assert self.first(client)["profile"] is None
        assert client.delete(f"/api/v1/satellites/{sat['id']}/profile").status_code == 404

    def test_updating_the_catalogue_keeps_ids_and_profiles(self, client, satellites, db_session):
        sat = self.first(client)
        client.put(f"/api/v1/satellites/{sat['id']}/profile", json=self.PROFILE)
        SqlAlchemySatelliteCatalog(db_session).replace_all(
            [self_sat(1, "Alpha 1 (renamed)", -10.2), self_sat(9, "NEW", 100.0)]
        )
        body = {s["norad_id"]: s for s in client.get("/api/v1/satellites").json()}
        assert body[1]["id"] == sat["id"] and body[1]["name"] == "Alpha 1 (renamed)" and body[1]["longitude_deg"] == -10.2
        assert body[1]["profile"]["eirp_saturation_dbw"] == 51.0
        assert 9 in body and 3 in body  # прежние спутники не пропадают при обновлении каталога


def self_sat(norad, name, lon):
    return sat(norad, name, lon)


class TestNeighbourCandidates:
    @pytest.fixture
    def crowded(self, db_session):
        SqlAlchemySatelliteCatalog(db_session).replace_all(
            [
                sat(10, "WANTED", 51.5),
                sat(11, "SAME SLOT", 51.52),
                sat(12, "EAST 1", 52.5),
                sat(13, "WEST 2", 49.5),
                sat(14, "EAST 3.5", 55.0),
                sat(15, "FAR", 70.0),
                sat(16, "DRIFTING", 52.0, drift=0.4),
                sat(17, "INCLINED", 53.0, inc=6.0),
            ]
        )

    def get(self, client, **params):
        response = client.get("/api/v1/satellites/neighbours", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    def test_the_nearest_come_first_with_the_side_and_the_distance(self, client, crowded):
        found = self.get(client, longitude_deg=51.5)
        assert [n["name"] for n in found] == ["EAST 1", "WEST 2", "EAST 3.5"]
        assert [(n["separation_deg"], n["east"]) for n in found] == [(1.0, True), (2.0, False), (3.5, True)]

    def test_the_satellite_itself_and_its_slot_are_not_a_neighbour(self, client, crowded):
        names = [n["name"] for n in self.get(client, longitude_deg=51.5)]
        assert "WANTED" not in names and "SAME SLOT" not in names

    def test_drifting_and_inclined_ones_are_not_neighbours(self, client, crowded):
        names = [n["name"] for n in self.get(client, longitude_deg=51.5, window_deg=10)]
        assert "DRIFTING" not in names and "INCLINED" not in names

    def test_the_window_limits_the_search(self, client, crowded):
        assert [n["name"] for n in self.get(client, longitude_deg=51.5, window_deg=1.5)] == ["EAST 1"]
        assert "FAR" in [n["name"] for n in self.get(client, longitude_deg=51.5, window_deg=20)]

    def test_the_orbit_is_a_circle(self, client, db_session):
        SqlAlchemySatelliteCatalog(db_session).replace_all([sat(20, "ACROSS EAST", -179.0), sat(21, "ACROSS WEST", 178.0)])
        found = self.get(client, longitude_deg=179.5)
        assert [(n["name"], n["separation_deg"], n["east"]) for n in found] == [
            ("ACROSS EAST", 1.5, True),
            ("ACROSS WEST", 1.5, False),
        ]

    def test_the_limit_applies(self, client, crowded):
        assert len(self.get(client, longitude_deg=51.5, window_deg=30, limit=2)) == 2

    def test_a_bad_longitude_is_422(self, client):
        assert client.get("/api/v1/satellites/neighbours", params={"longitude_deg": 200}).status_code == 422
        assert client.get("/api/v1/satellites/neighbours").status_code == 422


@pytest.fixture
def world(db_session):
    """Synthetic cities with the spellings the search has to see through."""
    SqlAlchemyPlaceCatalog(db_session).replace_all(
        [Country("RU", "Россия", "Russia", "EU"), Country("US", "США", "United States", "NA"), Country("BD", "Бангладеш", "Bangladesh", "AS")],
        [
            Place(1, "RU", "Альметьевск", "Al’met’yevsk", 54.90, 52.30, None, 150_000),
            Place(2, "RU", "Санкт-Петербург", "Saint Petersburg", 59.93, 30.31, None, 5_000_000),
            Place(3, "US", "Сент-Питерсберг", "Saint Petersburg", 27.77, -82.64, None, 260_000),
            Place(4, "RU", "Москва", "Moscow", 55.75, 37.62, 151.0, 10_000_000),
            Place(5, "RU", "Новомосковск", "Novomoskovsk", 54.01, 38.29, None, 120_000),
            Place(6, "US", "Москоу", "Moscow", 46.73, -117.00, None, 25_000),
            Place(7, "RU", "Королёв", "Korolëv", 55.92, 37.82, None, 220_000),
            Place(8, "BD", "Кокс-Базар", "Cox’s Bāzār", 21.45, 91.97, None, 250_000),
            Place(9, "RU", "Московский", "Moskovskiy", 55.60, 37.35, None, 30_000),
        ],
    )


class TestPlaceSearch:
    @staticmethod
    def names(client, q, **params):
        return [(p["name_en"], p["country_iso"]) for p in client.get("/api/v1/places/search", params={"q": q, **params}).json()]

    @pytest.mark.parametrize("typed", ["almetyevsk", "Almet'yevsk", "ALMETYEVSK", "альметьевск", "almet"])
    def test_apostrophes_case_and_language_do_not_matter(self, client, world, typed):
        assert self.names(client, typed)[0] == ("Al’met’yevsk", "RU")

    @pytest.mark.parametrize("typed", ["saintpetersburg", "saint-petersburg", "Saint Petersburg", "санкт петербург", "петербург"])
    def test_spaces_and_hyphens_do_not_matter_and_the_larger_city_comes_first(self, client, world, typed):
        found = self.names(client, typed)
        assert found[0] == ("Saint Petersburg", "RU")
        if typed.isascii():
            assert ("Saint Petersburg", "US") in found

    def test_e_with_diaeresis_and_diacritics(self, client, world):
        assert self.names(client, "королев")[0] == ("Korolëv", "RU")
        assert self.names(client, "korolev")[0] == ("Korolëv", "RU")
        assert self.names(client, "coxs bazar")[0] == ("Cox’s Bāzār", "BD")

    def test_the_exact_name_then_the_names_that_start_with_it_then_the_rest(self, client, world):
        # «mosk»: Moscow не подходит; Moskovskiy начинается с запроса, Novomoskovsk — только содержит, хоть и крупнее
        assert self.names(client, "mosk") == [("Moskovskiy", "RU"), ("Novomoskovsk", "RU")]
        # «moscow»: точное совпадение в обеих странах, крупный город первым
        assert self.names(client, "moscow") == [("Moscow", "RU"), ("Moscow", "US")]

    def test_a_word_of_the_name_ranks_above_a_mere_substring(self, client, world):
        assert self.names(client, "petersburg")[:2] == [("Saint Petersburg", "RU"), ("Saint Petersburg", "US")]

    def test_the_country_filter_and_the_limit(self, client, world):
        assert self.names(client, "moscow", country="us") == [("Moscow", "US")]
        assert len(self.names(client, "o", limit=2)) == 2

    @pytest.mark.parametrize("typed", ["moscow, us", "Moscow, United States", "moscow,united", "moscow, сша", "Moscow, United States "])
    def test_a_country_after_a_comma_narrows_the_search(self, client, world, typed):
        assert self.names(client, typed) == [("Moscow", "US")]

    def test_the_label_of_a_picked_city_finds_it_again(self, client, world):
        assert self.names(client, "Saint Petersburg, Russia") == [("Saint Petersburg", "RU")]
        assert self.names(client, "Cox’s Bāzār, Bangladesh") == [("Cox’s Bāzār", "BD")]

    def test_a_comma_without_a_country_yet_and_an_unknown_country(self, client, world):
        assert self.names(client, "moscow,") == [("Moscow", "RU"), ("Moscow", "US")]
        assert self.names(client, "moscow, atlantis") == []

    def test_a_comma_that_is_part_of_the_name(self, client, db_session):
        SqlAlchemyPlaceCatalog(db_session).replace_all(
            [Country("US", "США", "United States", "NA")],
            [Place(1, "US", "Вашингтон", "Washington, D.C.", 38.9, -77.0, None, 700_000)],
        )
        # «D.C.» — не страна: ищется весь текст, запятая в названии не мешает
        assert self.names(client, "washington, d.c.") == [("Washington, D.C.", "US")]
        assert self.names(client, "washington, us") == [("Washington, D.C.", "US")]

    def test_the_answer_carries_the_country_and_the_coordinates(self, client, world):
        first = client.get("/api/v1/places/search", params={"q": "moscow"}).json()[0]
        assert (first["country_name_en"], first["latitude_deg"], first["longitude_deg"], first["elevation_m"]) == ("Russia", 55.75, 37.62, 151.0)

    def test_nothing_to_search_gives_nothing_and_a_bad_country_is_rejected(self, client, world):
        assert self.names(client, " -’ ") == []
        assert client.get("/api/v1/places/search", params={"q": "moscow", "country": "RUS"}).status_code == 422
