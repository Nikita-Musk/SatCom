"""Carrier-in-carrier (7.4): CDM-760 degradation model, level ratio from the budget and modem limits."""
import math

import pytest

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.validity import validity_notes
from app.calculations.cnc import (
    CNC_BASE_DEGRADATION_DB,
    cnc_base_degradation_db,
    cnc_degradation_db,
    cnc_support_reasons,
    symbol_rate_ratio,
)
from app.domain.antenna import Antenna
from app.domain.carrier_budget import (
    AvailabilityTarget,
    CarrierBudget,
    CarrierInCarrierSpec,
    CarrierSpec,
    DownlinkSpec,
    InterferenceDensities,
    StationSite,
    TransponderSpec,
    UplinkSpec,
)
from app.domain.earth_station import GroundLocation
from app.domain.modem import Modem
from app.domain.propagation import PathLoss
from app.domain.units import Distance, Frequency
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog, ModCod
from app.schemas.budget import BudgetRequest

DELTA0 = {
    "QPSK": 0.3,
    "8PSK": 0.3,
    "16APSK": 0.4,
    "32APSK": 0.5,
    "64APSK": 0.6,
    "128APSK": 0.7,
    "256APSK": 0.8,
}


class TestCncFormulas:
    @pytest.mark.parametrize("modulation,delta0", sorted(DELTA0.items()))
    def test_at_zero_ratio_delta_is_delta0(self, modulation, delta0):
        assert CNC_BASE_DEGRADATION_DB[modulation] == delta0
        assert cnc_base_degradation_db(modulation) == delta0
        assert cnc_degradation_db(modulation, 0.0) == pytest.approx(delta0)

    @pytest.mark.parametrize("modulation,delta0", sorted(DELTA0.items()))
    @pytest.mark.parametrize("r", [-7.0, -3.0, -0.1])
    def test_negative_ratio_keeps_delta0(self, modulation, delta0, r):
        assert cnc_degradation_db(modulation, r) == pytest.approx(delta0)

    @pytest.mark.parametrize("modulation", sorted(DELTA0))
    def test_degradation_is_monotonic_in_r(self, modulation):
        rs = [x * 0.5 for x in range(-14, 15)]
        values = [cnc_degradation_db(modulation, r) for r in rs]
        assert all(b >= a for a, b in zip(values, values[1:]))
        positive = [r for r in rs if r >= 0]
        pos_values = [cnc_degradation_db(modulation, r) for r in positive]
        assert all(b > a for a, b in zip(pos_values, pos_values[1:]))
        assert cnc_degradation_db(modulation, 5.0) - cnc_degradation_db(modulation, 0.0) == pytest.approx(0.15)

    def test_unknown_modulation_is_rejected_by_formula_and_reported_by_limits(self):
        with pytest.raises(ValueError):
            cnc_degradation_db("8APSK", 0.0)
        reasons = cnc_support_reasons("8APSK", 0.0, 10e6, 10e6, 240.0)
        assert len(reasons) == 1 and "8APSK" in reasons[0]

    @pytest.mark.parametrize(
        "r,own_rs,other_rs,delay_ms,supported",
        [
            (0.0, 10e6, 10e6, 240.0, True),
            (7.0, 10e6, 10e6, 240.0, True),
            (-7.0, 10e6, 10e6, 240.0, True),
            (8.0, 10e6, 10e6, 240.0, False),
            (-8.0, 10e6, 10e6, 240.0, False),
            (0.0, 10e6, 30e6, 240.0, True),
            (0.0, 10e6, 30.01e6, 240.0, False),
            (0.0, 30e6, 10e6, 240.0, True),
            (0.0, 30.01e6, 10e6, 240.0, False),
            (0.0, 10e6, 10e6, 0.0, True),
            (0.0, 10e6, 10e6, 300.0, True),
            (0.0, 10e6, 10e6, -0.1, False),
            (0.0, 10e6, 10e6, 300.1, False),
        ],
    )
    def test_limits(self, r, own_rs, other_rs, delay_ms, supported):
        reasons = cnc_support_reasons("QPSK", r, own_rs, other_rs, delay_ms)
        assert (not reasons) is supported

    def test_symbol_rate_ratio_is_symmetric(self):
        assert symbol_rate_ratio(10.0, 30.0) == pytest.approx(3.0)
        assert symbol_rate_ratio(30.0, 10.0) == pytest.approx(3.0)


