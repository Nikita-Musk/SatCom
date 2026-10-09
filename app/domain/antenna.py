from dataclasses import dataclass

from app.calculations.antenna import calculate_antenna_gain
from app.calculations.constants import LIGHT_SPEED
from app.calculations.pointing import calculate_beamwidth_3db, calculate_pointing_loss
from app.domain.units import Angle, Distance, Frequency
from app.validation.validators import validate_positive_finite, validate_range


@dataclass(frozen=True)
class Antenna:
    """Parabolic reflector antenna."""

    diameter: Distance
    efficiency: float = 0.65

    def __post_init__(self) -> None:
        validate_positive_finite(diameter_m=self.diameter.meters)
        validate_range(self.efficiency, 0.0001, 1.0, "efficiency")

    def d_over_lambda(self, frequency: Frequency) -> float:
        """Diameter expressed in wavelengths."""
        return self.diameter.meters * frequency.hz / LIGHT_SPEED

    def gain_dbi(self, frequency: Frequency) -> float:
        """Boresight gain at the given frequency."""
        return calculate_antenna_gain(self.diameter.meters, frequency.ghz, self.efficiency)

    def beamwidth_3db_deg(self, frequency: Frequency) -> float:
        """Half-power beamwidth at the given frequency."""
        return calculate_beamwidth_3db(self.diameter.meters, frequency.ghz)

    def pointing_loss_db(self, frequency: Frequency, pointing_error: Angle) -> float:
        """Gain loss caused by a pointing error (Gaussian beam model, valid inside the main lobe)."""
        return calculate_pointing_loss(pointing_error.degrees, self.beamwidth_3db_deg(frequency))
