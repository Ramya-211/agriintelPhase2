import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.db.repositories import models
from app.ml import crop, fertilizer, registry, yield_model

ROOT = Path(__file__).resolve().parents[2]
GOOD = {"N": 90, "P": 42, "K": 43, "temperature": 20.9, "humidity": 82, "ph": 6.5, "rainfall": 203}


# ---------------- crop ----------------
def test_crop_probabilities_form_a_distribution_and_are_ranked():
    r = crop.recommend(GOOD, top_k=22)
    probs = [r["recommended"]["confidence"]] + [a["confidence"] for a in r["alternatives"]]
    assert len(probs) == 22 and abs(sum(probs) - 1) < 0.01 and probs == sorted(probs, reverse=True)
    assert r["recommended"]["crop"] == "rice"


def test_crop_explanation_adds_up_to_the_displayed_probability():
    """SHAP additivity: base rate + factor contributions == shown confidence (the reason raw forest probabilities ship)."""
    for row in [GOOD, {"N": 20, "P": 130, "K": 200, "temperature": 23, "humidity": 92, "ph": 6, "rainfall": 110},  # grapes-like
                {"N": 100, "P": 20, "K": 20, "temperature": 28, "humidity": 60, "ph": 7, "rainfall": 70}]:
        r = crop.recommend(row); e = r["explanation"]
        assert abs(e["base_rate_pct"] + sum(f["contribution_pts"] for f in e["factors"]) - r["recommended"]["confidence"] * 100) < 0.3


def test_crop_explanation_is_plain_language_and_complete():
    e = crop.recommend(GOOD)["explanation"]
    assert {f["feature"] for f in e["factors"]} == set(crop.FEATURES)
    assert all(f["sentence"] and "SHAP" not in f["sentence"] for f in e["factors"])
    assert [abs(f["contribution_pts"]) for f in e["factors"]] == sorted((abs(f["contribution_pts"]) for f in e["factors"]), reverse=True)
    assert e["target_crop"] == "rice" and e["method_note"]


def test_crop_is_deterministic():
    assert crop.recommend(GOOD) == crop.recommend(GOOD)


@pytest.mark.parametrize("bad,field", [({"N": None}, "N"), ({"humidity": "wet"}, "humidity"), ({"ph": float("nan")}, "ph"), ({"rainfall": float("inf")}, "rainfall")])
def test_crop_rejects_bad_inputs_with_field_names(bad, field):
    with pytest.raises(crop.InvalidInput) as e:
        crop.recommend({**GOOD, **bad})
    assert e.value.field == field and e.value.message


def test_crop_missing_field_named():
    with pytest.raises(crop.InvalidInput) as e:
        crop.recommend({k: v for k, v in GOOD.items() if k != "K"})
    assert e.value.field == "K"


def test_crop_warns_when_outside_training_range_but_still_answers():
    r = crop.recommend({**GOOD, "temperature": 60})
    assert r["warnings"] and r["warnings"][0]["feature"] == "temperature" and r["recommended"]["crop"]


def test_crop_sanity_on_real_rows_per_class():
    df = pd.read_csv(ROOT / "data/raw/crop_recommendation.csv").groupby("label").head(3)
    hits = sum(crop.recommend(r[crop.FEATURES].to_dict(), top_k=3)["recommended"]["crop"] == r["label"] for _, r in df.iterrows())
    assert hits / len(df) >= 0.95


# ---------------- yield ----------------
def test_yield_estimate_interval_and_history_are_coherent():
    y = yield_model.predict("rice", "Punjab", "Kharif")
    assert y["estimate_t_ha"] > 0 and y["interval"]["low"] < y["estimate_t_ha"] < y["interval"]["high"]
    assert 0.3 < y["estimate_t_ha"] / y["history"]["typical_t_ha"] < 3 and y["history"]["records"] > 0
    assert "state-level" in y["scope"].lower() and y["model"]["version"] == "yield-v1"


