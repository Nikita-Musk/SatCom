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
            "climate_zone": "K",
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
