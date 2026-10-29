"""Required inputs, AUTO defaults and the record of what the program assumed."""
import copy
import math

import itur
import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def minimal():
    """Only the required inputs (the quick calculation)."""
    return {
        "uplink": {"site": {"latitude_deg": 5.0, "longitude_deg": 35.0, "frequency_ghz": 14.2, "antenna_diameter_m": 3.7}},
        "downlink": {"site": {"latitude_deg": 6.0, "longitude_deg": 37.0, "frequency_ghz": 11.5, "antenna_diameter_m": 2.4}},
        "satellite": {
            "longitude_deg": 42.0,
            "transponder": {
                "sfd_reference_dbw_m2": -85.0, "g_over_t_uplink_db_k": 2.5,
                "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0,
            },
        },
        "carrier": {"standard": "DVB-S2", "modulation": "QPSK", "fec_rate": "3/4", "information_rate_mbps": 10.0},
        "availability": {"overall_pct": 99.5},
    }


def single_carrier(data):
    """The same request with one carrier in the transponder (no intermodulation of other carriers)."""
    data["satellite"]["transponder"]["carriers"] = 1
    return data


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


def assumptions(body):
    return {a["key"]: a for a in body["assumptions"]}


class TestMinimalRequest:
    def test_only_the_required_inputs_are_enough(self, client):
        body = post(client, minimal())
        assert body["mode"] == "sized"
        assert body["link_works"] is True
        assert body["station_power"]["hpa_power_w"] > 0
        assert [c["name"] for c in body["cases"]] == ["Clear", "Rain Up", "Rain Dn"]

    @pytest.mark.parametrize(
        "path",
        [
            "uplink.site.latitude_deg", "uplink.site.longitude_deg", "uplink.site.frequency_ghz", "uplink.site.antenna_diameter_m",
            "downlink.site.latitude_deg", "downlink.site.longitude_deg", "downlink.site.frequency_ghz", "downlink.site.antenna_diameter_m",
            "satellite.longitude_deg", "satellite.transponder.sfd_reference_dbw_m2", "satellite.transponder.g_over_t_uplink_db_k",
            "satellite.transponder.eirp_saturation_dbw", "satellite.transponder.bandwidth_mhz",
            "carrier.standard", "carrier.modulation", "carrier.fec_rate", "carrier.information_rate_mbps", "availability.overall_pct",
        ],
    )
    def test_each_required_input_is_really_required(self, client, path):
        data = minimal()
        node = data
        *parents, leaf = path.split(".")
        for part in parents:
            node = node[part]
        del node[leaf]
        assert client.post("/api/v1/budget", json=data).status_code == 422, path

    def test_the_minimal_request_can_be_solved_for_too(self, client):
        data = minimal()
        data["solve_for"] = "uplink_power"
        assert post(client, data)["solution"]["status"] == "solved"


