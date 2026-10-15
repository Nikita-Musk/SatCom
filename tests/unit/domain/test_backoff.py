import pytest

from app.calculations.transmitter import calculate_ibo_from_obo, calculate_obo_from_ibo
from app.domain.backoff import resolve_backoff
from app.domain.waveform import Dvbs2Catalog, ModCod

CATALOG = Dvbs2Catalog()


def modcod(modulation: str, fec: str) -> ModCod:
    return CATALOG.get(modulation, fec)


class TestInverseCharacteristic:
    @pytest.mark.parametrize("kind", ["TWTA", "SSPA"])
    @pytest.mark.parametrize("ibo", [0.0, 1.0, 2.5, 4.5, 7.0, 10.0])
    def test_roundtrip_on_the_curve(self, kind, ibo):
        assert calculate_ibo_from_obo(calculate_obo_from_ibo(ibo, kind), kind) == pytest.approx(ibo, abs=1e-9)

    def test_known_points(self):
        # SatMaster Pro: несколько несущих OBO 3.0 ↔ IBO 6.29; одна несущая OBO 1 ↔ IBO 4.96, OBO 5 ↔ IBO 11.18
        assert calculate_ibo_from_obo(3.0, "TWTA") == pytest.approx(6.29)
        assert calculate_ibo_from_obo(1.0, "TWTA", carriers=1) == pytest.approx(4.96)
        assert calculate_ibo_from_obo(5.0, "TWTA", carriers=1) == pytest.approx(11.18)

    def test_interpolates_between_points(self):
        # между (OBO 1, IBO 0) и (OBO 3, IBO 6.29)
        assert calculate_ibo_from_obo(2.0, "TWTA") == pytest.approx(6.29 / 2)

    def test_sspa_compresses_less_than_twta(self):
        assert calculate_ibo_from_obo(3.0, "SSPA") < calculate_ibo_from_obo(3.0, "TWTA")

    def test_beyond_the_characteristic_the_amplifier_is_linear(self):
        # TWTA, несколько несущих: последняя точка OBO 5 ↔ IBO 10.13; глубже сжатие не растёт, обе величины идут 1:1
        assert calculate_obo_from_ibo(15.0, "TWTA") == pytest.approx(15.0 - 5.13)
        assert calculate_ibo_from_obo(9.87, "TWTA") == pytest.approx(15.0)
        assert calculate_ibo_from_obo(calculate_obo_from_ibo(30.0, "SSPA"), "SSPA") == pytest.approx(30.0)

    def test_unknown_amplifier_and_negative_obo(self):
        with pytest.raises(ValueError, match="Unknown amplifier"):
            calculate_ibo_from_obo(2.0, "KLYSTRON")
        with pytest.raises(ValueError):
            calculate_ibo_from_obo(-1.0, "TWTA")


