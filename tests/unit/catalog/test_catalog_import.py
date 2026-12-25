from datetime import datetime

import pytest

from app.calculations.orbit import drift_deg_per_day, geostationary_longitude_deg, greenwich_sidereal_angle_deg
from app.infrastructure.catalog_import import (
    countries_from_geonames,
    extract_language_names,
    places_from_geonames,
    russian_names,
    satellites_from_celestrak,
)


class TestSiderealAngle:
    def test_j2000_noon(self):
        # Meeus, «Astronomical Algorithms»: GMST на 2000-01-01 12:00 UT = 280.46061837°
        assert greenwich_sidereal_angle_deg(datetime(2000, 1, 1, 12)) == pytest.approx(280.46061837, abs=1e-6)

    def test_example_from_meeus(self):
        # Пример 12.a: 1987-04-10 00:00 UT → 13h10m46.3668s = 197.693195°
        assert greenwich_sidereal_angle_deg(datetime(1987, 4, 10)) == pytest.approx(197.693195, abs=1e-4)


class TestLongitude:
    def test_a_satellite_above_the_greenwich_meridian(self):
        epoch = datetime(2026, 1, 1, 0)
        sidereal = greenwich_sidereal_angle_deg(epoch)
        # Круговая экваториальная орбита: RA = RAAN + ω + M; ставим RA равным звёздному времени → долгота 0
        assert geostationary_longitude_deg(epoch, sidereal, 0.0, 0.0, 0.0, 0.0) == pytest.approx(0.0, abs=1e-9)
        assert geostationary_longitude_deg(epoch, sidereal + 51.5, 0.0, 0.0, 0.0, 0.0) == pytest.approx(51.5, abs=1e-9)

    def test_west_is_negative_and_wraps(self):
        epoch = datetime(2026, 1, 1, 0)
        sidereal = greenwich_sidereal_angle_deg(epoch)
        assert geostationary_longitude_deg(epoch, sidereal - 60, 0.0, 0.0, 0.0, 0.0) == pytest.approx(-60.0, abs=1e-9)
        assert geostationary_longitude_deg(epoch, sidereal + 190, 0.0, 0.0, 0.0, 0.0) == pytest.approx(-170.0, abs=1e-9)

    def test_inclination_does_not_move_the_node(self):
        epoch = datetime(2026, 1, 1, 0)
        sidereal = greenwich_sidereal_angle_deg(epoch)
        assert geostationary_longitude_deg(epoch, sidereal + 10, 0.0, 0.0, 5.0, 0.0) == pytest.approx(10.0, abs=1e-9)

    def test_drift_is_zero_at_the_sidereal_rate(self):
        assert drift_deg_per_day(1.00273790935) == pytest.approx(0.0, abs=1e-12)
        assert drift_deg_per_day(1.0037) > 0 > drift_deg_per_day(1.0017)


def record(**over):
    base = {
        "OBJECT_NAME": "TEST-SAT 1",
        "EPOCH": "2026-10-03T05:31:22.469088",
        "MEAN_MOTION": 1.0027379,
        "ECCENTRICITY": 0.0002,
        "INCLINATION": 0.02,
        "RA_OF_ASC_NODE": 100.0,
        "ARG_OF_PERICENTER": 120.0,
        "MEAN_ANOMALY": 30.0,
        "NORAD_CAT_ID": 99001,
    }
    return base | over


class TestSatellitesFromCelestrak:
    def test_a_geostationary_record_is_converted(self):
        [sat] = satellites_from_celestrak([record()])
        assert sat.name == "TEST-SAT 1" and sat.norad_id == 99001
        assert -180 <= sat.longitude_deg <= 180
        assert sat.is_station_kept

    def test_other_orbits_and_broken_records_are_skipped(self):
        leo = record(NORAD_CAT_ID=2, MEAN_MOTION=15.5)
        steep = record(NORAD_CAT_ID=3, INCLINATION=40.0)
        broken = {"OBJECT_NAME": "x"}
        assert satellites_from_celestrak([leo, steep, broken]) == []

    def test_a_drifting_object_is_kept_but_not_station_kept(self):
        [sat] = satellites_from_celestrak([record(MEAN_MOTION=1.0047)])
        assert not sat.is_station_kept
        [inclined] = satellites_from_celestrak([record(INCLINATION=9.0)])
        assert not inclined.is_station_kept

    def test_sorted_by_longitude_and_deduplicated_by_norad_id(self):
        a = record(NORAD_CAT_ID=1, RA_OF_ASC_NODE=100.0)
        b = record(NORAD_CAT_ID=2, RA_OF_ASC_NODE=200.0)
        sats = satellites_from_celestrak([b, a, a])
        assert [s.norad_id for s in sats] in ([1, 2], [2, 1]) and len(sats) == 2
        assert sats[0].longitude_deg <= sats[1].longitude_deg