class TestAssumptions:
    def test_everything_chosen_automatically_is_listed(self, client):
        found = assumptions(post(client, minimal()))
        for key in (
            "uplink.polarization_tilt_deg", "uplink.antenna_efficiency", "uplink.coupling_loss_db", "uplink.mispoint_loss_db",
            "downlink.polarization_tilt_deg", "downlink.antenna_efficiency", "downlink.coupling_loss_db", "downlink.mispoint_loss_db",
            "uplink.altitude_m", "downlink.altitude_m", "uplink.hpa_type", "transponder.type",
            "uplink.station_type", "downlink.station_type", "uplink.hpa_c_over_imo_dbhz", "uplink.hpa_output_backoff_db",
            "uplink.interference.adjacent_channel", "uplink.interference.co_channel",
            "downlink.interference.adjacent_channel", "downlink.interference.co_channel",
            "downlink.antenna_noise_temperature_k", "downlink.lnb_noise_figure_db",
            "carrier.roll_off", "carrier.spacing_factor", "carrier.allocation_step_mhz",
            "carrier.implementation_loss_db", "carrier.system_margin_db",
        ):
            assert key in found, key

    def test_values_and_sources(self, client):
        found = assumptions(post(client, minimal()))
        assert found["uplink.polarization_tilt_deg"]["value"] == 45.0
        assert found["uplink.antenna_efficiency"]["value"] == pytest.approx(0.60, abs=0.005)  # Ku, передача (таблица усиления методики)
        assert found["downlink.antenna_efficiency"]["value"] == pytest.approx(0.65, abs=0.005)  # Ku, приём
        assert found["uplink.station_type"]["value"] == "VSAT" and found["downlink.station_type"]["value"] == "VSAT"
        assert found["uplink.coupling_loss_db"]["value"] == 0.3 and found["downlink.coupling_loss_db"]["value"] == 0.3  # VSAT
        # таблица методики: 3.7 м, Ku, передача 0.97 дБ на 13.5 ГГц → ×(14.2/13.5)²; 2.4 м, приём 0.42 дБ на 11.2 ГГц → ×(11.5/11.2)²
        assert found["uplink.mispoint_loss_db"]["value"] == pytest.approx(0.97 * (14.2 / 13.5) ** 2, abs=0.01)
        assert found["downlink.mispoint_loss_db"]["value"] == pytest.approx(0.42 * (11.5 / 11.2) ** 2, abs=0.01)
        assert found["uplink.hpa_output_backoff_db"]["value"] == 0.0  # одна несущая на HPA, QPSK
        assert found["uplink.hpa_type"]["value"] == "SSPA"
        assert found["transponder.type"]["value"] == "TWTA"
        assert found["downlink.lnb_noise_figure_db"]["value"] == 1.0  # Ku, оборудование неизвестно: 1 дБ по методике
        assert found["carrier.roll_off"]["value"] == 0.2
        assert found["uplink.altitude_m"]["source"] == "itu_map"
        assert found["downlink.antenna_noise_temperature_k"]["source"] == "computed"
        assert found["uplink.coupling_loss_db"]["source"] == "typical"

    def test_effects_that_are_left_out_are_marked_as_not_accounted(self, client):
        found = assumptions(post(client, minimal()))
        # соседние спутники без списка и без введённой плотности: типовое значение методики и SatMaster Pro, 100 дБ·Гц
        for key in ("uplink.interference.adjacent_satellite", "downlink.interference.adjacent_satellite"):
            assert found[key]["source"] == "typical" and found[key]["value"] == 100.0, key
        assert "adjacent_satellites.typical" not in found
        # остальное — типовые значения методики
        assert found["uplink.interference.adjacent_channel"]["value"] == 142.0
        assert found["uplink.interference.co_channel"]["value"] == 106.0  # Ku
        assert found["uplink.hpa_c_over_imo_dbhz"]["value"] == 140.0 and found["uplink.hpa_c_over_imo_dbhz"]["source"] == "typical"
        # carrier 10 Мбит/с занимает малую часть транспондера 36 МГц → в нём есть другие несущие, интермодуляция считается
        assert found["transponder.carriers"]["source"] == "computed"
        # рабочая точка по умолчанию — фиксированная точка методики, как у SatMaster: OBO 3 дБ и IBO по кривой усилителя
        assert found["transponder.obo_total_db"]["value"] == 3.0 and found["transponder.ibo_total_db"]["source"] == "computed"
        assert "transponder.operating_point" not in found
        assert found["transponder.c_over_im_db"]["source"] == "computed"  # по закону усилителя для IBO фиксированной точки
        alone = assumptions(post(client, single_carrier(minimal())))
        # одна несущая: как у SatMaster, C/IM по закону усилителя (её собственные искажения)
        assert alone["transponder.c_over_im_db"]["source"] == "computed" and alone["transponder.c_over_im_db"]["value"] is not None
        switched_off = single_carrier(minimal())
        switched_off["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False
        found = assumptions(post(client, switched_off))
        assert found["transponder.c_over_im_db"]["source"] == "not_accounted" and found["transponder.c_over_im_db"]["value"] is None

    def test_neutral_zero_defaults_are_not_listed(self, client):
        found = assumptions(post(client, minimal()))
        for key in ("uplink.other_losses_db", "uplink.power_control_db", "uplink.carriers_per_hpa", "carrier.overhead_pct", "carrier.spreading_gain_db", "transponder.attenuator_pad_db"):
            assert key not in found, key

    def test_what_the_user_gave_is_not_listed(self, client):
        data = minimal()
        data["uplink"]["site"].update(coupling_loss_db=0.8, antenna_efficiency=0.7, polarization_tilt_deg=0.0)
        data["carrier"].update(roll_off=0.25, system_margin_db=1.5)
        found = assumptions(post(client, data))
        for key in ("uplink.coupling_loss_db", "uplink.antenna_efficiency", "uplink.polarization_tilt_deg", "carrier.roll_off", "carrier.system_margin_db"):
            assert key not in found, key
        assert "downlink.coupling_loss_db" in found  # другой участок остался автоматическим

    def test_a_fully_specified_request_has_only_the_inherent_assumptions(self, client):
        data = minimal()
        data["uplink"]["site"].update(altitude_m=100.0, polarization_tilt_deg=45.0, antenna_efficiency=0.6, coupling_loss_db=0.3, mispoint_loss_db=0.5, other_losses_db=0.0, station_type="VSAT")
        data["downlink"]["site"].update(altitude_m=50.0, polarization_tilt_deg=45.0, antenna_efficiency=0.65, coupling_loss_db=0.3, mispoint_loss_db=0.4, other_losses_db=0.0, station_type="VSAT")
        data["uplink"]["hpa_type"] = "SSPA"
        data["uplink"]["hpa_output_backoff_db"] = 0.0
        data["satellite"]["transponder"]["type"] = "TWTA"
        data["downlink"].update(antenna_noise_temperature_k=45.0, lnb_noise_figure_db=1.0)
        data["carrier"].update(roll_off=0.2, spacing_factor=1.3, allocation_step_mhz=0.01, implementation_loss_db=0.0, system_margin_db=0.0)
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"adjacent_channel_dbhz": 142.0, "adjacent_satellite_dbhz": 110.0, "co_channel_dbhz": 115.0}
        data["uplink"]["hpa_c_over_imo_dbhz"] = 140.0
        data["band"] = "Ku"
        data["satellite"]["transponder"] |= {"c_over_im_db": 18.0, "carriers": 1, "ibo_total_db": 4.5, "obo_total_db": 3.0}
        assert assumptions(post(client, data)) == {}


