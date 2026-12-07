import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .auth import security
from .auth.router import router as auth_router
from .config import get_settings
from .db import migrate
from .errors import register_error_handlers
from .farm.router import router as farm_router
from .analysis.router import router as analysis_router
from .analysis.history import router as history_router
from .analysis.models_router import router as models_router
from .weather.router import router as weather_router
from .alerts.router import router as alerts_router
from .intelligence.router import router as intelligence_router
from .copilot.router import router as copilot_router
from .lifecycle.router import router as lifecycle_router
from .lifecycle.summary import router as summary_router
from .lifecycle.reports import router as reports_router

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    security.assert_configured()  # fail fast on a missing/weak JWT secret instead of at first login
    todo = migrate.pending()
    if todo:
        raise RuntimeError(f"Database schema is out of date (pending: {', '.join(todo)}). Run: python -m app.db.migrate")
    from .copilot import llm
    st = llm.status()
    logging.getLogger("agriintel").info("Copilot LLM: %s", f"configured provider={st['provider']} model={st['model']}" if st["configured"] else f"NOT configured ({st['reason']}); the Copilot will report it is unavailable")
    yield


app = FastAPI(
    title="AgriIntel AI API",
    description="Farm data → intelligence → explanation → recommendation → action.",
    version="2.0.0",
    lifespan=lifespan,
)


MAX_COPILOT_BODY = 16 * 1024


@app.middleware("http")
async def limit_copilot_body(request: Request, call_next):
    """Cheap guard: a message is at most 2000 characters, so a larger declared body is refused before it is read or parsed."""
    if request.method == "POST" and request.url.path.startswith("/api/copilot"):
        try:
            declared = int(request.headers.get("content-length", "0"))
        except ValueError:
            declared = MAX_COPILOT_BODY + 1
        if declared > MAX_COPILOT_BODY:
            return JSONResponse(status_code=413, content={"error": {"code": "payload_too_large", "message": "That request is too large.", "details": None}})
    return await call_next(request)


@app.middleware("http")
async def select_farm(request: Request, call_next):
    """Optional X-Farm-Id header chooses which of the user's farms farm-scoped routes use (ownership is verified in farms.get_by_user)."""
    from .db.repositories import farms as farm_repo
    raw = request.headers.get("x-farm-id", "")
    token = farm_repo.selected_farm_id.set(int(raw) if raw.isdigit() and len(raw) < 12 else None)
    try:
        return await call_next(request)
    finally:
        farm_repo.selected_farm_id.reset(token)


@app.middleware("http")
async def reject_cross_site_writes(request: Request, call_next):
    """CSRF defence in depth (cookie is already SameSite=Lax): browsers send Origin on cross-site writes."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin and origin not in get_settings().cors_origin_list:
            return JSONResponse(status_code=403, content={"error": {"code": "origin_not_allowed", "message": "This request came from an unrecognised origin.", "details": None}})
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Farm-Id"],
)
register_error_handlers(app)

system = APIRouter(prefix="/api", tags=["system"])


@system.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "agriintel-api", "version": app.version}


app.include_router(system)
app.include_router(auth_router)
app.include_router(farm_router)
app.include_router(analysis_router)
app.include_router(history_router)
app.include_router(models_router)
app.include_router(weather_router)
app.include_router(alerts_router)
app.include_router(intelligence_router)
app.include_router(copilot_router)
app.include_router(lifecycle_router)
app.include_router(summary_router)
app.include_router(reports_router)
