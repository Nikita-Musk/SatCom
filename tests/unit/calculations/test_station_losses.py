import pytest

from app.calculations.station_losses import (
    typical_lnb,
    MAX_POINTING_ERROR_DEG,
    band_of,
    beamwidth_3db_deg,
    mispointing_loss_db,
    typical_coupling_loss_db,
    typical_mispointing_loss_db,
    typical_pointing_error_deg,
)


class TestBands:
    @pytest.mark.parametrize(
        ("ghz", "band"), [(3.7, "C"), (6.2, "C"), (7.5, "X"), (11.5, "Ku"), (14.25, "Ku"), (20.0, "Ka"), (30.0, "Ka"), (9.0, None), (60.0, None)]
    )
    def test_band_of(self, ghz, band):
        assert band_of(ghz) == band


class TestCouplingLoss:
    def test_depends_on_band_and_direction(self):
        assert typical_coupling_loss_db(14.2, "transmit") == 0.2
        assert typical_coupling_loss_db(11.5, "receive") == 0.4
        assert typical_coupling_loss_db(6.1, "transmit") == 0.3
        assert typical_coupling_loss_db(3.9, "receive") == 0.5
        assert typical_coupling_loss_db(27.0, "transmit") == typical_coupling_loss_db(19.0, "receive") == 0.65

    def test_unknown_band_falls_back(self):
        assert typical_coupling_loss_db(9.0, "receive") == 0.3


class TestMispointing:
    def test_beamwidth_is_70_lambda_over_d(self):
        # 3.7 м на 4 ГГц: λ = 0.07495 м → 1.418°
        assert beamwidth_3db_deg(3.7, 4.0) == pytest.approx(70 * 0.0749481 / 3.7, rel=1e-5)
        assert beamwidth_3db_deg(1.2, 12.0) == pytest.approx(1.458, abs=0.001)

    def test_loss_formula(self):
        assert mispointing_loss_db(2.4, 11.5, beamwidth_3db_deg(2.4, 11.5) * 0.2) == pytest.approx(0.48)
        assert mispointing_loss_db(2.4, 11.5, 0.0) == 0.0
        # вдвое большая ошибка — вчетверо большая потеря
        assert mispointing_loss_db(3.0, 12.0, 0.2) == pytest.approx(4 * mispointing_loss_db(3.0, 12.0, 0.1))

    def test_the_published_rule_of_thumb(self):
        # ошибка в 1/10 ширины луча — около 0.12 дБ
        assert mispointing_loss_db(1.8, 12.0, 0.1 * beamwidth_3db_deg(1.8, 12.0)) == pytest.approx(0.12)

    def test_a_large_antenna_is_peaked_to_a_fifth_of_the_beam(self):
        for diameter, ghz in ((3.7, 4.0), (7.0, 14.0), (13.0, 11.0)):
            assert typical_mispointing_loss_db(diameter, ghz) == pytest.approx(0.48)
            assert typical_pointing_error_deg(diameter, ghz) < MAX_POINTING_ERROR_DEG

    def test_a_small_antenna_is_limited_by_the_operators_absolute_error(self):
        # 0.6 м на 14 ГГц: луч 2.5°, 20 % = 0.5° > 0.4° → ошибка 0.4°
        assert typical_pointing_error_deg(0.6, 14.0) == MAX_POINTING_ERROR_DEG
        assert typical_mispointing_loss_db(0.6, 14.0) < 0.48

    def test_the_same_dish_loses_more_on_the_higher_frequency_for_a_fixed_error(self):
        assert mispointing_loss_db(1.8, 14.0, 0.2) > mispointing_loss_db(1.8, 11.0, 0.2)

    def test_bad_input(self):
        with pytest.raises(ValueError):
            mispointing_loss_db(1.0, 12.0, -0.1)
        with pytest.raises(ValueError):
            beamwidth_3db_deg(0.0, 12.0)


class TestLnb:
    def test_by_band(self):
        assert typical_lnb(3.9) == ("temperature", 25.0)
        assert typical_lnb(11.5) == ("noise_figure", 0.8)
        assert typical_lnb(19.0) == ("noise_figure", 1.0)
        assert typical_lnb(7.5) == ("noise_figure", 1.0)