class TestAutoEqualsExplicit:
    """Leaving a field empty must give exactly the result of typing the value the program would choose."""

    def explicit(self, auto_body):
        a = assumptions(auto_body)
        data = minimal()
        for leg in ("uplink", "downlink"):
            data[leg]["interference"] = {
                "adjacent_channel_dbhz": a[f"{leg}.interference.adjacent_channel"]["value"],
                "co_channel_dbhz": a[f"{leg}.interference.co_channel"]["value"],
            }
            data[leg]["site"].update(
                station_type=a[f"{leg}.station_type"]["value"],
                altitude_m=a[f"{leg}.altitude_m"]["value"],
                polarization_tilt_deg=a[f"{leg}.polarization_tilt_deg"]["value"],
                antenna_efficiency=a[f"{leg}.antenna_efficiency"]["value"],
                coupling_loss_db=a[f"{leg}.coupling_loss_db"]["value"],
                mispoint_loss_db=a[f"{leg}.mispoint_loss_db"]["value"],
            )
        data["uplink"]["hpa_type"] = a["uplink.hpa_type"]["value"]
        data["uplink"]["hpa_c_over_imo_dbhz"] = a["uplink.hpa_c_over_imo_dbhz"]["value"]
        data["uplink"]["hpa_output_backoff_db"] = a["uplink.hpa_output_backoff_db"]["value"]
        data["satellite"]["transponder"]["type"] = a["transponder.type"]["value"]
        data["downlink"].update(lnb_noise_figure_db=a["downlink.lnb_noise_figure_db"]["value"])
        data["carrier"].update(roll_off=a["carrier.roll_off"]["value"], spacing_factor=a["carrier.spacing_factor"]["value"], allocation_step_mhz=a["carrier.allocation_step_mhz"]["value"], implementation_loss_db=0.0, system_margin_db=a["carrier.system_margin_db"]["value"])
        return data

    def test_same_result(self, client):
        auto = post(client, minimal())
        manual = post(client, self.explicit(auto))
        assert manual["station_power"]["hpa_power_w"] == pytest.approx(auto["station_power"]["hpa_power_w"], rel=2e-4)
        assert manual["derived"]["uplink_availability_pct"] == pytest.approx(auto["derived"]["uplink_availability_pct"], abs=2e-3)
        for a, m in zip(auto["cases"], manual["cases"], strict=True):
            assert m["end_to_end"]["c_over_ni_db"] == pytest.approx(a["end_to_end"]["c_over_ni_db"], abs=0.01)

    def test_the_antenna_noise_is_the_same_whether_calculated_or_typed(self, client):
        auto = post(client, minimal())
        manual_data = self.explicit(auto)
        manual_data["downlink"]["antenna_noise_temperature_k"] = auto["derived"]["antenna_noise_k"]
        manual = post(client, manual_data)
        assert manual["derived"]["antenna_noise_k"] == auto["derived"]["antenna_noise_k"]
        assert manual["station_power"]["hpa_power_w"] == pytest.approx(auto["station_power"]["hpa_power_w"], rel=2e-4)


