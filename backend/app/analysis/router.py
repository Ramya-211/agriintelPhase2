"""Crop Advisor, Yield Forecast and Fertilizer Analysis. Every successful analysis is saved for the signed-in user."""
from contextlib import contextmanager
from functools import lru_cache

import pandas as pd
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import JSONResponse

from ..deps import current_user
from ..db.repositories import farms
from ..errors import AppError
from ..farm import options
from ..ml import crop as crop_model, registry, yield_model
from ..ml.crop import InvalidInput
from . import common
from .schemas import CropIn, FertilizerIn, YieldIn

router = APIRouter(prefix="/api", tags=["analysis"])

CROP_LABELS = {"N": "Nitrogen", "P": "Phosphorus", "K": "Potassium", "temperature": "Temperature", "humidity": "Humidity", "ph": "Soil pH", "rainfall": "Rainfall",
               "crop": "Crop", "state": "State", "season": "Season"}
FARM_NPK = {"N": "nitrogen", "P": "phosphorus", "K": "potassium"}

PROBABILITY_SEMANTICS = {
    "type": "random_forest_vote_share",
    "calibrated": False,
    "text": ("Each probability is the share of the forest's 100+ trees that vote for that crop. It ranks crops against each other and equals "
             "the SHAP base rate plus the factor contributions shown, but it is NOT a calibrated likelihood or a suitability percentage. "
             "On held-out data the model is slightly under-confident (see model.metrics.ece)."),
    "explanation_unit": "percentage points of the selected crop's probability",
}
YIELD_SCOPE_WARNING = ("State-level reference estimate: it reflects typical yields of this crop in this state (state averages for rainfall, temperature, "
                       "fertilizer and pesticide), not a measurement or prediction for your individual farm.")


@contextmanager
def _guard():
    """Module-level InvalidInput -> field-level 422."""
    try:
        yield
    except InvalidInput as e:
        raise common.field_errors([{"field": e.field, "message": e.message}])


def _farm_for(user: dict, required: bool = True) -> dict:
    farm = farms.get_by_user(user["id"])
    if not farm:
        raise AppError(409, "farm_profile_required", "Create your farm profile first.", {"next": "/app/profile"})
    return farm


def _model_block(task: str, info: dict, model_id: int) -> dict:
    return {**info, "registered_model_id": model_id}


# ───────────────────────────── Crop Advisor ─────────────────────────────
@router.post("/crops/analyze")
def analyze_crop(body: CropIn, user: dict = Depends(current_user)):
    farm = _farm_for(user)
    raw = body.model_dump(exclude={"use_profile"})
    values, sources = common.prefill(raw, {k: v for k, v in common.PROFILE_SOURCE.items()} if body.use_profile else {}, farm, CROP_LABELS)
    common.require(values, crop_model.FEATURES, CROP_LABELS, body.use_profile)
    with _guard():
        res = crop_model.recommend({f: values[f] for f in crop_model.FEATURES}, top_k=5)
    mid = common.model_id_for("crop")
    rec = res["recommended"]
    result = {
        "recommended": {"crop": rec["crop"], "probability": rec["confidence"]},
        "alternatives": [{"crop": a["crop"], "probability": a["confidence"]} for a in res["alternatives"]],
        "probability_semantics": PROBABILITY_SEMANTICS,
        "input": res["input"], "input_sources": {f: sources.get(f, "request") for f in crop_model.FEATURES},
        "warnings": res["warnings"], "explanation": res["explanation"],
        "model": _model_block("crop", res["model"], mid),
    }
    headline = f"{rec['crop'].capitalize()} — {rec['confidence'] * 100:.1f}% model probability"
    saved = common.persist(user, farm, "crop", mid, {"values": res["input"], "sources": result["input_sources"], "use_profile": body.use_profile},
                           result, res["explanation"], headline, {"top_crop": rec["crop"], "top_confidence": rec["confidence"]})
    return {**saved, "kind": "crop", "headline": headline, **result}


# ───────────────────────────── Yield Forecast ─────────────────────────────
@lru_cache(maxsize=1)
def _yield_ranges() -> dict:
    df = pd.read_csv(registry.PROCESSED_DIR / "crop_yield_clean.csv", usecols=list(YieldIn.model_fields.keys() & {"rainfall_mm", "temp_avg", "temp_max", "temp_min", "fert_kg_per_ha", "pest_kg_per_ha"}))
    return {c: (float(df[c].min()), float(df[c].max())) for c in df.columns}


def _app_crop_of(dataset_crop: str) -> str | None:
    return next((k for k, v in yield_model.crop_map()["supported"].items() if v == dataset_crop), None)


@router.get("/yield/options")
def yield_options():
    """What the forecast can and cannot do, taken from the trained model's own coverage."""
    a = registry.artifact("yield")
    m = yield_model.crop_map()
    combos = sorted(({"crop": _app_crop_of(c["crop"]), "state": c["state"], "season": c["season"]} for c in a["combos"] if _app_crop_of(c["crop"])),
                    key=lambda c: (c["crop"], c["state"], c["season"]))
    return {"supported_crops": sorted(m["supported"]), "unsupported_crops": m["unsupported"], "combinations": combos,
            "states": sorted(a["state_defaults"]), "model": registry.model_info("yield"), "scope": yield_model.SCOPE}