class TestResolveBackoff:
    def test_both_given(self):
        b = resolve_backoff("TWTA", modcod("QPSK", "3/4"), ibo_db=4.48, obo_db=3.0)
        assert (b.ibo_db, b.obo_db, b.source) == (4.48, 3.0, "input")
        assert b.compression_db == pytest.approx(1.48)

    def test_only_obo_given_uses_the_characteristic(self):
        b = resolve_backoff("TWTA", modcod("QPSK", "3/4"), obo_db=3.0)
        assert b.source == "curve" and b.ibo_db == pytest.approx(6.29)
        one = resolve_backoff("TWTA", modcod("QPSK", "3/4"), obo_db=3.0, carriers=1)
        assert one.source == "curve" and one.ibo_db == pytest.approx(4.96 + 2 / 4 * (11.18 - 4.96))  # между OBO 1 и 5

    def test_only_ibo_given_uses_the_characteristic(self):
        b = resolve_backoff("TWTA", modcod("QPSK", "3/4"), ibo_db=6.29)
        assert b.source == "curve" and b.obo_db == pytest.approx(3.0)
        one = resolve_backoff("TWTA", modcod("QPSK", "3/4"), ibo_db=4.96, carriers=1)
        assert one.source == "curve" and one.obo_db == pytest.approx(1.0)

    def test_nothing_given_follows_the_modcod(self):
        b = resolve_backoff("TWTA", modcod("QPSK", "3/4"))
        assert b.source == "modcod"
        assert (b.ibo_db, b.obo_db) == (pytest.approx(2.5), 1.0)  # одна несущая на весь транспондер: OBO не меньше 1 дБ

    @pytest.mark.parametrize(
        "modulation, fec, ibo, obo",
        [("QPSK", "1/2", 2.5, 1.0), ("QPSK", "9/10", 2.5, 1.0), ("8PSK", "3/4", 2.5, 1.0), ("16APSK", "3/4", 4.0, 1.6), ("32APSK", "9/10", 7.0, 3.2)],
    )
    def test_a_single_carrier_through_a_twta_follows_the_published_optimum(self, modulation, fec, ibo, obo):
        # EBU Technical Review 2007 (QPSK 0/0.3, 8PSK 1/0.4, 16APSK 4/1.6, 32APSK 7/3.2), OBO не меньше 1 дБ на весь транспондер
        b = resolve_backoff("TWTA", modcod(modulation, fec))
        assert (b.ibo_db, b.obo_db, b.source) == (pytest.approx(ibo), pytest.approx(obo), "modcod")

    @pytest.mark.parametrize(
        "modulation, fec, ibo",
        [("QPSK", "1/2", 0.0), ("QPSK", "9/10", 2.0), ("8PSK", "3/4", 3.5), ("16APSK", "3/4", 6.0), ("32APSK", "9/10", 9.5)],
    )
    def test_other_amplifiers_use_the_recommended_input_back_off_table(self, modulation, fec, ibo):
        assert resolve_backoff("SSPA", modcod(modulation, fec)).ibo_db == ibo

    def test_higher_order_modulations_get_more_back_off(self):
        values = [resolve_backoff("TWTA", modcod(m, "3/4")).obo_db for m in ("QPSK", "8PSK", "16APSK", "32APSK")]
        assert values == sorted(values) and values == [1.0, 1.0, 1.6, 3.2]

    def test_a_higher_code_rate_gets_more_back_off_from_the_table(self):
        assert resolve_backoff("SSPA", modcod("16APSK", "9/10")).ibo_db > resolve_backoff("SSPA", modcod("16APSK", "2/3")).ibo_db

    def test_the_amplifier_type_changes_the_output_back_off(self):
        twta = resolve_backoff("TWTA", modcod("16APSK", "3/4"))
        sspa = resolve_backoff("SSPA", modcod("16APSK", "3/4"))
        assert (twta.ibo_db, twta.obo_db) == (4.0, 1.6)  # измеренная рабочая точка TWTA
        assert sspa.ibo_db == 6.0 and sspa.obo_db == pytest.approx(3.0 + (6.0 - 3.32) / (6.50 - 3.32) * 2.0)  # таблица рекомендаций и характеристика SSPA  # таблица рекомендаций и характеристика SSPA

    def test_a_modcod_without_a_recommendation_asks_for_values(self):
        custom = ModCod("8-QAM", "3/4", 2.0, 9.0)  # не DVB-S2
        with pytest.raises(ValueError, match="No recommended back-off"):
            resolve_backoff("TWTA", custom)
        assert resolve_backoff("TWTA", custom, obo_db=2.9).source == "curve"

    def test_negative_values_are_rejected(self):
        with pytest.raises(ValueError):
            resolve_backoff("TWTA", modcod("QPSK", "3/4"), ibo_db=-1.0)


class TestSingleCarrierCharacteristic:
    def test_it_passes_through_the_measured_points(self):
        from app.calculations.single_carrier import SINGLE_CARRIER_TWTA_POINTS, single_carrier_twta_obo_db

        for ibo, obo in SINGLE_CARRIER_TWTA_POINTS.values():
            assert single_carrier_twta_obo_db(ibo) == pytest.approx(obo)

    def test_it_interpolates_and_continues_the_last_slope(self):
        from app.calculations.single_carrier import single_carrier_twta_obo_db

        assert single_carrier_twta_obo_db(2.5) == pytest.approx(0.4 + (1.6 - 0.4) * 0.5)
        slope = (3.2 - 1.6) / 3
        assert single_carrier_twta_obo_db(10.0) == pytest.approx(3.2 + slope * 3)

    def test_8apsk_is_treated_like_8psk_and_the_high_orders_get_an_estimate(self):
        from app.calculations.single_carrier import single_carrier_twta_point
        from app.calculations.dvbs2x import recommended_ibo_s2x_db

        assert single_carrier_twta_point("8APSK", "5/9-L") == single_carrier_twta_point("8PSK", "2/3")
        ibo, obo = single_carrier_twta_point("64APSK", "7/9")
        assert ibo == recommended_ibo_s2x_db("64APSK", "7/9") and obo > 3.2

    def test_an_unknown_modulation_has_no_point(self):
        from app.calculations.single_carrier import single_carrier_twta_point

        assert single_carrier_twta_point("8-QAM", "3/4") is None


class TestOneDecibelFloor:
    def test_the_inverse_characteristic(self):
        from app.calculations.single_carrier import SINGLE_CARRIER_TWTA_POINTS, single_carrier_twta_ibo_db, single_carrier_twta_obo_db

        for ibo, obo in SINGLE_CARRIER_TWTA_POINTS.values():
            assert single_carrier_twta_ibo_db(obo) == pytest.approx(ibo)
        for obo in (0.35, 1.0, 2.0, 4.0, 6.0):
            assert single_carrier_twta_obo_db(single_carrier_twta_ibo_db(obo)) == pytest.approx(obo)

    def test_qpsk_and_8psk_are_held_one_decibel_below_saturation_the_rest_keep_their_optimum(self):
        from app.calculations.single_carrier import MIN_OPERATING_OBO_DB, single_carrier_twta_point

        assert MIN_OPERATING_OBO_DB == 1.0
        assert single_carrier_twta_point("QPSK", "1/2")[1] == 1.0
        assert single_carrier_twta_point("8PSK", "3/4")[1] == 1.0
        assert single_carrier_twta_point("16APSK", "3/4") == (4.0, 1.6)