class TestAutomaticValues:
    def test_altitude_comes_from_the_itu_r_p1511_map(self, client):
        body = post(client, minimal())
        expected = float(itur.topographic_altitude(5.0, 35.0).value) * 1000
        assert assumptions(body)["uplink.altitude_m"]["value"] == pytest.approx(max(0.0, expected), abs=0.01)

    def test_altitude_is_never_negative(self, client):
        data = minimal()
        data["uplink"]["site"].update(latitude_deg=0.0, longitude_deg=-30.0)  # океан
        data["satellite"]["longitude_deg"] = -20.0
        data["downlink"]["site"].update(latitude_deg=0.0, longitude_deg=-28.0)
        assert assumptions(post(client, data))["uplink.altitude_m"]["value"] >= 0.0

    def test_antenna_noise_is_the_sky_plus_the_ground_that_a_poor_antenna_sees(self, client):
        # Модель SatMaster Pro (11 AUTO-точек его отчётов): небо при 275 К плюс земля и перелив 90·(1 − КПД)
        body = post(client, minimal())
        gas_db = body["cases"][0]["downlink"]["attenuation"]["gaseous_db"]
        efficiency = assumptions(body)["downlink.antenna_efficiency"]["value"]
        inverse = 10 ** (-gas_db / 10)
        expected = 275.0 * (1 - inverse) + 2.725 * inverse + 90.0 * (1 - efficiency)
        assert body["derived"]["antenna_noise_k"] == pytest.approx(expected, abs=0.2)
        assert 20.0 < body["derived"]["antenna_noise_k"] < 80.0

    def test_a_worse_antenna_is_noisier_and_the_band_does_not_matter(self, client):
        def noise(efficiency, frequency=11.5):
            data = minimal()
            data["downlink"]["site"].update(antenna_efficiency=efficiency, frequency_ghz=frequency)
            return post(client, data)["derived"]["antenna_noise_k"]

        assert noise(0.5) - noise(0.7) == pytest.approx(90.0 * 0.2, abs=0.05)
        # C-диапазон: меняется лишь небо (газы), добавка земли та же
        assert noise(0.6, 3.9) - noise(0.6, 11.5) == pytest.approx(0.0, abs=6.0)

    def test_a_typed_gain_sets_the_efficiency_for_the_noise(self, client):
        # КПД «подразумевается» заданным усилением: 4.5 м на 11.7 ГГц при 40.22 дБи — КПД 3.5 %, антенна очень шумная
        data = minimal()
        data["downlink"]["site"].update(antenna_diameter_m=4.5, frequency_ghz=11.7, antenna_gain_dbi=40.22)
        assert post(client, data)["derived"]["antenna_noise_k"] > 90.0

    def test_a_given_antenna_noise_is_used(self, client):
        data = minimal()
        data["downlink"]["antenna_noise_temperature_k"] = 70.0
        body = post(client, data)
        assert body["derived"]["antenna_noise_k"] == 70.0
        assert "downlink.antenna_noise_temperature_k" not in assumptions(body)

    def test_a_noisier_antenna_needs_more_power(self, client):
        quiet = minimal()
        quiet["downlink"]["antenna_noise_temperature_k"] = 30.0
        noisy = minimal()
        noisy["downlink"]["antenna_noise_temperature_k"] = 120.0
        assert post(client, noisy)["station_power"]["hpa_power_w"] > post(client, quiet)["station_power"]["hpa_power_w"]


class TestInterferenceIsOptional:
    def test_without_densities_the_typical_ones_of_the_methodology_are_used(self, client):
        body = post(client, single_carrier(minimal()))
        for case in body["cases"]:
            for leg in ("uplink", "downlink"):
                interference = case[leg]["interference"]
                assert interference["adjacent_channel_db"] is not None  # 142 дБ·Гц
                assert interference["co_channel_db"] is not None  # 106 дБ·Гц (Ku)
                assert interference["adjacent_satellite_db"] is not None  # типовые 100 дБ·Гц, пока нет соседей и введённого значения
            assert case["end_to_end"]["c_over_i_db"] is not None

    def test_the_typical_values_are_used_with_the_path_of_a_carrier(self, client):
        body = post(client, single_carrier(minimal()))
        clear = body["cases"][0]
        nb = 10 * math.log10(body["space_segment"]["symbol_rate_msps"] * 1e6)
        # C/ACI = Csat/ACIo − NB − IBO на несущую (uplink)
        assert clear["uplink"]["interference"]["adjacent_channel_db"] == pytest.approx(142.0 - nb - clear["uplink"]["ibo_per_carrier_db"], abs=0.02)
        # совмещённая помеха идёт тем же путём, что и несущая (тот же IBO, замирает вместе с ней)
        assert clear["uplink"]["interference"]["co_channel_db"] == pytest.approx(106.0 - nb - clear["uplink"]["ibo_per_carrier_db"], abs=0.02)

    def test_the_typical_co_channel_density_depends_on_the_band(self, client):
        data = single_carrier(minimal())
        data["uplink"]["site"]["frequency_ghz"] = 6.2
        data["downlink"]["site"]["frequency_ghz"] = 3.9
        notes = assumptions(post(client, data))
        assert notes["uplink.interference.co_channel"]["value"] == 96.0 and notes["downlink.interference.co_channel"]["value"] == 96.0
        assert notes["uplink.interference.adjacent_channel"]["value"] == 142.0

    def test_bands_without_a_typical_value_have_no_co_channel_interference(self, client):
        data = single_carrier(minimal())
        data["uplink"]["site"]["frequency_ghz"] = 7.9
        data["downlink"]["site"]["frequency_ghz"] = 7.3
        notes = assumptions(post(client, data))
        assert notes["uplink.interference.co_channel"]["source"] == "not_accounted"

    def test_the_typical_values_can_be_switched_off(self, client):
        data = single_carrier(minimal())
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"none": True}
        body = post(client, data)
        for case in body["cases"]:
            for leg in ("uplink", "downlink", "end_to_end"):
                interference = case[leg]["interference"]
                assert interference["adjacent_channel_db"] is None and interference["co_channel_db"] is None
                assert interference["adjacent_satellite_db"] is None
        assert assumptions(body)["uplink.interference"]["source"] == "not_accounted"

    def test_switching_off_needs_less_power(self, client):
        typical = post(client, single_carrier(minimal()))["station_power"]["hpa_power_w"]
        data = single_carrier(minimal())
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"none": True}
        assert post(client, data)["station_power"]["hpa_power_w"] < typical

    def test_given_densities_appear_and_reduce_the_margin(self, client):
        clean = post(client, minimal())
        data = minimal()
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"adjacent_channel_dbhz": 125.0, "adjacent_satellite_dbhz": 100.0, "co_channel_dbhz": 100.0}
        noisy = post(client, data)
        assert noisy["cases"][0]["end_to_end"]["c_over_i_db"] is not None
        assert noisy["station_power"]["hpa_power_w"] > clean["station_power"]["hpa_power_w"]
        assert "uplink.interference.adjacent_channel" not in assumptions(noisy)

    def test_the_hpa_and_transponder_intermodulation_are_optional_too(self, client):
        data = minimal()
        data["uplink"]["hpa_c_over_imo_dbhz"] = 120.0
        data["satellite"]["transponder"]["c_over_im_db"] = 16.0
        body = post(client, data)
        assert body["cases"][0]["uplink"]["interference"]["intermodulation_db"] is not None
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == 16.0
        assert "uplink.hpa_c_over_imo_dbhz" not in assumptions(body)

    def test_the_report_stays_valid_json(self, client):
        data = single_carrier(minimal())
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"none": True}
        data["uplink"]["hpa_c_over_imo_dbhz"] = 400.0
        assert client.post("/api/v1/budget", json=data).json()["cases"][0]["downlink"]["interference"]["adjacent_channel_db"] is None


