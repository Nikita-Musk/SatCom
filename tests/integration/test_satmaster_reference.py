"""
Comparison with a real SatMaster Pro report.

The report is private data: put it at data/Test.html (the folder is not in git). Everything — inputs and
expected values — is read from the file at run time, nothing from it is stored in the repository.
The test is skipped when the file is missing.

Two checks:
  * bookkeeping — the weather of the report (printed attenuations) is fed in directly, so only the
    budget formulas are compared (tolerance ≈ 0.02–0.06 dB, limited by rounding of the printed values);
  * sizing — the real ITU-R model (P.837-6, like SatMaster) is used and the program has to find the
    uplink power and the availability split on its own.
"""
import html
import re
from pathlib import Path

import pytest

from app.domain.antenna import Antenna
from app.domain.carrier_budget import (
    AvailabilityTarget,
    CarrierBudget,
    CarrierSpec,
    DownlinkSpec,
    InterferenceDensities,
    StationSite,
    TransponderSpec,
    UplinkSpec,
)
from app.domain.earth_station import GroundLocation
from app.domain.propagation import ItuPropagationModel, PathLoss
from app.domain.units import Distance, Frequency
from app.domain.waveform import Dvbs2Catalog

REPORT = Path(__file__).resolve().parents[2] / "data" / "Test.html"
pytestmark = pytest.mark.skipif(not REPORT.exists(), reason="data/Test.html (SatMaster report) is not present")

# Положения станций восстановлены по азимуту, углу места и дальности из отчёта (в самом отчёте стоит «coord»)
UPLINK_LOCATION = (3.836, 11.488)
DOWNLINK_LOCATION = (4.055, 9.722)


class Report:
    """The tables of a SatMaster Pro HTML report as {row label: [list of cell lists]}."""

    def __init__(self, path: Path) -> None:
        text = path.read_text(encoding="utf-8", errors="replace")
        self.tables: list[dict[str, list[list[str]]]] = []
        for table in re.findall(r"<table.*?</table>", text, flags=re.S | re.I):
            rows: dict[str, list[list[str]]] = {}
            for row in re.findall(r"<tr>(.*?)(?=<tr>|</table>)", table, flags=re.S | re.I):
                cells = [
                    re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", cell))).strip()
                    for cell in re.split(r"<td[^>]*>", row)[1:]
                ]
                if cells:
                    rows.setdefault(cells[0], []).append(cells[1:])
            self.tables.append(rows)

    def cell(self, table: int, label: str, column: int = 0, occurrence: int = 0) -> str:
        return self.tables[table][label][occurrence][column]

    def number(self, table: int, label: str, column: int = 0, occurrence: int = 0) -> float:
        return float(self.cell(table, label, column, occurrence))

    def modcod(self) -> tuple[str, str]:
        match = re.search(r"(\d+)-?(APSK|PSK) \((\d+/\d+)\)", self.cell(1, "Modcod"))
        assert match, "Modcod line not understood"
        return f"{match[1]}{'APSK' if match[2] == 'APSK' else 'PSK'}", match[3]


INPUTS, SATELLITE, CARRIER, SATURATION, GENERAL, UPLINK, DOWNLINK, TOTALS, DENSITY, POWER, SPACE = (
    2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12,
)


@pytest.fixture(scope="module")
def report() -> Report:
    return Report(REPORT)


