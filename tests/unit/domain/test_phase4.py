import math

import pytest

from app.domain.amplifier import Amplifier
from app.domain.antenna import Antenna
from app.domain.earth_station import GroundLocation, ReceiveChain, StationLosses, TransmitChain
from app.domain.interference import Contribution, FixedInterference
from app.domain.link_budget import Downlink, LinkBudget, Uplink
from app.domain.propagation import LinkGeometry, PathLoss, PropagationConditions
from app.domain.satellite import Satellite
from app.domain.units import Angle, Distance, Frequency, Power, Temperature
from app.domain.waveform import Dvbs2Catalog, Waveform

C = 299792458.0


class FixedLossModel:
    def path_loss(self, frequency, geometry, site, conditions, antenna) -> PathLoss:
        return PathLoss(200.0, 0.0, 0.0, 0.0)


@pytest.fixture
def waveform():
    return Waveform(Dvbs2Catalog().get("QPSK", "3/4"), Frequency.from_mhz(36))


def make_station(tx_pointing=0.0, tx_pol=0.0, rx_pointing=0.0, rx_pol=0.0):
    return (
        GroundLocation(55.75, 37.62, Distance(200)),
        TransmitChain(Power(100), 1.5, Antenna(Distance(3.7)), Angle(tx_pointing), Angle(tx_pol)),
        ReceiveChain(Antenna(Distance(1.8)), 1.2, 0.5, Temperature(35.0), Angle(rx_pointing), Angle(rx_pol)),
    )


class TestStationLosses:
    def test_total(self):
        assert StationLosses(0.7, 0.1).total_db == pytest.approx(0.8)

    def test_defaults_are_zero(self):
        loss = make_station()[1].losses(Frequency.from_ghz(14))
        assert loss.pointing_db == 0.0 and loss.polarization_db == 0.0

    def test_pointing_loss_matches_gaussian_beam_formula(self):
        # θ3dB = 70·λ/D ; L = 12·(err/θ3dB)²
        beamwidth = 70 * (C / 14e9) / 3.7
        expected = 12 * (0.1 / beamwidth) ** 2
        loss = make_station(tx_pointing=0.1)[1].losses(Frequency.from_ghz(14))
        assert loss.pointing_db == pytest.approx(expected, rel=1e-9)
        assert loss.pointing_db == pytest.approx(0.731, abs=0.001)

    def test_polarization_loss_matches_formula(self):
        # L = -20·log10(cos θ): 5° → 0.0331 dB
        loss = make_station(rx_pol=5.0)[2].losses(Frequency.from_ghz(12))
        assert loss.polarization_db == pytest.approx(-20 * math.log10(math.cos(math.radians(5))))
        assert loss.polarization_db == pytest.approx(0.0331, abs=0.0002)

    def test_larger_antenna_has_narrower_beam_and_larger_loss_for_same_error(self):
        small = Antenna(Distance(1.2)).pointing_loss_db(Frequency.from_ghz(12), Angle(0.1))
        large = Antenna(Distance(3.7)).pointing_loss_db(Frequency.from_ghz(12), Angle(0.1))
        assert large > small

    def test_error_outside_main_lobe_rejected(self):
        with pytest.raises(ValueError, match="Pointing error"):
            make_station(tx_pointing=1.0)[1].losses(Frequency.from_ghz(14))


