"""
SatMaster Pro report importer and the row-by-row comparison with our budget.

Three layers of checks:
  * the parser and the conversion of a report into a request, on a SYNTHETIC report written in this file in the
    format SatMaster prints (the numbers are made up, nothing from a real report is stored in the repository);
  * a round trip: a budget is calculated, printed as such a report, read back and recalculated with the printed weather —
    every row has to agree (checks that the parser and the replay do not lose or shift anything);
  * the real reports in data/*.html (private, the folder is not in git), skipped when there are none.
"""
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.application.satmaster_report import (
    ReportError,
    compare,
    is_loading_plan,
    parse_report,
    request_from_report,
)
from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.calculations.multi_carrier import c_over_im_at_ibo_db
from app.calculations.station_losses import band_of
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog
from app.main import app
from app.schemas.budget import BudgetRequest

DATA = Path(__file__).resolve().parents[2] / "data"
UP_GHZ, DOWN_GHZ = 14.1, 11.7


def explicit_request() -> dict:
    def site(f, d, polarization, mispoint, **extra):
        return {
            "latitude_deg": 50.0, "longitude_deg": 30.0, "altitude_m": 225.0, "frequency_ghz": f, "antenna_diameter_m": d,
            "polarization": polarization, "coupling_loss_db": 0.5, "mispoint_loss_db": mispoint, "other_losses_db": 0.0, **extra,
        }

    densities = {"adjacent_channel_dbhz": 142.0, "adjacent_satellite_dbhz": 100.0, "co_channel_dbhz": 106.0}
    return {
        "rainfall_map": "ITU-R P.837-6",
        "uplink": {
            "site": site(UP_GHZ, 2.4, "vertical", 0.6, antenna_efficiency=0.62),
            "interference": densities, "hpa_c_over_imo_dbhz": 140.0, "hpa_output_backoff_db": 1.0, "power_control_db": 0.0,
            "carriers_per_hpa": 1,
        },
        "downlink": {
            "site": site(DOWN_GHZ, 1.2, "horizontal", 0.2, antenna_gain_dbi=40.2),
            "interference": densities, "lnb_noise_figure_db": 1.0,
            "mean_radiating_temperature_k": 322.0,
        },
        "satellite": {
            "longitude_deg": 51.5,
            "transponder": {
                "type": "LTWTA", "sfd_reference_dbw_m2": -80.0, "g_over_t_reference_db_k": 0.0, "g_over_t_uplink_db_k": 7.0,
                "attenuator_pad_db": 0.0, "eirp_saturation_dbw": 45.0, "bandwidth_mhz": 54.0, "ibo_total_db": 5.0,
                "obo_total_db": 3.0, "c_over_im_db": 18.6,
            },
        },
        "carrier": {
            "standard": "DVB-S2", "modulation": "8PSK", "fec_rate": "2/3", "information_rate_mbps": 10.0, "overhead_pct": 0.0,
            "roll_off": 0.2, "spacing_factor": 1.2, "allocation_step_mhz": 0.01, "implementation_loss_db": 0.0,
            "system_margin_db": 1.0,
        },
        "availability": {"overall_pct": 99.95},
    }


# --- a report in SatMaster's format, made from our own result ---------------------------------------------------------


def _table(title: str, columns: tuple[str, ...], rows: list[tuple]) -> str:
    head = f"<tr><td>{title}<td>" + "<td>".join(columns) + "\n"
    body = "".join("<tr>" + "".join(f"<td>{cell}" for cell in row) + "</tr>\n" for row in rows)
    return f"<table>\n{head}{body}</table>\n"


