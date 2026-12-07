"""Copilot orchestration. Request flow (every message reaches the configured LLM; nothing here writes answer text):

  auth/ownership (router) → provider configured? → idempotency check → rate limit → save user message
  → plan sources → build authorised evidence (+ retrieve documents) → evidence status → LLM call → citation validation → save answer

If the LLM call fails, NO assistant message is saved and a structured error is returned; a retry with the same client_message_id reuses the saved user message."""
import logging
import threading
import time

from ..config import get_settings
from ..db.repositories import chat
from ..errors import AppError
from ..rag import retrieve as rag
from . import evidence as ev, routing
from .llm import LLMError, LLMRequest, get_provider, redact
from .prompt import SYSTEM_PROMPT, build_user_turn
from .ratelimit import limiter
from .validate import check_citations, strip_rates

log = logging.getLogger("agriintel.copilot")
_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()
PER_ITEM_CHARS = 3500


def _lock_for(conv_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(conv_id, threading.Lock())


def _history(conv_id: int, exclude_id: int) -> list[dict]:
    s = get_settings()
    msgs = [m for m in chat.recent_for_prompt(conv_id, s.copilot_history_messages + 1) if m["id"] != exclude_id]
    out: list[dict] = []
    for m in msgs:
        content = m["content"][:1500]
        if out and out[-1]["role"] == m["role"]:
            out[-1]["content"] += "\n\n" + content          # providers want alternating roles
        else:
            out.append({"role": m["role"], "content": content})
    while out and out[0]["role"] != "user":
        out.pop(0)
    budget, kept = 6000, []
    for m in reversed(out):                                 # keep the newest turns inside the character budget
        budget -= len(m["content"])
        if budget < 0:
            break
        kept.append(m)
    kept.reverse()
    while kept and kept[0]["role"] != "user":
        kept.pop(0)
    return kept


ALIASES = {"paddy": "rice", "dhan": "rice", "makka": "maize", "corn": "maize", "gram": "chickpea", "chana": "chickpea", "arhar": "pigeonpeas", "tur": "pigeonpeas"}


def _expand_aliases(q: str) -> str:
    """Retrieval-only query expansion so local crop names find documents written with the dataset's crop names. The user's question itself is unchanged."""
    import re
    extra = {v for k, v in ALIASES.items() if re.search(rf"\b{k}\b", q.lower())}
    return q + (" " + " ".join(sorted(extra)) if extra else "")


def gather(user: dict, farm: dict | None, question: str, previous_user: str | None):
    """Authorised evidence + document retrieval for this question. Returns (plan, evidence_items, missing_notes, retrieval_info)."""
    plan = routing.plan(question, previous_user)
    items: list[ev.Evidence] = []
    missing: list[str] = []
    wants_farm = plan.owns or plan.needs_farm
    if wants_farm and not farm:
        missing.append("The user has no farm profile yet, so no farm-specific data exists.")
    if farm:
        if wants_farm or plan.intents & routing.FARM_INTENTS:
            items.append(ev.farm_profile(farm))
        builders = {"crop": lambda: ev.crop_analysis(user), "yield": lambda: ev.yield_analysis(user), "fertilizer": lambda: ev.fertilizer_analysis(user),
                    "weather": lambda: ev.weather_snapshot(farm), "alerts": lambda: ev.open_alerts(farm), "history": lambda: ev.history(user), "crops": lambda: ev.crop_calendar(user),
                    "summary": lambda: ev.farm_summary(user, farm)}
        for intent in ("summary", "crops", "crop", "yield", "fertilizer", "weather", "alerts", "history"):
            if intent in plan.intents:
                got, miss = builders[intent]()
                items += got; missing += miss
        if "alerts" in plan.intents and not any(i.kind == "alert" for i in items):
            missing.append("There are no open alerts for this farm right now.")
        if "health" in plan.intents and "summary" not in plan.intents:
            got, miss = ev.farm_summary(user, farm); items += got; missing += miss
    retrieval = {"mode": None, "status": "skipped", "trace": {}, "hits": []}
    if plan.use_documents:
        try:
            r = rag.retrieve(_expand_aliases(question))
            retrieval = {"mode": r.mode, "status": ("retrieved" if r.hits else ("empty_index" if r.trace.get("corpus_chunks") == 0 else "none_relevant")), "trace": r.trace, "hits": r.hits}
        except Exception as e:                               # retrieval failure must be visible, not fatal
            log.error("retrieval failed: %s", redact(str(e)))
            retrieval = {"mode": None, "status": "retrieval_failed", "trace": {}, "hits": []}
    for h in retrieval["hits"]:
        items.append(ev.Evidence("document", h.title, h.text, {"document_id": h.document_id, "chunk_id": h.chunk_id}, excerpt=h.text[:280].replace("\n", " ")))
        items[-1].meta["_hit"] = h
    return plan, items, missing, retrieval


def _fit_budget(items: list[ev.Evidence]) -> tuple[list[ev.Evidence], bool]:
    budget, out, truncated = get_settings().copilot_max_context_chars, [], False
    for e in items:
        t = e.text if len(e.text) <= PER_ITEM_CHARS else e.text[:PER_ITEM_CHARS - 1] + "…"
        truncated |= t != e.text
        if budget - len(t) < 0:
            truncated = True
            continue
        budget -= len(t); e.text = t; out.append(e)
    for n, e in enumerate(out, 1):
        e.id = f"S{n}"
    return out, truncated


def _status(plan, items, missing, retrieval, farm) -> tuple[list[str], str]:
    farm_kinds = {i.kind for i in items if i.kind != "document"}
    wants_farm = plan.owns or plan.needs_farm
    asked = plan.intents & routing.FARM_INTENTS
    if not wants_farm:
        state = "none_needed"
    elif not farm or (asked and not (farm_kinds - {"farm_profile"})):
        state = "insufficient"
    else:
        state = "partial" if missing else "sufficient"
    lines = [f"farm_profile: {'present' if farm else 'absent (user has not created one)'}",
             f"sources_selected_for_this_question: {', '.join(sorted(plan.intents)) or 'none (general question)'}"]
    lines += [f"NOT_FOUND: {m}" for m in missing]
    d = retrieval["status"]
    lines.append({"retrieved": f"document_retrieval: {len(retrieval['hits'])} relevant passage(s) found by {retrieval['mode']} retrieval",
                  "none_relevant": "document_retrieval: searched the knowledge base; NO sufficiently relevant passage was found. Do not imply document support.",
                  "empty_index": "document_retrieval: the knowledge base is empty. Do not imply document support.",
                  "retrieval_failed": "document_retrieval: FAILED technically. Do not imply document support.",
                  "skipped": "document_retrieval: not needed for this question"}[d])
    if state == "insufficient":
        lines.append("EVIDENCE_GATE: insufficient farm evidence for the farm-specific part of this question. Say what is missing and what the user can do next; give only clearly-labelled general knowledge.")
    return lines, state


def _source_payload(e: ev.Evidence) -> dict:
    base = {"id": e.id, "kind": e.kind, "label": e.label, "excerpt": e.excerpt, **{k: v for k, v in e.meta.items() if not k.startswith("_")}}
    h = e.meta.get("_hit")
    if h:
        base.update({"title": h.title, "publisher": h.publisher, "source_kind": h.source_kind, "url": h.url, "published_at": h.published_at, "section": h.section, "page": h.page,
                     "relevance": {"measure": "lexical_coverage_and_bm25" if h.cosine is None else "lexical_coverage_bm25_and_cosine", "coverage": h.coverage, "bm25": h.bm25, "cosine": h.cosine}})
    return base


def send_message(user: dict, farm: dict | None, conv: dict, content: str, client_message_id: str) -> dict:
    s = get_settings()
    content = content.strip()
    prior = chat.find_user_message(conv["id"], client_message_id)
    if prior:                                               # idempotent replay: return the saved answer without a second LLM call
        reply = chat.reply_for(prior["id"])
        if reply:
            return {"user_message": serialise(prior), "assistant_message": serialise(reply), "replayed": True}
    provider = get_provider()                               # raises LLMError('llm_not_configured') BEFORE anything is saved
    lock = _lock_for(conv["id"])
    if not lock.acquire(blocking=False):
        raise AppError(409, "conversation_busy", "This conversation is still answering your previous message. Please wait a moment.")
    try:
        if not prior:
            limiter.check(user["id"])
        user_mid = chat.add_user_message(conv["id"], content, client_message_id)
        existing = chat.reply_for(user_mid)
        if existing:
            return {"user_message": serialise(chat.get_message(user["id"], conv["id"], user_mid)), "assistant_message": serialise(existing), "replayed": True}

        hist = _history(conv["id"], user_mid)
        prev_user = next((m["content"] for m in reversed(hist) if m["role"] == "user"), None)
        plan, items, missing, retrieval = gather(user, farm, content, prev_user)
        items, truncated = _fit_budget(items)
        status_lines, evidence_status = _status(plan, items, missing, retrieval, farm)
        turn = build_user_turn(content, items, status_lines)
        req = LLMRequest(system=SYSTEM_PROMPT, messages=[*hist, {"role": "user", "content": turn}], max_tokens=s.llm_max_output_tokens, temperature=s.llm_temperature)
        try:
            res = provider.generate(req)
        except LLMError as e:
            raise AppError(e.status_code, e.code, e.message, {"retryable": e.transient, "user_message_id": user_mid, "retry_after_seconds": e.retry_after})

        text, cited, removed = check_citations(res.text, {i.id for i in items})
        text, rate_removed = strip_rates(text)
        warnings = []
        if removed:
            warnings.append("Some source references in the model's answer did not match the supplied evidence and were removed.")
        if rate_removed:
            warnings.append("An application-rate-like figure was removed because no validated rate exists in your records. Ask your local agricultural extension for rates.")
        if truncated:
            warnings.append("Some context was shortened to fit the size limit.")
        if retrieval["status"] == "retrieval_failed":
            warnings.append("Document retrieval failed technically; this answer is not backed by retrieved documents.")
        if res.stop_reason in ("max_tokens", "length"):
            warnings.append("The answer reached the length limit and may be cut short.")
        grounding = "evidence_backed" if cited else "general_knowledge"
        sources = [_source_payload(i) for i in items if i.id in cited]
        considered = [{"id": i.id, "kind": i.kind, "label": i.label, "cited": i.id in cited, **({k: v for k, v in i.meta.items() if k in ("created_at", "retrieved_at", "age_seconds", "freshness", "is_stale", "scope", "method")})} for i in items]
        payload = {"cited": sources, "considered": considered,
                   "retrieval": {"mode": retrieval["mode"], "status": retrieval["status"], "passages": len(retrieval["hits"]), "label": "keyword (BM25) retrieval" if retrieval["mode"] == "bm25" else ("hybrid keyword + embedding retrieval" if retrieval["mode"] == "hybrid" else None),
                                 "dense_error": retrieval["trace"].get("dense_error")},
                   "warnings": warnings}
        mid = chat.add_assistant_message(conv["id"], user_mid, text, intents=sorted(plan.intents), context_used=sorted({i.kind for i in items}), sources=payload, provider=res.provider,
                                         model=res.model, latency_ms=res.latency_ms, input_tokens=res.input_tokens, output_tokens=res.output_tokens, grounding=grounding, evidence_status=evidence_status)
        if mid is None:
            reply = chat.reply_for(user_mid)
        else:
            reply = chat.get_message(user["id"], conv["id"], mid)
        chat.set_title_if_default(user["id"], conv["id"], " ".join(content.split())[:60])
        log.info("copilot answered conv=%s provider=%s model=%s latency_ms=%s attempts=%s intents=%s evidence=%s retrieval=%s/%s cited=%d removed=%d tokens=%s/%s",
                 conv["id"], res.provider, res.model, res.latency_ms, res.attempts, sorted(plan.intents), evidence_status, retrieval["mode"], retrieval["status"], len(cited), len(removed), res.input_tokens, res.output_tokens)
        return {"user_message": serialise(chat.get_message(user["id"], conv["id"], user_mid)), "assistant_message": serialise(reply), "replayed": False}
    finally:
        lock.release()


def serialise(m: dict) -> dict:
    out = {"id": m["id"], "role": m["role"], "content": m["content"], "created_at": m["created_at"].isoformat() + "Z" if hasattr(m["created_at"], "isoformat") else m["created_at"]}
    if m["role"] == "assistant":
        sj = m.get("sources_json") or {}
        out.update({"grounding": m.get("grounding"), "evidence_status": m.get("evidence_status"), "sources": sj.get("cited", []), "context": sj.get("considered", []),
                    "retrieval": sj.get("retrieval"), "warnings": sj.get("warnings", []), "intents": m.get("intents_json") or [],
                    "generated_by": {"provider": m.get("provider"), "model": m.get("model")}, "reply_to_id": m.get("reply_to_id")})
    return out
