import pytest
from app.calculations.transmitter import (
    get_recommended_ibo,
    calculate_ibo_from_obo,
    calculate_obo_from_ibo,
    calculate_buc_power,
    calculate_tx_feed_losses,
    BucResult,
    TxFeedResult,
)


class TestGetRecommendedIbo:
    def test_qpsk_low_fec_returns_zero(self):
        # QPSK нечувствителен к нелинейности
        assert get_recommended_ibo("QPSK", "1/2") == 0.0

    def test_qpsk_high_fec_returns_small_ibo(self):
        assert get_recommended_ibo("QPSK", "9/10") == 2.0

    def test_16apsk_returns_significant_ibo(self):
        assert get_recommended_ibo("16APSK", "3/4") == 6.0

    def test_32apsk_returns_max_ibo(self):
        # 32APSK требует максимального back-off
        assert get_recommended_ibo("32APSK", "9/10") == 9.5

    def test_higher_modulation_needs_more_ibo(self):
        ibo_qpsk = get_recommended_ibo("QPSK", "3/4")
        ibo_8psk = get_recommended_ibo("8PSK", "3/4")
        ibo_16apsk = get_recommended_ibo("16APSK", "3/4")
        ibo_32apsk = get_recommended_ibo("32APSK", "3/4")
        assert ibo_qpsk < ibo_8psk < ibo_16apsk < ibo_32apsk

    def test_rejects_unknown_modcod(self):
        with pytest.raises(ValueError, match="Unknown ModCod"):
            get_recommended_ibo("64APSK", "3/4")

    def test_rejects_unknown_fec(self):
        with pytest.raises(ValueError, match="Unknown ModCod"):
            get_recommended_ibo("QPSK", "9/11")