def test_yield_explanation_groups_cover_every_factor_and_state_inputs_are_labelled():
    y = yield_model.predict("maize", "Karnataka", "Kharif")
    names = {f["factor"] for f in y["explanation"]["factors"]}
    assert "Typical yield for this crop in this state" in names and "Rainfall" in names
    assert 0 <= y["explanation"]["weather_and_inputs_share_pct"] <= 100
    assert all(v["source"].startswith("Karnataka average") for v in y["inputs"].values())


def test_yield_overrides_change_result_and_are_marked():
    base = yield_model.predict("rice", "Punjab", "Kharif")
    hi = yield_model.predict("rice", "Punjab", "Kharif", {"rainfall_mm": base["inputs"]["rainfall_mm"]["value"] * 1.8, "temp_min": -2})
    assert hi["inputs"]["rainfall_mm"]["source"] == "your override" and hi["inputs"]["temp_min"]["value"] == -2


@pytest.mark.parametrize("bad", [{"rainfall_mm": -5}, {"rainfall_mm": "lots"}, {"bogus": 1}, {"fert_kg_per_ha": float("nan")}])
def test_yield_rejects_bad_overrides(bad):
    with pytest.raises(crop.InvalidInput):
        yield_model.predict("rice", "Punjab", "Kharif", bad)


@pytest.mark.parametrize("args,code", [(("cotton", "Punjab", "Kharif"), "crop_unsupported"), (("apple", "Punjab", "Kharif"), "crop_unsupported"),
                                       (("kidneybeans", "Punjab", "Kharif"), "crop_unsupported"), (("notacrop", "Punjab", "Kharif"), "crop_unknown"),
                                       (("rice", "Jammu and Kashmir", "Kharif"), "state_unsupported"), (("rice", "Punjab", "Winter"), "no_history")])
def test_yield_refuses_instead_of_inventing_an_estimate(args, code):
    with pytest.raises(yield_model.Unsupported) as e:
        yield_model.predict(*args)
    assert e.value.code == code and "unavailable" in e.value.message.lower()


def test_every_app_supported_crop_has_a_working_forecast_somewhere():
    a = registry.artifact("yield")
    for key, ds in yield_model.crop_map()["supported"].items():
        combo = next(c for c in a["combos"] if c["crop"] == ds)
        assert yield_model.predict(key, combo["state"], combo["season"])["estimate_t_ha"] > 0, key


def test_yield_metrics_beat_the_baseline_they_claim_to_beat():
    m = registry.report("yield")["metrics"]
    for scope in ("test_all_crops", "test_app_supported_crops"):
        assert m[scope]["model"]["mae"] < m[scope]["baseline_crop_state_mean"]["mae"]
        assert m[scope]["model"]["median_ape_pct"] < m[scope]["baseline_crop_state_mean"]["median_ape_pct"]
    r = registry.report("yield")["interval"]
    assert r["show_in_ui"] == (r["test_coverage_all"] >= 0.85 and r["test_coverage_app_crops"] >= 0.85)


# ---------------- fertilizer (rule/data-derived, never a model) ----------------
def test_nutrient_status_boundaries():
    ref = registry.json_asset("nutrient_reference.json")["crops"]["rice"]["N"]
    assert fertilizer.status_of(ref["p25"], ref) == ("optimal", 0.0) and fertilizer.status_of(ref["p75"], ref) == ("optimal", 0.0)
    assert fertilizer.status_of(ref["p25"] - 1, ref) == ("low", 1.0) and fertilizer.status_of(ref["p75"] + 2.5, ref) == ("high", 2.5)


