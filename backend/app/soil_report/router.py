"""Extract clearly labelled soil values from uploaded laboratory reports.

This deliberately uses conservative label-based extraction. It does not infer
missing values or silently convert units/oxide forms.
"""
from __future__ import annotations

import io
import re
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile

router = APIRouter(prefix="/api/soil-report", tags=["soil-report"])
MAX_BYTES = 8 * 1024 * 1024
ALLOWED = {"application/pdf", "image/jpeg", "image/png"}

# Require an explicit nutrient label and take the closest numeric value after it.
# Supports e.g. "Available Nitrogen: 280 kg/ha", "P = 18.5", "Potassium 140".
LABELS: dict[str, tuple[str, ...]] = {
    "N": (r"available\s+nitrogen", r"nitrogen", r"\bN\b"),
    "P": (r"available\s+phosphorus", r"available\s+phosphate", r"phosphorus", r"\bP\b"),
    "K": (r"available\s+potassium", r"potassium", r"\bK\b"),
    "ph": (r"soil\s*pH", r"\bpH\b"),
}
NUMBER = r"([-+]?(?:\d{1,4}(?:,\d{3})+|\d+)?(?:\.\d+)?)"


def _extract_label_value(text: str, labels: tuple[str, ...]) -> float | None:
    # Search each line first so a label cannot accidentally consume a number from
    # a distant section of the report. Labels such as P and K are case-sensitive.
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        for label in labels:
            flags = re.IGNORECASE if label not in (r"\bN\b", r"\bP\b", r"\bK\b") else 0
            match = re.search(rf"{label}\s*(?:\([^)]*\))?\s*(?:[:=\-]|\s)\s*{NUMBER}", line, flags)
            if match and match.group(1):
                try:
                    value = float(match.group(1).replace(",", ""))
                    if value >= 0 and value <= 100000:
                        return value
                except ValueError:
                    pass
    # Also support compact tables where a label and value are separated by tabs.
    for label in labels:
        flags = re.IGNORECASE if label not in (r"\bN\b", r"\bP\b", r"\bK\b") else 0
        match = re.search(rf"(?<![A-Za-z]){label}(?![A-Za-z])[^\d\n]{{0,12}}{NUMBER}", text, flags)
        if match and match.group(1):
            try:
                value = float(match.group(1).replace(",", ""))
                if value >= 0 and value <= 100000:
                    return value
            except ValueError:
                pass
    return None


def _read_pdf(data: bytes) -> tuple[str, list[str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise HTTPException(503, "PDF support is not installed. Run: pip install pypdf") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages[:20])
        warnings: list[str] = []
        if not text.strip():
            warnings.append("This PDF has no selectable text. It may be scanned; OCR is needed. You can enter values manually.")
        return text, warnings
    except Exception as exc:
        raise HTTPException(422, "Could not read this PDF. Try exporting it again or enter the values manually.") from exc


def _read_image(data: bytes) -> tuple[str, list[str]]:
    try:
        from PIL import Image
        import pytesseract
        image = Image.open(io.BytesIO(data)).convert("RGB")
        text = pytesseract.image_to_string(image)
        warnings = [] if text.strip() else ["No readable text was detected in this image. Try a sharper, well-lit image or enter values manually."]
        return text, warnings
    except ImportError:
        return "", ["Image OCR is not installed. Install Pillow and pytesseract, and install the Tesseract OCR application, or enter values manually."]
    except Exception:
        return "", ["Could not read text from this image. Check that Tesseract OCR is installed and try a clearer image, or enter values manually."]


@router.post("/extract")
async def extract_soil_report(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = (file.filename or "").lower()
    content_type = (file.content_type or "").lower()
    if not (filename.endswith(".pdf") or filename.endswith((".jpg", ".jpeg", ".png"))):
        raise HTTPException(415, "Unsupported file type. Upload a PDF, JPG, JPEG, or PNG soil report.")
    data = await file.read(MAX_BYTES + 1)
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File exceeds 8 MB. Choose a smaller report.")
    if filename.endswith(".pdf") or content_type == "application/pdf":
        text, warnings = _read_pdf(data)
    else:
        text, warnings = _read_image(data)

    extracted: dict[str, float] = {}
    for key, labels in LABELS.items():
        value = _extract_label_value(text, labels)
        if value is not None:
            extracted[key] = value

    if not any(k in extracted for k in ("N", "P", "K")):
        warnings.append("No confidently labelled NPK values were found. Verify the report and enter values manually if needed.")
    warnings.append("Review every extracted value and its unit against the original laboratory report before using it for recommendations.")
    return {"extracted": extracted, "warnings": warnings, "text_found": bool(text.strip())}
