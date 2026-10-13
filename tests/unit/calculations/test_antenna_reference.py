import statistics

import pytest

from app.calculations.antenna_reference import REFERENCE_ANTENNAS, clear_sky_noise_k, implied_spillover_k
from app.calculations.station_losses import SPILLOVER_NOISE_K, typical_spillover_noise_k


class TestEfficiency:
    def test_every_published_gain_gives_an_efficiency_near_065(self):
        for antenna in REFERENCE_ANTENNAS:
            for direction in ("receive", "transmit"):
                assert 0.58 <= antenna.efficiency(direction) <= 0.72, (antenna.model, direction)

    def test_the_mean_supports_the_auto_value_065(self):
        values = [a.efficiency(d) for a in REFERENCE_ANTENNAS for d in ("receive", "transmit")]
        assert statistics.mean(values) == pytest.approx(0.65, abs=0.02)

    def test_a_known_datasheet_point(self):
        # Series 1132, 1.2 м, Rx 41.00 дБи на середине 10.70–11.70 ГГц: идеальное усиление 20·log(π·D·f/c) = 42.97 дБ
        antenna = REFERENCE_ANTENNAS[0]
        assert antenna.efficiency("receive") == pytest.approx(10 ** ((41.0 - 42.97) / 10), abs=0.005)


class TestTable:
    def test_three_entries_are_read_in_the_datasheet(self):
        assert sum(a.verified for a in REFERENCE_ANTENNAS) == 3  # 1.2 м Ku, 1.8 м C, 1.8 м Ku
        assert {a.band for a in REFERENCE_ANTENNAS} == {"C", "Ku"}

    def test_noise_decreases_with_elevation(self):
        for antenna in REFERENCE_ANTENNAS:
            temps = [t for _, t in antenna.noise_k_by_elevation]
            assert temps == sorted(temps, reverse=True), antenna.model


class TestSpillover:
    def test_clear_sky_noise_is_largest_at_low_elevation(self):
        assert clear_sky_noise_k("Ku", 10) > clear_sky_noise_k("Ku", 40) > 2.725
        assert clear_sky_noise_k("C", 20) < clear_sky_noise_k("Ku", 20)

    def test_the_typical_values_follow_the_table(self):
        for band, constant in SPILLOVER_NOISE_K.items():
            implied = [x for a in REFERENCE_ANTENNAS if a.band == band for x in implied_spillover_k(a)]
            assert min(implied) - 1 <= constant <= max(implied) + 1, band  # внутри разброса паспортов
        ku = [x for a in REFERENCE_ANTENNAS if a.band == "Ku" for x in implied_spillover_k(a)]
        c = [x for a in REFERENCE_ANTENNAS if a.band == "C" for x in implied_spillover_k(a)]
        assert statistics.median(ku) == pytest.approx(SPILLOVER_NOISE_K["Ku"], abs=1.0)
        assert statistics.mean(c) == pytest.approx(SPILLOVER_NOISE_K["C"], abs=1.0)

    def test_lookup_by_frequency(self):
        assert typical_spillover_noise_k(3.9) == 38.0
        assert typical_spillover_noise_k(11.5) == 21.0
        assert typical_spillover_noise_k(30.0) == 30.0  # Ka и прочее — прежнее типовое значение
