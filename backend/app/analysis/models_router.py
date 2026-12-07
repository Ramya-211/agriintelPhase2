"""Model cards served from registered metadata + evaluation reports (never hard-coded)."""
import hashlib
import json

from fastapi import APIRouter

from ..db.repositories import models
from ..errors import AppError
from ..ml import registry
from .common import iso_utc

router = APIRouter(prefix="/api/models", tags=["models"])
TASKS = ("crop", "yield", "fertilizer")


def _same(a, b) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    return a == b


def _model_card(task: str) -> dict:
    try:
        r = registry.report(task)
        art = registry.ARTIFACT_DIR / f"{registry.VERSIONS[task]}.joblib"
        row = models.get_active(task)
    except registry.ModelUnavailable as e:
        return {"task": task, "available": False, "error": {"code": "model_unavailable", "message": str(e)}}
    checks = {
        "artifact_present": art.exists(),
        "registered": row is not None and row["version"] == r["version"],
        "registered_metrics_match_report": bool(row) and _same(row["metrics_json"], r["metrics"]),
        "registered_dataset_hash_matches_report": bool(row) and row["dataset_hash"] == r["dataset_sha256"],
    }
    return {"task": task, "available": checks["artifact_present"], "type": "machine_learning", "name": r["algorithm"], "version": r["version"],
            "trained_at": r["trained_at"], "dataset": r["dataset"], "dataset_sha256": r["dataset_sha256"], "rows": r["rows"],
            "metrics": r["metrics"], "scope": r.get("scope"), "limitations": r.get("notes", []), "probability_semantics": None,
            "registered_model_id": row["id"] if row else None, "verification": checks}


def _crop_extra(card: dict) -> dict:
    from .router import PROBABILITY_SEMANTICS
    card["probability_semantics"] = PROBABILITY_SEMANTICS
    return card


def _fertilizer_card() -> dict:
    try:
        ab = registry.json_asset("nutrient_reference.json")
        ev = json.loads((registry.REPORT_DIR / "fertilizer_ablation.json").read_text())
    except (registry.ModelUnavailable, FileNotFoundError) as e:
        return {"task": "fertilizer", "available": False, "error": {"code": "model_unavailable", "message": str(e)}}
    return {"task": "fertilizer", "available": True, "type": "rule_based", "name": "Nutrient-band rules + composition ranking", "version": None,
            "trained_at": None, "is_machine_learning": False, "dataset": ab["source"], "dataset_sha256": ab["source_sha256"],
            "metrics": None, "method": ab["method"], "limitations": ab["limitations"],
            "why_not_ml": "A leakage ablation showed the fertilizer dataset cannot support a farm-conditions-to-product classifier; the evidence is below.",
            "ablation_evidence": ev}


@router.get("")
def list_models():
    cards = [_crop_extra(_model_card("crop")), _model_card("yield"), _fertilizer_card()]
    return {"models": cards}


@router.get("/{task}")
def get_model(task: str):
    if task not in TASKS:
        raise AppError(404, "not_found", "Unknown model task.", {"tasks": list(TASKS)})
    card = _fertilizer_card() if task == "fertilizer" else _model_card(task)
    if task == "crop" and card.get("available") is not None and "error" not in card:
        card = _crop_extra(card)
    if card.get("available") is False and "error" in card:
        raise AppError(503, "model_unavailable", card["error"]["message"], {"task": task})
    return card