def render_report(request: dict, body: dict, *, polarization=("Vertical", "Horizontal"), modcod="8-PSK (2/3)") -> str:
    up_site, down_site = request["uplink"]["site"], request["downlink"]["site"]
    trans = request["satellite"]["transponder"]
    carrier = request["carrier"]
    cases, general = body["cases"], (body["uplink_general"], body["downlink_general"])
    space, power, sat = body["space_segment"], body["station_power"], body["saturation"]
    up_dens = request["uplink"]["interference"]

    def f(x, n=2):
        return f"{x:.{n}f}"

    def per_case(path):
        return tuple(f(path(c)) for c in cases)

    inputs = [
        ("Site latitude", "50.00N", "50.00N", "", "degrees"),
        ("Site longitude", "30.00E", "30.00E", "", "degrees"),
        ("Site altitude", f(up_site["altitude_m"] / 1000, 3), f(down_site["altitude_m"] / 1000, 3), "", "km"),
        ("Frequency", up_site["frequency_ghz"], down_site["frequency_ghz"], "", "GHz"),
        ("Polarization", polarization[0], polarization[1], ""),
        ("Rain model", "ITU-R", "ITU-R", ""),
        ("Rain zone or mm/h", "35.8", "35.8"),  # R0.01 по карте P.837-6 для 50N 30E
        ("Overall availability (average year)", f(request["availability"]["overall_pct"], 4), "AUTO", "", "%"),
        ("Antenna aperture", up_site["antenna_diameter_m"], down_site["antenna_diameter_m"], "", "metres"),
        ("Antenna efficiency or gain (+ or - prefix)", f(up_site["antenna_efficiency"] * 100), "+" + f(down_site["antenna_gain_dbi"]), "", "% or dBi"),
        ("Coupling loss", up_site["coupling_loss_db"], down_site["coupling_loss_db"], "", "dB"),
        ("Antenna mispoint loss", up_site["mispoint_loss_db"], down_site["mispoint_loss_db"], "", "dB"),
        ("Other path losses (site diversity gain -ve)", 0, 0, "", "dB"),
        ("LNB noise figure or temp (+ prefix)", "", request["downlink"]["lnb_noise_figure_db"], "", "dB or K"),
        ("Antenna noise", "", f(body["derived"]["antenna_noise_k"]), "", "K"),
        ("Csat/ACIo", up_dens["adjacent_channel_dbhz"], "", "", "dB/Hz"),
        ("Csat/ASIo", up_dens["adjacent_satellite_dbhz"], "", "", "dB/Hz"),
        ("Csat/CCIo", up_dens["co_channel_dbhz"], "", "", "dB/Hz"),
        ("HPA C/IMo", request["uplink"]["hpa_c_over_imo_dbhz"], "", "", "dB/Hz"),
        ("Csat/ACIo", "", up_dens["adjacent_channel_dbhz"], "", "dB/Hz"),
        ("Csat/ASIo", "", up_dens["adjacent_satellite_dbhz"], "", "dB/Hz"),
        ("Csat/CCIo", "", up_dens["co_channel_dbhz"], "", "dB/Hz"),
        ("Uplink station HPA output back-off", request["uplink"]["hpa_output_backoff_db"], "", "", "dB"),
        ("Uplink power control available", 0, "", "", "dB"),
        ("Number of carriers / HPA", 1, "", ""),
        ("Required HPA power", "MIN", "", "", "W"),
    ]
    satellite = [
        ("Satellite longitude", "51.50E", "", "", "degrees"),
        ("Transponder type", trans["type"], "", ""),
        ("G/T Reference", 0, "", "", "dB/K"),
        ("SFD Reference", trans["sfd_reference_dbw_m2"], "", "", "dBW/m2"),
        ("Receive G/T", trans["g_over_t_uplink_db_k"], "", "", "dB/K"),
        ("Attenuator pad (gain step)", 0, "", "", "dB"),
        ("Effective SFD", f(trans["sfd_reference_dbw_m2"] - 7), "", "", "dBW/m2"),
        ("Satellite ALC", 0, "", "", "dB"),
        ("EIRP (saturation)", trans["eirp_saturation_dbw"], "", "", "dBW"),
        ("Transponder bandwidth", trans["bandwidth_mhz"], "", "", "MHz"),
        ("Input back off total", trans["ibo_total_db"], "", "", "dB"),
        ("Output back off total", trans["obo_total_db"], "", "", "dB"),
        ("C/IM", trans["c_over_im_db"], "", "", "dB"),
        ("Carriers per transponder", "AUTO", "", ""),
    ]
    carrier_rows = [
        ("Modulation", "8-PSK", "", ""),
        ("Required Es/No", f(cases[0]["end_to_end"]["required_es_over_nio_db"]), "", "", "dB"),
        ("Information rate", carrier["information_rate_mbps"], "", "", "Mbps"),
        ("Information rate overhead", 0, "", "", "%"),
        ("FEC code rate", "0.6602", "", ""),
        ("Spreading gain", 0, "", "", "dB"),
        ("(1 + Roll off factor)", 1 + carrier["roll_off"], "", ""),
        ("Carrier spacing factor", carrier["spacing_factor"], "", ""),
        ("Bandwidth allocation step size", carrier["allocation_step_mhz"], "", "", "MHz"),
        ("Implementation loss", 0, "", "", "dB"),
        ("System margin", carrier["system_margin_db"], "", "", "dB"),
    ]
    saturation = [
        ("Gain 1m^2", f(sat["gain_1m2_db"]), "", "", "dB/m2"),
        ("Uplink C/No", f(sat["uplink_c_over_no_dbhz"]), "", "", "dB.Hz"),
        ("Downlink C/No", f(sat["downlink_c_over_no_dbhz"]), "", "", "dB.Hz"),
        ("Total C/No", f(sat["total_c_over_no_dbhz"]), "", "", "dB.Hz"),
        ("Uplink EIRP for saturation", f(sat["uplink_eirp_for_saturation_dbw"]), "", "", "dBW"),
    ]
    general_rows = [
        ("Elevation", *(f(g["elevation_deg"]) for g in general), "", "degrees"),
        ("True azimuth", *(f(g["azimuth_deg"]) for g in general), "", "degrees"),
        ("Path distance to satellite", *(f(g["distance_km"]) for g in general), "", "km"),
        ("XPD during rain", *(f(g["xpd_rain_db"]) for g in general), "", "dB"),
        ("Antenna efficiency", *(f(g["antenna_efficiency_pct"]) for g in general), "", "%"),
        ("Antenna gain", *(f(g["antenna_gain_dbi"]) for g in general), "", "dBi"),
        ("Availability (average year)", *(f(g["availability_pct"], 4) for g in general), "", "%"),
    ]

    def case_rows(leg: str, specs: list[tuple[str, callable]]) -> list[tuple]:
        return [(label, *per_case(lambda c, g=getter: g(c[leg])), "dB") for label, getter in specs]

    def attenuation(leg: str):
        return [
            ("Free space loss", lambda x: x["fspl_db"]),
            ("Antenna mispoint", lambda x: x["mispoint_db"]),
            ("Atmospheric absorption", lambda x: x["attenuation"]["gaseous_db"]),
            ("Tropospheric scintillation", lambda x: x["attenuation"]["scintillation_db"]),
            ("Cloud attenuation", lambda x: x["attenuation"]["cloud_db"]),
            ("Rain attenuation", lambda x: x["attenuation"]["rain_db"]),
            ("Total attenuation (gas-rain-cloud-scintillation)", lambda x: x["attenuation"]["total_db"]),
        ]

    def interference(leg: str):
        return [
            ("C/ACI", lambda x: x["interference"]["adjacent_channel_db"]),
            ("C/ASI", lambda x: x["interference"]["adjacent_satellite_db"]),
            ("C/CCI", lambda x: x["interference"]["co_channel_db"]),
            ("C/IM", lambda x: x["interference"]["intermodulation_db"]),
        ]

    uplink_rows = case_rows(
        "uplink",
        [
            ("Transmit EIRP", lambda x: x["eirp_dbw"]),
            ("Input back-off per carrier", lambda x: x["ibo_per_carrier_db"]),
            *attenuation("uplink"),
            ("C/No (thermal)", lambda x: x["c_over_no_dbhz"]),
            *interference("uplink"),
            ("C/(N+I) [ = Es/(No+Io) ]", lambda x: x["c_over_ni_db"]),
        ],
    )
    downlink_rows = case_rows(
        "downlink",
        [
            ("Output back-off per carrier", lambda x: x["obo_per_carrier_db"]),
            ("Satellite EIRP per carrier", lambda x: x["eirp_per_carrier_dbw"]),
            *attenuation("downlink"),
            ("Noise increase due to precipitation", lambda x: x["noise_increase_db"]),
            ("Downlink degradation (DND)", lambda x: x["degradation_db"]),
            ("Total system noise", lambda x: x["system_noise_k"]),
            ("Figure of merit (G/T)", lambda x: x["g_over_t_db_k"]),
            ("C/No (thermal)", lambda x: x["c_over_no_dbhz"]),
            *interference("downlink"),
            ("C/(N+I) [ = Es/(No+Io) ]", lambda x: x["c_over_ni_db"]),
        ],
    )
    totals_rows = case_rows(
        "end_to_end",
        [
            ("C/No (thermal)", lambda x: x["c_over_no_dbhz"]),
            ("C/I (total)", lambda x: x["c_over_i_db"]),
            ("C/(N+I) [ = Es/(No+Io) ]", lambda x: x["c_over_ni_db"]),
            ("Net Es/(No+Io)", lambda x: x["net_es_over_nio_db"]),
            ("Required Es/(No+Io)", lambda x: x["required_es_over_nio_db"]),
            ("Excess margin", lambda x: x["excess_margin_db"]),
        ],
    )
    density_rows = [
        ("Flange transmit (up)", *per_case(lambda c: c["eirp_density"]["flange_transmit_dbw_hz"]), "dBW/Hz"),
        ("Satellite (down)", *per_case(lambda c: c["eirp_density"]["satellite_dbw_hz"]), "dBW/Hz"),
        ("Flange receive (down)", *per_case(lambda c: c["eirp_density"]["flange_receive_dbw_hz"]), "dBW/Hz"),
    ]
    power_rows = [
        ("Antenna feed flange power per carrier", f(power["flange_power_dbw"]), "", "", "dBW"),
        ("Total HPA power required", f(power["hpa_power_dbw"], 4), "", "", "dBW"),
        ("Required HPA power", f(power["hpa_power_w"], 4), "", "", "W"),
    ]
    space_rows = [
        ("Symbol rate", f(space["symbol_rate_msps"], 4), "", "", "Mbaud"),
        ("Transmit rate", f(space["transmit_rate_mbps"], 4), "", "", "Mbps"),
        ("Occupied bandwidth", f(space["occupied_bandwidth_mhz"], 4), "", "", "MHz"),
        ("Allocated transponder bandwidth", f(space["allocated_bandwidth_mhz"], 4), "", "", "MHz"),
        ("Percentage transponder bandwidth used", f(space["bandwidth_used_pct"]), "", "", "%"),
        ("Used transponder power", f(space["used_power_dbw"]), "", "", "dBW"),
        ("Percentage transponder power used", f(space["power_used_pct"]), "", "", "%"),
        ("Max carriers / transponder", f(space["max_carriers"])),
        ("Power equivalent bandwidth usage", f(space["power_equivalent_bandwidth_mhz"], 4), "", "", "MHz"),
    ]
    three = ("Clear", "Rain Up", "Rain Dn", "Units")
    return (
        "<html><body>"
        + _table("Link Budget", (), [])
        + _table("", (), [("Service Name", "synthetic"), ("Satellite name", "TEST SAT"), ("Modcod", f"DVBS2,normal frame,{modcod},no pilots")])
        + _table("Link Input Parameters", ("Up", "Down", "", "Units"), inputs)
        + _table("Satellite Input Parameters", ("Value", "", "", "Units"), satellite)
        + _table("Carrier/Link Input Parameters", ("Value", "", "", "Units"), carrier_rows)
        + _table("Calculations at Saturation", ("Value", "", "", "Units"), saturation)
        + _table("General Calculations", ("Up", "Down", "", "Units"), general_rows)
        + _table("Uplink Calculation", three, uplink_rows)
        + _table("Downlink Calculation", three, downlink_rows)
        + _table("Totals per Carrier (End-to-End)", three, totals_rows)
        + _table("EIRP Density Calculations", three, density_rows)
        + _table("Earth Station Power Requirements", ("Value", "", "", "Units"), power_rows)
        + _table("Space Segment Utilization", ("Value", "", "", "Units"), space_rows)
        + "</body></html>"
    )


