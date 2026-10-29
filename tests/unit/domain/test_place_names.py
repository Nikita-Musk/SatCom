"""How the city search compares names: case, diacritics, apostrophes, spaces and hyphens do not matter."""
import pytest

from app.domain.catalog import Country, Place, country_matches, name_words, normalize_name, search_key, split_city_country


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("almetyevsk", "Al’met’yevsk"),
        ("Almet'yevsk", "Al’met’yevsk"),
        ("saintpetersburg", "Saint Petersburg"),
        ("saint-petersburg", "Saint Petersburg"),
        ("SAINT PETERSBURG", "Saint-Petersburg"),
        ("coxs bazar", "Cox’s Bāzār"),
        ("королев", "Королёв"),
        ("санкт петербург", "Санкт-Петербург"),
    ],
)
def test_the_same_name_however_it_is_typed(typed, stored):
    assert normalize_name(typed) == normalize_name(stored)


def test_an_apostrophe_joins_the_letters_and_does_not_split_the_word():
    assert name_words("Al’met’yevsk") == ["almetyevsk"]
    assert name_words("Saint-Petersburg") == ["saint", "petersburg"]
    assert name_words("Cox’s Bāzār") == ["coxs", "bazar"]


def test_the_key_holds_both_names():
    place = Place(1, "RU", "Альметьевск", "Al’met’yevsk", 54.9, 52.3, None, 150_000)
    assert search_key(place) == "almetyevsk альметьевск"


def test_a_country_after_the_last_comma():
    assert split_city_country("Moscow, US") == ("Moscow", " US")
    assert split_city_country("Moscow") == ("Moscow", None)
    assert split_city_country(", US") == (", US", None)  # без города запятая — просто часть запроса


def test_the_country_by_its_code_or_the_beginning_of_a_name():
    russia = Country("RU", "Россия", "Russia", "EU")
    assert all(country_matches(russia, typed) for typed in ("ru", "RU", "rus", "Russia", "росс", " Россия "))
    assert not any(country_matches(russia, typed) for typed in ("", "us", "ssia"))
