from sqlalchemy import Float, ForeignKey, Integer, String, UniqueConstraint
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