class ReportedWeather:
    """Propagation that returns the attenuations printed in the report (columns Rain Up / Rain Dn)."""

    def __init__(self, report: Report) -> None:
        def column(table: int, case: int) -> PathLoss:
            def value(label: str) -> float:
                return report.number(table, label, case)

            return PathLoss(
                fspl_db=0.0,
                gaseous_db=value("Atmospheric absorption"),
                rain_db=value("Rain attenuation"),
                atmospheric_total_db=value("Total attenuation (gas-rain-cloud-scintillation)"),
                cloud_db=value("Cloud attenuation"),
                scintillation_db=value("Tropospheric scintillation"),
            )

        self.up_faded = column(UPLINK, 1)
        self.down_faded = column(DOWNLINK, 2)
        self.up_clear = column(UPLINK, 0)
        self.down_clear = column(DOWNLINK, 0)
        self.up_ghz = report.number(INPUTS, "Frequency", 0)

    def path_loss(self, frequency, geometry, site, conditions, antenna) -> PathLoss:
        return self.up_faded if abs(frequency.ghz - self.up_ghz) < 1e-9 else self.down_faded

    def clear_sky_loss(self, frequency, geometry, site, conditions, antenna) -> PathLoss:
        return self.up_clear if abs(frequency.ghz - self.up_ghz) < 1e-9 else self.down_clear

    def surface_temperature_k(self, site) -> float:  # не используется: температура задаётся явно
        return 300.0

    def rain_cross_polar_discrimination_db(self, frequency, geometry, conditions, rain_attenuation_db) -> float:
        return ItuPropagationModel().rain_cross_polar_discrimination_db(
            frequency, geometry, conditions, rain_attenuation_db
        )


def build(report: Report, propagation, availability: AvailabilityTarget) -> CarrierBudget:
    def site(column: int, location: tuple[float, float], tilt: float) -> StationSite:
        efficiency = report.number(INPUTS, "Antenna efficiency or gain (+ or - prefix)", column) / 100
        return StationSite(
            GroundLocation(*location, Distance(report.number(INPUTS, "Site altitude", column) * 1000)),
            Frequency.from_ghz(report.number(INPUTS, "Frequency", column)),
            Antenna(Distance(report.number(INPUTS, "Antenna aperture", column)), efficiency),
            tilt,
            None,
            report.number(INPUTS, "Coupling loss", column),
            report.number(INPUTS, "Antenna mispoint loss", column),
            report.number(INPUTS, "Other path losses (site diversity gain -ve)", column),
        )

    def densities(column: int, occurrence: int) -> InterferenceDensities:
        return InterferenceDensities(
            report.number(INPUTS, "Csat/ACIo", column, occurrence),
            report.number(INPUTS, "Csat/ASIo", column, occurrence),
            report.number(INPUTS, "Csat/CCIo", column, occurrence),
        )

    # Для дождя у SatMaster «Horizontal» (Up) и «Vertical» (Down) соответствуют наклону 90° и 0° по ITU-R P.838
    up = UplinkSpec(
        site(0, UPLINK_LOCATION, 90.0),
        densities(0, 0),
        report.number(INPUTS, "HPA C/IMo"),
        report.number(INPUTS, "Uplink station HPA output back-off"),
        report.number(INPUTS, "Uplink power control available"),
        int(report.number(INPUTS, "Number of carriers / HPA")),
    )
    down = DownlinkSpec(
        site(1, DOWNLINK_LOCATION, 0.0),
        densities(1, 1),
        report.number(INPUTS, "Antenna noise", 1),
        lnb_noise_figure_db=report.number(INPUTS, "LNB noise figure or temp (+ prefix)", 1),
        reference_temperature_k=288.4,  # по отчёту: именно так получается 139.27 К
        mean_radiating_temperature_k=301.8,  # подобрано по шуму в дождь (339.6 К)
    )
    transponder = TransponderSpec(
        report.number(SATELLITE, "SFD Reference"),
        report.number(SATELLITE, "G/T Reference"),
        report.number(SATELLITE, "Receive G/T"),
        report.number(SATELLITE, "EIRP (saturation)"),
        Frequency.from_mhz(report.number(SATELLITE, "Transponder bandwidth")),
        report.number(SATELLITE, "Output back off total"),
        report.number(SATELLITE, "C/IM"),
        report.number(UPLINK, "Transponder input back-off (total)"),
        report.number(SATELLITE, "Attenuator pad (gain step)"),
    )
    modulation, fec = report.modcod()
    carrier = CarrierSpec(
        Dvbs2Catalog().get(modulation, fec),
        report.number(SPACE, "Information rate") * 1e6,
        report.number(CARRIER, "Information rate overhead"),
        report.number(CARRIER, "(1 + Roll off factor)") - 1,
        report.number(CARRIER, "Carrier spacing factor"),
        report.number(CARRIER, "Bandwidth allocation step size") * 1e6,
        report.number(CARRIER, "Implementation loss"),
        report.number(CARRIER, "System margin"),
    )
    longitude = float(report.cell(SATELLITE, "Satellite longitude")[:-1])
    return CarrierBudget(up, down, longitude, transponder, carrier, availability, propagation)