class NoRainPropagation:
    """Simple propagation model: fixed gas attenuation on both legs, no rain fade."""

    GAS_DB = 0.4

    def clear_sky_loss(self, frequency, geometry, site, conditions, antenna):
        return PathLoss(0.0, self.GAS_DB, 0.0, self.GAS_DB)

    def path_loss(self, frequency, geometry, site, conditions, antenna):
        return PathLoss(0.0, self.GAS_DB, 0.0, self.GAS_DB)

    def surface_temperature_k(self, site):
        return 290.0

    def topographic_altitude_m(self, latitude_deg, longitude_deg):
        return 0.0

    def rain_cross_polar_discrimination_db(self, frequency, geometry, conditions, rain_attenuation_db):
        return math.inf


LOCATION = GroundLocation(0.0, 51.5, Distance(0.0))
DENSITIES = InterferenceDensities.none()
CATALOG = Dvbs2xCatalog()


def make_budget(
    modulation="QPSK",
    fec_rate="3/4",
    carrier_in_carrier: CarrierInCarrierSpec | None = None,
    modcod: ModCod | None = None,
    symbol_rate_sps: float | None = None,
) -> CarrierBudget:
    up_site = StationSite(LOCATION, Frequency.from_ghz(14), Antenna(Distance(3.0), 0.65), coupling_loss_db=0.5)
    down_site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8), 0.65), coupling_loss_db=0.3)
    mc = modcod or CATALOG.get(modulation, fec_rate)
    carrier = (
        CarrierSpec.from_symbol_rate(mc, symbol_rate_sps, carrier_in_carrier=carrier_in_carrier, system_margin_db=0.5)
        if symbol_rate_sps is not None
        else CarrierSpec(mc, 20e6, carrier_in_carrier=carrier_in_carrier, system_margin_db=0.5)
    )
    return CarrierBudget(
        uplink=UplinkSpec(up_site, DENSITIES, math.inf, hpa_output_backoff_db=1.0),
        downlink=DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
        satellite_longitude_deg=51.5,
        transponder=TransponderSpec(
            sfd_reference_dbw_m2=-85.0,
            g_over_t_reference_db_k=0.0,
            g_over_t_uplink_db_k=3.0,
            eirp_saturation_dbw=50.0,
            bandwidth=Frequency.from_mhz(72),
            obo_total_db=3.0,
            c_over_im_db=None,
            ibo_total_db=8.0,
            carrier_count=2,
        ),
        carrier=carrier,
        availability=AvailabilityTarget(99.5, 99.8),
        propagation=NoRainPropagation(),
    )


EIRP_UP = 62.0


def budget_with_r(modulation, fec_rate, r_target, **cnc_kw) -> tuple[CarrierBudget, float]:
    plain = make_budget(modulation, fec_rate).evaluate(EIRP_UP, 0.2)
    own_eirp_down = plain.case("Clear").downlink.eirp_per_carrier_dbw
    cnc = CarrierInCarrierSpec(other_downlink_eirp_dbw=own_eirp_down + r_target, **cnc_kw)
    budget = make_budget(modulation, fec_rate, carrier_in_carrier=cnc)
    return budget, own_eirp_down


def modulation_fec(modulation: str) -> str:
    return {"QPSK": "3/4", "8PSK": "3/4", "16APSK": "3/4", "32APSK": "3/4", "64APSK": "4/5", "128APSK": "3/4", "256APSK": "3/4"}[modulation]


