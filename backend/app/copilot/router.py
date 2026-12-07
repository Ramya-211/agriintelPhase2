"""Copilot HTTP API. Ownership of every conversation/message is enforced in SQL (user_id join); ids from the browser are never trusted."""
import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..config import get_settings
from ..db.repositories import chat, farms, knowledge
from ..deps import current_user
from ..errors import AppError
from ..rag import embed as emb
from . import llm, service

router = APIRouter(prefix="/api/copilot", tags=["copilot"])
UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
MAX_CONVERSATIONS = 200


class ConversationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(None, max_length=160)


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=2000)
    client_message_id: str

    @field_validator("content")
    @classmethod
    def _not_blank(cls, v):
        if not v.strip():
            raise ValueError("Message can't be empty.")
        return v

    @field_validator("client_message_id")
    @classmethod
    def _uuid(cls, v):
        if not UUID.match(v):
            raise ValueError("client_message_id must be a UUID.")
        return v.lower()


def _conv(user, conv_id: int) -> dict:
    c = chat.get_conversation(user["id"], conv_id)
    if not c:
        raise AppError(404, "not_found", "That conversation wasn't found.")
    return c


def _iso(dt):
    return dt.isoformat() + "Z" if dt else None


def _conv_view(c, **extra):
    return {"id": c["id"], "title": c["title"], "created_at": _iso(c["created_at"]), "updated_at": _iso(c["updated_at"]), **extra}


@router.get("/status")
def status(user: dict = Depends(current_user)):
    s = get_settings()
    stats = knowledge.stats()
    docs = knowledge.list_documents()
    dense = bool(docs) and all(d["chunks"] == d["embedded_chunks"] for d in docs) and emb.configured()
    mode = "hybrid" if (s.rag_backend == "hybrid" and dense) else "bm25"
    return {"llm": llm.status(),
            "retrieval": {"mode": mode, "label": "Keyword (BM25) retrieval" if mode == "bm25" else "Hybrid keyword + embedding retrieval", "requested_backend": s.rag_backend,
                          "documents": stats["documents"], "chunks": stats["chunks"], "embeddings_available": dense},
            "limits": {"max_message_chars": 2000, "per_minute": s.copilot_rate_per_minute, "per_hour": s.copilot_rate_per_hour},
            "capabilities": ["general_agriculture", "farm_records", "model_explanations", "weather_and_alerts", "combined_questions"],
            "has_farm_profile": farms.get_by_user(user["id"]) is not None}


@router.get("/knowledge")
def knowledge_status(user: dict = Depends(current_user)):
    """Read-only list of what is indexed. There is intentionally no endpoint to add documents (ingestion is an operator CLI)."""
    return {"documents": [{"id": d["id"], "title": d["title"], "publisher": d["publisher"], "source_kind": d["source_kind"], "licence": d["licence"], "review_status": d["review_status"],
                           "url": d["url"], "published_at": str(d["published_at"]) if d["published_at"] else None, "topic": d["topic"], "chunks": d["chunks"],
                           "embedded_chunks": d["embedded_chunks"], "ingested_at": _iso(d["ingested_at"])} for d in knowledge.list_documents()]}


@router.post("/conversations", status_code=201)
def create_conversation(body: ConversationIn, user: dict = Depends(current_user)):
    if chat.count_conversations(user["id"]) >= MAX_CONVERSATIONS:
        raise AppError(409, "conversation_limit", "You've reached the conversation limit. Delete an old conversation first.")
    farm = farms.get_by_user(user["id"])
    cid = chat.create_conversation(user["id"], (body.title or "New conversation").strip() or "New conversation", farm["id"] if farm else None)
    return _conv_view(chat.get_conversation(user["id"], cid), message_count=0)


@router.get("/conversations")
def list_conversations(user: dict = Depends(current_user)):
    return {"items": [_conv_view(c, message_count=c["message_count"]) for c in chat.list_with_preview(user["id"])]}


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: int, user: dict = Depends(current_user)):
    c = _conv(user, conv_id)
    return {**_conv_view(c), "messages": [service.serialise(m) for m in chat.messages(user["id"], conv_id)]}


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: int, user: dict = Depends(current_user)):
    if not chat.delete_conversation(user["id"], conv_id):
        raise AppError(404, "not_found", "That conversation wasn't found.")


@router.post("/conversations/{conv_id}/messages")
def send(conv_id: int, body: MessageIn, user: dict = Depends(current_user)):
    c = _conv(user, conv_id)
    farm = farms.get_by_user(user["id"])           # server-side lookup: never a browser-supplied farm id
    return service.send_message(user, farm, c, body.content, body.client_message_id)