class TestBackwardCompatibility:
    def test_full_requests_of_the_earlier_form_still_work(self, client):
        data = minimal()
        data["uplink"]["site"].update(altitude_m=100.0, coupling_loss_db=0.3, mispoint_loss_db=0.5, other_losses_db=0.0)
        data["uplink"].update(hpa_c_over_imo_dbhz=140.0, hpa_type="TWTA", hpa_output_backoff_db=0.5, power_control_db=0.0, carriers_per_hpa=1)
        before = copy.deepcopy(data)
        body = post(client, data)
        assert data == before  # запрос не изменяется
        # задан только OBO: IBO берётся по характеристике усилителя
        assert body["derived"]["hpa_obo_db"] == 0.5 and body["derived"]["hpa_backoff_source"] == "curve"


class TestPartialInterference:
    def test_each_density_is_optional_on_its_own(self, client):
        data = minimal()
        data["uplink"]["interference"] = {"adjacent_satellite_dbhz": 110.0}
        body = post(client, data)
        interference = body["cases"][0]["uplink"]["interference"]
        assert interference["adjacent_satellite_db"] is not None
        assert interference["adjacent_channel_db"] is not None and interference["co_channel_db"] is not None  # типовые значения
        notes = assumptions(body)
        assert "uplink.interference.adjacent_channel" in notes and "uplink.interference.co_channel" in notes
        assert "uplink.interference.adjacent_satellite" not in notes

    def test_an_empty_object_is_the_same_as_none(self, client):
        data = minimal()
        data["downlink"]["interference"] = {}
        assert "downlink.interference.adjacent_channel" in assumptions(post(client, data))


