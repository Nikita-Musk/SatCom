from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class ModemRow(Base):
    __tablename__ = "modems"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    manufacturer: Mapped[str] = mapped_column(String(100), default="")
    source: Mapped[str] = mapped_column(String(500), default="")
    min_symbol_rate_sps: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_symbol_rate_sps: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_symbol_rate_by_modulation: Mapped[dict[str, float] | None] = mapped_column(JSON, nullable=True)

    modcods: Mapped[list["ModemModCodRow"]] = relationship(
        back_populates="modem", cascade="all, delete-orphan", order_by="ModemModCodRow.id"
    )


class ModemModCodRow(Base):
    __tablename__ = "modem_modcods"
    __table_args__ = (UniqueConstraint("modem_id", "modulation", "fec_rate"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    modem_id: Mapped[int] = mapped_column(ForeignKey("modems.id", ondelete="CASCADE"))
    modulation: Mapped[str] = mapped_column(String(20))
    fec_rate: Mapped[str] = mapped_column(String(20))
    spectral_efficiency: Mapped[float] = mapped_column(Float)
    required_es_n0_db: Mapped[float] = mapped_column(Float)

    modem: Mapped[ModemRow] = relationship(back_populates="modcods")


class ScenarioRow(Base):
    __tablename__ = "scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SatelliteRow(Base):
    """A geostationary satellite (a neighbour to take interference from, or the one in use)."""

    __tablename__ = "satellites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    norad_id: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    longitude_deg: Mapped[float] = mapped_column(Float)
    inclination_deg: Mapped[float] = mapped_column(Float)
    drift_deg_per_day: Mapped[float] = mapped_column(Float)
    epoch: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(200), default="")


class CountryRow(Base):
    __tablename__ = "countries"

    iso: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    name_en: Mapped[str] = mapped_column(String(100))
    continent: Mapped[str] = mapped_column(String(2))


class PlaceRow(Base):
    __tablename__ = "places"
    __table_args__ = (Index("ix_places_country_name", "country_iso", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    geoname_id: Mapped[int] = mapped_column(Integer, unique=True)
    country_iso: Mapped[str] = mapped_column(ForeignKey("countries.iso", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str] = mapped_column(String(200))
    latitude_deg: Mapped[float] = mapped_column(Float)
    longitude_deg: Mapped[float] = mapped_column(Float)
    elevation_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    population: Mapped[int] = mapped_column(Integer, default=0)
    # нормализованные английское и русское названия через пробел (domain.catalog.search_key): поиск без регистра,
    # диакритики, апострофов и пробелов одним LIKE
    search_key: Mapped[str] = mapped_column(String(420), default="")


class SatelliteProfileRow(Base):
    __tablename__ = "satellite_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    satellite_id: Mapped[int] = mapped_column(ForeignKey("satellites.id", ondelete="CASCADE"), unique=True)
    sfd_reference_dbw_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    g_over_t_uplink_db_k: Mapped[float | None] = mapped_column(Float, nullable=True)
    eirp_saturation_dbw: Mapped[float | None] = mapped_column(Float, nullable=True)
    bandwidth_mhz: Mapped[float | None] = mapped_column(Float, nullable=True)
    transponder_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    g_over_t_reference_db_k: Mapped[float | None] = mapped_column(Float, nullable=True)
    attenuator_pad_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    ibo_total_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    obo_total_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    c_over_im_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
