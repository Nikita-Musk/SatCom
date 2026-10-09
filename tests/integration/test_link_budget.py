import copy
import math

import pytest
from pydantic import ValidationError

from app.schemas.link_budget import LinkBudgetRequest
from app.api.dependencies import get_use_case


def run(data):
    return get_use_case().execute(LinkBudgetRequest(**data))


class TestLinkBudgetService:
    def test_geometry(self, request_data):
        r = run(request_data)
        # WGS84, станция на высоте 200 м (эталон посчитан через PROJ)
        assert r.geometry.elevation_deg == pytest.approx(25.29, abs=0.005)
        assert r.geometry.azimuth_deg == pytest.approx(163.35, abs=0.005)
        assert r.geometry.slant_range_km == pytest.approx(39035.4, abs=0.05)
        assert r.geometry.propagation_delay_ms == pytest.approx(130.21, abs=0.005)

    def test_uplink_station_eirp(self, request_data):
        tx = run(request_data).uplink.transmit
        # 100 W = 20 dBW; G(3.7 m, 14 GHz, 0.65) = 11.36 + 22.92 - 1.87 + 20.4 = 52.82 dBi
        assert tx.tx_power_dbw == pytest.approx(20.0)
        assert tx.antenna_gain_dbi == pytest.approx(52.82, abs=0.01)
        assert tx.eirp_dbw == pytest.approx(71.32, abs=0.01)

    def test_free_space_loss_per_frequency(self, request_data):
        r = run(request_data)
        # 92.45 + 20log(f) + 20log(39035.35)
        assert r.uplink.path.fspl_db == pytest.approx(207.20, abs=0.01)
        assert r.downlink.path.fspl_db == pytest.approx(205.86, abs=0.01)

    def test_total_path_loss_is_fspl_plus_atmosphere(self, request_data):
        r = run(request_data)
        for p in (r.uplink.path, r.downlink.path):
            assert p.total_path_loss_db == pytest.approx(p.fspl_db + p.atmospheric_total_db, abs=0.011)

    def test_atmosphere_combined_as_in_p618(self, request_data):
        # A_T = A_G + sqrt((A_R + A_C)^2 + A_S^2)   (ITU-R P.618 §2.5)
        r = run(request_data)
        for p in (r.uplink.path, r.downlink.path):
            expected = p.atmospheric_loss_db + math.hypot(
                p.rain_loss_db + p.cloud_loss_db, p.scintillation_loss_db
            )
            assert p.atmospheric_total_db == pytest.approx(expected, abs=0.02)

    def test_rain_loss_is_larger_on_uplink_frequency(self, request_data):
        r = run(request_data)
        assert r.uplink.path.rain_loss_db > r.downlink.path.rain_loss_db

    def test_uses_manual_satellite_values(self, request_data):
        r = run(request_data)
        assert r.downlink.satellite_eirp_dbw == 50.0
        assert r.uplink.satellite_g_over_t_db_k == 3.0

    def test_uplink_cn_matches_link_equation(self, request_data):
        r = run(request_data)
        # C/N = EIRP - L + G/T + 228.6 - 10log(B)
        expected = (
            r.uplink.transmit.eirp_dbw
            - r.uplink.path.total_path_loss_db
            + 3.0
            + 228.6
            - 75.563  # 10log10(36e6)
        )
        assert r.uplink.cn_db == pytest.approx(expected, abs=0.02)

    def test_downlink_cn_matches_link_equation(self, request_data):
        r = run(request_data)
        expected = (
            50.0
            - r.downlink.path.total_path_loss_db
            + r.downlink.receive.g_over_t_db_k
            + 228.6
            - 75.563
        )
        assert r.downlink.cn_db == pytest.approx(expected, abs=0.02)

    def test_total_cn_combines_both_hops(self, request_data):
        p = run(request_data).performance
        total = -10 * math.log10(10 ** (-p.cn_uplink_db / 10) + 10 ** (-p.cn_downlink_db / 10))
        assert p.cn_db == pytest.approx(total, abs=0.02)
        assert p.cn_db < min(p.cn_uplink_db, p.cn_downlink_db)

    def test_weak_satellite_eirp_lowers_total_cn(self, request_data):
        strong = run(request_data).performance.cn_db
        request_data["satellite"]["eirp_dbw"] = 40.0
        assert run(request_data).performance.cn_db < strong

    def test_weak_satellite_g_over_t_lowers_total_cn(self, request_data):
        strong = run(request_data).performance.cn_db
        request_data["satellite"]["g_over_t_db_k"] = -5.0
        assert run(request_data).performance.cn_db < strong

    def test_bit_rate(self, request_data):
        p = run(request_data).performance
        # Rs = 36/1.2 = 30 Msym/s; η(QPSK 3/4) = 1.487473
        assert p.symbol_rate_msps == pytest.approx(30.0)
        assert p.bit_rate_mbps == pytest.approx(44.624, abs=0.001)

    def test_margin_uses_dvbs2_threshold(self, request_data):
        r = run(request_data)
        # QPSK 3/4: Es/N0 = 4.03 dB, η = 1.487473 → Eb/N0 = 2.3056 dB
        assert r.performance.required_eb_n0_db == pytest.approx(2.3056, abs=0.006)
        expected_margin = (
            r.performance.eb_n0_db
            - r.performance.required_eb_n0_db
            - r.performance.implementation_margin_db
        )
        assert r.performance.link_margin_db == pytest.approx(expected_margin, abs=0.02)
        assert r.performance.is_viable is True

    def test_implementation_margin_reduces_link_margin(self, request_data):
        base = run(request_data).performance.link_margin_db
        data = copy.deepcopy(request_data)
        data["link_params"]["implementation_margin_db"] = 3.0
        assert run(data).performance.link_margin_db == pytest.approx(base - 2.0, abs=0.02)

    def test_not_viable_when_power_too_low(self, request_data):
        request_data["satellite"]["eirp_dbw"] = -20.0
        r = run(request_data)
        assert r.performance.link_margin_db < 0
        assert r.performance.is_viable is False

    def test_manual_elevation_and_range_override_geometry(self, request_data):
        request_data["propagation"]["elevation_deg"] = 40.0
        request_data["propagation"]["slant_range_km"] = 37000.0
        r = run(request_data)
        assert r.geometry.elevation_deg == 40.0
        assert r.geometry.slant_range_km == 37000.0

    def test_missing_satellite_block_rejected(self, request_data):
        del request_data["satellite"]
        with pytest.raises(ValidationError):
            LinkBudgetRequest(**request_data)

    def test_higher_order_modulation_needs_more_signal(self, request_data):
        qpsk = run(request_data).performance.required_eb_n0_db
        request_data["link_params"]["modulation"] = "16APSK"
        request_data["link_params"]["fec_rate"] = "3/4"
        assert run(request_data).performance.required_eb_n0_db > qpsk

    def test_fec_5_6_is_supported(self, request_data):
        request_data["link_params"]["fec_rate"] = "5/6"
        assert run(request_data).performance.required_eb_n0_db > 0

    def test_below_horizon_raises(self, request_data):
        request_data["propagation"]["ground_station"]["longitude_deg"] = -120.0
        with pytest.raises(ValueError, match="below the horizon"):
            run(request_data)

    def test_low_elevation_raises_clear_error(self, request_data):
        request_data["propagation"]["ground_station"]["latitude_deg"] = 78.0
        request_data["propagation"]["ground_station"]["longitude_deg"] = 51.5
        with pytest.raises(ValueError, match="minimum"):
            run(request_data)


class TestRequestValidation:
    @pytest.mark.parametrize(
        "modulation, fec",
        [("QPSK", "7/8"), ("8PSK", "1/2"), ("BPSK", "1/2"), ("16APSK", "1/2")],
    )
    def test_rejects_non_dvbs2_modcod(self, request_data, modulation, fec):
        request_data["link_params"]["modulation"] = modulation
        request_data["link_params"]["fec_rate"] = fec
        with pytest.raises(ValueError, match="Unknown modulation/FEC"):
            run(request_data)

    def test_zero_implementation_margin_allowed(self, request_data):
        request_data["link_params"]["implementation_margin_db"] = 0.0
        assert run(request_data).performance.implementation_margin_db == 0.0

    def test_manual_elevation_above_90_rejected(self, request_data):
        request_data["propagation"]["elevation_deg"] = 120.0
        with pytest.raises(ValidationError):
            LinkBudgetRequest(**request_data)

    def test_missing_required_block(self, request_data):
        del request_data["link_params"]
        with pytest.raises(ValidationError):
            LinkBudgetRequest(**request_data)