@pytest.fixture(scope="module")
def synthetic():
    request = explicit_request()
    use_case = CalculateCarrierBudget(lambda version: ItuPropagationModel(version), Dvbs2Catalog())
    body = use_case.execute(BudgetRequest.model_validate(request)).model_dump(mode="json")
    return request, body


@pytest.fixture(scope="module")
def synthetic_report(synthetic):
    request, body = synthetic
    return parse_report(render_report(request, body))


# --- the parser ---------------------------------------------------------------------------------------------------------


class TestParser:
    def test_every_table_is_found_by_its_title(self, synthetic_report):
        assert "Uplink Calculation" in synthetic_report.sections and "Space Segment Utilization" in synthetic_report.sections
        assert synthetic_report.header["Satellite name"] == "TEST SAT"

    def test_an_empty_cell_keeps_its_place(self, synthetic_report):
        # LNB: у Up пусто, у Down — значение; Csat/ACIo встречается дважды (вверх и вниз)
        assert synthetic_report.cell("Link Input Parameters", "LNB noise figure or temp (+ prefix)", 0) == ""
        assert synthetic_report.number("Link Input Parameters", "LNB noise figure or temp (+ prefix)", 1) == 1.0
        assert synthetic_report.number("Link Input Parameters", "Csat/ASIo", 0, 0) == 100.0
        assert synthetic_report.number("Link Input Parameters", "Csat/ASIo", 1, 1) == 100.0

    def test_text_that_is_not_a_report_is_rejected(self):
        with pytest.raises(ReportError, match="no table"):
            parse_report("<html><body>hello</body></html>")

    def test_a_report_without_a_table_is_named(self):
        with pytest.raises(ReportError, match="Downlink Calculation"):
            parse_report("<table><tr><td>Link Input Parameters<td>Up</tr></table>")

    def test_a_missing_row_is_named(self, synthetic_report):
        with pytest.raises(ReportError, match="Nonexistent"):
            synthetic_report.number("Uplink Calculation", "Nonexistent")