class TestCncInDomainBudget:
    @pytest.mark.parametrize("modulation,delta0", sorted(DELTA0.items()))
    def test_required_es_n0_rises_by_exactly_delta(self, modulation, delta0):
        fec = modulation_fec(modulation)
        plain = make_budget(modulation, fec).evaluate(EIRP_UP, 0.2)
        budget, own_eirp_down = budget_with_r(modulation, fec, 4.0)
        result = budget.evaluate(EIRP_UP, 0.2)
        expected_delta = delta0 + 0.03 * 4.0
        for name in ("Clear", "Rain Up", "Rain Dn"):
            base_case = plain.case(name).end_to_end
            cnc_case = result.case(name).end_to_end
            assert cnc_case.cnc_level_ratio_db == pytest.approx(4.0)
            assert cnc_case.cnc_degradation_db == pytest.approx(expected_delta)
            assert cnc_case.required_es_over_nio_db - base_case.required_es_over_nio_db == pytest.approx(expected_delta)
            assert base_case.excess_margin_db - cnc_case.excess_margin_db == pytest.approx(expected_delta)
            # деградация идёт в требуемый Es/N0, а не в шум: принятое C/(N+I) и потери прежние
            assert cnc_case.c_over_ni_db == pytest.approx(base_case.c_over_ni_db)
            assert cnc_case.net_es_over_nio_db == pytest.approx(base_case.net_es_over_nio_db)
        assert result.cnc_supported

    @pytest.mark.parametrize("r,delta_offset", [(0.0, 0.0), (-5.0, 0.0), (-20.0, 0.0), (5.0, 0.15)])
    def test_delta_depends_on_r_sign(self, r, delta_offset):
        budget, _ = budget_with_r("16APSK", "3/4", r)
        result = budget.evaluate(EIRP_UP, 0.2)
        end = result.case("Clear").end_to_end
        assert end.cnc_level_ratio_db == pytest.approx(r)
        assert end.cnc_degradation_db == pytest.approx(0.4 + delta_offset)

    def test_ratio_r_is_taken_from_budget_levels(self):
        plain = make_budget("QPSK", "3/4").evaluate(EIRP_UP, 0.2)
        own_eirp_down = plain.case("Clear").downlink.eirp_per_carrier_dbw
        budget = make_budget("QPSK", "3/4", CarrierInCarrierSpec(other_downlink_eirp_dbw=own_eirp_down + 2.5))
        result = budget.evaluate(EIRP_UP, 0.2)
        up_case = result.case("Clear").end_to_end
        assert up_case.cnc_level_ratio_db == pytest.approx(2.5)
        # рост собственного EIRP uplink поднимает свой уровень на демодуляторе и снижает r
        stronger = budget.evaluate(EIRP_UP + 3.0, 0.2).case("Clear")
        assert stronger.end_to_end.cnc_level_ratio_db == pytest.approx(2.5 - (stronger.downlink.eirp_per_carrier_dbw - plain.case("Clear").downlink.eirp_per_carrier_dbw))
        # уровень собственной несущей на входе демодулятора — из бюджета (путь downlink общий у обеих несущих)
        own_rx = budget._demodulator_level_dbw(stronger.downlink.eirp_per_carrier_dbw, stronger.downlink.attenuation)
        other_rx = budget._demodulator_level_dbw(own_eirp_down + 2.5, stronger.downlink.attenuation)
        assert other_rx - own_rx == pytest.approx(stronger.end_to_end.cnc_level_ratio_db)

    @pytest.mark.parametrize("r", [8.0, -8.0])
    def test_r_outside_7_gives_unsupported_note_and_impossible_link_not_error(self, r):
        budget, _ = budget_with_r("QPSK", "3/4", r)
        result = budget.evaluate(EIRP_UP, 0.2)  # не бросает ValueError
        assert not result.cnc_supported
        assert any(f"{r:+.2f}" in reason for reason in result.cnc_unsupported_reasons)
        assert math.isinf(result.feasible_margin_db) and result.feasible_margin_db < 0
        assert math.isinf(result.bandwidth_margin_db) and result.bandwidth_margin_db < 0
        notes = validity_notes(budget, result, ())
        warnings = [n for n in notes if n.code == "carrier.cnc_unsupported"]
        assert len(warnings) == 1 and warnings[0].severity == "warning"
        assert "CnC не поддерживается" in warnings[0].message and f"{r:+.2f}" in warnings[0].message
        assert any(n.code == "carrier.cnc" and n.severity == "info" for n in notes)

    @pytest.mark.parametrize("r", [7.0, -7.0])
    def test_boundary_7_db_is_supported(self, r):
        budget, _ = budget_with_r("QPSK", "3/4", r)
        result = budget.evaluate(EIRP_UP, 0.2)
        assert result.cnc_supported
        assert not [n for n in validity_notes(budget, result, ()) if n.code == "carrier.cnc_unsupported"]

    @pytest.mark.parametrize("factor", [3.1, 1 / 3.1])
    def test_symbol_rate_ratio_above_3_to_1_is_unsupported(self, factor):
        own_rs = make_budget("QPSK", "3/4").carrier.symbol_rate_sps
        budget, _ = budget_with_r("QPSK", "3/4", 0.0, other_symbol_rate_sps=own_rs * factor)
        result = budget.evaluate(EIRP_UP, 0.2)
        assert not result.cnc_supported
        notes = validity_notes(budget, result, ())
        assert any(n.code == "carrier.cnc_unsupported" and "символьных скоростей" in n.message for n in notes)

    @pytest.mark.parametrize("delay_ms", [-1.0, 305.0])
    def test_loop_delay_outside_0_300_ms_is_unsupported(self, delay_ms):
        budget, _ = budget_with_r("QPSK", "3/4", 0.0, loop_delay_ms=delay_ms)
        result = budget.evaluate(EIRP_UP, 0.2)
        assert not result.cnc_supported
        assert any("задержка" in r for r in result.cnc_unsupported_reasons)

    def test_loop_delay_auto_from_budget_geometry_is_round_trip(self):
        budget, _ = budget_with_r("QPSK", "3/4", 0.0, loop_delay_ms=None)
        result = budget.evaluate(EIRP_UP, 0.2)
        expected_ms = (result.uplink_general.delay_s + result.downlink_general.delay_s) * 1000.0
        assert budget._cnc_loop_delay_ms(budget.carrier.carrier_in_carrier) == pytest.approx(expected_ms)
        assert 200.0 < expected_ms < 300.0
        assert result.cnc_supported

    def test_unsupported_cnc_modulation_gives_note_without_error(self):
        budget, _ = budget_with_r("8APSK", "5/9-L", 0.0)
        result = budget.evaluate(EIRP_UP, 0.2)
        assert not result.cnc_supported
        assert any(n.code == "carrier.cnc_unsupported" for n in validity_notes(budget, result, ()))

    def test_without_cnc_nothing_changes(self):
        budget = make_budget("QPSK", "3/4")
        assert budget.carrier.carrier_in_carrier is None
        result = budget.evaluate(EIRP_UP, 0.2)
        assert result.cnc_supported and result.cnc_unsupported_reasons == ()
        for case in result.cases:
            end = case.end_to_end
            assert end.cnc_level_ratio_db is None and end.cnc_degradation_db is None
            assert end.required_es_over_nio_db == budget.carrier.required_es_n0_db
            assert end.excess_margin_db == end.net_es_over_nio_db - end.required_es_over_nio_db
        assert not [n for n in validity_notes(budget, result, ()) if n.code.startswith("carrier.cnc")]

    def test_sized_budget_accounts_for_cnc_degradation(self):
        plain = make_budget("QPSK", "3/4")
        plain_eirp, _ = plain.size_uplink_eirp()
        # чужой уровень задан так, что при подборе мощности r остаётся малым и CnC поддерживается
        cnc = CarrierInCarrierSpec(other_downlink_eirp_dbw=plain.evaluate(plain_eirp + 1.0).case("Clear").downlink.eirp_per_carrier_dbw)
        sized_budget = make_budget("QPSK", "3/4", carrier_in_carrier=cnc)
        result = sized_budget.sized()
        assert result.cnc_supported
        assert result.worst_excess_margin_db == pytest.approx(0.0, abs=1e-3)
        assert result.case("Clear").end_to_end.cnc_degradation_db > 0.2


