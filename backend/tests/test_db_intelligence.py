import pytest
from mysql.connector import errors
from app.db import pool
from app.db.repositories import analyses, alerts, weather, health, chat, knowledge, reference
from tests.helpers import make_user_and_farm

CROP = {"top_crop": "rice", "top_confidence": 0.874}


def _crop_run(user, farm, **kw):
    return analyses.create(user, farm["id"], "crop", None, {"N": 90}, {"top": "rice"}, {"why": []}, "Rice — 87.4%", CROP, **kw)


# ---------- analyses ----------
def test_run_roundtrip_returns_original_inputs_output_explanation(user, farm):
    rid = _crop_run(user, farm)
    r = analyses.get(user, rid)
    assert r["input_json"] == {"N": 90} and r["output_json"] == {"top": "rice"} and r["explanation_json"] == {"why": []}
    assert float(r["detail"]["top_confidence"]) == 0.874 and r["headline"] == "Rice — 87.4%"


def test_user_cannot_read_another_users_run(user, farm):
    rid = _crop_run(user, farm)
    other, _ = make_user_and_farm("other@example.com")
    assert analyses.get(other, rid) is None
    assert analyses.list_for_user(other) == []


def test_header_and_detail_are_atomic(user, farm):
    with pytest.raises(errors.DatabaseError):  # confidence > 1 violates CHECK on the detail row
        analyses.create(user, farm["id"], "crop", None, {}, {}, None, "bad", {"top_crop": "rice", "top_confidence": 1.5})
    assert pool.fetch_one("SELECT COUNT(*) AS n FROM analysis_runs")["n"] == 0  # header rolled back too


def test_unknown_kind_rejected(user, farm):
    with pytest.raises(ValueError):
        analyses.create(user, farm["id"], "pesticide", None, {}, {}, None, "x", {})


def test_yield_and_fertilizer_details_and_interval_check(user, farm):
    analyses.create(user, farm["id"], "yield", None, {}, {}, None, "4.82 t/ha",
                    {"crop": "Rice", "state": "Punjab", "season": "Kharif", "predicted_t_ha": 4.82, "interval_low": 4.1, "interval_high": 5.5})
    analyses.create(user, farm["id"], "fertilizer", None, {}, {}, None, "Fertilizer analysis",
                    {"target_crop": "rice", "n_status": "low", "p_status": "optimal", "k_status": "high", "product": None, "product_source": "none"})
    with pytest.raises(errors.DatabaseError):
        analyses.create(user, farm["id"], "yield", None, {}, {}, None, "x",
                        {"crop": "Rice", "state": "P", "season": "K", "predicted_t_ha": 4, "interval_low": 6, "interval_high": 5})
    assert analyses.latest(user, "yield")["detail"]["crop"] == "Rice"


def test_history_view_lists_newest_first_with_filter(user, farm):
    a = _crop_run(user, farm, created_at="2026-10-02 08:00:00")
    b = _crop_run(user, farm, created_at="2026-10-07 08:00:00")
    analyses.create(user, farm["id"], "yield", None, {}, {}, None, "4.82 t/ha",
                    {"crop": "Rice", "state": "P", "season": "K", "predicted_t_ha": 4.82, "interval_low": None, "interval_high": None},
                    created_at="2026-10-05 08:00:00")
    ids = [r["id"] for r in analyses.list_for_user(user)]
    assert ids[0] == b and ids[-1] == a and len(ids) == 3
    assert [r["kind"] for r in analyses.list_for_user(user, kind="yield")] == ["yield"]
    assert len(analyses.list_for_user(user, since="2026-10-04")) == 2


def test_analytics_helpers(user, farm):
    for crop in ("rice", "rice", "maize"):
        analyses.create(user, farm["id"], "crop", None, {}, {}, None, crop, {"top_crop": crop, "top_confidence": 0.8})
    assert {c["crop"]: c["n"] for c in analyses.crop_counts(user)} == {"rice": 2, "maize": 1}


def test_demo_flag_preserved(user, farm):
    rid = _crop_run(user, farm, is_demo=True)
    assert analyses.get(user, rid)["is_demo"] == 1


# ---------- alerts ----------
def _alert(farm, key="wx_rain", priority="high", category="weather", **kw):
    return alerts.upsert_open(farm["id"], category, priority, "Heavy rain", "What", "Why", "Action", key, **kw)


def test_open_alert_deduplicates_by_key(farm):
    a, created = _alert(farm); b, created2 = _alert(farm)
    assert created and not created2 and a == b
    assert len(alerts.list_for_farm(farm["id"])) == 1


def test_resolved_alert_can_reopen(farm):
    a, _ = _alert(farm)
    assert alerts.resolve(farm["id"], a)
    b, created = _alert(farm)
    assert created and b != a
    assert len(alerts.list_for_farm(farm["id"], resolved=True)) == 1  # history keeps the old one


def test_read_state_and_counts(farm):
    a, _ = _alert(farm, "k1", "critical"); _alert(farm, "k2", "low")
    assert alerts.counts(farm["id"]) == {"open": 2, "unread": 2, "by_priority": {"critical": 1, "low": 1}}
    alerts.mark_read(farm["id"], a)
    assert alerts.counts(farm["id"])["unread"] == 1
    assert [x["id"] for x in alerts.list_for_farm(farm["id"], unread=True)] != [a]
    assert [x["id"] for x in alerts.list_for_farm(farm["id"], unread=False)] == [a]