class TestRequestFromReport:
    def test_inputs_are_read_back(self, synthetic, synthetic_report):
        original, _ = synthetic
        request, _ = request_from_report(synthetic_report)
        assert request.uplink.site.frequency_ghz == UP_GHZ and request.downlink.site.frequency_ghz == DOWN_GHZ
        assert request.uplink.site.latitude_deg == pytest.approx(50.0) and request.uplink.site.longitude_deg == pytest.approx(30.0)
        assert request.uplink.site.altitude_m == pytest.approx(225.0)
        assert request.satellite.longitude_deg == pytest.approx(51.5)
        assert request.satellite.transponder.type == "LTWTA"
        assert request.carrier.modulation == "8PSK" and request.carrier.fec_rate == "2/3"
        assert request.carrier.roll_off == pytest.approx(0.2)
        assert request.carrier.required_es_n0_db == pytest.approx(6.62)
        assert request.uplink.hpa_c_over_imo_dbhz == 140.0 and request.uplink.hpa_output_backoff_db == 1.0
        assert request.availability.overall_pct == pytest.approx(99.95)

    def test_the_polarization_is_passed_by_name_so_that_the_skew_is_applied(self, synthetic_report):
        request, _ = request_from_report(synthetic_report)
        assert request.uplink.site.polarization == "vertical" and request.uplink.site.polarization_tilt_deg is None
        assert request.downlink.site.polarization == "horizontal" and request.downlink.site.polarization_tilt_deg is None

    def test_circular_polarization(self, synthetic):
        request, body = synthetic
        report = parse_report(render_report(request, body, polarization=("Circular", "Circular")))
        converted, _ = request_from_report(report)
        assert converted.uplink.site.polarization == "circular"

    def test_a_plus_prefix_is_a_gain_in_dbi_otherwise_an_efficiency(self, synthetic_report):
        request, _ = request_from_report(synthetic_report)
        assert request.uplink.site.antenna_efficiency == pytest.approx(0.62) and request.uplink.site.antenna_gain_dbi is None
        assert request.downlink.site.antenna_gain_dbi == pytest.approx(40.2) and request.downlink.site.antenna_efficiency is None

    def test_min_power_is_sized_and_a_number_is_a_given_power(self, synthetic, synthetic_report):
        request, _ = request_from_report(synthetic_report)
        assert request.uplink.hpa_power_w is None
        request_data, body = synthetic
        text = render_report(request_data, body).replace("<td>MIN", "<td>250")
        given, _ = request_from_report(parse_report(text))
        assert given.uplink.hpa_power_w == 250.0

    def test_auto_carriers_are_left_to_the_program_and_said_so(self, synthetic_report):
        request, notes = request_from_report(synthetic_report)
        assert request.satellite.transponder.carriers is None
        assert any("AUTO" in note for note in notes)

    def test_qpsk_and_the_x_standard(self, synthetic):
        request, body = synthetic
        report = parse_report(render_report(request, body, modcod="4-PSK (3/4)").replace("DVBS2,", "DVBS2X,"))
        converted, _ = request_from_report(report)
        assert (converted.carrier.standard, converted.carrier.modulation, converted.carrier.fec_rate) == ("DVB-S2X", "QPSK", "3/4")

    def test_a_modcod_line_that_is_not_understood_is_reported(self, synthetic):
        request, body = synthetic
        with pytest.raises(ReportError, match="Modcod"):
            request_from_report(parse_report(render_report(request, body, modcod="weird")))


