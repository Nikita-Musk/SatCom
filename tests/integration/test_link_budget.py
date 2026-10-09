import copy

import pytest
from pydantic import ValidationError

from app.schemas.link_budget import LinkBudgetRequest
from app.services.link_budget_service import calculate_link_budget


@pytest.fixture
def request_data():
    """Moscow → Belintersat-1, Ku-band, QPSK 3/4 (same case as link_test.py)."""
    return {
        "transmit_side": {
            "tx_power_w": 10.0,
            "tx_losses_db": 1.5,
            "antenna_diameter_m": 1.2,
            "antenna_efficiency": 0.65,
        },
        "receive_side": {
            "antenna_diameter_m": 1.8,
            "antenna_efficiency": 0.65,
            "noise_figure_db": 1.2,
            "line_loss_db": 0.5,
            "antenna_noise_temp_k": 35.0,
        },
        "propagation": {
            "ground_station": {
                "latitude_deg": 55.75,
                "longitude_deg": 37.62,
                "altitude_m": 200.0,
            },
            "satellite_position": {"longitude_deg": 51.5, "altitude_km": 35786.0},
            "availability_pct": 99.9,
            "climate_zone": "K",
        },
        "link_params": {
            "frequency_ghz": 12.0,
            "bandwidth_hz": 36_000_000,
            "modulation": "QPSK",
            "fec_rate": "3/4",
            "roll_off_factor": 0.20,
            "implementation_margin_db": 1.0,
        },
    }


def run(data):
    return calculate_link_budget(LinkBudgetRequest(**data))


class TestLinkBudgetService:
    def test_geometry(self, request_data):
        r = run(request_data)
        assert r.geometry.elevation_deg == pytest.approx(25.26, abs=0.05)
        assert r.geometry.slant_range_km == pytest.approx(39042.4, abs=0.1)
        assert r.geometry.propagation_delay_ms == pytest.approx(130.23, abs=0.05)

    def test_transmit(self, request_data):
        r = run(request_data)
        # 10 W = 10 dBW; G = 20log(1.2)+20log(12)+10log(0.65)+20.4 = 41.70 dBi
        assert r.transmit.tx_power_dbw == pytest.approx(10.0)
        assert r.transmit.antenna_gain_dbi == pytest.approx(41.70, abs=0.01)
        assert r.transmit.eirp_dbw == pytest.approx(50.20, abs=0.01)

    def test_free_space_loss(self, request_data):
        r = run(request_data)
        # 92.45 + 20log(12) + 20log(39042.4)
        assert r.path.fspl_db == pytest.approx(205.86, abs=0.01)

    def test_total_path_loss_is_sum_of_parts(self, request_data):
        p = run(request_data).path
        parts = p.fspl_db + p.atmospheric_loss_db + p.rain_loss_db
        assert p.total_path_loss_db == pytest.approx(parts, abs=0.011)

    def test_cn_matches_link_equation(self, request_data):
        r = run(request_data)
        # C/N = EIRP - L + G/T + 228.6 - 10log(B)
        expected = (
            r.transmit.eirp_dbw
            - r.path.total_path_loss_db
            + r.receive.g_over_t_db_k
            + 228.6
            - 10 * 7.5563  # 10log10(36e6)
        )
        assert r.performance.cn_db == pytest.approx(expected, abs=0.05)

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
        request_data["transmit_side"]["tx_power_w"] = 0.0001
        r = run(request_data)
        assert r.performance.link_margin_db < 0
        assert r.performance.is_viable is False

    def test_manual_elevation_and_range_override_geometry(self, request_data):
        request_data["propagation"]["elevation_deg"] = 40.0
        request_data["propagation"]["slant_range_km"] = 37000.0
        r = run(request_data)
        assert r.geometry.elevation_deg == 40.0
        assert r.geometry.slant_range_km == 37000.0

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
        with pytest.raises(ValidationError):
            LinkBudgetRequest(**request_data)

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
