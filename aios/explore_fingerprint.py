"""S2: screen identity / fingerprint (pure functions).

Spec: EXPLORE-SPEC-V3.3 §4.5 / handover S2.  Structural fingerprint =
window role + normalised title + nav/row label sets; state values and
dynamic labels (time/date/percent/path) are excluded, scroll band is
a sub-state (not identity).  Row-label digits are NOT folded (column
rows 列16/列17 must stay distinct) except counter rows (未読 3件).

Variant rule (final form): role present and equal, normalised titles
equal (both empty counts), label sets non-empty, Jaccard >= 0.9.
No role/title evidence or empty sets => never a variant; label-less
identity is exact-fingerprint equality, handled by the caller.
Kind vocabulary is the spec's; this module keeps no separate mapping
-- callers pass nav labels (menu/tab/sidebar/menu-item/list-item/
expander/preferences) and row labels already split.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass

_TIME = re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?\b")
_DATE = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|\b\d{1,2}月\d{1,2}日\b")
_PERCENT = re.compile(r"\d+(\.\d+)?\s*%")
# ASCII-only path chars: \w would eat following CJK.
_PATH = re.compile(r"(?:~|/)[A-Za-z0-9_.\-./ ]*")
_DIGITS = re.compile(r"\d+")
_WS = re.compile(r"\s+")
_COUNTER_ROW = re.compile(
    r"\d+\s*(件|個|人|%|％|分|秒|時間|日|MB|GB|KB)|"
    r"\b\d+\s*(items?|unread|notifications?)\b", re.IGNORECASE)

VARIANT_THRESHOLD = 0.9


def normalize_label(label: str, *, dynamic: bool = True) -> str:
    s = unicodedata.normalize("NFKC", label or "")
    s = s.replace("_", "")                    # mnemonic marker
    s = s.replace("…", "").replace("...", "")
    s = _WS.sub(" ", s).strip().lower()
    if dynamic:
        s = _PATH.sub(" ", s)
        s = _TIME.sub("#", s)
        s = _DATE.sub("#", s)
        s = _PERCENT.sub("#%", s)
        s = _DIGITS.sub("#", s)
        s = _WS.sub(" ", s).strip()
    return s


def normalize_title(s: str) -> str:
    return normalize_label(s, dynamic=True)


@dataclass(frozen=True)
class Observation:
    window_role: str = ""
    window_title: str = ""
    nav_labels: tuple = ()
    row_labels: tuple = ()
    scroll_band: int = 0        # sub-state, excluded from identity


def _label_set(labels, *, dynamic: bool) -> frozenset:
    return frozenset(x for x in
                     (normalize_label(l, dynamic=dynamic) for l in labels) if x)


def _row_set(rows) -> frozenset:
    out = set()
    for r in rows:
        x = normalize_label(r, dynamic=bool(_COUNTER_ROW.search(r or "")))
        if x:
            out.add(x)
    return frozenset(out)


def _identity_set(obs: Observation) -> frozenset:
    return _label_set(obs.nav_labels, dynamic=True) | _row_set(obs.row_labels)


def screen_fingerprint(obs: Observation) -> str:
    canonical = {
        "window_role": obs.window_role,
        "window_title": normalize_title(obs.window_title),
        "nav_labels": sorted(_label_set(obs.nav_labels, dynamic=True)),
        # Row labels: no digit folding except counter rows.
        "row_labels": sorted(_row_set(obs.row_labels)),
    }
    blob = json.dumps(canonical, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    if not a and not b:
        return 1.0      # convention only; is_variant never uses it
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def fingerprint_similarity(a, b) -> float:
    """Jaccard over identity label sets (Observation or label iterable).

    Similarity alone does not decide variants: role/title evidence and
    non-empty sets are required by is_variant().
    """
    sa = _identity_set(a) if isinstance(a, Observation) else _label_set(a, dynamic=False)
    sb = _identity_set(b) if isinstance(b, Observation) else _label_set(b, dynamic=False)
    if not sa or not sb:
        return 0.0
    return jaccard(sa, sb)


def is_variant(a: Observation, b: Observation,
               threshold: float = VARIANT_THRESHOLD) -> bool:
    if not a.window_role or not b.window_role or a.window_role != b.window_role:
        return False
    if normalize_title(a.window_title) != normalize_title(b.window_title):
        return False
    sa, sb = _identity_set(a), _identity_set(b)
    if not sa or not sb:
        return False
    return jaccard(sa, sb) >= threshold