# --- the replay ---------------------------------------------------------------------------------------------------------


class TestRoundTrip:
    def test_the_printed_report_is_reproduced_row_by_row(self, synthetic_report):
        comparison = compare(synthetic_report, "printed")
        assert len(comparison.rows) > 150
        assert comparison.mismatches == [], [(r.section, r.label, r.column, r.reported, r.ours) for r in comparison.mismatches]

    def test_a_changed_printed_value_is_found(self, synthetic):
        request, body = synthetic
        text = render_report(request, body)
        # испорченная строка: C/No вниз в ясную погоду на 1 дБ
        value = f"{body['cases'][0]['downlink']['c_over_no_dbhz']:.2f}"
        assert text.count(f"<td>{value}") >= 1
        broken = text.replace(f"<td>{value}", f"<td>{float(value) + 1:.2f}", 1)
        labels = [(r.label, r.column) for r in compare(parse_report(broken), "printed").mismatches]
        assert labels, "the spoiled value must be found"

    def test_the_sizing_modes_run_on_the_same_report(self, synthetic_report):
        itu = compare(synthetic_report, "itu")
        sized = compare(synthetic_report, "sized")
        assert itu.weather == "itu" and sized.weather == "sized"
        assert any(r.label == "Availability (average year)" for r in sized.rows)
        assert itu.response is not None and itu.response.mode == "sized"
        assert math.isfinite(sized.response.station_power.hpa_power_w)

    def test_a_rain_rate_typed_in_satmaster_is_used_and_said(self, synthetic):
        request, body = synthetic
        mapped = compare(parse_report(render_report(request, body)), "itu")
        assert not any("вручную" in note for note in mapped.notes)
        typed_text = render_report(request, body).replace("<td>35.8<td>35.8", "<td>80<td>80")
        typed = compare(parse_report(typed_text), "itu")
        assert any("вручную" in note and "80" in note for note in typed.notes)
        assert typed.response.cases[1].uplink.attenuation.rain_db > mapped.response.cases[1].uplink.attenuation.rain_db * 1.3

    def test_the_xpd_of_satmaster_is_a_known_difference_not_a_failure(self, synthetic_report):
        comparison = compare(synthetic_report, "itu")
        assert {r.label for r in comparison.known_differences} <= {"XPD during rain"}


