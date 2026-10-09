import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.infrastructure.db.models import Base

@pytest.fixture
def typical_c_antenna():
    """A typical C-band antenna"""
    return {
        "diameter_m": 2.4,
        "frequency_ghz": 4.0,
        "efficiency": 0.65,
    }

@pytest.fixture
def typical_ku_antenna():
    """A typical Ku-band antenna"""
    return {
        "diameter_m": 1.2,
        "frequency_ghz": 12.0,
        "efficiency": 0.65,
    }

@pytest.fixture
def typical_link():
    """A typical LBA"""
    return {
        "eirp_dbw": 57.2,
        "fspl_db": 165.6,
        "g_over_t_db_k": 22.97,
        "bandwidth_hz": 36e6,
    }


@pytest.fixture
def request_data():
    """Moscow gateway → Belintersat-1 (51.5°E), Ku-band, QPSK 3/4 (same case as link_test.py).

    EIRP/G/T of the satellite are placeholder values, not real Belintersat-1 data.
    """
    return {
        "transmit_side": {
            "tx_power_w": 100.0,
            "tx_losses_db": 1.5,
            "antenna_diameter_m": 3.7,
            "antenna_efficiency": 0.65,
        },
        "receive_side": {
            "antenna_diameter_m": 1.8,
            "antenna_efficiency": 0.65,
            "noise_figure_db": 1.2,
            "line_loss_db": 0.5,
            "antenna_noise_temp_k": 35.0,
        },
        "satellite": {"eirp_dbw": 50.0, "g_over_t_db_k": 3.0},
        "propagation": {
            "ground_station": {
                "latitude_deg": 55.75,
                "longitude_deg": 37.62,
                "altitude_m": 200.0,
            },
            "satellite_position": {"longitude_deg": 51.5, "altitude_km": 35786.0},
            "availability_pct": 99.9,
        },
        "link_params": {
            "uplink_frequency_ghz": 14.0,
            "downlink_frequency_ghz": 12.0,
            "bandwidth_hz": 36_000_000,
            "modulation": "QPSK",
            "fec_rate": "3/4",
            "roll_off_factor": 0.20,
            "implementation_margin_db": 1.0,
        },
    }


@pytest.fixture
def db_session():
    """In-memory SQLite database with the real schema (production uses PostgreSQL)."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@pytest.fixture
def synthetic_modem():
    """A made-up modem for tests — not real vendor data."""
    from app.domain.modem import Modem
    from app.domain.waveform import ModCod

    return Modem(
        name="Test Modem",
        manufacturer="Acme",
        source="synthetic test data",
        min_symbol_rate_sps=1e6,
        max_symbol_rate_sps=40e6,
        modcods=(
            ModCod("QPSK", "3/4", 1.45, 6.0),
            ModCod("8PSK", "2/3", 1.90, 9.0),
        ),
    )


@pytest.fixture
def budget_data():
    """Synthetic scenario: two stations in East Africa, a satellite at 42°E, QPSK 3/4, 10 Mbit/s."""

    def site(lat, lon, alt, freq, diameter, coupling, mispoint):
        return {
            "latitude_deg": lat, "longitude_deg": lon, "altitude_m": alt, "frequency_ghz": freq,
            "polarization_tilt_deg": 45.0, "antenna_diameter_m": diameter, "antenna_efficiency": 0.65,
            "coupling_loss_db": coupling, "mispoint_loss_db": mispoint, "other_losses_db": 0.0,
        }

    densities = {"adjacent_channel_dbhz": 142.0, "adjacent_satellite_dbhz": 110.0, "co_channel_dbhz": 115.0}
    return {
        "uplink": {
            "site": site(5.0, 35.0, 100.0, 14.2, 3.7, 0.3, 0.5),
            "interference": densities,
            "hpa_c_over_imo_dbhz": 140.0,
        },
        "downlink": {
            "site": site(6.0, 37.0, 50.0, 11.5, 2.4, 0.2, 0.4),
            "interference": densities,
            "antenna_noise_temperature_k": 50.0,
            "lnb_noise_figure_db": 1.2,
        },
        "satellite": {
            "longitude_deg": 42.0,
            "transponder": {
                "sfd_reference_dbw_m2": -85.0, "g_over_t_reference_db_k": 0.0, "g_over_t_uplink_db_k": 2.5,
                "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0, "obo_total_db": 3.0,
                "ibo_total_db": 4.5, "c_over_im_db": 18.0,
            },
        },
        "carrier": {"modulation": "QPSK", "fec_rate": "3/4", "information_rate_mbps": 10.0, "system_margin_db": 1.0},
        "availability": {"overall_pct": 99.5},
    }
