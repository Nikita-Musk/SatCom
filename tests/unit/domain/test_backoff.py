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
        # Точки таблицы TWTA: IBO 4.5 ↔ OBO 2.9, IBO 6.0 ↔ OBO 4.2
        assert calculate_ibo_from_obo(2.9, "TWTA") == pytest.approx(4.5)
        assert calculate_ibo_from_obo(4.2, "TWTA") == pytest.approx(6.0)

    def test_interpolates_between_points(self):
        # между (IBO 1.0, OBO 0.5) и (IBO 1.5, OBO 0.8)
        assert calculate_ibo_from_obo(0.65, "TWTA") == pytest.approx(1.25)

    def test_sspa_compresses_less_than_twta(self):
        assert calculate_ibo_from_obo(3.0, "SSPA") < calculate_ibo_from_obo(3.0, "TWTA")

    def test_beyond_the_characteristic(self):
        with pytest.raises(ValueError, match="beyond"):
            calculate_ibo_from_obo(20.0, "TWTA")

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
        b = resolve_backoff("TWTA", modcod("QPSK", "3/4"), obo_db=2.9)
        assert b.source == "curve" and b.ibo_db == pytest.approx(4.5)

    def test_only_ibo_given_uses_the_characteristic(self):
        b = resolve_backoff("TWTA", modcod("QPSK", "3/4"), ibo_db=4.5)
        assert b.source == "curve" and b.obo_db == pytest.approx(2.9)

    def test_nothing_given_follows_the_modcod(self):
        b = resolve_backoff("TWTA", modcod("QPSK", "3/4"))
        assert b.source == "modcod"
        assert (b.ibo_db, b.obo_db) == (1.0, 0.5)  # рекомендованный IBO QPSK 3/4 = 1.0 дБ

    @pytest.mark.parametrize(
        "modulation, fec, ibo",
        [("QPSK", "1/2", 0.0), ("QPSK", "9/10", 2.0), ("8PSK", "3/4", 3.5), ("16APSK", "3/4", 6.0), ("32APSK", "9/10", 9.5)],
    )
    def test_recommended_values_come_from_the_dvbs2_table(self, modulation, fec, ibo):
        assert resolve_backoff("TWTA", modcod(modulation, fec)).ibo_db == ibo

    def test_higher_order_modulations_get_more_back_off(self):
        values = [resolve_backoff("TWTA", modcod(m, "3/4")).obo_db for m in ("QPSK", "8PSK", "16APSK", "32APSK")]
        assert values == sorted(values) and len(set(values)) == 4

    def test_a_higher_code_rate_gets_more_back_off(self):
        assert resolve_backoff("TWTA", modcod("16APSK", "9/10")).ibo_db > resolve_backoff("TWTA", modcod("16APSK", "2/3")).ibo_db

    def test_the_amplifier_type_changes_the_output_back_off(self):
        twta = resolve_backoff("TWTA", modcod("16APSK", "3/4"))
        sspa = resolve_backoff("SSPA", modcod("16APSK", "3/4"))
        assert twta.ibo_db == sspa.ibo_db == 6.0
        assert twta.obo_db == pytest.approx(4.2) and sspa.obo_db == pytest.approx(5.3)

    def test_a_modcod_without_a_recommendation_asks_for_values(self):
        custom = ModCod("8-QAM", "3/4", 2.0, 9.0)  # не DVB-S2
        with pytest.raises(ValueError, match="No recommended back-off"):
            resolve_backoff("TWTA", custom)
        assert resolve_backoff("TWTA", custom, obo_db=2.9).source == "curve"

    def test_negative_values_are_rejected(self):
        with pytest.raises(ValueError):
            resolve_backoff("TWTA", modcod("QPSK", "3/4"), ibo_db=-1.0)