class TestCalculateOboFromIbo:
    """The characteristic is SatMaster Pro's (series of reports 2026-10-14/15): type, and one / two / three or more carriers."""

    def test_zero_ibo_gives_zero_obo(self):
        # При насыщении входа одна несущая даёт насыщенную мощность: IBO = 0 → OBO = 0
        for kind in ("TWTA", "LTWTA", "SSPA"):
            assert calculate_obo_from_ibo(0.0, kind, carriers=1) == 0.0

    def test_with_several_carriers_the_saturated_amplifier_gives_one_decibel_less(self):
        # отчёты 37, 57, 58: OBO 1 дБ при AUTO-IBO даёт IBO 0.00 у всех трёх типов — несколько несущих на входе насыщения дают на 1 дБ меньше мощности
        for kind in ("TWTA", "LTWTA", "SSPA"):
            assert calculate_obo_from_ibo(0.0, kind) == 1.0
            assert calculate_ibo_from_obo(1.0, kind) == 0.0
            assert calculate_ibo_from_obo(0.5, kind) == 0.0

    @pytest.mark.parametrize(
        "kind, carriers, points",
        [
            ("LTWTA", 4, [(1.0, 0.0), (3.0, 4.48), (5.0, 7.61)]),
            ("LTWTA", 1, [(1.0, 3.63), (3.0, 6.19), (5.0, 8.18)]),
            ("LTWTA", 2, [(3.0, 5.66)]),
            ("TWTA", 2, [(3.0, 7.39)]),
            ("TWTA", 4, [(1.0, 0.0), (3.0, 6.29), (5.0, 10.13)]),
            ("TWTA", 1, [(1.0, 4.96), (3.0, 8.56), (5.0, 11.18)]),
            ("SSPA", 2, [(3.0, 4.81)]),
            ("SSPA", 4, [(1.0, 0.0), (3.0, 3.32), (5.0, 6.50)]),
            ("SSPA", 1, [(1.0, 2.28), (3.0, 4.81), (5.0, 6.94)]),
        ],
    )
    def test_the_points_of_the_satmaster_reports(self, kind, carriers, points):
        for obo, ibo in points:
            assert calculate_ibo_from_obo(obo, kind, carriers) == pytest.approx(ibo, abs=0.005)
            assert calculate_obo_from_ibo(ibo, kind, carriers) == pytest.approx(obo, abs=0.01) or ibo == 0.0

    def test_three_or_more_carriers_give_the_same_curve(self):
        for kind in ("TWTA", "LTWTA", "SSPA"):
            assert calculate_ibo_from_obo(3.0, kind, 3) == calculate_ibo_from_obo(3.0, kind, 4) == calculate_ibo_from_obo(3.0, kind, 8)

    def test_one_carrier_compresses_harder_than_two_and_than_several(self):
        for kind in ("TWTA", "LTWTA"):
            one, two, many = (calculate_ibo_from_obo(3.0, kind, n) for n in (1, 2, 4))
            assert one > two > many, kind
        # SSPA: кривые одной и двух несущих совпадают (4.81 в отчётах 64 и 65), многих несущих — ниже (3.32)
        assert calculate_ibo_from_obo(3.0, "SSPA", 1) == calculate_ibo_from_obo(3.0, "SSPA", 2) > calculate_ibo_from_obo(3.0, "SSPA", 4)
        # IBO при OBO 3 дБ для одной / двух / многих несущих (отчёты 42, 53, 38 — LTWTA; 63, 40 — TWTA; 64, 41 — SSPA)
        assert [round(calculate_ibo_from_obo(3.0, "LTWTA", n), 2) for n in (1, 2, 4)] == [6.19, 5.66, 4.48]
        assert [round(calculate_ibo_from_obo(3.0, "TWTA", n), 2) for n in (1, 2, 4)] == [8.56, 7.39, 6.29]
        assert [round(calculate_ibo_from_obo(3.0, "SSPA", n), 2) for n in (1, 2, 4)] == [4.81, 4.81, 3.32]

    def test_deep_in_the_linear_region_the_compression_stops_growing(self):
        # глубже последней точки таблицы OBO растёт вместе с IBO; сжатие IBO − OBO постоянно
        for carriers, compression in ((1, 11.18 - 5.0), (4, 10.13 - 5.0)):
            assert 20.0 - calculate_obo_from_ibo(20.0, "TWTA", carriers) == pytest.approx(compression, abs=0.01)
            assert 30.0 - calculate_obo_from_ibo(30.0, "TWTA", carriers) == pytest.approx(compression, abs=0.01)

    def test_sspa_compresses_less_than_the_tubes(self):
        # SSPA — точка SatMaster: при OBO 3 дБ IBO 3.32 (сжатие 0.3 дБ), у TWTA 6.29, у LTWTA 4.48
        assert calculate_ibo_from_obo(3.0, "SSPA") < calculate_ibo_from_obo(3.0, "LTWTA") < calculate_ibo_from_obo(3.0, "TWTA")

    def test_sspa_more_linear_than_twta(self):
        # При одинаковом IBO SSPA даёт меньший OBO — меньше потери мощности
        for ibo in [2.0, 4.0, 6.0, 8.0]:
            obo_twta = calculate_obo_from_ibo(ibo, "TWTA")
            obo_sspa = calculate_obo_from_ibo(ibo, "SSPA")
            assert obo_sspa > obo_twta, (
                f"At IBO={ibo}dB: SSPA OBO ({obo_sspa}) "
                f"should be > TWTA OBO ({obo_twta})"
            )

    def test_higher_ibo_gives_higher_obo(self):
        obos_twta = [calculate_obo_from_ibo(float(i), "TWTA") for i in range(0, 11)]
        assert obos_twta == sorted(obos_twta)

    def test_interpolation_between_table_points(self):
        # 3.0 дБ → 1.8, 4.0 дБ → 2.5, 3.5 должно быть между ними
        obo_3 = calculate_obo_from_ibo(3.0, "TWTA")
        obo_4 = calculate_obo_from_ibo(4.0, "TWTA")
        obo_35 = calculate_obo_from_ibo(3.5, "TWTA")
        assert obo_3 < obo_35 < obo_4

    def test_case_insensitive_amplifier_type(self):
        assert calculate_obo_from_ibo(6.0, "twta") == calculate_obo_from_ibo(6.0, "TWTA")
        assert calculate_obo_from_ibo(6.0, "sspa") == calculate_obo_from_ibo(6.0, "SSPA")

    def test_rejects_unknown_amplifier_type(self):
        with pytest.raises(ValueError, match="Unknown amplifier type"):
            calculate_obo_from_ibo(3.0, "KLYSTRON")

    def test_rejects_negative_ibo(self):
        with pytest.raises(ValueError, match="ibo_db"):
            calculate_obo_from_ibo(-1.0, "TWTA")


