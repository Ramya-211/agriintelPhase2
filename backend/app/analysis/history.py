"""Saved analyses. Every query is scoped to the signed-in user in SQL; another user's id is indistinguishable from a missing one (404)."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from ..db.repositories import analyses
from ..deps import current_user
from ..errors import AppError
from .common import iso_utc

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("")
def list_history(kind: str | None = Query(None, pattern="^(crop|yield|fertilizer)$"), limit: int = Query(20, ge=1, le=100),
                 offset: int = Query(0, ge=0), since: datetime | None = None, user: dict = Depends(current_user)):
    since_naive = since.astimezone(__import__("datetime").timezone.utc).replace(tzinfo=None) if since and since.tzinfo else since
    rows = analyses.list_for_user(user["id"], kind, since_naive, limit, offset)
    total = analyses.count_for_user(user["id"], kind, since_naive)
    items = [{"id": r["id"], "kind": r["kind"], "headline": r["headline"], "is_demo": bool(r["is_demo"]), "created_at": iso_utc(r["created_at"])} for r in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{run_id}")
def get_history(run_id: int, user: dict = Depends(current_user)):
    run = analyses.get(user["id"], run_id)
    if not run:
        raise AppError(404, "not_found", "That analysis wasn't found.")
    m = run["model"]
    d = {k: (float(v) if hasattr(v, "as_tuple") else v) for k, v in (run["detail"] or {}).items() if k != "run_id"}
    return {"id": run["id"], "kind": run["kind"], "headline": run["headline"], "is_demo": bool(run["is_demo"]), "created_at": iso_utc(run["created_at"]),
            "input": run["input_json"], "output": run["output_json"], "explanation": run["explanation_json"], "detail": d,
            "model": ({"id": m["id"], "task": m["task"], "algorithm": m["algorithm"], "version": m["version"], "trained_at": iso_utc(m["trained_at"])} if m else None)}
