"""Post-generation checks: citations must refer to supplied evidence; application-rate-like figures are removed."""
import re

CITE = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]")
RATE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:kg|kgs|g|gm|ml|l|litres?|liters?|quintals?|q)\s*(?:/|per)\s*(?:ha|hectare|acre|bigha|bhigha)\b", re.I)


def check_citations(text: str, valid_ids: set[str]) -> tuple[str, list[str], list[str]]:
    """Returns (clean text, cited ids in order of first use, removed unsupported ids). Unsupported references are deleted, never kept."""
    cited, removed = [], []
    def sub(m):
        ids = re.findall(r"S\d+", m.group(1))
        keep = [i for i in ids if i in valid_ids]
        removed.extend(i for i in ids if i not in valid_ids)
        for i in keep:
            if i not in cited:
                cited.append(i)
        return "".join(f"[{i}]" for i in keep)
    clean = CITE.sub(sub, text)
    clean = re.sub(r"[ \t]{2,}", " ", clean)
    return clean.strip(), cited, removed


def strip_rates(text: str) -> tuple[str, bool]:
    new, n = RATE.subn("[application rate removed]", text)
    return new, n > 0
