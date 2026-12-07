"""Crop recommendation: raw random-forest vote-share probabilities (NOT calibrated) + SHAP explanation in plain language."""

import math
from functools import lru_cache
from sklearn.ensemble import RandomForestClassifier
import numpy as np
import pandas as pd
import shap

from . import registry

FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
META = {  # label, unit (None = unitless / dataset units)
    "N": ("Nitrogen", "dataset units"), "P": ("Phosphorus", "dataset units"), "K": ("Potassium", "dataset units"),
    "temperature": ("Temperature", "°C"), "humidity": ("Humidity", "%"), "ph": ("Soil pH", ""), "rainfall": ("Rainfall", "mm"),
}
METHOD_NOTE = ("Factor contributions come from SHAP on the underlying random forest (in probability points for the selected crop). "
               "The probability shown is the forest's raw vote share (not a calibrated likelihood); base rate + the contributions equals it exactly.")


class InvalidInput(ValueError):
    """Carries a field-level message the API layer can surface."""
    def __init__(self, field: str, message: str):
        super().__init__(message); self.field, self.message = field, message


@lru_cache(maxsize=1)
def _explainer():
    pipeline = registry.artifact("crop")["raw_model"]

    # The final step of the pipeline is the fitted Random Forest.
    forest = pipeline.steps[-1][1]

    if not isinstance(forest, RandomForestClassifier):
        raise TypeError(
            "Expected RandomForestClassifier as the final pipeline step."
        )

    return shap.TreeExplainer(forest)


def _clean(inputs: dict) -> dict:
    out = {}
    for f in FEATURES:
        if f not in inputs or inputs[f] is None:
            raise InvalidInput(f, f"{META[f][0]} is required.")
        try:
            v = float(inputs[f])
        except (TypeError, ValueError):
            raise InvalidInput(f, f"{META[f][0]} must be a number.")
        if not math.isfinite(v):
            raise InvalidInput(f, f"{META[f][0]} must be a finite number.")
        out[f] = v
    return out


def _fmt(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"


def _factor(f: str, value: float, contribution: float, crop: str, ref: dict) -> dict:
    label, unit = META[f]
    r = ref[crop][f]
    lo, hi = r["p10"], r["p90"]
    pos = "below" if value < lo else "above" if value > hi else "within"
    u = f" {unit}" if unit and unit != "dataset units" else ""
    rng = f"{_fmt(lo)}–{_fmt(hi)}{u}"
    pts = contribution * 100
    direction = "toward" if contribution > 0.0005 else "away from" if contribution < -0.0005 else "neutral"
    where = {"within": f"is within the typical range for {crop} ({rng})",
             "below": f"is below the typical range for {crop} ({rng})", "above": f"is above the typical range for {crop} ({rng})"}[pos]
    if direction == "neutral":
        sentence = f"{label} of {_fmt(value)}{u} {where}; it barely changes the result."
    else:
        sentence = f"{label} of {_fmt(value)}{u} {where}, pushing the model {direction} {crop} ({pts:+.1f} points)."
    return {"feature": f, "label": label, "value": value, "unit": unit, "contribution_pts": round(pts, 2), "direction": direction,
            "typical_range": [lo, hi], "position": pos, "sentence": sentence}


def recommend(inputs: dict, top_k: int = 5) -> dict:
    a = registry.artifact("crop")
    x = _clean(inputs)
    warnings = []
    for f in FEATURES:
        lo, hi = a["ranges"][f]
        if not lo <= x[f] <= hi:
            warnings.append({"feature": f, "message": f"{META[f][0]} of {_fmt(x[f])} is outside the range the model was trained on ({_fmt(lo)}–{_fmt(hi)}); treat this result with extra caution."})
    row = pd.DataFrame([x], columns=FEATURES)
    proba = a["model"].predict_proba(row)[0]
    classes = list(a["model"].classes_)
    order = np.argsort(proba)[::-1][:top_k]
    ranked = [{"crop": classes[i], "confidence": round(float(proba[i]), 4)} for i in order]
    top = ranked[0]["crop"]

    ex = _explainer()
    sv = ex.shap_values(row)
    ci = classes.index(top)
    vals = sv[ci][0] if isinstance(sv, list) else sv[0, :, ci]
    base = float(np.atleast_1d(ex.expected_value)[ci])
    factors = sorted((_factor(f, x[f], float(v), top, a["crop_reference"]) for f, v in zip(FEATURES, vals)), key=lambda d: -abs(d["contribution_pts"]))
    drivers = [f["label"] for f in factors if f["direction"] == "toward"][:2]
    margin = ranked[0]["confidence"] - (ranked[1]["confidence"] if len(ranked) > 1 else 0)
    summary = (f"{top.capitalize()} is the best match for these conditions"
               + (f", mainly because of {' and '.join(d.lower() for d in drivers)}." if drivers else ".")
               + (f" {ranked[1]['crop'].capitalize()} is a close second." if len(ranked) > 1 and margin < 0.15 else ""))
    return {"recommended": ranked[0], "alternatives": ranked[1:], "input": x, "warnings": warnings,
            "explanation": {"target_crop": top, "method": "SHAP TreeExplainer (exact) on the underlying random forest", "method_note": METHOD_NOTE,
                            "base_rate_pct": round(base * 100, 2), "summary": summary, "factors": factors},
            "model": registry.model_info("crop")}
