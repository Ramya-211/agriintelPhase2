"""State-level reference yield estimate with exact SHAP explanation and a validated prediction interval."""
import math
from functools import lru_cache

import numpy as np
import pandas as pd
import shap

from . import registry
from .crop import InvalidInput

NUM_LABELS = {"rainfall_mm": "Annual rainfall (mm)", "temp_avg": "Average temperature (°C)", "temp_max": "Maximum temperature (°C)", "temp_min": "Minimum temperature (°C)",
              "fert_kg_per_ha": "State fertilizer use (kg/ha)", "pest_kg_per_ha": "State pesticide use (kg/ha)"}
SCOPE = "State-level reference estimate. It describes typical yield for this crop in this state, not an exact prediction for an individual farm."


class Unsupported(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message); self.code, self.message = code, message


@lru_cache(maxsize=1)
def _explainer():
    return shap.TreeExplainer(registry.artifact("yield")["model"])


def crop_map() -> dict:
    return registry.json_asset("crop_mapping.json")


def supported() -> list[dict]:
    return [{"crop": k, "dataset_crop": v} for k, v in crop_map()["supported"].items()]


def resolve_crop(crop: str) -> str:
    m = crop_map()
    if crop in m["supported"]: return m["supported"][crop]
    if crop in m["unsupported"]:
        raise Unsupported("crop_unsupported", f"Yield forecast unavailable for this crop: {m['unsupported'][crop]}.")
    raise Unsupported("crop_unknown", "Yield forecast unavailable for this crop.")


def state_defaults(state: str) -> dict:
    d = registry.artifact("yield")["state_defaults"].get(state)
    if d is None:
        raise Unsupported("state_unsupported", f"Yield forecast unavailable for {state}: no reliable climate and input data for it in the reference dataset.")
    return d


def predict(crop: str, state: str, season: str, overrides: dict | None = None) -> dict:
    a = registry.artifact("yield")
    ds_crop = resolve_crop(crop)
    defaults = state_defaults(state)
    combo = next((c for c in a["combos"] if c["crop"] == ds_crop and c["state"] == state and c["season"] == season), None)
    if combo is None:
        seasons = sorted({c["season"] for c in a["combos"] if c["crop"] == ds_crop and c["state"] == state})
        hint = f" It has records for: {', '.join(seasons)}." if seasons else " The reference data has no records of this crop in this state."
        raise Unsupported("no_history", f"Yield forecast unavailable for {crop} in {state} ({season}).{hint}")
    inputs, overridden = dict(defaults), []
    for k, v in (overrides or {}).items():
        if k not in a["num_features"]: raise InvalidInput(k, "Unknown input.")
        try: fv = float(v)
        except (TypeError, ValueError): raise InvalidInput(k, f"{NUM_LABELS[k]} must be a number.")
        may_be_negative = k in ("temp_avg", "temp_min")          # sub-zero temperatures are physically valid; the other inputs are not
        if not math.isfinite(fv) or (fv < 0 and not may_be_negative): raise InvalidInput(k, f"{NUM_LABELS[k]} has an invalid value.")
        inputs[k] = fv; overridden.append(k)

    enc = a["encoder"]
    row = {**inputs, "year": a["last_year"], "crop": ds_crop, "state": state, "season": season}
    cs_mean, cs_n = _enc(enc, ds_crop, state)
    X = {c: 0.0 for c in a["columns"]}
    for k in a["num_features"] + (["year"] if a["use_year"] else []): X[k] = float(row[k])
    for c, v in (("crop", ds_crop), ("state", state), ("season", season)): X[f"{c}={v}"] = 1.0
    X["cs_mean_log_yield"], X["cs_history_n"] = float(cs_mean), float(cs_n)
    Xdf = pd.DataFrame([X], columns=a["columns"])
    log_pred = float(a["model"].predict(Xdf)[0])
    est = math.exp(log_pred)
    q = a["conformal_q_log"]
    interval = ({"low": round(est * math.exp(-q), 3), "high": round(est * math.exp(q), 3), "nominal": round(1 - a["alpha"], 2)}
                if a["interval_justified"] else None)

    ex = _explainer(); sv = ex.shap_values(Xdf)[0]; base = float(np.atleast_1d(ex.expected_value)[0])
    idx = {c: i for i, c in enumerate(a["columns"])}
    contrib = {g: float(sum(sv[idx[c]] for c in cols)) for g, cols in a["groups"].items()}
    history = math.exp(float(cs_mean))
    factors = sorted(({"factor": g, "log_effect": round(v, 4), "multiplier": round(math.exp(v), 3), "direction": "raises" if v > 0.005 else "lowers" if v < -0.005 else "neutral"}
                      for g, v in contrib.items()), key=lambda f: -abs(f["log_effect"]))
    weather_share = sum(abs(contrib[g]) for g in ("Rainfall", "Temperature", "State fertilizer use", "State pesticide use") if g in contrib)
    total = sum(abs(v) for v in contrib.values()) or 1.0
    return {"crop": crop, "dataset_crop": ds_crop, "state": state, "season": season, "estimate_t_ha": round(est, 3), "interval": interval,
            "history": {"typical_t_ha": round(history, 3), "records": int(cs_n), "basis": "geometric mean of this crop's yields in this state across all years in the reference data",
                        "last_year": a["last_year"]},
            "inputs": {k: {"label": NUM_LABELS[k], "value": inputs[k], "source": "your override" if k in overridden else f"{state} average, {a['last_year'] - 4}-{a['last_year']}"} for k in a["num_features"]},
            "explanation": {"method": "SHAP TreeExplainer (exact), log scale: multipliers compose multiplicatively on top of the dataset-wide average estimate",
                            "dataset_average_t_ha": round(math.exp(base), 3), "factors": factors,
                            "weather_and_inputs_share_pct": round(weather_share / total * 100, 1),
                            "summary": (f"The estimate is mainly {crop}'s own record in {state} (typically {history:.2f} t/ha over {int(cs_n)} records)"
                                        f"; rainfall, temperature and state input levels account for about {weather_share / total * 100:.0f}% of the model's explanation.")},
            "scope": SCOPE, "model": registry.model_info("yield")}


def _enc(enc, ds_crop, state):
    hit = enc["cs"].get((ds_crop, state))
    return hit if hit else (enc["crop"].get(ds_crop, enc["global"]), 0)
