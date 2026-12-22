"""S3: frontier score + strict negative penalty (pure functions).

Spec: EXPLORE-SPEC-V3.3 §4.3/§4.4 / handover S3.  The runtime
``gschema_map.page_rank`` is untouched; strict rules live here only.

score = 40*row_overlap (saturating min(1, expected/3), parent-page
inheritance 0.5, material subpage_labels full weight)
      + entrance_prior (phase 0 only)
      + 20*label_match + 10*kind_prior + 5*unvisited
      - 8*depth - 15*revisit_risk - negative_penalty (cap 30)

Page correspondence requires label_match >= 0.6 (containment or
better) or a material-declared subpage entrance; weak ja-bigram
matches never attach another page's rows/negatives (bigram
contribution is capped below the correspondence threshold).
Negative penalty applies only when every specific token of a
negative label is contained in the candidate page's expected-row
tokens AND no unresolved target row is expected there; self-page
exact match rescues.  It defers, never deletes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .explore_fingerprint import normalize_label

KIND_PRIOR = {
    "tab": 1.0, "sidebar": 1.0, "list-item": 0.9, "subpage": 0.9,
    "dialog-open": 0.8, "preferences": 0.8, "expander": 0.7,
    "search": 0.6, "menu": 0.5, "menu-item": 0.5, "btn": 0.4,
    "lnk": 0.3, "scr": 0.2,
    # shortcut / gtk-action: phase-0 seeds, unscored (prior 0).
}
NAV_KINDS = frozenset({"tab", "sidebar"})
PAGE_MATCH_THRESHOLD = 0.6
OVERLAP_SATURATION_ROWS = 3
INHERITANCE_FACTOR = 0.5
NEGATIVE_CAP = 30.0

STOPWORDS = frozenset({
    "enable", "show", "use", "visible", "settings", "setting",
    "general", "details", "other", "the", "a", "of",
    "設定", "表示", "一般", "詳細", "その他", "有効", "使用",
})


def tokens(label: str) -> frozenset:
    """Specific tokens: latin words + CJK bigrams, minus stopwords.

    Stopword substrings are stripped before bigramming so cross-
    boundary bigrams (詳細設定 -> 細設) do not survive; an all-
    stopword label tokenises to nothing specific.
    """
    s = normalize_label(label, dynamic=False)
    out = set()
    for w in re.findall(r"[a-z0-9]+", s):
        if w not in STOPWORDS:
            out.add(w)
    for run in re.findall(r"[぀-ヿ一-鿿]+", s):
        for w in sorted((w for w in STOPWORDS if not w.isascii()),
                        key=len, reverse=True):
            run = run.replace(w, "")
        if not run or run in STOPWORDS:
            continue
        if len(run) == 1:
            out.add(run)
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in STOPWORDS:
                out.add(bg)
    return frozenset(out)


def _bigrams(s: str) -> frozenset:
    s = normalize_label(s, dynamic=False).replace(" ", "")
    return frozenset(s[i:i + 2] for i in range(len(s) - 1))


def label_match(candidate: str, page_names) -> float:
    """Exact 1.0, containment 0.6, else token coverage.

    ja bigram similarity only ranks (capped < 0.6): it must never
    create page correspondence on its own.
    """
    cand = normalize_label(candidate, dynamic=False)
    if not cand:
        return 0.0
    best = 0.0
    for name in page_names:
        n = normalize_label(name, dynamic=False)
        if not n:
            continue
        if cand == n:
            return 1.0
        if cand in n or n in cand:
            best = max(best, 0.6)
            continue
        ct, nt = tokens(cand), tokens(n)
        if ct and nt:
            cov = len(ct & nt) / len(ct | nt)
            if not cand.isascii() or not n.isascii():
                cov = min(0.59, cov)   # ja tokens are bigrams: rank only
            best = max(best, cov)
        if not cand.isascii() or not n.isascii():
            cb, nb = _bigrams(cand), _bigrams(n)
            if cb and nb:
                best = max(best, min(0.59, len(cb & nb) / len(cb | nb)))
    return best


@dataclass(frozen=True)
class PageMaterial:
    name: str
    row_labels: tuple = ()
    negative_labels: tuple = ()
    subpage_labels: tuple = ()   # material-declared entrances, full weight


@dataclass(frozen=True)
class FrontierCandidate:
    label: str
    kind: str
    depth: int = 1
    occurrence: int = 0          # same label+kind index on origin screen
    from_screen: str = ""
    target_unvisited: bool = True
    revisit_risk: float = 0.0
    parent_page: str = ""


Candidate = FrontierCandidate


@dataclass(frozen=True)
class ScoreContext:
    pages: tuple = ()
    unresolved_row_labels: frozenset = frozenset()
    phase: int = 1               # 0 = seed arrival, 1 = dialog interior
    visited_page_names: frozenset = frozenset()


def _matching_pages(c: FrontierCandidate, ctx: ScoreContext):
    out = []
    cand = normalize_label(c.label, dynamic=False)
    for p in ctx.pages:
        if label_match(c.label, [p.name]) >= PAGE_MATCH_THRESHOLD:
            out.append(p)
        elif cand in {normalize_label(s, dynamic=False)
                      for s in p.subpage_labels}:
            out.append(p)
    return out


def expected_unresolved_rows(c: FrontierCandidate, ctx: ScoreContext) -> float:
    unresolved = {normalize_label(r, dynamic=False)
                  for r in ctx.unresolved_row_labels}
    if not unresolved:
        return 0.0
    expected = set()
    for p in _matching_pages(c, ctx):
        expected |= {normalize_label(r, dynamic=False) for r in p.row_labels}
    direct = len(expected & unresolved)
    if direct or c.kind not in ("subpage", "dialog-open", "expander"):
        return float(direct)
    for p in ctx.pages:
        if normalize_label(p.name, dynamic=False) == \
                normalize_label(c.parent_page, dynamic=False):
            parent = {normalize_label(r, dynamic=False) for r in p.row_labels}
            return INHERITANCE_FACTOR * len(parent & unresolved)
    return 0.0


def row_overlap(c: FrontierCandidate, ctx: ScoreContext) -> float:
    return min(1.0, expected_unresolved_rows(c, ctx) / OVERLAP_SATURATION_ROWS)


def negative_penalty(c: FrontierCandidate, ctx: ScoreContext) -> float:
    if any(normalize_label(c.label, dynamic=False)
           == normalize_label(p.name, dynamic=False) for p in ctx.pages):
        return 0.0                                   # self-page rescue
    if expected_unresolved_rows(c, ctx) > 0:
        return 0.0                                   # target expected here
    count = 0
    for p in _matching_pages(c, ctx):
        page_tokens = set(tokens(p.name))
        for r in p.row_labels:
            page_tokens |= tokens(r)
        for neg in p.negative_labels:
            nt = tokens(neg)
            if nt and nt <= page_tokens:             # all specific tokens
                count += 1
    return min(NEGATIVE_CAP, 10.0 * count)


def entrance_prior(c: FrontierCandidate, ctx: ScoreContext) -> float:
    """Phase-0 convention prior; never in phase 1, never for nav kinds."""
    if ctx.phase != 0 or c.kind in NAV_KINDS:
        return 0.0
    lab = (c.label or "").strip()
    if re.fullmatch(r"(環境設定|設定|preferences|settings)(…|\.\.\.)?",
                    lab, re.IGNORECASE):
        return 20.0
    if c.kind == "menu" and re.fullmatch(r"(編集|edit)", lab, re.IGNORECASE):
        return 10.0
    return 0.0


def score_candidate(c: FrontierCandidate, ctx: ScoreContext) -> float:
    return (40.0 * row_overlap(c, ctx)
            + entrance_prior(c, ctx)
            + 20.0 * label_match(c.label, [p.name for p in ctx.pages])
            + 10.0 * KIND_PRIOR.get(c.kind, 0.0)
            + 5.0 * (1.0 if c.target_unvisited else 0.0)
            - 8.0 * c.depth
            - 15.0 * c.revisit_risk
            - negative_penalty(c, ctx))


def frontier_key(c: FrontierCandidate):
    """Dedupe key (§4.4): nav is global, entrances are per-screen;
    occurrence distinguishes same label+kind nodes on one screen."""
    if c.kind in NAV_KINDS and c.occurrence == 0:
        return (c.label, c.kind)
    return (c.label, c.kind, c.from_screen, c.occurrence)


def filter_frontier(cands, ctx: ScoreContext):
    """Phase rules + dedupe + visited-page suppression.

    Phase 1 generates no menu/menu-item candidates (derailment source);
    visited tab/sidebar page names are not regenerated.
    """
    visited = {normalize_label(v, dynamic=False)
               for v in ctx.visited_page_names}
    seen, out = set(), []
    for c in cands:
        if ctx.phase >= 1 and c.kind in ("menu", "menu-item"):
            continue
        if c.kind in NAV_KINDS and \
                normalize_label(c.label, dynamic=False) in visited:
            continue
        key = frontier_key(c)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def sort_frontier(cands, ctx: ScoreContext):
    """Deterministic: score desc, depth asc, label asc, kind asc."""
    return sorted(filter_frontier(cands, ctx),
                  key=lambda c: (-score_candidate(c, ctx), c.depth,
                                 c.label, c.kind))
