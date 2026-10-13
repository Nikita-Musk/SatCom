"""Required inputs, AUTO defaults and the record of what the program assumed."""
import copy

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
            "downlink.antenna_noise_temperature_k", "downlink.lnb_noise_figure_db",
            "carrier.roll_off", "carrier.spacing_factor", "carrier.allocation_step_mhz",
            "carrier.implementation_loss_db", "carrier.system_margin_db",
        ):
            assert key in found, key

    def test_values_and_sources(self, client):
        found = assumptions(post(client, minimal()))
        assert found["uplink.polarization_tilt_deg"]["value"] == 45.0
        assert found["uplink.antenna_efficiency"]["value"] == 0.65
        assert found["uplink.coupling_loss_db"]["value"] == 0.2  # Ku, передача
        assert found["downlink.coupling_loss_db"]["value"] == 0.4  # Ku, приём
        assert found["uplink.mispoint_loss_db"]["value"] == pytest.approx(0.48, abs=0.01)  # 20 % ширины луча
        assert found["uplink.hpa_type"]["value"] == "SSPA"
        assert found["transponder.type"]["value"] == "TWTA"
        assert found["downlink.lnb_noise_figure_db"]["value"] == 0.8  # Ku: паспорта LNB, максимум 0.8 дБ
        assert found["carrier.roll_off"]["value"] == 0.2
        assert found["uplink.altitude_m"]["source"] == "itu_map"
        assert found["downlink.antenna_noise_temperature_k"]["source"] == "computed"
        assert found["uplink.coupling_loss_db"]["source"] == "typical"

    def test_effects_that_are_left_out_are_marked_as_not_accounted(self, client):
        found = assumptions(post(client, minimal()))
        for key in ("uplink.interference", "downlink.interference", "uplink.hpa_c_over_imo_dbhz"):
            assert found[key]["source"] == "not_accounted" and found[key]["value"] is None, key
        # carrier 10 Мбит/с занимает малую часть транспондера 36 МГц → в нём есть другие несущие, интермодуляция считается
        assert found["transponder.carriers"]["source"] == "computed"
        assert found["transponder.operating_point"]["source"] == "computed"  # баланс мощности и полосы
        assert found["transponder.c_over_im_db"]["source"] == "typical"
        alone = assumptions(post(client, single_carrier(minimal())))
        assert alone["transponder.c_over_im_db"]["source"] == "not_accounted" and alone["transponder.c_over_im_db"]["value"] is None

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
        data["uplink"]["site"].update(altitude_m=100.0, polarization_tilt_deg=45.0, antenna_efficiency=0.65, coupling_loss_db=0.2, mispoint_loss_db=0.48, other_losses_db=0.0)
        data["downlink"]["site"].update(altitude_m=50.0, polarization_tilt_deg=45.0, antenna_efficiency=0.65, coupling_loss_db=0.4, mispoint_loss_db=0.48, other_losses_db=0.0)
        data["uplink"]["hpa_type"] = "SSPA"
        data["satellite"]["transponder"]["type"] = "TWTA"
        data["downlink"].update(antenna_noise_temperature_k=45.0, lnb_noise_figure_db=1.0)
        data["carrier"].update(roll_off=0.2, spacing_factor=1.3, allocation_step_mhz=0.01, implementation_loss_db=0.0, system_margin_db=0.0)
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"adjacent_channel_dbhz": 142.0, "adjacent_satellite_dbhz": 110.0, "co_channel_dbhz": 115.0}
        data["uplink"]["hpa_c_over_imo_dbhz"] = 140.0
        data["satellite"]["transponder"]["c_over_im_db"] = 18.0
        data["satellite"]["transponder"]["carriers"] = 1
        assert assumptions(post(client, data)) == {}