class TestStationLossesFollowTheStation:
    def test_a_hub_has_a_larger_coupling_loss_than_a_vsat(self, client):
        data = minimal()
        data["uplink"]["site"]["station_type"] = "HUB"
        found = assumptions(post(client, data))
        assert found["uplink.coupling_loss_db"]["value"] == 1.0
        assert found["downlink.coupling_loss_db"]["value"] == 0.3  # вторая станция осталась VSAT
        assert "uplink.station_type" not in found  # задано пользователем

    def test_the_hub_needs_more_power(self, client):
        vsat = post(client, minimal())["station_power"]["hpa_power_w"]
        data = minimal()
        data["uplink"]["site"]["station_type"] = "HUB"
        assert post(client, data)["station_power"]["hpa_power_w"] > vsat

    def test_the_station_type_is_vsat_by_default_and_recorded(self, client):
        found = assumptions(post(client, minimal()))
        assert found["uplink.station_type"]["value"] == "VSAT" and found["uplink.station_type"]["source"] == "typical"

    def test_an_unknown_station_type_is_rejected(self, client):
        data = minimal()
        data["uplink"]["site"]["station_type"] = "GATEWAY"
        assert client.post("/api/v1/budget", json=data).status_code == 422

    def test_mispointing_comes_from_the_table_by_size_band_and_direction(self, client):
        data = minimal()
        data["uplink"]["site"]["antenna_diameter_m"] = 1.8
        data["downlink"]["site"]["antenna_diameter_m"] = 1.8
        found = assumptions(post(client, data))
        assert found["uplink.mispoint_loss_db"]["value"] == pytest.approx(0.47 * (14.2 / 13.5) ** 2, abs=0.01)
        assert found["downlink.mispoint_loss_db"]["value"] == pytest.approx(0.32 * (11.5 / 11.2) ** 2, abs=0.01)

    def test_c_band_antennas_lose_much_less(self, client):
        data = minimal()
        data["uplink"]["site"] |= {"frequency_ghz": 6.2, "antenna_diameter_m": 3.7}
        data["downlink"]["site"] |= {"frequency_ghz": 3.8, "antenna_diameter_m": 3.7}
        found = assumptions(post(client, data))
        assert found["uplink.mispoint_loss_db"]["value"] == pytest.approx(0.20, abs=0.01)
        assert found["downlink.mispoint_loss_db"]["value"] == pytest.approx(0.08, abs=0.01)

    def test_large_antennas_with_tracking_lose_a_tenth_of_a_decibel(self, client):
        data = minimal()
        data["uplink"]["site"]["antenna_diameter_m"] = 7.3
        assert assumptions(post(client, data))["uplink.mispoint_loss_db"]["value"] == 0.12

    def test_the_efficiency_follows_the_gain_table_of_the_methodology(self, client):
        data = minimal()
        data["uplink"]["site"] |= {"frequency_ghz": 6.2, "antenna_diameter_m": 3.7}
        data["downlink"]["site"] |= {"frequency_ghz": 3.8, "antenna_diameter_m": 3.7}
        found = assumptions(post(client, data))
        assert found["uplink.antenna_efficiency"]["value"] == pytest.approx(0.65, abs=0.005)  # C, передача
        assert found["downlink.antenna_efficiency"]["value"] == pytest.approx(0.70, abs=0.005)  # C, приём

    def test_the_gain_in_the_report_is_the_gain_of_the_table(self, client):
        body = post(client, minimal())
        # 3.7 м, Ku, передача, 14.2 ГГц: 52.62 + 20·lg(14.2/14.25)
        assert body["uplink_general"]["antenna_gain_dbi"] == pytest.approx(52.62 + 20 * math.log10(14.2 / 14.25), abs=0.03)
        # 2.4 м, Ku, приём, 11.5 ГГц: 48.07 + 20·lg(11.5/12.5)
        assert body["downlink_general"]["antenna_gain_dbi"] == pytest.approx(48.07 + 20 * math.log10(11.5 / 12.5), abs=0.03)

    def test_a_given_pointing_error_becomes_the_loss(self, client):
        data = minimal()
        data["uplink"]["site"]["pointing_error_deg"] = 0.1  # 3.7 м, 14.2 ГГц: луч 0.399° → 12·(0.1/0.399)²
        body = post(client, data)
        entry = assumptions(body)["uplink.mispoint_loss_db"]
        assert entry["source"] == "computed" and entry["value"] == pytest.approx(12 * (0.1 / 0.3993) ** 2, abs=0.01)
        # то же, что ввести потерю напрямую
        direct = minimal()
        direct["uplink"]["site"]["mispoint_loss_db"] = 12 * (0.1 / (70 * 299792458 / 14.2e9 / 3.7)) ** 2
        assert post(client, direct)["station_power"]["hpa_power_w"] == pytest.approx(body["station_power"]["hpa_power_w"], rel=1e-3)

    def test_an_explicit_loss_wins_over_the_error(self, client):
        data = minimal()
        data["uplink"]["site"] |= {"pointing_error_deg": 0.3, "mispoint_loss_db": 0.7}
        assert "uplink.mispoint_loss_db" not in assumptions(post(client, data))


class TestLnbFollowsTheBand:
    def test_ku_downlink_gets_one_decibel(self, client):
        found = assumptions(post(client, minimal()))
        assert found["downlink.lnb_noise_figure_db"]["value"] == 1.0 and found["downlink.lnb_noise_figure_db"]["source"] == "typical"
        assert "downlink.lnb_temperature_k" not in found

    def test_c_band_downlink_gets_half_a_decibel(self, client):
        data = minimal()
        data["uplink"]["site"]["frequency_ghz"] = 6.2
        data["downlink"]["site"]["frequency_ghz"] = 3.9
        found = assumptions(post(client, data))
        assert found["downlink.lnb_noise_figure_db"]["value"] == 0.5
        assert "downlink.lnb_temperature_k" not in found

    def test_other_bands_keep_one_decibel(self, client):
        data = minimal()
        data["uplink"]["site"]["frequency_ghz"] = 7.9
        data["downlink"]["site"]["frequency_ghz"] = 7.3
        assert assumptions(post(client, data))["downlink.lnb_noise_figure_db"]["value"] == 1.0

    def test_a_given_lnb_is_not_replaced_and_not_listed(self, client):
        data = minimal()
        data["downlink"]["lnb_temperature_k"] = 60.0
        found = assumptions(post(client, data))
        assert not any(k.startswith("downlink.lnb") for k in found)

    def test_the_c_band_lnb_is_quieter_than_one_decibel(self, client):
        data = minimal()
        data["uplink"]["site"]["frequency_ghz"] = 6.2
        data["downlink"]["site"]["frequency_ghz"] = 3.9
        auto = post(client, data)["station_power"]["hpa_power_w"]
        data["downlink"]["lnb_noise_figure_db"] = 1.0
        assert post(client, data)["station_power"]["hpa_power_w"] > auto  # шумный LNB требует больше мощности
        data["downlink"]["lnb_noise_figure_db"] = 0.5
        assert post(client, data)["station_power"]["hpa_power_w"] == pytest.approx(auto, rel=1e-9)


