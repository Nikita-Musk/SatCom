"""The CnC network (phase 7.4): the pair A ↔ B on ONE frequency — the transponder band counts once,
the power is the sum of the two carriers; the level ratio r and the CDM-760 degradation come from the budgets."""
import pytest
from pydantic import ValidationError

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.calculate_network import CalculateNetwork
from app.calculations.cnc import CNC_BASE_DEGRADATION_DB
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.schemas.network import NetworkRequest

TRANSPONDER = {"sfd_reference_dbw_m2": -85.0, "g_over_t_uplink_db_k": 2.5, "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0}

A = {"name": "A", "latitude_deg": 5.0, "longitude_deg": 35.0, "antenna_diameter_m": 1.8, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5}
# the same station beside A: equal levels give r = 0 dB exactly
B = dict(A, name="B")
HUB = dict(A, name="HUB", antenna_diameter_m=3.7, station_type="HUB")
VSAT = dict(A, name="VSAT", antenna_diameter_m=0.45)


def carrier(rate, modcod=None):
    data = {"standard": "DVB-S2", "information_rate_mbps": rate}
    if modcod is not None:
        data.update(modulation=modcod[0], fec_rate=modcod[1])
    return data


def cnc_data(modcod_ab=None, modcod_ba=None, a=A, b=B, rate_ab=2.0, rate_ba=2.0, links=2):
    """The pair A ↔ B on one frequency (both directions by default, the CnC pair)."""
    all_links = [
        {"source": a["name"], "destination": b["name"], "carrier": carrier(rate_ab, modcod_ab)},
        {"source": b["name"], "destination": a["name"], "carrier": carrier(rate_ba, modcod_ba)},
    ]
    return {
        "topology": "cnc",
        "task": "rates_given",
        "satellite": {"longitude_deg": 42.0, "transponder": TRANSPONDER},
        "stations": [a, b],
        "links": all_links[:links],
        "availability": {"overall_pct": 99.5},
    }


@pytest.fixture(scope="module")
def network():
    return CalculateNetwork(CalculateCarrierBudget(ItuPropagationModel, Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog()))


def calculate(network, data):
    return network.execute(NetworkRequest.model_validate(data))


@pytest.fixture(scope="module")
def pair(network):
    return calculate(network, cnc_data(modcod_ab=("16APSK", "3/4"), modcod_ba=("16APSK", "3/4")))


@pytest.fixture(scope="module")
def unbalanced(network):
    return calculate(network, cnc_data(modcod_ab=("16APSK", "3/4"), modcod_ba=("16APSK", "3/4"), rate_ab=4.0, rate_ba=2.0))


@pytest.fixture(scope="module")
def unsupported(network):
    """HUB 3.7 m ↔ VSAT 0.45 m: the carriers are ~8.5 dB apart, CnC works only within ±7 dB."""
    return calculate(network, cnc_data(a=HUB, b=VSAT))


class TestThePairOnOneFrequency:
    def test_the_band_counts_once_the_power_is_the_sum(self, unbalanced):
        t = unbalanced.transponder
        rows = unbalanced.rows
        assert t.carriers == 2
        assert t.used_bandwidth_mhz == pytest.approx(max(r.allocated_bandwidth_mhz for r in rows), abs=0.01)
        assert t.used_peb_mhz == pytest.approx(sum(r.peb_mhz for r in rows), abs=0.05)

    def test_the_saving_against_the_plain_duplex(self, unbalanced):
        rows = unbalanced.rows
        duplex = sum(r.allocated_bandwidth_mhz for r in rows)
        cnc = unbalanced.cnc
        assert cnc.cnc_bandwidth_mhz == pytest.approx(max(r.allocated_bandwidth_mhz for r in rows), abs=0.01)
        assert cnc.duplex_bandwidth_mhz == pytest.approx(duplex, abs=0.01)
        assert cnc.bandwidth_saving_mhz == pytest.approx(duplex - max(r.allocated_bandwidth_mhz for r in rows), abs=0.01)
        assert 0.0 < cnc.bandwidth_saving_pct < 100.0

    def test_every_direction_reports_ratio_degradation_and_margins(self, unbalanced):
        assert [d.direction for d in unbalanced.cnc.directions] == ["A → B", "B → A"]
        for direction, row in zip(unbalanced.cnc.directions, unbalanced.rows, strict=True):
            assert direction.margin_db == pytest.approx(row.margin_db, abs=0.05)

    def test_the_network_works(self, unbalanced):
        assert all(row.link_works for row in unbalanced.rows)
        assert unbalanced.network_works


class TestEqualLevels:
    @pytest.mark.parametrize("modcod", ["QPSK", "8PSK", "16APSK", "32APSK"])
    def test_the_ratio_is_zero_and_the_degradation_is_delta0(self, network, modcod):
        modulation = (modcod, "3/4")
        response = calculate(network, cnc_data(modcod_ab=modulation, modcod_ba=modulation))
        for direction in response.cnc.directions:
            assert direction.level_ratio_db == pytest.approx(0.0, abs=1e-6)
            assert direction.degradation_db == pytest.approx(CNC_BASE_DEGRADATION_DB[modcod], abs=1e-6)

    def test_the_price_is_the_margin_the_degradation_eats(self, pair):
        for direction in pair.cnc.directions:
            assert direction.margin_db == pytest.approx(0.0, abs=0.05)
            assert direction.margin_plain_db == pytest.approx(direction.degradation_db, abs=0.05)
            assert direction.margin_plain_db - direction.margin_db == pytest.approx(direction.degradation_db, abs=0.05)

    def test_the_degradation_grows_with_the_ratio(self, unbalanced):
        # B → A is the weaker carrier: the stronger partner sits on its frequency, r > 0, the slope is 0.03 dB/dB
        weaker = next(d for d in unbalanced.cnc.directions if d.direction == "B → A")
        stronger = next(d for d in unbalanced.cnc.directions if d.direction == "A → B")
        assert weaker.level_ratio_db > 0.0
        assert stronger.level_ratio_db == pytest.approx(-weaker.level_ratio_db, abs=0.05)
        expected = CNC_BASE_DEGRADATION_DB["16APSK"] + 0.03 * weaker.level_ratio_db
        assert weaker.degradation_db == pytest.approx(expected, abs=0.01)


class TestUnsupportedOutside7dB:
    def test_the_network_does_not_work(self, unsupported):
        assert not unsupported.network_works
        assert all(not row.link_works for row in unsupported.rows)

    def test_the_note_is_reported(self, unsupported):
        assert any(note.code.endswith("carrier.cnc_unsupported") for note in unsupported.validity)
        assert any("CnC не поддерживается" in note for note in unsupported.notes)
        assert any(
            note.severity == "warning" and note.code.endswith("carrier.cnc_unsupported") for note in unsupported.validity
        )

    def test_the_ratio_is_outside_the_limits(self, unsupported):
        for direction in unsupported.cnc.directions:
            assert abs(direction.level_ratio_db) > 7.0


class TestOneCarrierIsThePlainBudget:
    @pytest.fixture(scope="module")
    def single(self, network):
        return calculate(network, cnc_data(modcod_ab=("QPSK", "3/4"), links=1))

    @pytest.fixture(scope="module")
    def plain(self, network):
        data = cnc_data(modcod_ab=("QPSK", "3/4"), links=1)
        data["topology"] = "point_to_point"
        return calculate(network, data)

    def test_no_cnc_without_the_pair(self, single):
        assert single.cnc is None
        assert single.transponder.carriers == 1
        assert not [note for note in single.validity if "cnc" in note.code]

    def test_the_same_rows_as_the_plain_budget(self, single, plain):
        for single_row, plain_row in zip(single.rows, plain.rows, strict=True):
            assert single_row.modcod == plain_row.modcod
            assert single_row.hpa_power_w == pytest.approx(plain_row.hpa_power_w, rel=1e-3)
            assert single_row.allocated_bandwidth_mhz == pytest.approx(plain_row.allocated_bandwidth_mhz, abs=0.01)
            assert single_row.peb_mhz == pytest.approx(plain_row.peb_mhz, abs=0.05)
            assert single_row.margin_db == pytest.approx(plain_row.margin_db, abs=0.05)

    def test_the_same_transponder_totals(self, single, plain):
        assert single.transponder.used_bandwidth_mhz == pytest.approx(plain.transponder.used_bandwidth_mhz, abs=0.01)
        assert single.transponder.used_peb_mhz == pytest.approx(plain.transponder.used_peb_mhz, abs=0.05)


class TestValidation:
    def test_one_frequency_is_required(self):
        data = cnc_data()
        data["stations"][1] = dict(data["stations"][1], tx_frequency_ghz=14.25)
        with pytest.raises(ValidationError, match="ONE frequency"):
            NetworkRequest.model_validate(data)

    def test_two_stations_are_required(self):
        data = cnc_data()
        data["stations"].append(dict(VSAT))
        with pytest.raises(ValidationError, match="pair"):
            NetworkRequest.model_validate(data)

    def test_the_pair_is_the_two_opposite_directions(self):
        data = cnc_data()
        data["links"][1] = {"source": "A", "destination": "B", "carrier": carrier(2.0)}
        with pytest.raises(ValidationError, match="same direction"):
            NetworkRequest.model_validate(data)

    def test_fill_transponder_is_not_offered_for_cnc_yet(self):
        data = cnc_data()
        data["task"] = "fill_transponder"
        with pytest.raises(ValidationError, match="fill_transponder"):
            NetworkRequest.model_validate(data)