class TestApi:
    @pytest.fixture
    def client(self):
        return TestClient(app)

    def post(self, client, html, **extra):
        return client.post("/api/v1/satmaster/compare", json={"html": html, **extra})

    def test_the_comparison_comes_back_row_by_row(self, client, synthetic):
        request, body = synthetic
        response = self.post(client, render_report(request, body), weather="printed")
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["weather"] == "printed" and data["mismatches"] == 0 and len(data["rows"]) > 150
        row = next(r for r in data["rows"] if r["label"] == "Transmit EIRP" and r["column"] == "Rain Up")
        assert row["ok"] and row["difference"] == pytest.approx(0.0, abs=0.02)
        assert data["title"]["Satellite name"] == "TEST SAT"
        assert data["request"]["uplink"]["site"]["frequency_ghz"] == UP_GHZ and data["budget"]["mode"] == "hpa_power"

    def test_the_request_returned_is_the_one_of_the_report_not_of_the_mode(self, client, synthetic):
        request, body = synthetic
        data = self.post(client, render_report(request, body), weather="printed").json()
        assert data["request"]["uplink"]["hpa_power_w"] is None  # MIN в отчёте — мощность ищется

    def test_a_known_difference_is_counted_apart(self, client, synthetic):
        request, body = synthetic
        xpd = f"{body['uplink_general']['xpd_rain_db']:.2f}"
        text = render_report(request, body).replace(f"<td>{xpd}", f"<td>{float(xpd) + 20:.2f}", 1)  # как XPD у SatMaster
        data = self.post(client, text, weather="itu").json()
        assert data["mismatches"] == 0 and data["known_differences"] == 1
        assert all(r["known"] for r in data["rows"] if not r["ok"])

    def test_text_that_is_not_a_report_is_unprocessable(self, client):
        response = self.post(client, "<html>nothing</html>")
        assert response.status_code == 422 and "table" in response.json()["detail"]

    def test_an_empty_text_is_rejected(self, client):
        assert self.post(client, "").status_code == 422