class _StaticModems:
    def __init__(self, modem: Modem):
        self._modem = modem

    def get(self, modem_id: int) -> Modem | None:
        return self._modem if modem_id == self._modem.id else None

    def list_modems(self) -> list[Modem]:
        return [self._modem]

    def get_by_name(self, name: str) -> Modem | None:
        return self._modem if name == self._modem.name else None

    def save(self, modem: Modem) -> Modem:
        return modem


def make_request(**carrier_extra) -> BudgetRequest:
    return BudgetRequest.model_validate(
        {
            "uplink": {
                "site": {"latitude_deg": 0.0, "longitude_deg": 50.0, "altitude_m": 0.0, "frequency_ghz": 14.0, "antenna_diameter_m": 3.0},
                "hpa_output_backoff_db": 1.0,
                "eirp_dbw": EIRP_UP,
            },
            "downlink": {
                "site": {"latitude_deg": 1.0, "longitude_deg": 53.0, "altitude_m": 0.0, "frequency_ghz": 12.0, "antenna_diameter_m": 1.8},
                "antenna_noise_temperature_k": 40.0,
                "lnb_noise_figure_db": 1.0,
            },
            "satellite": {
                "longitude_deg": 51.5,
                "transponder": {
                    "sfd_reference_dbw_m2": -85.0,
                    "g_over_t_uplink_db_k": 3.0,
                    "eirp_saturation_dbw": 50.0,
                    "bandwidth_mhz": 72.0,
                    "ibo_total_db": 8.0,
                    "obo_total_db": 3.0,
                    "carriers": 1,
                    "c_over_im_for_lone_carrier": False,
                },
            },
            "carrier": {"standard": "DVB-S2", "modulation": "QPSK", "fec_rate": "3/4", "information_rate_mbps": 20.0, **carrier_extra},
            "availability": {"overall_pct": 99.5, "uplink_pct": 99.8},
        }
    )


