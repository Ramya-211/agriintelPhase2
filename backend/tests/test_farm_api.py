import csv
from pathlib import Path
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from app.deps import current_farm
from app.errors import register_error_handlers
from app.farm import options
from tests.helpers import register

DATA = Path(__file__).resolve().parents[2] / "data" / "raw"


@pytest.fixture
def authed(client):
    register(client)
    return client


def test_profile_endpoints_require_login(client):
    assert client.get("/api/farm").status_code == 401
    assert client.put("/api/farm", json={"name": "x"}).status_code == 401


def test_new_user_has_empty_profile_and_zero_completeness(authed):
    body = authed.get("/api/farm").json()
    assert body["profile"] is None and body["completeness"]["pct"] == 0 and len(body["completeness"]["missing"]) == 10


def test_creating_profile_requires_name(authed):
    r = authed.put("/api/farm", json={"state": "Telangana"})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "name"


def test_create_then_partial_update_recomputes_completeness(authed):
    r = authed.put("/api/farm", json={"name": "Green Valley", "state": "telangana"})  # case-insensitive choice
    p = r.json()
    assert p["profile"]["state"] == "Telangana" and p["completeness"]["pct"] == 15
    r2 = authed.put("/api/farm", json={"latitude": 17.385, "longitude": 78.4867, "season": "Kharif"}).json()
    assert r2["profile"]["name"] == "Green Valley" and r2["profile"]["latitude"] == 17.385  # earlier fields kept
    assert r2["completeness"]["pct"] == 15 + 15 + 10
    assert authed.get("/api/auth/me").json()["has_farm_profile"] is True


def test_explicit_null_or_blank_clears_optional_field_but_name_cannot_be_cleared(authed):
    authed.put("/api/farm", json={"name": "F", "soil_type": "Loamy", "irrigation": "Drip"})
    p = authed.put("/api/farm", json={"soil_type": None, "irrigation": "  "}).json()["profile"]
    assert p["soil_type"] is None and p["irrigation"] is None
    r = authed.put("/api/farm", json={"name": ""})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "name"


@pytest.mark.parametrize("payload,field,fragment", [
    ({"name": "F", "state": "Atlantis"}, "state", "Choose a state"),
    ({"name": "F", "current_crop": "dragonfruit"}, "current_crop", "Choose a crop"),
    ({"name": "F", "season": "Monsoon"}, "season", "Choose a season"),
    ({"name": "F", "soil_ph": 15}, "soil_ph", "Soil pH must be at most 14"),
    ({"name": "F", "area_ha": 0}, "area_ha", "Farm area must be greater than 0"),
    ({"name": "F", "nitrogen": -5}, "nitrogen", "Nitrogen must be at least 0"),
    ({"name": "F", "latitude": 95, "longitude": 10}, "latitude", "Latitude must be at most 90"),
    ({"name": "F", "soil_ph": "acidic"}, "soil_ph", "Soil pH must be a number"),
    ({"name": "F", "latitude": 17.3}, "", "both latitude and longitude"),
])
def test_validation_errors_are_field_level_and_readable(authed, payload, field, fragment):
    r = authed.put("/api/farm", json=payload)
    assert r.status_code == 422
    details = r.json()["error"]["details"]
    assert any(d["field"] == field and fragment in d["message"] for d in details), details


def test_crop_choice_is_normalised_to_canonical_spelling(authed):
    assert authed.put("/api/farm", json={"name": "F", "current_crop": "Rice"}).json()["profile"]["current_crop"] == "rice"


def test_client_cannot_assign_ownership_or_unknown_fields(authed, make_client):
    other = make_client(); register(other, email="b@example.com")
    authed.put("/api/farm", json={"name": "Mine", "user_id": 999, "id": 999, "completeness_pct": 100})
    mine = authed.get("/api/farm").json()
    assert mine["profile"]["completeness_pct"] == 10 and mine["profile"]["id"] != 999
    assert other.get("/api/farm").json()["profile"] is None  # other user unaffected and sees only their own


def test_each_user_sees_only_their_own_farm(authed, make_client):
    other = make_client(); register(other, email="b@example.com")
    authed.put("/api/farm", json={"name": "Asha's farm"}); other.put("/api/farm", json={"name": "Ben's farm"})
    assert authed.get("/api/farm").json()["profile"]["name"] == "Asha's farm"
    assert other.get("/api/farm").json()["profile"]["name"] == "Ben's farm"


def test_options_endpoint_is_public_and_complete(client):
    o = client.get("/api/farm/options").json()
    assert set(o) == {"states", "seasons", "crops", "soil_types", "irrigation"} and "Telangana" in o["states"]


def test_option_lists_match_the_datasets_they_come_from():
    with open(DATA / "crop_yield.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert set(options.STATES) == {r["State"].strip() for r in rows}
    assert set(options.SEASONS) == {r["Season"].strip() for r in rows}
    with open(DATA / "crop_recommendation.csv", newline="", encoding="utf-8") as f:
        assert set(options.CROPS) == {r["label"].strip() for r in csv.DictReader(f)}


def test_current_farm_dependency_demands_a_profile(client):
    """The shared dependency used by every farm-scoped route (crop, yield, alerts, ...)."""
    mini = FastAPI(); register_error_handlers(mini)
    mini.add_api_route("/farm-scoped", lambda farm=Depends(current_farm): {"farm_id": farm["id"]})
    c = TestClient(mini)
    assert c.get("/farm-scoped").status_code == 401
    c.cookies.update(register(client).cookies)
    r = c.get("/farm-scoped")
    assert r.status_code == 409 and r.json()["error"]["code"] == "farm_profile_required"
    client.put("/api/farm", json={"name": "F"})
    assert c.get("/farm-scoped").status_code == 200
