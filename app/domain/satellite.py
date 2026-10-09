from dataclasses import dataclass

from app.calculations.constants import GEO_ALTITUDE_KM
from app.domain.units import Distance
from app.validation.validators import validate_finite, validate_range


@dataclass(frozen=True)
class Satellite:
    """
    Geostationary satellite as seen from one ground station.

    EIRP and G/T are the values towards the station location — entered manually
    for now, later taken from a coverage map.
    """

    longitude_deg: float
    eirp_dbw: float
    g_over_t_db_k: float
    altitude: Distance = Distance.from_km(GEO_ALTITUDE_KM)
    name: str = ""

    def __post_init__(self) -> None:
        validate_range(self.longitude_deg, -180.0, 180.0, "longitude_deg")
        validate_finite(eirp_dbw=self.eirp_dbw, g_over_t_db_k=self.g_over_t_db_k)
