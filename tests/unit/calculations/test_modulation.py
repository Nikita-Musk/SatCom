import math

import pytest

from app.calculations.dvbs2 import DVBS2_MODCODS
from app.calculations.modulation import (
    calculate_bit_rate_bps,
    calculate_eb_n0,
    calculate_link_margin_db,
    calculate_symbol_rate_sps,
    get_modcod,
    get_required_eb_n0_db,
    get_required_es_n0_db,
)


class TestModCodTable:
    def test_has_all_28_dvbs2_modcods(self):
        assert len(DVBS2_MODCODS) == 28

    @pytest.mark.parametrize(
        "modulation, fec, es_n0",
        [
            ("QPSK", "1/4", -2.35),   # ETSI EN 302 307-1, Table 13
            ("QPSK", "3/4", 4.03),
            ("8PSK", "5/6", 9.35),
            ("16APSK", "9/10", 13.13),
            ("32APSK", "9/10", 16.05),
        ],
    )
    def test_required_es_n0_matches_standard(self, modulation, fec, es_n0):
        assert get_required_es_n0_db(modulation, fec) == es_n0

    def test_unknown_combination_raises(self):
        with pytest.raises(ValueError, match="Unknown modulation/FEC"):
            get_modcod("QPSK", "7/8")  # 7/8 нет в DVB-S2

    def test_bpsk_not_supported(self):
        with pytest.raises(ValueError):
            get_modcod("BPSK", "1/2")


class TestRequiredEbN0:
    def test_qpsk_3_4(self):
        # Eb/N0 = 4.03 - 10*log10(1.487473) ≈ 2.30 dB
        assert get_required_eb_n0_db("QPSK", "3/4") == pytest.approx(2.30, abs=0.01)

    def test_eb_n0_equals_es_n0_minus_efficiency(self):
        for (mod, fec), spec in DVBS2_MODCODS.items():
            expected = spec.ideal_es_n0_db - 10 * math.log10(spec.spectral_efficiency)
            assert get_required_eb_n0_db(mod, fec) == pytest.approx(expected)


class TestRates:
    def test_symbol_rate(self):
        assert calculate_symbol_rate_sps(36e6, 0.20) == pytest.approx(30e6)

    def test_bit_rate_qpsk_3_4(self):
        # Rs = 30 Msym/s, η = 1.487473 → 44.62 Mbps
        assert calculate_bit_rate_bps(36e6, "QPSK", "3/4", 0.20) == pytest.approx(
            44.624e6, rel=1e-4
        )

    def test_bit_rate_grows_with_modulation_order(self):
        qpsk = calculate_bit_rate_bps(36e6, "QPSK", "3/4")
        psk8 = calculate_bit_rate_bps(36e6, "8PSK", "3/4")
        apsk16 = calculate_bit_rate_bps(36e6, "16APSK", "3/4")
        assert qpsk < psk8 < apsk16

    @pytest.mark.parametrize("roll_off", [0.0, 0.04, 0.5])
    def test_roll_off_out_of_range(self, roll_off):
        with pytest.raises(ValueError):
            calculate_symbol_rate_sps(36e6, roll_off)

    @pytest.mark.parametrize("bandwidth", [0.0, -1.0, float("inf")])
    def test_invalid_bandwidth(self, bandwidth):
        with pytest.raises(ValueError):
            calculate_bit_rate_bps(bandwidth, "QPSK", "3/4")


class TestEbN0AndMargin:
    def test_eb_n0(self):
        # C/N0 = 90 dBHz, R = 10 Mbps (70 dBHz) → 20 dB
        assert calculate_eb_n0(90.0, 10e6) == pytest.approx(20.0)

    def test_eb_n0_invalid_bit_rate(self):
        with pytest.raises(ValueError):
            calculate_eb_n0(90.0, 0.0)

    def test_margin(self):
        assert calculate_link_margin_db(10.0, 6.0, 1.0) == pytest.approx(3.0)

    def test_margin_negative_when_below_threshold(self):
        assert calculate_link_margin_db(5.0, 6.0, 1.0) < 0

    def test_margin_allows_negative_required_eb_n0(self):
        assert calculate_link_margin_db(0.0, -1.5, 0.0) == pytest.approx(1.5)
