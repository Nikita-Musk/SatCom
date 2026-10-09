from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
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