# --- the real reports (private data) -----------------------------------------------------------------------------------


def real_reports() -> list[Path]:
    found = []
    for path in sorted(DATA.rglob("*.html")) if DATA.exists() else []:
        try:
            parse_report(path.read_text(encoding="utf-8", errors="replace"))
        except ReportError:
            continue
        found.append(path)
    return found


REAL = real_reports()


def beyond_the_model(report) -> bool:
    """The overall availability of the report is above what ITU-R P.618 (each leg to 99.999 %) allows: only the printed weather."""
    if report.has("Link Input Parameters", "Overall availability (average year)"):
        overall = report.number("Link Input Parameters", "Overall availability (average year)")
    else:  # своя доступность у каждой линии (отчёт 92): общая — их произведение
        overall = report.number("Link Input Parameters", "Availability (average year)") * report.number("Link Input Parameters", "Availability (average year)", 1) / 100
    return overall > 99.99 and not is_loading_plan(report)


def link_is_hopeless(report) -> bool:
    """SatMaster printed margins of tens of decibels below zero: the link cannot be closed by any power (interference-limited)."""
    return any(report.number("Totals per Carrier (End-to-End)", "Excess margin", i) < -20 for i in range(3))


def link_does_not_close(report) -> bool:
    """SatMaster stopped at the power of the transponder and printed a negative margin: its availability split is arbitrary."""
    return any(report.number("Totals per Carrier (End-to-End)", "Excess margin", i) < -0.005 for i in range(3))