class TestCncThroughUseCase:
    def setup_method(self):
        self.use_case = CalculateCarrierBudget(lambda _v: NoRainPropagation(), Dvbs2Catalog(), extended_catalog=CATALOG)

    def test_without_cnc_response_is_unchanged(self):
        plain = self.use_case.execute(make_request())
        explicit_off = self.use_case.execute(make_request(carrier_in_carrier=False))
        assert plain.model_dump() == explicit_off.model_dump()
        assert plain.derived.required_es_n0_db == pytest.approx(4.03)
        assert all(c.end_to_end.cnc_degradation_db is None for c in plain.cases)

    def test_modem_threshold_gets_delta0_of_its_modulation(self):
        modem = Modem(
            name="Test modem",
            manufacturer="Test",
            modcods=(
                ModCod("QPSK", "3/4", 1.45, 6.4),
                ModCod("16APSK", "3/4", 2.9, 11.7),
            ),
            id=7,
        )
        use_case = CalculateCarrierBudget(lambda _v: NoRainPropagation(), Dvbs2Catalog(), modems=_StaticModems(modem))
        for modulation, fec, threshold, delta0 in (("QPSK", "3/4", 6.4, 0.3), ("16APSK", "3/4", 11.7, 0.4)):
            req = make_request(modem_id=7, modulation=modulation, fec_rate=fec)
            base = use_case.execute(req)
            assert base.derived.required_es_n0_db == pytest.approx(threshold, abs=0.01)
            plain_run = use_case.run(req)
            own_eirp_down = plain_run.result.case("Clear").downlink.eirp_per_carrier_dbw

            at_zero = use_case.execute(make_request(
                modem_id=7, modulation=modulation, fec_rate=fec,
                carrier_in_carrier=True, cnc_other_downlink_eirp_dbw=own_eirp_down,
            ))
            assert at_zero.derived.required_es_n0_db == pytest.approx(threshold + delta0, abs=0.01)

            at_plus4 = use_case.execute(make_request(
                modem_id=7, modulation=modulation, fec_rate=fec,
                carrier_in_carrier=True, cnc_other_downlink_eirp_dbw=own_eirp_down + 4.0,
            ))
            assert at_plus4.derived.required_es_n0_db == pytest.approx(threshold + delta0 + 0.12, abs=0.01)
            assert at_plus4.cases[0].end_to_end.cnc_level_ratio_db == pytest.approx(4.0)

    def test_typed_threshold_also_gets_cnc_degradation(self):
        base = self.use_case.execute(make_request(required_es_n0_db=5.0))
        plain_run = self.use_case.run(make_request(required_es_n0_db=5.0))
        own_eirp_down = plain_run.result.case("Clear").downlink.eirp_per_carrier_dbw
        cnc = self.use_case.execute(make_request(
            required_es_n0_db=5.0, carrier_in_carrier=True, cnc_other_downlink_eirp_dbw=own_eirp_down + 5.0
        ))
        assert cnc.derived.required_es_n0_db == pytest.approx(5.0 + 0.3 + 0.15, abs=0.01)
        assert base.derived.required_es_n0_db == pytest.approx(5.0)

    @pytest.mark.parametrize("r", [8.0, -8.0])
    def test_api_level_r_plus_minus_8_returns_validity_note_not_422_and_link_not_works(self, r):
        base_run = self.use_case.run(make_request())
        own_eirp_down = base_run.result.case("Clear").downlink.eirp_per_carrier_dbw
        response = self.use_case.execute(make_request(
            carrier_in_carrier=True, cnc_other_downlink_eirp_dbw=own_eirp_down + r
        ))
        assert response.link_works is False
        notes = [n for n in response.validity if n.code == "carrier.cnc_unsupported"]
        assert len(notes) == 1 and notes[0].severity == "warning" and "CnC не поддерживается" in notes[0].message

    @pytest.mark.parametrize("extra", [
        {"cnc_loop_delay_ms": 310.0},
        {"cnc_loop_delay_ms": -5.0},
        {"cnc_other_symbol_rate_msps": 80.0},
    ])
    def test_api_level_limit_violations_give_notes_not_422(self, extra):
        response = self.use_case.execute(make_request(carrier_in_carrier=True, **extra))
        assert response.link_works is False
        assert any("CnC не поддерживается" in n.message and n.severity == "warning" for n in response.validity)
