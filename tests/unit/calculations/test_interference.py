import math

import pytest

from app.calculations.interference import in_band_c_over_i_db, spectral_overlap_fraction

CARRIER = 36e6


class TestSpectralOverlap:
    def test_identical_bands(self):
        assert spectral_overlap_fraction(CARRIER, CARRIER) == pytest.approx(1.0)

    def test_narrow_interferer_inside_the_carrier(self):
        assert spectral_overlap_fraction(CARRIER, 5e6, 3e6) == pytest.approx(1.0)

    def test_wider_interferer_is_diluted(self):
        # 72 МГц помеха поверх 36 МГц несущей: в полосу попадает половина мощности
        assert spectral_overlap_fraction(CARRIER, 72e6) == pytest.approx(0.5)

    def test_partial_overlap_by_offset(self):
        # помеха 36 МГц, смещена на 18 МГц: перекрытие 18 МГц → 50 %
        assert spectral_overlap_fraction(CARRIER, 36e6, 18e6) == pytest.approx(0.5)
        assert spectral_overlap_fraction(CARRIER, 36e6, -18e6) == pytest.approx(0.5)

    def test_adjacent_bands_do_not_overlap(self):
        assert spectral_overlap_fraction(CARRIER, 36e6, 36e6) == 0.0

    def test_far_away_interferer(self):
        assert spectral_overlap_fraction(CARRIER, 10e6, 100e6) == 0.0

    def test_narrow_interferer_at_the_carrier_edge(self):
        # полоса помехи 10 МГц, центр на краю несущей (18 МГц): внутри лишь половина
        assert spectral_overlap_fraction(CARRIER, 10e6, 18e6) == pytest.approx(0.5)

    @pytest.mark.parametrize("carrier, interferer", [(0.0, 1e6), (1e6, 0.0), (-1.0, 1e6)])
    def test_invalid_bandwidths(self, carrier, interferer):
        with pytest.raises(ValueError):
            spectral_overlap_fraction(carrier, interferer)

    def test_non_finite_offset(self):
        with pytest.raises(ValueError):
            spectral_overlap_fraction(CARRIER, CARRIER, float("nan"))


class TestInBandCOverI:
    def test_full_overlap_keeps_value(self):
        assert in_band_c_over_i_db(20.0, 1.0) == pytest.approx(20.0)

    def test_half_overlap_improves_by_3db(self):
        assert in_band_c_over_i_db(20.0, 0.5) == pytest.approx(20.0 + 10 * math.log10(2))

    def test_tenth_overlap_improves_by_10db(self):
        assert in_band_c_over_i_db(20.0, 0.1) == pytest.approx(30.0)

    def test_no_overlap_means_no_interference(self):
        assert in_band_c_over_i_db(20.0, 0.0) is None

    @pytest.mark.parametrize("fraction", [-0.1, 1.1])
    def test_invalid_fraction(self, fraction):
        with pytest.raises(ValueError):
            in_band_c_over_i_db(20.0, fraction)