@pytest.mark.skipif(not REAL, reason="data/**/*.html (SatMaster reports) are not present")
@pytest.mark.parametrize("path", REAL, ids=lambda p: p.name)
def test_satmaster_c_over_im_is_the_law_of_type_input_back_off_and_band(path):
    """The C/IM SatMaster prints (its AUTO value) follows from the amplifier type, the input back-off and the band alone."""
    report = parse_report(path.read_text(encoding="utf-8", errors="replace"))
    kind = report.cell("Satellite Input Parameters", "Transponder type").strip().upper()
    band = band_of(report.number("Link Input Parameters", "Frequency", 1))
    ibo = report.number("Uplink Calculation", "Transponder input back-off (total)")
    printed = report.number("Downlink Calculation", "C/IM")
    assert c_over_im_at_ibo_db(ibo, kind, band) == pytest.approx(printed, abs=0.01)


@pytest.mark.skipif(not REAL, reason="data/**/*.html (SatMaster reports) are not present")
@pytest.mark.parametrize("path", REAL, ids=lambda p: p.name)
class TestRealReports:
    """Every report of data/: the budget agrees with SatMaster row by row, then the whole program finds its power."""

    def load(self, path):
        return parse_report(path.read_text(encoding="utf-8", errors="replace"))

    @staticmethod
    def hpa_difference_db(report, comparison):
        reported = report.number("Earth Station Power Requirements", "Required HPA power")
        return 10 * math.log10(comparison.response.station_power.hpa_power_w / reported)

    def test_bookkeeping_with_the_printed_weather(self, path):
        """SatMaster's attenuations are fed in: the budget formulas alone, to the rounding of the printed values."""
        comparison = compare(self.load(path), "printed")
        assert len(comparison.rows) > 150
        assert comparison.mismatches == [], [(r.label, r.column, r.reported, r.ours) for r in comparison.mismatches]

    def test_itu_weather_with_the_split_of_satmaster(self, path):
        report = self.load(path)
        if beyond_the_model(report):
            with pytest.raises(ReportError, match="above 99.99"):
                compare(report, "itu")
            return
        if link_is_hopeless(report):
            hopeless = compare(report, "itu")  # like SatMaster the program prints the best it can: a negative margin, not an error
            assert not hopeless.response.link_works and any(n.code == "link.unreachable" for n in hopeless.response.validity)
            return
        comparison = compare(report, "itu")
        if is_loading_plan(report):
            # число несущих задано: мощность — из плана загрузки (1/N), доступность SatMaster доходит до 99.9996 %, у нас до 99.99 %
            assert abs(self.hpa_difference_db(report, comparison)) < 0.1
            assert any(a.key == "transponder.load_plan" for a in comparison.response.assumptions)
        elif any("делим доступность сами" in note for note in comparison.notes) or link_does_not_close(report):
            # доля SatMaster вне области ITU-R P.618 (> 99.999 %) или связь не замыкается: погодные строки несравнимы
            assert abs(self.hpa_difference_db(report, comparison)) < 0.3
        else:
            assert comparison.mismatches == [], [(r.label, r.column, r.reported, r.ours) for r in comparison.mismatches]

    def test_the_whole_program_finds_the_power_of_satmaster(self, path):
        """Our own availability split, our ITU-R weather: the uplink HPA power within 0.12 dB of the report."""
        report = self.load(path)
        if beyond_the_model(report):
            with pytest.raises(ReportError, match="above 99.99"):
                compare(report, "sized")
            return
        if link_is_hopeless(report):
            hopeless = compare(report, "sized")  # like SatMaster the program prints the best it can: a negative margin, not an error
            assert not hopeless.response.link_works and any(n.code == "link.unreachable" for n in hopeless.response.validity)
            return
        comparison = compare(report, "sized")
        assert self.hpa_difference_db(report, comparison) == pytest.approx(0.0, abs=0.12)
        if is_loading_plan(report):
            assert comparison.response.space_segment.power_used_pct == pytest.approx(report.number("Space Segment Utilization", "Percentage transponder power used"), abs=0.01)

