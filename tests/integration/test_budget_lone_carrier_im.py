"""C/IM of a lone carrier: SatMaster's law by default (AUTO = SatMaster), none with `c_over_im_for_lone_carrier: false`."""
import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_session
from app.calculations.multi_carrier import c_over_im_at_ibo_db
from app.main import app

# сценарий budget_data в Ku: закон SatMaster для Ku (в C было бы 13.65)
KU_TWTA_AT_IBO_4_96 = c_over_im_at_ibo_db(4.96, "TWTA", "Ku")


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def lone(budget_data):
    """A TWTA with one carrier at an output back-off of 1 dB: the amplifier law gives IBO 4.96 dB and C/IM 13.65 dB in C (SatMaster), 14.22 in Ku."""
    transponder = budget_data["satellite"]["transponder"]
    transponder.pop("ibo_total_db")
    transponder.pop("c_over_im_db")
    transponder.update(type="TWTA", obo_total_db=1.0, carriers=1)
    budget_data["uplink"]["hpa_power_w"] = 100.0  # the power is given: no search that the lowered margin could make impossible
    return budget_data


def budget(client, data):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == 200, response.text
    return response.json()


def clear(body):
    return next(c for c in body["cases"] if c["name"] == "Clear")


def codes(body):
    return {n["code"] for n in body["validity"]}


class TestLoneCarrierIntermodulation:
    def test_switched_off_a_lone_carrier_has_no_intermodulation(self, client, lone):
        lone["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False
        assert clear(budget(client, lone))["downlink"]["interference"]["intermodulation_db"] is None

    def test_by_default_it_gets_the_c_over_im_of_the_amplifier_law_as_in_satmaster(self, client, lone):
        # отчёт 92: SatMaster считает C/IM и единственной несущей; без него HPA вышла бы на 0.8 дБ меньше
        body = budget(client, lone)
        assert clear(body)["downlink"]["interference"]["intermodulation_db"] == pytest.approx(KU_TWTA_AT_IBO_4_96, abs=0.05)
        assert any(a["key"] == "transponder.c_over_im_db" and a["source"] == "computed" for a in body["assumptions"])

    def test_the_margin_is_lower_by_the_effect_of_that_c_over_im(self, client, lone):
        with_im = clear(budget(client, lone))["end_to_end"]["c_over_ni_db"]
        lone["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False
        without = clear(budget(client, lone))["end_to_end"]["c_over_ni_db"]
        assert without - with_im > 1.0  # near saturation the intermodulation of the law dominates

    def test_a_typed_c_over_im_wins_over_the_option(self, client, lone):
        lone["satellite"]["transponder"].update(c_over_im_for_lone_carrier=True, c_over_im_db=30.0)
        assert clear(budget(client, lone))["downlink"]["interference"]["intermodulation_db"] == 30.0

    def test_a_given_input_back_off_is_used_for_the_law(self, client, lone):
        lone["satellite"]["transponder"].pop("obo_total_db")
        lone["satellite"]["transponder"].update(ibo_total_db=4.96, c_over_im_for_lone_carrier=True)
        assert clear(budget(client, lone))["downlink"]["interference"]["intermodulation_db"] == pytest.approx(KU_TWTA_AT_IBO_4_96, abs=0.05)

    def test_a_shared_transponder_is_not_touched_by_the_option(self, client, lone):
        lone["satellite"]["transponder"]["carriers"] = 4
        plain = clear(budget(client, lone))["downlink"]["interference"]["intermodulation_db"]
        lone["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = True
        assert clear(budget(client, lone))["downlink"]["interference"]["intermodulation_db"] == plain
        assert plain is not None


class TestNoteAboutTheLoneCarrier:
    def test_switched_off_near_saturation_the_note_is_a_warning_with_the_size_of_the_effect(self, client, lone):
        lone["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False
        body = budget(client, lone)
        note = next(n for n in body["validity"] if n["code"] == "transponder.lone_carrier_im")
        assert note["severity"] == "warning" and "SatMaster" in note["message"] and f"{KU_TWTA_AT_IBO_4_96:.1f}" in note["message"]

    def test_a_link_limited_by_its_noise_has_nothing_to_say(self, client, lone):
        # the law gives 23.8 dB at OBO 9 dB; against the noise of a weak link that is not worth a remark
        lone["satellite"]["transponder"].update(obo_total_db=9.0, c_over_im_for_lone_carrier=False)
        lone["uplink"]["hpa_power_w"] = 2.0
        assert "transponder.lone_carrier_im" not in codes(budget(client, lone))

    def test_the_note_is_only_there_when_the_c_over_im_is_switched_off(self, client, lone):
        assert "transponder.lone_carrier_im" not in codes(budget(client, lone))  # AUTO = SatMaster: сказать нечего
        lone["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False
        assert "transponder.lone_carrier_im" in codes(budget(client, lone))
        lone["satellite"]["transponder"].update(c_over_im_db=20.0)
        assert "transponder.lone_carrier_im" not in codes(budget(client, lone))