class TestCalculateBucPower:
    def test_known_result_16apsk_3_4_twta(self):
        result = calculate_buc_power(40.0, "16APSK", "3/4", "TWTA")
        # rated: 40W = 16.02 dBW
        # IBO = 6.0 dB (из таблицы)
        # OBO = 2.91 dB (TWTA с несколькими несущими: точки OBO 1 ↔ IBO 0 и 3 ↔ IBO 6.29, SatMaster Pro)
        # actual_dbw = 16.02 - 2.91 = 13.11 dBW
        assert result.rated_power_dbw == pytest.approx(16.02, abs=0.01)
        assert result.ibo_db == 6.0
        assert result.obo_db == pytest.approx(2.91, abs=0.01)
        assert result.actual_power_dbw == pytest.approx(13.11, abs=0.05)

    def test_qpsk_no_backoff(self):
        result = calculate_buc_power(10.0, "QPSK", "1/2", "TWTA")
        # IBO=0: насыщение входа; усилитель с несколькими несущими даёт на 1 дБ меньше мощности насыщения
        assert result.ibo_db == 0.0
        assert result.obo_db == 1.0
        assert result.actual_power_dbw == pytest.approx(9.0, abs=0.01)

    def test_manual_ibo_overrides_table(self):
        # Пользователь задаёт IBO вручную
        result = calculate_buc_power(40.0, "16APSK", "3/4", "TWTA", manual_ibo_db=3.0)
        assert result.ibo_db == 3.0
        assert result.obo_db == pytest.approx(1.0 + 3.0 / 6.29 * 2.0, abs=0.01)  # линейно от (IBO 0, OBO 1) до (IBO 6.29, OBO 3)

    def test_sspa_gives_more_power_than_twta(self):
        # SSPA более линейный → меньше OBO → больше выходной мощности
        result_twta = calculate_buc_power(40.0, "16APSK", "3/4", "TWTA")
        result_sspa = calculate_buc_power(40.0, "16APSK", "3/4", "SSPA")
        assert result_twta.actual_power_dbw > result_sspa.actual_power_dbw

    def test_returns_buc_result_dataclass(self):
        result = calculate_buc_power(10.0, "QPSK", "3/4")
        assert isinstance(result, BucResult)

    def test_amplifier_type_stored_uppercase(self):
        result = calculate_buc_power(10.0, "QPSK", "3/4", "twta")
        assert result.amplifier_type == "TWTA"

    def test_rejects_zero_rated_power(self):
        with pytest.raises(ValueError, match="rated_power_w"):
            calculate_buc_power(0.0, "QPSK", "3/4")

    def test_rejects_negative_manual_ibo(self):
        with pytest.raises(ValueError):
            calculate_buc_power(10.0, "QPSK", "3/4", manual_ibo_db=-1.0)


class TestCalculateTxFeedLosses:
    def test_known_result(self):
        result = calculate_tx_feed_losses(0.8, 0.3, 0.4)
        assert result.total_loss_db == pytest.approx(1.5, abs=0.001)

    def test_all_zeros_gives_zero_total(self):
        result = calculate_tx_feed_losses(0.0, 0.0, 0.0)
        assert result.total_loss_db == 0.0

    def test_default_all_zeros(self):
        result = calculate_tx_feed_losses()
        assert result.total_loss_db == 2.0

    def test_individual_losses_preserved(self):
        result = calculate_tx_feed_losses(0.8, 0.3, 0.4)
        assert result.waveguide_loss_db == 0.8
        assert result.connector_loss_db == 0.3
        assert result.branching_loss_db == 0.4

    def test_returns_tx_feed_result_dataclass(self):
        result = calculate_tx_feed_losses()
        assert isinstance(result, TxFeedResult)

    def test_rejects_negative_waveguide_loss(self):
        with pytest.raises(ValueError, match="waveguide_loss_db"):
            calculate_tx_feed_losses(waveguide_loss_db=-0.1)

    def test_rejects_negative_connector_loss(self):
        with pytest.raises(ValueError, match="connector_loss_db"):
            calculate_tx_feed_losses(connector_loss_db=-0.1)