class TestSystemMargin:
    def test_it_is_one_decibel_by_default_and_recorded(self, client):
        found = assumptions(post(client, minimal()))
        assert found["carrier.system_margin_db"]["value"] == 1.0 and found["carrier.system_margin_db"]["source"] == "typical"

    def test_it_is_part_of_the_required_signal_to_noise(self, client):
        body = post(client, minimal())
        end = body["cases"][0]["end_to_end"]
        assert end["system_margin_db"] == 1.0
        assert end["net_es_over_nio_db"] == pytest.approx(end["c_over_ni_db"] - 1.0, abs=0.01)

    def test_a_given_margin_replaces_it(self, client):
        data = minimal()
        data["carrier"]["system_margin_db"] = 0.0
        body = post(client, data)
        assert "carrier.system_margin_db" not in assumptions(body)
        assert body["cases"][0]["end_to_end"]["system_margin_db"] == 0.0

    def test_one_decibel_of_margin_costs_about_one_decibel_of_power(self, client):
        data = minimal()
        data["carrier"]["system_margin_db"] = 0.0
        without = post(client, data)["station_power"]["hpa_power_w"]
        with_margin = post(client, minimal())["station_power"]["hpa_power_w"]
        assert 1.15 < with_margin / without < 1.40  # 1 дБ = ×1.26, чуть больше из-за шума и интермодуляции


class TestLtwta:
    def test_the_transponder_can_be_an_ltwta(self, client):
        data = minimal()
        data["satellite"]["transponder"] |= {"type": "LTWTA", "carriers": 1}
        body = post(client, data)
        assert "transponder.type" not in assumptions(body)

    def test_the_linearizer_reduces_the_compression_with_several_carriers(self, client):
        results = {}
        for kind in ("TWTA", "LTWTA", "SSPA"):
            data = minimal()
            data["satellite"]["transponder"] |= {"type": kind, "obo_total_db": 3.0, "carriers": 4}
            results[kind] = post(client, data)["derived"]["transponder_ibo_db"]
        assert results["LTWTA"] < results["TWTA"]  # меньше сжатие → та же OBO при меньшем IBO
        # точки SatMaster Pro при OBO 3 дБ и четырёх несущих (отчёты 38, 40, 41): LTWTA 4.48, TWTA 6.29, SSPA 3.32
        assert results["LTWTA"] == pytest.approx(4.48, abs=0.01)
        assert results["TWTA"] == pytest.approx(6.29, abs=0.01)
        assert results["SSPA"] == pytest.approx(3.32, abs=0.01)

    def test_one_carrier_compresses_harder_than_several_whatever_the_type(self, client):
        results = {}
        for kind in ("TWTA", "LTWTA", "SSPA"):
            data = minimal()
            data["satellite"]["transponder"] |= {"type": kind, "obo_total_db": 3.0, "carriers": 1}
            results[kind] = post(client, data)["derived"]["transponder_ibo_db"]
        # одна несущая (SatMaster Pro, отчёты 42, 66, 65): IBO при OBO 3 дБ — LTWTA 6.19, TWTA 8.56, SSPA 4.81
        assert results["LTWTA"] == pytest.approx(6.19, abs=0.01)
        assert results["TWTA"] == pytest.approx(8.56, abs=0.01) and results["SSPA"] == pytest.approx(4.81, abs=0.01)
        assert results["SSPA"] < results["LTWTA"] < results["TWTA"]

    def test_ltwta_is_not_an_amplifier_of_the_station(self, client):
        data = minimal()
        data["uplink"]["hpa_type"] = "LTWTA"
        assert client.post("/api/v1/budget", json=data).status_code == 422


class TestAdjacentSatelliteDefault:
    """Without neighbours and a typed density the adjacent-satellite Csat/ASIo is 100 dB·Hz, the typical value of SatMaster Pro."""

    def test_the_default_is_100_dbhz_on_both_legs_and_no_neighbour_is_listed(self, client):
        body = post(client, minimal())
        found = assumptions(body)
        for key in ("uplink.interference.adjacent_satellite", "downlink.interference.adjacent_satellite"):
            assert found[key]["value"] == 100.0 and found[key]["source"] == "typical"
        assert body["adjacent_satellites"] == []

    def test_it_does_not_depend_on_the_dish_or_the_transponder(self, client):
        for dish in (0.6, 3.7):
            data = minimal()
            data["downlink"]["site"]["antenna_diameter_m"] = dish
            data["satellite"]["transponder"]["bandwidth_mhz"] = 72.0
            assert assumptions(post(client, data))["downlink.interference.adjacent_satellite"]["value"] == 100.0

    def test_it_costs_power(self, client):
        with_asi = post(client, minimal())["station_power"]["hpa_power_w"]
        data = minimal()
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"none": True}
        without = post(client, data)["station_power"]["hpa_power_w"]
        assert with_asi > without

    def test_a_typed_density_replaces_it_on_that_leg_only(self, client):
        data = minimal()
        data["uplink"]["interference"] = {"adjacent_satellite_dbhz": 108.0}
        found = assumptions(post(client, data))
        assert "uplink.interference.adjacent_satellite" not in found  # введено пользователем
        assert found["downlink.interference.adjacent_satellite"]["value"] == 100.0  # у другого участка — типовое

    def test_listed_neighbours_replace_it(self, client):
        data = minimal()
        data["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        body = post(client, data)
        found = assumptions(body)
        assert "uplink.interference.adjacent_satellite" not in found and "adjacent_satellites.typical" not in found
        assert [n["nominal"] for n in body["adjacent_satellites"]] == [False]

    def test_none_switches_it_off(self, client):
        data = minimal()
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"none": True}
        body = post(client, data)
        assert body["cases"][0]["downlink"]["interference"]["adjacent_satellite_db"] is None
        assert body["adjacent_satellites"] == [] and assumptions(body)["downlink.interference"]["source"] == "not_accounted"