def _unavailable(code: str, message: str, requested: dict):
    return {"available": False, "code": code, "message": message, "requested": requested, "saved": False, "scope": yield_model.SCOPE}


@router.post("/yield/analyze")
def analyze_yield(body: YieldIn, user: dict = Depends(current_user)):
    farm = _farm_for(user)
    cycle = common.cycle_context(user, farm, body.crop_cycle_id)
    raw = body.model_dump(exclude={"use_profile", "crop_cycle_id"})
    if cycle:                                   # the cycle supplies crop/season when the caller left them out; nothing else is assumed
        raw["crop"] = raw.get("crop") or (cycle["crop"] if cycle["crop"] in options.CROPS else None)
        raw["season"] = raw.get("season") or cycle.get("season")
    mapping = {"crop": "current_crop", "state": "state", "season": "season"} if body.use_profile else {}
    values, sources = common.prefill(raw, mapping, farm, CROP_LABELS)
    common.require(values, ["crop", "state", "season"], CROP_LABELS, body.use_profile)
    for f in ("crop", "state", "season"):
        sources.setdefault(f, "request")
    requested = {f: values[f] for f in ("crop", "state", "season")}
    overrides = {k: values[k] for k in ("rainfall_mm", "temp_avg", "temp_max", "temp_min", "fert_kg_per_ha", "pest_kg_per_ha") if values.get(k) is not None}

    try:
        defaults = yield_model.state_defaults(values["state"])
        yield_model.resolve_crop(values["crop"])
        eff = {**defaults, **overrides}
        if not eff["temp_min"] <= eff["temp_avg"] <= eff["temp_max"]:
            raise common.field_errors([{"field": "temp_avg", "message": "Temperatures must satisfy minimum ≤ average ≤ maximum."}])
        with _guard():
            res = yield_model.predict(values["crop"], values["state"], values["season"], overrides)
    except yield_model.Unsupported as e:
        return _unavailable(e.code, e.message, requested)

    warnings = []
    ranges = _yield_ranges()
    for k, v in overrides.items():
        lo, hi = ranges[k]
        if not lo <= v <= hi:
            warnings.append({"feature": k, "message": f"{res['inputs'][k]['label']} of {v:g} is outside the range in the training data ({lo:g}–{hi:g}); treat the estimate with extra caution."})
    for f in res["explanation"]["factors"]:
        word = {"raises": "raises", "lowers": "lowers", "neutral": "barely changes"}[f["direction"]]
        f["sentence"] = f"{f['factor']} {word} the estimate (×{f['multiplier']:g} relative to the dataset-wide average)."
    mid = common.model_id_for("yield")
    iv = res["interval"]
    result = {
        "available": True, "kind_of_estimate": "state_level_reference", "scope_warning": YIELD_SCOPE_WARNING,
        "crop": res["crop"], "dataset_crop": res["dataset_crop"], "state": res["state"], "season": res["season"],
        "estimate_t_ha": res["estimate_t_ha"],
        "interval": ({**iv, "note": "Range expected to contain about the nominal share of historical state-level yields (checked on held-out years); not a guarantee for a single farm."} if iv else None),
        "interval_available": iv is not None,
        "history": res["history"], "inputs": res["inputs"], "input_sources": sources, "warnings": warnings,
        "explanation": res["explanation"], "scope": res["scope"],
        "model": _model_block("yield", res["model"], mid),
    }
    headline = f"{res['crop'].capitalize()} in {res['state']} — {res['estimate_t_ha']:.2f} t/ha (state-level reference)"
    saved = common.persist(user, farm, "yield", mid, {"crop": res["crop"], "state": res["state"], "season": res["season"], "overrides": overrides,
                                                       "sources": sources, "use_profile": body.use_profile},
                           result, res["explanation"], headline,
                           {"crop": res["crop"], "state": res["state"], "season": res["season"], "predicted_t_ha": res["estimate_t_ha"],
                            "interval_low": iv["low"] if iv else None, "interval_high": iv["high"] if iv else None})
    common.link_cycle(saved["id"], user["id"], cycle)
    return {**saved, "kind": "yield", "saved": True, "crop_cycle_id": cycle["id"] if cycle else None, "headline": headline, **result}