class TestAmplifier:
    def test_recommended_ibo_for_modcod(self):
        point = Amplifier(Power(100), "TWTA").operating_point(Dvbs2Catalog().get("QPSK", "3/4"))
        # DVB-S2 QPSK 3/4: IBO 1.0 dB → TWTA OBO 0.5 dB → 20 − 0.5 = 19.5 dBW
        assert point.ibo_db == 1.0
        assert point.obo_db == pytest.approx(0.5)
        assert point.output_power.dbw == pytest.approx(19.5)
        assert point.output_power.watts == pytest.approx(89.125, abs=0.001)

    def test_higher_order_modulation_backs_off_more(self):
        catalog = Dvbs2Catalog()
        qpsk = Amplifier(Power(100)).operating_point(catalog.get("QPSK", "3/4"))
        apsk = Amplifier(Power(100)).operating_point(catalog.get("16APSK", "3/4"))
        assert apsk.output_power.watts < qpsk.output_power.watts

    def test_manual_ibo_overrides_recommendation(self):
        point = Amplifier(Power(100), "SSPA", ibo_db=3.0).operating_point(Dvbs2Catalog().get("QPSK", "3/4"))
        assert point.ibo_db == 3.0
        assert point.obo_db == pytest.approx(2.5)  # SSPA: IBO 3.0 → OBO 2.5
        assert point.kind == "SSPA"

    def test_interpolates_between_table_points(self):
        point = Amplifier(Power(100), "TWTA", ibo_db=1.25).operating_point(Dvbs2Catalog().get("QPSK", "3/4"))
        assert point.obo_db == pytest.approx(0.65)  # между 0.5 (IBO 1.0) и 0.8 (IBO 1.5)

    def test_unknown_amplifier_type(self):
        with pytest.raises(ValueError, match="Unknown amplifier type"):
            Amplifier(Power(100), "KLYSTRON").operating_point(Dvbs2Catalog().get("QPSK", "3/4"))

    def test_negative_ibo_rejected(self):
        with pytest.raises(ValueError):
            Amplifier(Power(100), "TWTA", ibo_db=-1.0)


class TestInterference:
    def build(self, waveform, interference=(), station_args=None):
        location, tx, rx = make_station(**(station_args or {}))
        from app.domain.earth_station import EarthStation

        station = EarthStation(location, tx, rx)
        satellite = Satellite(51.5, 50.0, 3.0)
        return LinkBudget(
            Uplink(station, satellite, Frequency.from_ghz(14)),
            Downlink(station, satellite, Frequency.from_ghz(12)),
            waveform,
            PropagationConditions(99.9),
            FixedLossModel(),
            LinkGeometry(Angle(30), Distance.from_km(38000)),
            interference,
        )

    def test_no_interference_has_two_contributions(self, waveform):
        result = self.build(waveform).calculate()
        assert [c.name for c in result.contributions] == ["Uplink", "Downlink"]

    def test_interference_lowers_total_cn(self, waveform):
        base = self.build(waveform).calculate().cn_db
        with_asi = self.build(waveform, (FixedInterference("ASI", 25.0),)).calculate().cn_db
        assert with_asi < base

    def test_total_is_inverse_sum_of_all_contributions(self, waveform):
        result = self.build(
            waveform, (FixedInterference("ASI up", 30.0), FixedInterference("Intermod", 24.0))
        ).calculate()
        expected = -10 * math.log10(sum(10 ** (-c.cn_db / 10) for c in result.contributions))
        assert result.cn_db == pytest.approx(expected)
        assert [c.name for c in result.contributions][2:] == ["ASI up", "Intermod"]

    def test_weak_interference_dominates(self, waveform):
        result = self.build(waveform, (FixedInterference("Jammer", 5.0),)).calculate()
        assert result.cn_db == pytest.approx(5.0, abs=0.5)

    def test_empty_name_rejected(self):
        with pytest.raises(ValueError):
            FixedInterference(" ", 20.0)

    def test_non_finite_rejected(self):
        with pytest.raises(ValueError):
            FixedInterference("x", float("nan"))

    def test_leg_losses_reduce_leg_cn(self, waveform):
        clean = self.build(waveform).calculate()
        mispointed = self.build(waveform, station_args={"tx_pointing": 0.1, "rx_pol": 5.0}).calculate()
        assert mispointed.uplink.cn_db == pytest.approx(clean.uplink.cn_db - 0.731, abs=0.002)
        assert mispointed.downlink.cn_db == pytest.approx(clean.downlink.cn_db - 0.0331, abs=0.001)
        assert mispointed.uplink.losses.pointing_db == pytest.approx(0.731, abs=0.001)
        assert Contribution("Uplink", 1.0).name == "Uplink"
