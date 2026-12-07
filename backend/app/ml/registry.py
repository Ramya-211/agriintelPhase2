"""Loads trained artifacts and their evaluation reports; registers them in model_metadata.
Artifacts are produced by ml/train_*.py; nothing here invents a metric: everything shown comes from the report JSON."""
import json
import os
from functools import lru_cache
from pathlib import Path

import joblib

ROOT = Path(__file__).resolve().parents[3]                   # repo root (backend/app/ml/registry.py -> repo)
ARTIFACT_DIR = Path(os.environ.get("ML_ARTIFACT_DIR", ROOT / "ml" / "artifacts"))
REPORT_DIR = Path(os.environ.get("ML_REPORT_DIR", ROOT / "ml" / "reports"))
PROCESSED_DIR = Path(os.environ.get("ML_PROCESSED_DIR", ROOT / "data" / "processed"))

VERSIONS = {"crop": "crop-v1", "yield": "yield-v1"}


class ModelUnavailable(RuntimeError):
    """Raised when an artifact/report is missing; API layers translate this to a 503 with a human message."""


def _need(path: Path) -> Path:
    if not path.exists():
        raise ModelUnavailable(f"Model file {path.name} not found. Train it with: python ml/train_{path.stem.split('-')[0]}.py")
    return path


@lru_cache(maxsize=None)
def artifact(task: str) -> dict:
    return joblib.load(_need(ARTIFACT_DIR / f"{VERSIONS[task]}.joblib"))


@lru_cache(maxsize=None)
def report(task: str) -> dict:
    return json.loads(_need(REPORT_DIR / f"{VERSIONS[task]}.json").read_text())


@lru_cache(maxsize=None)
def json_asset(name: str) -> dict:
    return json.loads(_need(PROCESSED_DIR / name).read_text())


def model_info(task: str) -> dict:
    """Compact, UI-safe model card built only from the evaluation report."""
    r = report(task)
    return {"task": task, "version": r["version"], "algorithm": r["algorithm"], "trained_at": r["trained_at"], "dataset": r["dataset"],
            "rows": r["rows"], "metrics": r["metrics"], "scope": r.get("scope"), "notes": r.get("notes", [])}


def register_all() -> dict[str, int]:
    """Write each trained model's real metrics into model_metadata (idempotent per task+version)."""
    from ..db.repositories import models
    out = {}
    for task in VERSIONS:
        r = report(task)
        out[task] = models.register(task, r["algorithm"], r["version"], r["trained_at"], r["dataset_sha256"], r["metrics"],
                                    r.get("params") or r.get("selection", {}).get("chosen"), str((ARTIFACT_DIR / f"{r['version']}.joblib").name))
    return out


if __name__ == "__main__":
    print("registered:", register_all())
