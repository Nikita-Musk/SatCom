import pytest
from app.calculations.transmitter import (
    get_recommended_ibo,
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
        # При насыщении IBO=0 → OBO=0
        assert calculate_obo_from_ibo(0.0, "TWTA") == 0.0
        assert calculate_obo_from_ibo(0.0, "SSPA") == 0.0

    def test_twta_6db_ibo(self):
        # TWTA при IBO=6дБ → OBO≈2.67дБ: линейно между замерами EBU (IBO 4 ↔ OBO 1.6 и IBO 7 ↔ OBO 3.2), сжатие 3.3 дБ
        assert calculate_obo_from_ibo(6.0, "TWTA") == pytest.approx(2.667, abs=0.01)

    def test_twta_points_of_the_published_measurements(self):
        # EBU Technical Review 2007 (лабораторный TWTA с одной несущей) и satsig.net (многонесущий транспондер)
        for ibo, obo in [(1.0, 0.4), (4.0, 1.6), (7.0, 3.2), (10.0, 4.5)]:
            assert calculate_obo_from_ibo(ibo, "TWTA") == pytest.approx(obo)

    def test_twta_compression_is_several_decibels_in_the_working_range(self):
        # Разность IBO − OBO у лампового усилителя растёт до 5.5 дБ: «обобщённая» таблица с 1.7 дБ ей противоречила
        assert 10.0 - calculate_obo_from_ibo(10.0, "TWTA") == pytest.approx(5.5)
        assert 3.0 < 7.0 - calculate_obo_from_ibo(7.0, "TWTA") < 4.0

    def test_sspa_6db_ibo(self):
        # SSPA при IBO=6дБ → OBO=5.3дБ (компрессия 0.7дБ — более линейный)
        assert calculate_obo_from_ibo(6.0, "SSPA") == pytest.approx(5.3, abs=0.01)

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
        # OBO = 2.667 dB (TWTA при IBO=6, линейно между замерами EBU)
        # actual_dbw = 16.02 - 2.667 = 13.35 dBW
        assert result.rated_power_dbw == pytest.approx(16.02, abs=0.01)
        assert result.ibo_db == 6.0
        assert result.obo_db == pytest.approx(2.667, abs=0.01)
        assert result.actual_power_dbw == pytest.approx(13.35, abs=0.05)

    def test_qpsk_no_backoff(self):
        result = calculate_buc_power(10.0, "QPSK", "1/2", "TWTA")
        # IBO=0 → OBO=0 → работаем на насыщении
        assert result.ibo_db == 0.0
        assert result.obo_db == 0.0
        assert result.actual_power_dbw == pytest.approx(10.0, abs=0.01)

    def test_manual_ibo_overrides_table(self):
        # Пользователь задаёт IBO вручную
        result = calculate_buc_power(40.0, "16APSK", "3/4", "TWTA", manual_ibo_db=3.0)
        assert result.ibo_db == 3.0
        assert result.obo_db == pytest.approx(1.2, abs=0.01)  # 0.4 + (3 − 1)·0.4 между точками IBO 1 и 4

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