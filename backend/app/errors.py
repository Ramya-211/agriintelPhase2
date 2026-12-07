"""One structured error shape for the whole API: {"error": {"code", "message", "details"}}."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mysql.connector import errors as mysql_errors
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details=None):
        self.status_code, self.code, self.message, self.details = status_code, code, message, details
        super().__init__(message)


def _body(code: str, message: str, details=None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


_LABELS = {"soil_ph": "Soil pH", "area_ha": "Farm area", "nitrogen": "Nitrogen", "phosphorus": "Phosphorus", "potassium": "Potassium",
           "latitude": "Latitude", "longitude": "Longitude", "temperature": "Temperature", "humidity": "Humidity", "rainfall": "Rainfall",
           "N": "Nitrogen", "P": "Phosphorus", "K": "Potassium", "ph": "Soil pH", "rainfall_mm": "Annual rainfall",
           "temp_avg": "Average temperature", "temp_max": "Maximum temperature", "temp_min": "Minimum temperature",
           "fert_kg_per_ha": "Fertilizer use", "pest_kg_per_ha": "Pesticide use", "crop": "Crop", "state": "State", "season": "Season",
           "name": "Name", "email": "Email", "password": "Password"}


def _friendly(e: dict) -> str:
    """Translate pydantic's technical messages into plain language for the UI."""
    field = str(e["loc"][-1]) if e.get("loc") else ""
    label = _LABELS.get(field, field.replace("_", " ").capitalize() or "This value")
    ctx, kind = e.get("ctx") or {}, e.get("type", "")
    if kind == "extra_forbidden": return "Unknown field."
    if kind == "finite_number": return f"{label} must be a finite number."
    if kind == "greater_than_equal": return f"{label} must be at least {ctx.get('ge'):g}."
    if kind == "less_than_equal": return f"{label} must be at most {ctx.get('le'):g}."
    if kind == "greater_than": return f"{label} must be greater than {ctx.get('gt'):g}."
    if kind == "less_than": return f"{label} must be less than {ctx.get('lt'):g}."
    if kind == "missing": return f"{label} is required."
    if kind == "string_too_long": return f"{label} must be at most {ctx.get('max_length')} characters."
    if kind == "string_too_short": return f"{label} is required." if ctx.get("min_length") == 1 else f"{label} must be at least {ctx.get('min_length')} characters."
    if kind in {"float_parsing", "int_parsing", "float_type", "int_type"}: return f"{label} must be a number."
    return e["msg"].removeprefix("Value error, ")


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=_body(exc.code, exc.message, exc.details))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        fields = [
            {"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": _friendly(e)}
            for e in exc.errors()
        ]
        return JSONResponse(status_code=422, content=_body("validation_error", "Some fields need attention.", fields))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return JSONResponse(status_code=exc.status_code, content=_body("http_error", str(exc.detail)))

    from .ml.registry import ModelUnavailable
    from .copilot.llm.base import LLMError

    @app.exception_handler(LLMError)
    async def _llm_error(_: Request, exc: LLMError):
        import logging
        logging.getLogger("agriintel").warning("LLM error: %s", exc)
        return JSONResponse(status_code=exc.status_code, content=_body(exc.code, exc.message, {"retryable": exc.transient}))

    @app.exception_handler(ModelUnavailable)
    async def _model_unavailable(_: Request, exc: ModelUnavailable):
        import logging
        logging.getLogger("agriintel").error("Model unavailable: %s", exc)
        return JSONResponse(status_code=503, content=_body("model_unavailable", "This analysis model isn't available right now. Please try again later.", {"reason": str(exc)}))

    @app.exception_handler(mysql_errors.InterfaceError)
    @app.exception_handler(mysql_errors.OperationalError)
    @app.exception_handler(mysql_errors.PoolError)
    async def _db_down(_: Request, exc: Exception):
        import logging
        logging.getLogger("agriintel").error("Database unavailable: %s", exc)
        return JSONResponse(status_code=503, content=_body("database_unavailable", "We can't reach the database right now. Please try again in a moment."))

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        # Logged by the server; the client gets a safe message, never a stack trace.
        import logging
        logging.getLogger("agriintel").exception("Unhandled error", exc_info=exc)
        return JSONResponse(status_code=500, content=_body("internal_error", "Something went wrong on our side. Please try again."))
