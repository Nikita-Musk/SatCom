import math

import pytest

from app.calculations.antenna_patterns import (
    s465_gain_dbi,
    s465_phi_min_deg,
    s580_gain_dbi,
    s580_phi_min_deg,
    s731_cross_polar_gain_dbi,
)

# 3.7 m на 14 ГГц: D/λ = 3.7 / (c/14e9) = 172.8, Gmax ≈ 52.8 дБи
D_LAMBDA = 172.8
G_MAX = 52.8


class TestPhiMin:
    def test_large_antenna(self):
        assert s465_phi_min_deg(172.8) == 1.0
        assert s580_phi_min_deg(172.8) == 1.0

    def test_phi_min_grows_for_mid_size_antenna(self):
        assert s465_phi_min_deg(80) == pytest.approx(1.25)  # 100 λ/D

    def test_small_antenna_uses_second_formula(self):
        # 114·(D/λ)^−1.09: D/λ = 30 → 2.8°
        assert s465_phi_min_deg(30) == pytest.approx(114 * 30**-1.09)
        assert s465_phi_min_deg(30) == pytest.approx(2.80, abs=0.01)

    def test_small_antenna_phi_min_at_least_2_degrees(self):
        assert s465_phi_min_deg(48) >= 2.0


class TestS465:
    @pytest.mark.parametrize(
        "phi, expected",
        [
            (2.0, 32 - 25 * math.log10(2.0)),   # 24.47
            (5.0, 32 - 25 * math.log10(5.0)),   # 14.53
            (10.0, 7.0),
            (30.0, 32 - 25 * math.log10(30.0)),  # −4.93
            (47.9, 32 - 25 * math.log10(47.9)),
        ],
    )
    def test_envelope(self, phi, expected):
        assert s465_gain_dbi(phi, D_LAMBDA, G_MAX) == pytest.approx(expected)

    @pytest.mark.parametrize("phi", [48.0, 90.0, 180.0])
    def test_far_sidelobes_floor(self, phi):
        assert s465_gain_dbi(phi, D_LAMBDA, G_MAX) == -10.0

    def test_symmetric(self):
        assert s465_gain_dbi(-3.0, D_LAMBDA, G_MAX) == s465_gain_dbi(3.0, D_LAMBDA, G_MAX)

    def test_on_axis_is_peak_gain(self):
        assert s465_gain_dbi(0.0, D_LAMBDA, G_MAX) == G_MAX

    def test_main_lobe_quadratic(self):
        # Gmax − 2.5e-3·(172.8·0.1)² = 52.8 − 0.7465
        assert s465_gain_dbi(0.1, D_LAMBDA, G_MAX) == pytest.approx(52.0535, abs=0.001)

    def test_main_lobe_does_not_drop_below_envelope_at_phi_min(self):
        assert s465_gain_dbi(0.99, D_LAMBDA, G_MAX) >= s465_gain_dbi(1.0, D_LAMBDA, G_MAX) - 1e-9

    def test_continuous_at_phi_min(self):
        assert s465_gain_dbi(0.999999, D_LAMBDA, G_MAX) == pytest.approx(s465_gain_dbi(1.0, D_LAMBDA, G_MAX), abs=1e-3)

    def test_never_exceeds_peak_gain(self):
        tiny = s465_gain_dbi(2.5, 10.0, 25.0)  # маленькая антенна: огибающая выше пика
        assert tiny <= 25.0

    def test_invalid_angle(self):
        with pytest.raises(ValueError):
            s465_gain_dbi(181.0, D_LAMBDA, G_MAX)


class TestS580:
    @pytest.mark.parametrize(
        "phi, expected",
        [
            (1.0, 29.0),
            (2.0, 29 - 25 * math.log10(2.0)),    # 21.47
            (3.0, 29 - 25 * math.log10(3.0)),    # 17.07
            (10.0, 4.0),
            (20.0, 29 - 25 * math.log10(20.0)),  # −3.52
        ],
    )
    def test_design_objective(self, phi, expected):
        assert s580_gain_dbi(phi, D_LAMBDA, G_MAX) == pytest.approx(expected)

    def test_flat_part_between_20_and_26_3_degrees(self):
        assert s580_gain_dbi(22.0, D_LAMBDA, G_MAX) == -3.5
        assert s580_gain_dbi(26.0, D_LAMBDA, G_MAX) == -3.5

    def test_falls_back_to_s465_beyond_26_3(self):
        assert s580_gain_dbi(40.0, D_LAMBDA, G_MAX) == pytest.approx(32 - 25 * math.log10(40.0))
        assert s580_gain_dbi(100.0, D_LAMBDA, G_MAX) == -10.0

    def test_better_than_s465_in_the_near_sidelobes(self):
        # S.580 — цель проектирования, она на 3 дБ строже огибающей S.465
        assert s580_gain_dbi(3.0, D_LAMBDA, G_MAX) == pytest.approx(s465_gain_dbi(3.0, D_LAMBDA, G_MAX) - 3.0)

    def test_small_antenna_uses_s465(self):
        assert s580_gain_dbi(5.0, 30.0, 40.0) == s465_gain_dbi(5.0, 30.0, 40.0)


class TestS731CrossPolar:
    @pytest.mark.parametrize(
        "phi, expected",
        [
            (2.0, 23 - 20 * math.log10(2.0)),         # 16.98
            (7.0, 23 - 20 * math.log10(7.0)),         # 6.10
            (10.0, 20.2 - 16.7 * math.log10(10.0)),   # 3.5
            (26.3, 20.2 - 16.7 * math.log10(26.3)),
            (40.0, 32 - 25 * math.log10(40.0)),
            (60.0, -10.0),
        ],
    )
    def test_envelope(self, phi, expected):
        assert s731_cross_polar_gain_dbi(phi, D_LAMBDA, G_MAX) == pytest.approx(expected)

    def test_cross_polar_below_co_polar(self):
        # разница убывает с углом (≈4.5 дБ на 2°, ≈1.3 дБ на 8°); на 15° огибающая S.731
        # уже выше цели S.580 — это свойство самих рекомендаций
        for phi in (2.0, 3.0, 5.0, 8.0):
            assert s731_cross_polar_gain_dbi(phi, D_LAMBDA, G_MAX) < s580_gain_dbi(phi, D_LAMBDA, G_MAX)

    def test_segments_are_continuous(self):
        # в самой рекомендации стык на 7° имеет разрыв 0.011 дБ из-за округления коэффициентов
        assert s731_cross_polar_gain_dbi(7.0, D_LAMBDA, G_MAX) == pytest.approx(
            s731_cross_polar_gain_dbi(7.0001, D_LAMBDA, G_MAX), abs=0.02
        )
        assert s731_cross_polar_gain_dbi(26.3, D_LAMBDA, G_MAX) == pytest.approx(
            s731_cross_polar_gain_dbi(26.3001, D_LAMBDA, G_MAX), abs=0.02
        )

    def test_inside_phi_r_uses_value_at_phi_r(self):
        assert s731_cross_polar_gain_dbi(0.2, D_LAMBDA, G_MAX) == pytest.approx(23.0)