@router.post("/soil-report/extract")
async def extract_soil_report(file: UploadFile = File(...), user: dict = Depends(current_user)):
    """Extract possible soil measurements from a PDF/image; never saves or auto-confirms values."""
    allowed = {"application/pdf", "image/jpeg", "image/png"}
    content_type = (file.content_type or "").lower()
    filename = (file.filename or "").lower()
    if content_type not in allowed and not filename.endswith((".pdf", ".jpg", ".jpeg", ".png")):
        raise common.field_errors([{"field": "file", "message": "Upload a PDF, JPG, JPEG or PNG soil report."}])
    data = await file.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise common.field_errors([{"field": "file", "message": "File is too large. Maximum size is 8 MB."}])
    text = ""
    warnings = []
    if filename.endswith(".pdf") or content_type == "application/pdf":
        try:
            from pypdf import PdfReader
            import io
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:20])
        except Exception:
            warnings.append("Could not read embedded PDF text. Try a clearer image or enter values manually.")
    else:
        # OCR is optional because the Tesseract executable is a system dependency.
        if shutil.which("tesseract"):
            try:
                from PIL import Image
                import io
                proc = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng"], input=data, capture_output=True, timeout=15)
                text = proc.stdout.decode("utf-8", errors="replace") if proc.returncode == 0 else ""
            except Exception:
                warnings.append("Image OCR was unavailable. Enter the values manually.")
        else:
            warnings.append("Image OCR is not configured on this server. Enter the values manually, or upload a text-based PDF.")
    # Label-based extraction only: no unlabeled numbers are guessed into N/P/K fields.
    patterns = {
        "N": r"(?:nitrogen|\bN\b)\s*(?:\(.*?\))?\s*[:=\-]?\s*(\d+(?:\.\d+)?)",
        "P": r"(?:phosphorus|phosphorous|\bP\b)\s*(?:\(.*?\))?\s*[:=\-]?\s*(\d+(?:\.\d+)?)",
        "K": r"(?:potassium|\bK\b)\s*(?:\(.*?\))?\s*[:=\-]?\s*(\d+(?:\.\d+)?)",
        "ph": r"(?:soil\s*)?p\s*H\s*[:=\-]?\s*(\d+(?:\.\d+)?)",
    }
    values = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            value = float(match.group(1))
            upper = 14 if key == "ph" else 1000
            if 0 <= value <= upper:
                values[key] = value
    if not text.strip():
        warnings.append("No readable text was found. This can happen with scanned PDFs or images; enter the values manually.")
    return {"extracted": values, "needs_review": True, "text_found": bool(text.strip()), "warnings": warnings,
            "note": "These are tentative label-based extractions, not verified lab results. Review every value and unit before using it."}

# ───────────────────────────── Fertilizer analysis ─────────────────────────────
@router.post("/fertilizer/analyze")
def analyze_fertilizer(body: FertilizerIn, user: dict = Depends(current_user)):
    farm = _farm_for(user)
    cycle = common.cycle_context(user, farm, body.crop_cycle_id)
    raw = body.model_dump(exclude={"use_profile", "crop_cycle_id", "test_date", "value_source"})
    if cycle and not raw.get("crop") and cycle["crop"] in options.CROPS:
        raw["crop"] = cycle["crop"]
    mapping = {"crop": "current_crop", **FARM_NPK} if body.use_profile else {}
    values, sources = common.prefill(raw, mapping, farm, CROP_LABELS)
    common.require(values, ["crop", "N", "P", "K"], CROP_LABELS, body.use_profile)
    with _guard():
        res = fertilizer.analyze(values["crop"], values["N"], values["P"], values["K"])
    status = {n["nutrient"]: n["status"] for n in res["nutrients"]}
    g = res["guidance"]
    result = {
        "method": "rule_based", "is_machine_learning": False,
        "method_note": "Nutrient status compares your values with the inter-quartile band of this crop's readings in the crop dataset. Product guidance is a composition rule. No machine-learning model is used.",
        "crop": res["crop"], "nutrients": res["nutrients"], "headline": res["headline"],
        "guidance": g, "derived_from": res["derived_from"], "caveat": res["caveat"], "limitations": res["limitations"],
        "input_sources": {f: sources.get(f, "request") for f in ("crop", "N", "P", "K")},
        "test_date": body.test_date.isoformat() if body.test_date else None, "value_source": body.value_source,
        "value_source_note": ("Values you entered yourself" if body.value_source == "farmer_entered" else "Values you reported from a laboratory test (not verified by AgriIntel)") + "; the status labels are a rule-based comparison with the crop dataset, not a laboratory result.",
    }
    top = g["products"][0]["product"] if g["products"] else None
    saved = common.persist(user, farm, "fertilizer", None, {"crop": res["crop"], "N": values["N"], "P": values["P"], "K": values["K"],
                                                             "sources": result["input_sources"], "use_profile": body.use_profile,
                                                             "test_date": result["test_date"], "value_source": body.value_source},
                           result, {"method": "rule_based", "nutrients": res["nutrients"], "guidance": g}, res["headline"][:200],
                           {"target_crop": res["crop"], "n_status": status["N"], "p_status": status["P"], "k_status": status["K"],
                            "product": top, "product_source": g["source"]})
    common.link_cycle(saved["id"], user["id"], cycle)
    return {**saved, "kind": "fertilizer", "crop_cycle_id": cycle["id"] if cycle else None, **result}
