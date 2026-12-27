"""Field-level fix matcher. SHADOW MODE: it suggests, the runbook applies the fix.

Input  (plain dict): {failure_type, service, field, bad_value, rule (optional), message (optional)}
Output (plain dict): {fix, field, confidence}, or None when there is no safe suggestion.

What it does
- It chooses ONLY from the whitelist ({fix name: field it changes}) kept in recovery/.
- It never produces a value. The fix function in recovery/ computes the new value and
  records before and after. `bad_value` is accepted so the input matches the agreed
  contract, but this version does not use it to choose.
- Among whitelisted fixes for the failing field, the one whose description is most
  similar to the failure text is chosen (TF-IDF and cosine, plain Python).
- `confidence` is that text similarity. It is NOT a calibrated probability.

Safety: no suggestion for the payment service or for payment_uncertain.
"""
import math
import re
from collections import Counter
from typing import Dict, Optional, Tuple

# Provisional and NOT USED. In shadow mode nothing acts on the confidence.
MIN_CONFIDENCE = 0.80

NEVER_SERVICES = {"payment"}
NEVER_TYPES = {"payment_uncertain"}

# Optional extra words that describe a fix, used only to rank fixes for the same field.
HINTS = {
    "correct_pincode": "validation reject postal pincode valid for locality",
}

_WORD = re.compile(r"[a-z]+")
_STOP = {"for", "the", "a", "of", "to", "and", "does", "not", "is"}


def _tokens(text: str):
    return [w for w in _WORD.findall(str(text).lower().replace("_", " ")) if w not in _STOP and len(w) > 1]


def _descriptor(fix: str, field: str) -> str:
    return f"{fix} {field} {HINTS.get(fix, '')}"


FALLBACK_WHITELIST = {"correct_pincode": "pincode"}  # copy of the recovery whitelist


def load_whitelist() -> Tuple[Dict[str, str], str]:
    """Find WHITELIST in the recovery package, or fall back to a labelled copy."""
    try:
        import importlib
        import pkgutil

        import recovery

        for info in pkgutil.iter_modules(recovery.__path__):
            try:
                module = importlib.import_module(f"recovery.{info.name}")
            except Exception:
                continue
            found = getattr(module, "WHITELIST", None)
            if isinstance(found, dict) and found:
                return dict(found), f"recovery.{info.name}.WHITELIST"
    except Exception:
        pass
    return dict(FALLBACK_WHITELIST), "local copy (the recovery WHITELIST was not found)"


def suggest(failure: dict, whitelist: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """Suggest a whitelisted fix for the failing field. `whitelist` defaults to the recovery one."""
    if whitelist is None:
        whitelist, _ = load_whitelist()
    field = failure.get("field")
    if not field:
        return None
    if failure.get("service") in NEVER_SERVICES or failure.get("failure_type") in NEVER_TYPES:
        return None
    candidates = {fix: f for fix, f in whitelist.items() if f == field}
    if not candidates:
        return None

    docs = {fix: Counter(_tokens(_descriptor(fix, f))) for fix, f in candidates.items()}
    n = len(docs)
    df = Counter(term for d in docs.values() for term in d)
    idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}

    def weigh(counts):
        vec = {t: c * idf[t] for t, c in counts.items() if t in idf}
        norm = math.sqrt(sum(v * v for v in vec.values()))
        return {t: v / norm for t, v in vec.items()} if norm else {}

    query_text = " ".join(str(failure.get(k, "")) for k in ("failure_type", "field", "rule", "message"))
    query = weigh(Counter(_tokens(query_text)))
    scored = []
    for fix, counts in docs.items():
        vec = weigh(counts)
        scored.append((sum(w * vec.get(t, 0.0) for t, w in query.items()), fix))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    sim, best = scored[0]
    return {"fix": best, "field": field, "confidence": round(sim, 2)}