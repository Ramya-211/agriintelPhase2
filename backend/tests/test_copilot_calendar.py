"""Copilot x crop calendar. The LLM is MOCKED: these prove which authorised records are placed in front of it, not what a real model would answer."""
from datetime import date, timedelta

from tests.test_copilot_api import fake, me, new_conv, ask, farmer  # noqa: F401
from tests.helpers import register

TODAY = date.today()


def _setup(c):
    f = c.post("/api/farms", json={"name": "Green Valley", "state": "Karnataka"}).json()
    c.post("/api/crop-cycles", json={"farm_id": f["id"], "crop": "rice", "variety": "BPT 5204", "sowing_date": (TODAY - timedelta(days=40)).isoformat(), "area_ha": 2})
    c.post("/api/crop-cycles", json={"farm_id": f["id"], "crop": "tomato", "sowing_date": (TODAY - timedelta(days=10)).isoformat()})
    return f


def test_calendar_records_reach_the_model_for_a_paddy_question(me, fake):
    _setup(me)
    cid = new_conv(me)
    r = ask(me, cid, "I sowed paddy on 10 June. What activities should I plan next?")
    assert r.status_code == 200, r.text
    turn = fake.last_turn
    assert "Your crop cycles and calendar" in turn and "BPT 5204" in turn and "tomato" in turn and f"Today's date: {TODAY.isoformat()}" in turn
    assert "ESTIMATE from general guidance" in turn and "farmer-entered" in turn
    assert any(s["kind"] == "crop_calendar" for s in r.json()["assistant_message"]["sources"])


def test_no_cycles_is_reported_as_missing_not_invented(me, fake):
    me.post("/api/farms", json={"name": "Empty"})
    r = ask(me, new_conv(me), "What should I do next for my crops?")
    assert r.status_code == 200 and "No crop cycles are saved" in fake.last_turn and "crop_calendar" not in fake.last_turn.split("<question>")[0].split('kind="')[-1][:20]


def test_other_users_cycles_never_reach_the_model(me, fake, make_client):
    _setup(me)
    o = make_client(); register(o, "o@example.com"); o.post("/api/farms", json={"name": "Theirs"})
    from tests.test_copilot_api import fake as _f  # noqa: F401
    r = ask(o, new_conv(o), "Show my crop cycles and upcoming activities")
    assert r.status_code == 200 and "BPT 5204" not in fake.last_turn and "No crop cycles are saved" in fake.last_turn


def test_general_question_does_not_pull_in_farm_calendar(me, fake):
    _setup(me)
    ask(me, new_conv(me), "What is crop rotation?")
    assert "Your crop cycles and calendar" not in fake.last_turn
