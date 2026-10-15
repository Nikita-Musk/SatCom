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
    def test_zero_ibo_gives_zero_obo(self):
        # При насыщении IBO=0 → OBO=0 для одной несущей и SSPA
        assert calculate_obo_from_ibo(0.0, "TWTA", single_carrier=True) == 0.0
        assert calculate_obo_from_ibo(0.0, "SSPA") == 0.0

    def test_with_several_carriers_the_saturated_amplifier_is_one_decibel_below_the_saturation(self):
        # отчёты SatMaster: OBO 1 дБ при AUTO-IBO даёт IBO 0.00 — несколько несущих на входе насыщения дают на 1 дБ меньше мощности
        assert calculate_obo_from_ibo(0.0, "TWTA") == 1.0
        assert calculate_obo_from_ibo(0.0, "LTWTA") == 1.0
        assert calculate_ibo_from_obo(1.0, "LTWTA") == 0.0
        assert calculate_ibo_from_obo(0.5, "LTWTA") == 0.0

    def test_twta_ibo_of_the_satmaster_point(self):
        # TWTA, несколько несущих: точка SatMaster Pro (AUTO-IBO при OBO 3 дБ даёт 6.29 дБ)
        assert calculate_obo_from_ibo(6.29, "TWTA") == pytest.approx(3.0, abs=0.01)

    def test_twta_points_of_the_published_measurements(self):
        # одна несущая: EBU Technical Review 2007 (лабораторный TWTA)
        for ibo, obo in [(1.0, 0.4), (4.0, 1.6), (7.0, 3.2)]:
            assert calculate_obo_from_ibo(ibo, "TWTA", single_carrier=True) == pytest.approx(obo)
        # несколько несущих: SatMaster Pro и satsig.net (многонесущий транспондер, IBO 10 ↔ OBO 4.5)
        for ibo, obo in [(6.29, 3.0), (10.0, 4.5)]:
            assert calculate_obo_from_ibo(ibo, "TWTA") == pytest.approx(obo)

    def test_one_carrier_compresses_harder_than_several(self):
        for ibo in (2.0, 4.0, 6.0, 8.0):
            assert calculate_obo_from_ibo(ibo, "TWTA", True) < calculate_obo_from_ibo(ibo, "TWTA") + 0.5
        # при IBO 7 разность 3.8 дБ у одной несущей, 2.5–3 дБ у нескольких
        assert 7.0 - calculate_obo_from_ibo(7.0, "TWTA", True) == pytest.approx(3.8)
        # LTWTA: с несколькими несущими — три точки SatMaster Pro (OBO 1 / 3 / 5 → IBO 0 / 4.48 / 7.61), с одной несущей
        # форма кривой EBU, пропущенная через точку SatMaster (OBO 3 ↔ IBO 6.19)
        assert calculate_ibo_from_obo(1.0, "LTWTA") == pytest.approx(0.0)
        assert calculate_ibo_from_obo(3.0, "LTWTA") == pytest.approx(4.48, abs=0.005)
        assert calculate_ibo_from_obo(5.0, "LTWTA") == pytest.approx(7.61, abs=0.005)
        assert calculate_ibo_from_obo(3.0, "LTWTA", True) == pytest.approx(6.19, abs=0.005)
        assert calculate_obo_from_ibo(7.0, "LTWTA", True) == pytest.approx(3.468, abs=0.001)

    def test_deep_in_the_linear_region_the_compression_stops_growing(self):
        assert 20.0 - calculate_obo_from_ibo(20.0, "TWTA", True) == pytest.approx(5.5, abs=0.01)
        assert 20.0 - calculate_obo_from_ibo(20.0, "TWTA") == pytest.approx(5.5, abs=0.01)

    def test_sspa_ibo_of_the_satmaster_point(self):
        # SSPA: точка SatMaster Pro (AUTO-IBO при OBO 3 дБ даёт 3.32 дБ); сжатие порядка 0.3–0.4 дБ — более линейный усилитель
        assert calculate_obo_from_ibo(3.32, "SSPA") == pytest.approx(3.0, abs=0.01)
        assert calculate_obo_from_ibo(6.0, "SSPA") == pytest.approx(5.6, abs=0.01)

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
        # OBO = 2.91 dB (TWTA с несколькими несущими: 1.0 при насыщении, 3.0 при IBO 6.29, SatMaster Pro)
        # actual_dbw = 16.02 - 2.91 = 13.11 dBW
        assert result.rated_power_dbw == pytest.approx(16.02, abs=0.01)
        assert result.ibo_db == 6.0
        assert result.obo_db == pytest.approx(2.91, abs=0.01)
        assert result.actual_power_dbw == pytest.approx(13.11, abs=0.05)

    def test_qpsk_no_backoff(self):
        result = calculate_buc_power(10.0, "QPSK", "1/2", "TWTA")
        # IBO=0: работаем на насыщении входа; усилитель с несколькими несущими даёт на 1 дБ меньше мощности насыщения
        assert result.ibo_db == 0.0
        assert result.obo_db == 1.0
        assert result.actual_power_dbw == pytest.approx(9.0, abs=0.01)

    def test_manual_ibo_overrides_table(self):
        # Пользователь задаёт IBO вручную
        result = calculate_buc_power(40.0, "16APSK", "3/4", "TWTA", manual_ibo_db=3.0)
        assert result.ibo_db == 3.0
        assert result.obo_db == pytest.approx(1.95, abs=0.01)  # линейно от (0, 1.0) до (6.29, 3.0)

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