class TestBookkeepingAgainstTheReport:
    @pytest.fixture(scope="class")
    def result(self, report):
        up_availability = report.number(GENERAL, "Availability (average year)", 0)
        overall = report.number(INPUTS, "Overall availability (average year)")
        budget = build(report, ReportedWeather(report), AvailabilityTarget(overall, up_availability))
        return budget.evaluate(report.number(UPLINK, "Transmit EIRP", 0))

    @staticmethod
    def check(ours: float, expected: float, tolerance: float, label: str = "") -> None:
        assert ours == pytest.approx(expected, abs=tolerance), label

    def test_availability_split_and_geometry(self, result, report):
        self.check(100 - result.downlink_unavailability_pct, report.number(GENERAL, "Availability (average year)", 1), 0.001, "down availability")
        for column, general in ((0, result.uplink_general), (1, result.downlink_general)):
            self.check(general.elevation_deg, report.number(GENERAL, "Elevation", column), 0.05, "elevation")
            self.check(general.azimuth_deg, report.number(GENERAL, "True azimuth", column), 0.05, "azimuth")
            self.check(general.distance_km, report.number(GENERAL, "Path distance to satellite", column), 3.0, "distance")
            self.check(general.antenna_gain_dbi, report.number(GENERAL, "Antenna gain", column), 0.01, "antenna gain")
            self.check(general.downtime_hours, report.number(GENERAL, "Link downtime (average year)", column), 0.1, "downtime")
            self.check(general.worst_month_availability_pct, report.number(GENERAL, "Availability (worst month)", column), 0.01, "worst month")
            self.check(general.worst_month_downtime_hours, report.number(GENERAL, "Link downtime (worst month)", column), 0.02, "worst-month downtime")

    def test_saturation(self, result, report):
        s = result.saturation
        self.check(s.gain_1m2_db, report.number(SATURATION, "Gain 1m^2"), 0.01)
        self.check(s.uplink_c_over_no_dbhz, report.number(SATURATION, "Uplink C/No"), 0.02)
        self.check(s.downlink_c_over_no_dbhz, report.number(SATURATION, "Downlink C/No"), 0.05)
        self.check(s.total_c_over_no_dbhz, report.number(SATURATION, "Total C/No"), 0.05)
        self.check(s.uplink_eirp_for_saturation_dbw, report.number(SATURATION, "Uplink EIRP for saturation"), 0.01)

    @pytest.mark.parametrize("index, name", enumerate(("Clear", "Rain Up", "Rain Dn")))
    def test_uplink_rows(self, result, report, index, name):
        up = result.case(name).uplink
        rows = {
            "Transmit EIRP": up.eirp_dbw,
            "Input back-off per carrier": up.ibo_per_carrier_db,
            "Total attenuation (gas-rain-cloud-scintillation)": up.attenuation.total_db,
            "C/No (thermal)": up.c_over_no_dbhz,
            "C/N (thermal)": up.c_over_n_db,
            "C/ACI": up.interference.adjacent_channel_db,
            "C/ASI": up.interference.adjacent_satellite_db,
            "C/CCI": up.interference.co_channel_db,
            "C/IM": up.interference.intermodulation_db,
            "C/(N+I) [ = Es/(No+Io) ]": up.c_over_ni_db,
            "Eb/(No+Io)": up.eb_over_nio_db,
        }
        for label, ours in rows.items():
            self.check(ours, report.number(UPLINK, label, index), 0.02, f"uplink {name}: {label}")

    @pytest.mark.parametrize("index, name", enumerate(("Clear", "Rain Up", "Rain Dn")))
    def test_downlink_rows(self, result, report, index, name):
        down = result.case(name).downlink
        rows = {
            "Output back-off per carrier": (down.obo_per_carrier_db, 0.02),
            "Satellite EIRP per carrier": (down.eirp_per_carrier_dbw, 0.02),
            "Noise increase due to precipitation": (down.noise_increase_db, 0.03),
            "Downlink degradation (DND)": (down.degradation_db, 0.05),
            "Total system noise": (down.system_noise_k, 1.0),
            "Figure of merit (G/T)": (down.g_over_t_db_k, 0.03),
            "C/No (thermal)": (down.c_over_no_dbhz, 0.05),
            "C/ACI": (down.interference.adjacent_channel_db, 0.02),
            "C/ASI": (down.interference.adjacent_satellite_db, 0.02),
            "C/CCI": (down.interference.co_channel_db, 0.02),
            "C/IM": (down.interference.intermodulation_db, 0.02),
            "C/(N+I) [ = Es/(No+Io) ]": (down.c_over_ni_db, 0.05),
            "Eb/(No+Io)": (down.eb_over_nio_db, 0.05),
        }
        for label, (ours, tolerance) in rows.items():
            self.check(ours, report.number(DOWNLINK, label, index), tolerance, f"downlink {name}: {label}")

    @pytest.mark.parametrize("index, name", enumerate(("Clear", "Rain Up", "Rain Dn")))
    def test_end_to_end_rows(self, result, report, index, name):
        e = result.case(name).end_to_end
        rows = {
            "C/No (thermal)": e.c_over_no_dbhz,
            "C/N (thermal)": e.c_over_n_db,
            "C/ACI": e.interference.adjacent_channel_db,
            "C/ASI": e.interference.adjacent_satellite_db,
            "C/CCI": e.interference.co_channel_db,
            "C/IM": e.interference.intermodulation_db,
            "C/I (total)": e.c_over_i_db,
            "C/(No+Io)": e.c_over_n0io_dbhz,
            "C/(N+I) [ = Es/(No+Io) ]": e.c_over_ni_db,
            "Eb/(No+Io)": e.eb_over_nio_db,
            "Net Es/(No+Io)": e.net_es_over_nio_db,
            "Required Es/(No+Io)": e.required_es_over_nio_db,
            "Excess margin": e.excess_margin_db,
        }
        for label, ours in rows.items():
            self.check(ours, report.number(TOTALS, label, index), 0.06, f"end-to-end {name}: {label}")

    @pytest.mark.parametrize("index, name", enumerate(("Clear", "Rain Up", "Rain Dn")))
    def test_eirp_density(self, result, report, index, name):
        d = result.case(name).eirp_density
        self.check(d.flange_transmit_dbw_hz, report.number(DENSITY, "Flange transmit (up)", index), 0.02)
        self.check(d.satellite_dbw_hz, report.number(DENSITY, "Satellite (down)", index), 0.02)
        self.check(d.flange_receive_dbw_hz, report.number(DENSITY, "Flange receive (down)", index), 0.1)

    def test_earth_station_power(self, result, report):
        p = result.station_power
        self.check(p.flange_power_dbw, report.number(POWER, "Antenna feed flange power per carrier"), 0.02)
        self.check(p.hpa_power_dbw, report.number(POWER, "Total HPA power required"), 0.02)
        self.check(p.hpa_power_w, report.number(POWER, "Required HPA power"), 0.1)

    def test_space_segment(self, result, report):
        s = result.space_segment
        self.check(s.symbol_rate_sps / 1e6, report.number(SPACE, "Symbol rate"), 0.001, "symbol rate")
        self.check(s.transmit_rate_bps / 1e6, report.number(SPACE, "Transmit rate"), 0.002, "transmit rate")
        self.check(s.noise_bandwidth_dbhz, report.number(SPACE, "Noise Bandwidth"), 0.01, "noise bandwidth")
        self.check(s.occupied_bandwidth_hz / 1e6, report.number(SPACE, "Occupied bandwidth"), 0.001, "occupied")
        self.check(s.minimum_allocated_bandwidth_hz / 1e6, report.number(SPACE, "Minimum allocated bandwidth required"), 0.001, "min allocated")
        self.check(s.allocated_bandwidth_hz / 1e6, report.number(SPACE, "Allocated transponder bandwidth"), 0.0001, "allocated")
        self.check(s.bandwidth_used_pct, report.number(SPACE, "Percentage transponder bandwidth used"), 0.05, "% bandwidth")
        self.check(s.used_power_dbw, report.number(SPACE, "Used transponder power"), 0.02, "used power")
        self.check(s.power_used_pct, report.number(SPACE, "Percentage transponder power used"), 0.1, "% power")
        self.check(s.max_carriers, report.number(SPACE, "Max carriers / transponder"), 0.05, "max carriers")
        self.check(s.link_efficiency_bps_hz, report.number(SPACE, "Link efficiency"), 0.01, "efficiency")
        self.check(s.power_equivalent_bandwidth_hz / 1e6, report.number(SPACE, "Power equivalent bandwidth usage"), 0.02, "power-equivalent bw")
        assert s.limited_by == report.cell(SPACE, "Limited by:")