class TestAutoEqualsExplicit:
    """Leaving a field empty must give exactly the result of typing the value the program would choose."""

    def explicit(self, auto_body):
        a = assumptions(auto_body)
        data = minimal()
        for leg in ("uplink", "downlink"):
            data[leg]["site"].update(
                altitude_m=a[f"{leg}.altitude_m"]["value"],
                polarization_tilt_deg=a[f"{leg}.polarization_tilt_deg"]["value"],
                antenna_efficiency=a[f"{leg}.antenna_efficiency"]["value"],
                coupling_loss_db=a[f"{leg}.coupling_loss_db"]["value"],
                mispoint_loss_db=a[f"{leg}.mispoint_loss_db"]["value"],
            )
        data["uplink"]["hpa_type"] = a["uplink.hpa_type"]["value"]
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

    def test_antenna_noise_is_the_atmosphere_plus_spillover(self, client):
        body = post(client, minimal())
        gas_db = body["cases"][0]["downlink"]["attenuation"]["gaseous_db"]
        surface_k = float(itur.surface_mean_temperature(6.0, 37.0).value)
        inverse = 10 ** (-gas_db / 10)
        expected = surface_k * (1 - inverse) + 2.725 * inverse + 21.0  # перелив в Ku-диапазоне (11.5 ГГц) — медиана по паспортам
        assert body["derived"]["antenna_noise_k"] == pytest.approx(expected, abs=0.2)
        assert 20.0 < body["derived"]["antenna_noise_k"] < 80.0

    def test_the_spillover_follows_the_band(self, client):
        data = minimal()
        data["downlink"]["site"]["frequency_ghz"] = 3.9  # C-band
        data["uplink"]["site"]["frequency_ghz"] = 6.2
        body = post(client, data)
        gas_db = body["cases"][0]["downlink"]["attenuation"]["gaseous_db"]
        surface_k = float(itur.surface_mean_temperature(6.0, 37.0).value)
        inverse = 10 ** (-gas_db / 10)
        assert body["derived"]["antenna_noise_k"] == pytest.approx(surface_k * (1 - inverse) + 2.725 * inverse + 38.0, abs=0.2)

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
    def test_without_densities_no_interference_is_reported(self, client):
        for case in post(client, single_carrier(minimal()))["cases"]:
            for leg in ("uplink", "downlink", "end_to_end"):
                interference = case[leg]["interference"]
                assert interference["adjacent_channel_db"] is None
                assert interference["adjacent_satellite_db"] is None
                assert interference["co_channel_db"] is None
            assert case["end_to_end"]["c_over_i_db"] is None

    def test_given_densities_appear_and_reduce_the_margin(self, client):
        clean = post(client, minimal())
        data = minimal()
        data["uplink"]["interference"] = data["downlink"]["interference"] = {"adjacent_channel_dbhz": 140.0, "adjacent_satellite_dbhz": 100.0, "co_channel_dbhz": 105.0}
        noisy = post(client, data)
        assert noisy["cases"][0]["end_to_end"]["c_over_i_db"] is not None
        assert noisy["station_power"]["hpa_power_w"] > clean["station_power"]["hpa_power_w"]
        assert "uplink.interference" not in assumptions(noisy)

    def test_the_hpa_and_transponder_intermodulation_are_optional_too(self, client):
        data = minimal()
        data["uplink"]["hpa_c_over_imo_dbhz"] = 120.0
        data["satellite"]["transponder"]["c_over_im_db"] = 16.0
        body = post(client, data)
        assert body["cases"][0]["uplink"]["interference"]["intermodulation_db"] is not None
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == 16.0
        assert "uplink.hpa_c_over_imo_dbhz" not in assumptions(body)

    def test_the_report_stays_valid_json(self, client):
        # раньше «бесконечная» помеха ломала JSON; теперь вместо неё null
        assert client.post("/api/v1/budget", json=single_carrier(minimal())).json()["cases"][0]["end_to_end"]["c_over_i_db"] is None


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
        assert interference["adjacent_channel_db"] is None and interference["co_channel_db"] is None
        notes = assumptions(body)
        assert "uplink.interference.adjacent_channel" in notes and "uplink.interference.co_channel" in notes
        assert "uplink.interference.adjacent_satellite" not in notes
        assert "uplink.interference" not in notes

    def test_an_empty_object_is_the_same_as_none(self, client):
        data = minimal()
        data["downlink"]["interference"] = {}
        assert "downlink.interference" in assumptions(post(client, data))


