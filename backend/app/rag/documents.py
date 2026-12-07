"""Document parsing + metadata validation. Local files only: there is no URL fetching anywhere in ingestion (no SSRF surface).

Supported: .md / .txt with a `---` front-matter block, and .pdf with a sidecar `<file>.pdf.meta.json`.
Required metadata: title, publisher, source_kind (authored|published), licence.
Optional: url (http/https only), published_at (YYYY-MM-DD), topic, tags. Nothing is ever defaulted to look more authoritative than it is."""
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
KINDS = {"authored", "published"}
REQUIRED = ("title", "publisher", "source_kind", "licence")


class IngestError(ValueError):
    pass


@dataclass
class Section:
    heading: str | None
    text: str
    page: int | None = None


@dataclass
class ParsedDoc:
    meta: dict
    sections: list[Section] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(f"{s.heading or ''}\n{s.text}" for s in self.sections)


def normalise(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def validate_meta(meta: dict) -> dict:
    missing = [k for k in REQUIRED if not str(meta.get(k, "")).strip()]
    if missing:
        raise IngestError(f"Missing required metadata: {', '.join(missing)}")
    if meta["source_kind"] not in KINDS:
        raise IngestError("source_kind must be 'authored' or 'published'")
    url = str(meta.get("url") or "").strip()
    if url and not re.match(r"^https?://[^\s]+$", url):
        raise IngestError("url must be an http(s) URL")
    pub = str(meta.get("published_at") or "").strip()
    if pub:
        try:
            date.fromisoformat(pub)
        except ValueError:
            raise IngestError("published_at must be YYYY-MM-DD")
    out = {k: (str(meta[k]).strip() if meta.get(k) is not None else None) for k in ("title", "publisher", "source_kind", "licence", "url", "published_at", "topic", "tags")}
    out["url"], out["published_at"] = url or None, pub or None
    if out["source_kind"] == "published" and not (out["url"] or out.get("published_at")):
        raise IngestError("A 'published' document needs a url or published_at so it can be traced; use source_kind: authored otherwise")
    for k, limit in (("title", 255), ("publisher", 160), ("licence", 120), ("url", 500), ("topic", 80), ("tags", 200)):
        if out[k] and len(out[k]) > limit:
            raise IngestError(f"{k} is too long (max {limit})")
    return out


def _front_matter(raw: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not m:
        raise IngestError("Missing front-matter block (---) with document metadata")
    meta = {}
    for line in m.group(1).split("\n"):
        if not line.strip() or line.strip().startswith("#"):
            continue
        k, sep, v = line.partition(":")
        if not sep:
            raise IngestError(f"Bad front-matter line: {line[:40]!r}")
        meta[k.strip()] = v.strip().strip('"')
    return meta, m.group(2)


def _sections_from_text(body: str) -> list[Section]:
    sections, heading, buf = [], None, []
    for line in body.split("\n"):
        h = re.match(r"^#{1,4}\s+(.*)$", line)
        if h:
            if "".join(buf).strip():
                sections.append(Section(heading, normalise("\n".join(buf))))
            heading, buf = h.group(1).strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append(Section(heading, normalise("\n".join(buf))))
    return sections


def parse(path: Path) -> ParsedDoc:
    path = Path(path)
    if not path.is_file():
        raise IngestError("File not found")
    if path.stat().st_size > MAX_BYTES:
        raise IngestError("File is larger than the 8 MB limit")
    ext = path.suffix.lower()
    if ext in (".md", ".txt"):
        try:
            raw = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise IngestError("File is not valid UTF-8 text")
        meta, body = _front_matter(raw)
        sections = _sections_from_text(body)
    elif ext == ".pdf":
        sidecar = path.with_name(path.name + ".meta.json")
        if not sidecar.is_file():
            raise IngestError("PDF needs a sidecar metadata file named <file>.pdf.meta.json")
        try:
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
        except ValueError:
            raise IngestError("Sidecar metadata is not valid JSON")
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            sections = [Section(None, normalise(p.extract_text() or ""), i + 1) for i, p in enumerate(reader.pages)]
        except Exception:
            raise IngestError("PDF could not be parsed (corrupted, encrypted or not a PDF)")
        sections = [s for s in sections if s.text]
    else:
        raise IngestError(f"Unsupported file type '{ext}' (use .md, .txt or .pdf)")
    if not isinstance(meta, dict):
        raise IngestError("Metadata must be an object")
    meta = validate_meta(meta)
    if sum(len(s.text) for s in sections) < 200:
        raise IngestError("Document has too little extractable text (under 200 characters)")
    return ParsedDoc(meta=meta, sections=sections)