def test_priority_sort_order_and_filters(farm):
    for key, pr, cat in [("a", "low", "farm"), ("b", "critical", "weather"), ("c", "medium", "crop"), ("d", "info", "yield"), ("e", "high", "fertilizer")]:
        _alert(farm, key, pr, cat)
    order = [x["priority"] for x in alerts.list_for_farm(farm["id"], sort="priority")]
    assert order == ["critical", "high", "medium", "low", "info"]
    assert [x["category"] for x in alerts.list_for_farm(farm["id"], category="crop")] == ["crop"]
    assert [x["priority"] for x in alerts.list_for_farm(farm["id"], priority="high")] == ["high"]


def test_sort_is_whitelisted_and_filters_are_parameterized(farm):
    _alert(farm)
    with pytest.raises(ValueError):
        alerts.list_for_farm(farm["id"], sort="created_at; DROP TABLE alerts")
    assert alerts.list_for_farm(farm["id"], category="weather' OR '1'='1") == []
    assert len(alerts.list_for_farm(farm["id"])) == 1


def test_alert_enum_rejects_invalid_priority(farm):
    with pytest.raises(errors.DatabaseError):
        alerts.upsert_open(farm["id"], "weather", "urgent", "t", "w", "y", "a", "k")


def test_alerts_isolated_between_farms(farm):
    _, other_farm = make_user_and_farm("o@example.com")
    a, _ = _alert(farm)
    assert alerts.get(other_farm["id"], a) is None
    assert alerts.mark_read(other_farm["id"], a) is False
    assert alerts.resolve(other_farm["id"], a) is False
    assert alerts.get(farm["id"], a)["resolved_at"] is None


def test_resolve_by_key_for_rules_engine(farm):
    _alert(farm, "wx_heat")
    assert alerts.resolve_by_key(farm["id"], "wx_heat") == 1
    assert alerts.resolve_by_key(farm["id"], "wx_heat") == 0


# ---------- weather / health ----------
def test_weather_snapshot_roundtrip_and_latest(farm):
    weather.add(farm["id"], "open_meteo", 31.5, 70, 0, 12, {"raw": 1}, {"heat": "high"}, fetched_at="2026-10-01 06:00:00")
    weather.add(farm["id"], "open_meteo", 29.0, 80, 12.5, 9, {"raw": 2}, {"rain": "medium"}, fetched_at="2026-10-02 06:00:00")
    w = weather.latest(farm["id"])
    assert w["temp_c"] == 29.0 and w["risks_json"] == {"rain": "medium"} and w["payload_json"] == {"raw": 2}
    assert len(weather.series(farm["id"], since="2026-10-02")) == 1


def test_health_score_bounds_enforced(farm):
    health.add(farm["id"], 72.5, {"nutrients": 0.8}, "v1")
    assert health.latest(farm["id"])["score"] == 72.5
    with pytest.raises(errors.DatabaseError):
        health.add(farm["id"], 140, {}, "v1")


# ---------- chat ----------
def test_chat_flow_and_ownership(user):
    other, _ = make_user_and_farm("o@example.com")
    cid = chat.create_conversation(user, "Rice questions")
    chat.add_message(cid, "user", "Why rice?")
    chat.add_message(cid, "assistant", "Because…", intents=["ml_explain"], context_used=[{"type": "crop_run", "id": 1}],
                     sources=[{"title": "T", "publisher": "P", "passage": "x"}])
    msgs = chat.messages(user, cid)
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["sources_json"][0]["publisher"] == "P"
    assert chat.messages(other, cid) == [] and chat.get_conversation(other, cid) is None
    assert chat.delete_conversation(other, cid) is False
    assert chat.delete_conversation(user, cid) is True
    assert pool.fetch_one("SELECT COUNT(*) AS n FROM chat_messages")["n"] == 0


# ---------- knowledge ----------
def test_knowledge_ingest_is_idempotent_and_joins_metadata():
    doc, created = knowledge.add_document("Crop Rotation Basics", "AgriIntel curated notes", "h" * 64, topic="practices")
    again, created2 = knowledge.add_document("Crop Rotation Basics", "AgriIntel curated notes", "h" * 64)
    assert created and not created2 and doc == again
    knowledge.add_chunks(doc, [{"index": 0, "section": "Overview", "text": "Rotation alternates crops.", "token_count": 4}])
    c = knowledge.all_chunks()[0]
    assert c["title"] == "Crop Rotation Basics" and c["review_status"] == "curated_unreviewed" and c["embedding"] is None
    with pytest.raises(errors.IntegrityError):
        knowledge.add_chunks(doc, [{"index": 0, "text": "dup position", "token_count": 2}])


# ---------- reference data ----------
def test_reference_yield_load_and_query():
    n = reference.replace_all([("Rice", 2018, "Kharif", "Punjab", 100.0, 400.0, 4.0, 900.0), ("Rice", 2019, "Kharif", "Punjab", 100.0, 420.0, 4.2, 950.0)])
    assert n == 2 and [r["crop_year"] for r in reference.series("Rice", "Punjab")] == [2018, 2019]
    assert reference.supported_crops()[0]["crop"] == "Rice"
    reference.replace_all([])  # replace is a full reload, not an append
    assert reference.series("Rice", "Punjab") == []