class TestTypicalNeighboursOnRequest:
    """`typical_neighbours: true`: two typical neighbours at ±2° (the standard orbital spacing); their interference follows from the antenna."""

    @staticmethod
    def requested():
        return minimal() | {"typical_neighbours": True}

    def test_two_typical_neighbours_are_listed_in_the_report(self, client):
        body = post(client, self.requested())
        names = [n["name"] for n in body["adjacent_satellites"]]
        assert names == ["−2° (типовой сосед)", "+2° (типовой сосед)"]
        assert all(n["nominal"] for n in body["adjacent_satellites"])
        longitudes = sorted(n["longitude_deg"] for n in body["adjacent_satellites"])
        assert longitudes == [pytest.approx(40.0), pytest.approx(44.0)]  # спутник на 42°E

    def test_the_typical_density_follows_the_carrier_like_the_others(self, client):
        body = post(client, single_carrier(self.requested()))
        clear = body["cases"][0]
        nb = 10 * math.log10(body["space_segment"]["symbol_rate_msps"] * 1e6)
        found = assumptions(body)
        up, down = found["uplink.interference.adjacent_satellite"]["value"], found["downlink.interference.adjacent_satellite"]["value"]
        assert clear["uplink"]["interference"]["adjacent_satellite_db"] == pytest.approx(up - nb - clear["uplink"]["ibo_per_carrier_db"], abs=0.02)
        assert clear["downlink"]["interference"]["adjacent_satellite_db"] == pytest.approx(down - nb - clear["downlink"]["obo_per_carrier_db"], abs=0.02)

    def test_a_small_dish_discriminates_less_than_a_large_one(self, client):
        values = {}
        for dish in (0.6, 1.2, 2.4, 3.7):
            data = self.requested()
            data["downlink"]["site"]["antenna_diameter_m"] = dish
            values[dish] = assumptions(post(client, data))["downlink.interference.adjacent_satellite"]["value"]
        assert values[0.6] < values[1.2] < values[2.4] < values[3.7]
        assert values[3.7] - values[0.6] > 10.0

    def test_a_wider_transponder_means_a_lower_density_per_hertz(self, client):
        # плотность Csat/ASIo = 10·lg(полоса соседа) + подавление: вдвое шире транспондер — на 3 дБ выше (и помеха на Гц слабее)
        narrow, wide = self.requested(), self.requested()
        narrow["satellite"]["transponder"]["bandwidth_mhz"] = 36.0
        wide["satellite"]["transponder"]["bandwidth_mhz"] = 72.0
        a = assumptions(post(client, narrow))["uplink.interference.adjacent_satellite"]["value"]
        b = assumptions(post(client, wide))["uplink.interference.adjacent_satellite"]["value"]
        assert b - a == pytest.approx(3.0, abs=0.05)

    def test_a_typed_density_replaces_it_on_that_leg_only(self, client):
        data = self.requested()
        data["uplink"]["interference"] = {"adjacent_satellite_dbhz": 108.0}
        found = assumptions(post(client, data))
        assert "uplink.interference.adjacent_satellite" not in found  # введено пользователем
        assert found["downlink.interference.adjacent_satellite"]["source"] == "computed"  # у другого участка — типовые соседи

    def test_nothing_is_assumed_when_both_densities_are_typed(self, client):
        data = self.requested()
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"adjacent_satellite_dbhz": 105.0}
        body = post(client, data)
        assert body["adjacent_satellites"] == [] and "adjacent_satellites.typical" not in assumptions(body)

    def test_listed_neighbours_replace_them(self, client):
        data = self.requested()
        data["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        body = post(client, data)
        assert "adjacent_satellites.typical" not in assumptions(body)
        assert [n["nominal"] for n in body["adjacent_satellites"]] == [False]

    def test_the_longitude_wraps_around(self, client):
        data = self.requested()
        data["satellite"]["longitude_deg"] = 179.0
        data["uplink"]["site"] |= {"longitude_deg": 150.0, "latitude_deg": 40.0}
        data["downlink"]["site"] |= {"longitude_deg": 150.0, "latitude_deg": 40.0}
        body = post(client, data)
        assert sorted(n["longitude_deg"] for n in body["adjacent_satellites"]) == [pytest.approx(-179.0), pytest.approx(177.0)]
