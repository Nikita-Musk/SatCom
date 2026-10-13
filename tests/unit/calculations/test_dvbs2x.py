import math

import pytest

from app.calculations.dvbs2 import DVBS2_MODCODS
from app.calculations.dvbs2x import (
    DVBS2X_MODCODS,
    DVBS2X_NEW_MODCODS,
    DVBS2X_ROLL_OFFS,
    plframe_efficiency,
    recommended_ibo_s2x_db,
)
from app.calculations.transmitter import get_recommended_ibo
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog


class TestTable:
    def test_counts(self):
        assert len(DVBS2X_NEW_MODCODS) == 39
        assert len(DVBS2X_MODCODS) == len(DVBS2_MODCODS) + 39  # ключи S2 и S2X-добавок не пересекаются

    def test_values_from_etsi_table_20a(self):
        # EN 302 307-2 V1.4.1, Table 20a (нормальный кадр, FER 1e-5)
        spec = DVBS2X_NEW_MODCODS[("QPSK", "2/9")]
        assert (spec.spectral_efficiency, spec.ideal_es_n0_db, spec.csat_hard_limiter_db) == (0.434841, -2.85, -2.45)
        spec = DVBS2X_NEW_MODCODS[("256APSK", "3/4")]
        assert (spec.bits_per_symbol, spec.spectral_efficiency, spec.ideal_es_n0_db) == (8, 5.900855, 19.57)
        assert DVBS2X_NEW_MODCODS[("16APSK", "3/5-L")].ideal_es_n0_db == 7.41
        assert DVBS2X_NEW_MODCODS[("16APSK", "3/5")].ideal_es_n0_db == 7.8

    def test_low_rate_variants_are_separate_modcods(self):
        assert ("16APSK", "3/5") in DVBS2X_NEW_MODCODS and ("16APSK", "3/5-L") in DVBS2X_NEW_MODCODS

    def test_spectral_efficiency_is_the_code_rate_times_bits(self):
        # η = bits · R для обычных (не -L) кодов с известной дробью; -L коды имеют иной эффективный FEC
        for (modulation, fec), spec in DVBS2X_NEW_MODCODS.items():
            if fec.endswith("-L"):
                continue
            num, den = fec.split("/")
            assert spec.spectral_efficiency == pytest.approx(spec.bits_per_symbol * int(num) / int(den), rel=0.12), (modulation, fec)

    def test_required_esn0_grows_with_efficiency_inside_a_modulation(self):
        for modulation in ("QPSK", "8PSK", "64APSK", "256APSK"):
            rows = sorted(
                (s.spectral_efficiency, s.ideal_es_n0_db) for (m, f), s in DVBS2X_NEW_MODCODS.items() if m == modulation and not f.endswith("-L")
            )
            assert [r[1] for r in rows] == sorted(r[1] for r in rows), modulation

    def test_shannon_limit_is_respected(self):
        # Es/N0 ≥ 2^η − 1 для любого ModCod (граница Шеннона при единичной полосе на символ)
        for key, spec in DVBS2X_MODCODS.items():
            assert 10 ** (spec.ideal_es_n0_db / 10) >= 2 ** spec.spectral_efficiency - 1, key

    def test_hard_limiter_is_worse_than_linear(self):
        assert all(s.csat_hard_limiter_db > s.ideal_es_n0_db for s in DVBS2X_NEW_MODCODS.values())

    def test_extra_roll_offs(self):
        assert set(DVBS2X_ROLL_OFFS) == {0.35, 0.25, 0.20, 0.15, 0.10, 0.05}


class TestCatalogs:
    def test_dvbs2x_contains_every_dvbs2_modcod_with_the_same_values(self):
        s2, s2x = Dvbs2Catalog(), Dvbs2xCatalog()
        for m in s2.all():
            x = s2x.get(m.modulation, m.fec_rate)
            assert (x.spectral_efficiency, x.ideal_es_n0_db) == (m.spectral_efficiency, m.ideal_es_n0_db)
        assert len(s2x.all()) == 67 and len(s2.all()) == 28

    def test_dvbs2_rejects_s2x_modcods_and_says_which_standard(self):
        with pytest.raises(ValueError, match="DVB-S2"):
            Dvbs2Catalog().get("256APSK", "3/4")
        assert Dvbs2xCatalog().get("256APSK", "3/4").csat_hard_limiter_db == 24.02

    def test_hard_limiter_only_for_the_s2x_additions(self):
        s2x = Dvbs2xCatalog()
        assert s2x.get("QPSK", "1/2").csat_hard_limiter_db is None
        assert s2x.get("64APSK", "5/6").csat_hard_limiter_db == 20.44


class TestFrame:
    def test_qpsk_normal_frame(self):
        # S = 32400 / 90 = 360 слотов; пилоты: int(359/16) = 22 блока по 36 символов
        assert plframe_efficiency(2, pilots=False) == pytest.approx(32400 / 32490)
        assert plframe_efficiency(2, pilots=True) == pytest.approx(32400 / (32490 + 22 * 36))

    def test_pilots_always_cost_something(self):
        for bits in (2, 3, 4, 5, 6, 8):
            assert plframe_efficiency(bits, True) < plframe_efficiency(bits, False) < 1

    def test_128apsk_has_no_whole_number_of_slots(self):
        assert plframe_efficiency(7, True) is None

    def test_bad_input(self):
        with pytest.raises(ValueError):
            plframe_efficiency(0, True)


class TestBackoff:
    def test_s2x_modcods_get_a_recommendation(self):
        for key in DVBS2X_NEW_MODCODS:
            assert get_recommended_ibo(*key) >= 0

    def test_it_grows_with_the_order_of_the_modulation(self):
        order = [("QPSK", "11/20"), ("8PSK", "13/18"), ("16APSK", "77/90"), ("32APSK", "7/9"), ("64APSK", "7/9"), ("128APSK", "7/9"), ("256APSK", "3/4")]
        values = [get_recommended_ibo(*k) for k in order]
        assert values == sorted(values)

    def test_inside_a_modulation_it_follows_the_efficiency_between_the_dvbs2_anchors(self):
        lo, hi = get_recommended_ibo("16APSK", "2/3"), get_recommended_ibo("16APSK", "9/10")
        mid = recommended_ibo_s2x_db("16APSK", "7/9")
        assert lo < mid < hi

    def test_dvbs2_values_are_untouched(self):
        assert get_recommended_ibo("QPSK", "1/2") == 0.0
        assert get_recommended_ibo("32APSK", "9/10") == 9.5

    def test_unknown_modcod(self):
        with pytest.raises(ValueError):
            recommended_ibo_s2x_db("QPSK", "7/8")
        with pytest.raises(ValueError):
            get_recommended_ibo("QPSK", "7/8")

    def test_values_are_finite(self):
        assert all(math.isfinite(get_recommended_ibo(*k)) for k in DVBS2X_NEW_MODCODS)
