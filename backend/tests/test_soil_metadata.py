"""Soil analyses record the test date and where the values came from; reports show both."""
from datetime import date, timedelta

import pytest

from tests.helpers import register


@pytest.fixture
def farmed(client):
    register(client)
    assert client.put("/api/farm", json={"name": "Soil Farm", "state": "Punjab", "current_crop": "rice"}).status_code == 200
    return client


def test_soil_metadata_is_stored_and_reported(farmed):
    r = farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 40, "P": 40, "K": 40, "test_date": "2026-09-01", "value_source": "laboratory"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["test_date"] == "2026-09-01" and d["value_source"] == "laboratory"
    assert "laboratory" in d["value_source_note"].lower() and "not verified" in d["value_source_note"].lower()
    csv = farmed.get("/api/reports/soil_health.csv")
    assert csv.status_code == 200
    text = csv.content.decode("utf-8-sig")
    assert "Soil test date" in text and "2026-09-01" in text and "Laboratory (reported by farmer)" in text


def test_default_value_source_is_farmer_entered(farmed):
    d = farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 40, "P": 40, "K": 40}).json()
    assert d["value_source"] == "farmer_entered" and d["test_date"] is None


def test_invalid_test_date_and_source_rejected(farmed):
    future = (date.today() + timedelta(days=30)).isoformat()
    for extra in ({"test_date": future}, {"test_date": "1990-01-01"}, {"value_source": "guess"}):
        r = farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 40, "P": 40, "K": 40, **extra})
        assert r.status_code == 422, extra