class TestStationLossesFollowTheStation:
    def test_coupling_loss_follows_band_and_direction(self, client):
        data = minimal()
        data["uplink"]["site"]["frequency_ghz"] = 6.2  # C-band, передача
        data["downlink"]["site"]["frequency_ghz"] = 3.9  # C-band, приём
        found = assumptions(post(client, data))
        assert found["uplink.coupling_loss_db"]["value"] == 0.3
        assert found["downlink.coupling_loss_db"]["value"] == 0.5

    def test_mispointing_depends_on_the_size_of_the_antenna(self, client):
        data = minimal()
        data["uplink"]["site"]["antenna_diameter_m"] = 0.6
        small = assumptions(post(client, data))["uplink.mispoint_loss_db"]["value"]
        large = assumptions(post(client, minimal()))["uplink.mispoint_loss_db"]["value"]
        assert small < large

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
    def test_ku_downlink_gets_a_noise_figure(self, client):
        found = assumptions(post(client, minimal()))
        assert found["downlink.lnb_noise_figure_db"]["value"] == 0.8 and found["downlink.lnb_noise_figure_db"]["source"] == "typical"
        assert "downlink.lnb_temperature_k" not in found

    def test_c_band_downlink_gets_a_noise_temperature(self, client):
        data = minimal()
        data["uplink"]["site"]["frequency_ghz"] = 6.2
        data["downlink"]["site"]["frequency_ghz"] = 3.9
        found = assumptions(post(client, data))
        assert found["downlink.lnb_temperature_k"]["value"] == 25.0 and found["downlink.lnb_temperature_k"]["unit"] == "К"
        assert "downlink.lnb_noise_figure_db" not in found

    def test_other_bands_keep_the_old_default(self, client):
        data = minimal()
        data["uplink"]["site"]["frequency_ghz"] = 7.9
        data["downlink"]["site"]["frequency_ghz"] = 7.3
        assert assumptions(post(client, data))["downlink.lnb_noise_figure_db"]["value"] == 1.0

    def test_a_given_lnb_is_not_replaced_and_not_listed(self, client):
        data = minimal()
        data["downlink"]["lnb_temperature_k"] = 60.0
        found = assumptions(post(client, data))
        assert not any(k.startswith("downlink.lnb") for k in found)

    def test_the_c_band_lnb_is_the_25k_one_not_a_1_db_noise_figure(self, client):
        data = minimal()
        data["uplink"]["site"]["frequency_ghz"] = 6.2
        data["downlink"]["site"]["frequency_ghz"] = 3.9
        auto = post(client, data)["station_power"]["hpa_power_w"]
        data["downlink"]["lnb_noise_figure_db"] = 1.0
        assert post(client, data)["station_power"]["hpa_power_w"] > auto  # шумный LNB 75 К требует больше мощности
        data["downlink"].pop("lnb_noise_figure_db")
        data["downlink"]["lnb_temperature_k"] = 25.0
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

    def test_the_linearizer_reduces_the_compression(self, client):
        results = {}
        for kind in ("TWTA", "LTWTA", "SSPA"):
            data = minimal()
            data["satellite"]["transponder"] |= {"type": kind, "obo_total_db": 3.0, "carriers": 1}
            results[kind] = post(client, data)["derived"]["transponder_ibo_db"]
        assert results["LTWTA"] < results["TWTA"]  # меньше сжатие → та же OBO при меньшем IBO
        assert results["LTWTA"] == pytest.approx(4.49, abs=0.02)  # единственная известная точка: OBO 3.0 ↔ IBO 4.48

    def test_ltwta_is_not_an_amplifier_of_the_station(self, client):
        data = minimal()
        data["uplink"]["hpa_type"] = "LTWTA"
        assert client.post("/api/v1/budget", json=data).status_code == 422