def test_fertilizer_products_only_suggested_for_low_nutrients_and_labelled_as_rule():
    low_n = fertilizer.analyze("rice", 10, 48, 40)
    assert low_n["nutrients"][0]["status"] == "low" and low_n["guidance"]["source"] == "rule"
    assert all(p["composition_share"]["N"] > 0.5 for p in low_n["guidance"]["products"])
    assert "no machine-learning model" in low_n["guidance"]["not_a_model"].lower()
    ok = fertilizer.analyze("rice", 80, 48, 40)
    assert [n["status"] for n in ok["nutrients"]] == ["optimal"] * 3 and ok["guidance"]["products"] == [] and ok["guidance"]["source"] == "none"
    assert "soil test" in ok["caveat"].lower()


def test_fertilizer_gives_no_application_quantities():
    blob = json.dumps(fertilizer.analyze("rice", 10, 5, 5)["guidance"]).lower()
    assert not any(w in blob for w in ("kg/ha", "per acre", "dosage:", "apply "))


def test_fertilizer_high_nutrient_is_penalised_not_recommended():
    r = fertilizer.analyze("rice", 10, 140, 40)       # N low, P very high
    assert all(p["composition_share"]["P"] < 0.5 for p in r["guidance"]["products"])


@pytest.mark.parametrize("args,field", [(("dragonfruit", 1, 1, 1), "crop"), (("rice", -1, 1, 1), "N"), (("rice", 1, "x", 1), "P")])
def test_fertilizer_validation(args, field):
    with pytest.raises(crop.InvalidInput) as e:
        fertilizer.analyze(*args)
    assert e.value.field == field


# ---------------- registry, reproducibility, honesty guards ----------------
def _same(a, b):
    """Recursive equality with a tight float tolerance: MySQL's JSON type may alter the last ulp of a double."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return a == pytest.approx(b, rel=1e-12, abs=1e-15)
    return a == b


def test_register_models_writes_the_real_metrics_idempotently():
    ids = registry.register_all(); assert registry.register_all() == ids
    for task in ("crop", "yield"):
        row = models.get_active(task); rep = registry.report(task)
        assert row["id"] == ids[task] and row["version"] == rep["version"] and _same(row["metrics_json"], json.loads(json.dumps(rep["metrics"])))
        assert row["dataset_hash"] == rep["dataset_sha256"]


def test_metrics_comparison_helper_still_detects_real_changes():
    assert _same({"a": [1.0, {"b": 0.9018859144369944}]}, {"a": [1, {"b": 0.9018859144369943}]})
    assert not _same({"a": 0.90}, {"a": 0.91}) and not _same({"a": 1}, {"b": 1})


def test_reports_match_the_datasets_they_were_trained_on():
    for task, rel in (("crop", "data/raw/crop_recommendation.csv"), ("yield", "data/processed/crop_yield_clean.csv")):
        assert registry.report(task)["dataset_sha256"] == hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), f"{task}: dataset changed since training; retrain"


def test_missing_model_raises_a_clear_error(monkeypatch, tmp_path):
    registry.artifact.cache_clear()
    monkeypatch.setattr(registry, "ARTIFACT_DIR", tmp_path)
    with pytest.raises(registry.ModelUnavailable, match="Train it with"):
        registry.artifact("crop")
    registry.artifact.cache_clear()


def test_cleaned_yield_data_respects_documented_exclusions():
    d = pd.read_csv(ROOT / "data/processed/crop_yield_clean.csv")
    assert not d.crop.isin(["Coconut", "Cotton(lint)", "Jute", "Mesta", "Sannhamp"]).any()
    assert (d.yield_t_ha > 0).all() and (d.area_ha > 0).all() and "Jammu and Kashmir" not in set(d.state) and d.year.max() == 2019
    assert set(yield_model.crop_map()["supported"].values()) <= set(d.crop)


def test_fertilizer_leakage_finding_is_recorded_and_still_true():
    a = json.loads((ROOT / "ml/reports/fertilizer_ablation.json").read_text())["experiments"]
    assert a["npk_only"]["accuracy_mean"] > 0.95                                          # label is encoded in the product's own composition
    assert a["environment_only (temp, humidity, moisture)"]["accuracy_mean"] < 0.2        # real farm conditions carry almost no signal