class TestSizingAgainstTheReport:
    """The program finds the uplink power and the availability split itself (the AUTO / MIN of the report)."""

    @pytest.fixture(scope="class")
    def result(self, report):
        overall = report.number(INPUTS, "Overall availability (average year)")
        budget = build(report, ItuPropagationModel(rainfall_map_version=6), AvailabilityTarget(overall))
        return budget.sized()

    def test_the_availability_split_is_found(self, result, report):
        assert 100 - result.uplink_unavailability_pct == pytest.approx(report.number(GENERAL, "Availability (average year)", 0), abs=0.005)
        assert 100 - result.downlink_unavailability_pct == pytest.approx(report.number(GENERAL, "Availability (average year)", 1), abs=0.005)

    def test_the_uplink_power_is_found(self, result, report):
        assert result.station_power.eirp_per_carrier_dbw == pytest.approx(report.number(UPLINK, "Transmit EIRP", 0), abs=0.1)
        assert result.station_power.hpa_power_w == pytest.approx(report.number(POWER, "Required HPA power"), rel=0.03)

    def test_both_rain_cases_just_meet_the_requirement_and_clear_sky_has_the_reported_reserve(self, result, report):
        assert result.case("Rain Up").end_to_end.excess_margin_db == pytest.approx(0.0, abs=0.01)
        assert result.case("Rain Dn").end_to_end.excess_margin_db == pytest.approx(0.0, abs=0.01)
        assert result.case("Clear").end_to_end.excess_margin_db == pytest.approx(report.number(TOTALS, "Excess margin", 0), abs=0.05)

    def test_the_weather_agrees_with_the_report_for_rain_and_clouds(self, result, report):
        up, down = result.case("Rain Up").uplink.attenuation, result.case("Rain Dn").downlink.attenuation
        assert up.rain_db == pytest.approx(report.number(UPLINK, "Rain attenuation", 1), abs=0.05)
        assert up.cloud_db == pytest.approx(report.number(UPLINK, "Cloud attenuation", 1), abs=0.02)
        assert down.rain_db == pytest.approx(report.number(DOWNLINK, "Rain attenuation", 2), abs=0.05)
        assert down.cloud_db == pytest.approx(report.number(DOWNLINK, "Cloud attenuation", 2), abs=0.02)