COUNTRY_INFO = [
    "# comment",
    "RU\tRUS\t643\tRS\tRussia\tMoscow\t17100000\t146000000\tEU\t.ru\tRUB\tRuble\t7\t\t\tru\t2017370\t",
    "KE\tKEN\t404\tKE\tKenya\tNairobi\t580367\t53000000\tAF\t.ke\tKES\tShilling\t254\t\t\ten\t192950\t",
    "US\tUSA\t840\tUS\tUnited States\tWashington\t9629091\t327000000\tNA\t.us\tUSD\tDollar\t1\t\t\ten\t6252001\t",
]


def city(geoname_id, name, country, lat, lon, population, elevation="", dem=""):
    cols = [str(geoname_id), name, name, "", str(lat), str(lon), "P", "PPL", country, "", "", "", "", "", str(population), elevation, dem, "UTC", "2020-01-01"]
    return "\t".join(cols)


class TestRussianNames:
    def rows(self):
        return [
            ["1", "2017370", "ru", "Россия", "1", "", "", ""],
            ["2", "2017370", "ru", "РФ", "", "", "", ""],
            ["3", "524901", "ru", "Москва", "", "", "", ""],
            ["4", "524901", "ru", "Первопрестольная", "", "", "1", ""],
            ["5", "524901", "ru", "Москва (ист.)", "", "", "", "1"],
            ["6", "524901", "en", "Moscow", "1", "", "", ""],
        ]

    def test_the_preferred_name_wins_over_the_first(self):
        assert russian_names(self.rows())[2017370] == "Россия"

    def test_colloquial_historic_and_other_languages_are_ignored(self):
        names = russian_names(self.rows())
        assert names[524901] == "Москва"

    def test_short_rows_do_not_fail(self):
        assert russian_names([["1"], []]) == {}


class TestPlaces:
    def test_only_eurasia_and_africa_countries(self):
        countries = countries_from_geonames(COUNTRY_INFO, {2017370: "Россия"})
        assert {c.iso for c in countries} == {"RU", "KE"}
        assert next(c for c in countries if c.iso == "RU").name == "Россия"
        assert next(c for c in countries if c.iso == "KE").name == "Kenya"  # перевода нет — английское

    def test_cities_of_the_wanted_countries_with_coordinates_and_elevation(self):
        lines = [
            city(524901, "Moscow", "RU", 55.75222, 37.61556, 10381222, dem="151"),
            city(184745, "Nairobi", "KE", -1.28333, 36.81667, 2750547, elevation="1661"),
            city(5128581, "New York", "US", 40.71427, -74.00597, 8175133),
        ]
        places = places_from_geonames(lines, {"RU", "KE"}, {524901: "Москва"})
        assert [p.name for p in places] == ["Москва", "Nairobi"]
        moscow, nairobi = places
        assert (moscow.latitude_deg, moscow.longitude_deg) == (55.75222, 37.61556)
        assert moscow.elevation_m == 151 and nairobi.elevation_m == 1661
        assert moscow.name_en == "Moscow" and nairobi.population == 2750547

    def test_broken_lines_are_skipped(self):
        assert places_from_geonames(["garbage", city("x", "A", "RU", 1, 2, 3)], {"RU"}, {}) == []


class TestLanguageRows:
    def test_only_rows_of_the_language_are_kept(self):
        lines = ["1\t10\tru\tМосква\t1\n", "2\t10\ten\tMoscow\t1\n", "3\t11\t\tlink\n", "4\t11\truu\tx\n", "short\n"]
        assert extract_language_names(lines, "ru") == ["1\t10\tru\tМосква\t1\n"]
