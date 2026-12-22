"""Local offline bilingual UI view via system gettext .mo catalogs.

Architecture boundary (LoomOS): the human desktop stays Japanese (or any
user locale), while the local operator model (Qwen2.5-3B) reasons far
more accurately when English tasks meet English UI labels.

100% local / offline (zero network, works in ``local_only`` mode): reads
compiled ``.mo`` catalogs already installed under ``/usr/share/locale``
(e.g. ``/usr/share/locale/ja/LC_MESSAGES/*.mo``) using stdlib ``gettext``.
Works automatically for fresh unseen installed apps with zero hardcoding.
"""
from __future__ import annotations

import gettext
import glob
import os
import re
import unicodedata
from functools import lru_cache
from typing import Mapping, Optional, Sequence

_MNEMONIC_TAIL_RE = re.compile(r"\(\s*_?[A-Za-z0-9]\s*\)\s*$")
_JA_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_UI_DOMAIN_HINTS = (
    "gnome-control-center", "gnome-text-editor", "nautilus",
    "gnome-calculator", "gnome-shell", "gnome-", "gtk4", "gtk3",
    "libadwaita", "papers", "loupe", "ptyxis", "epiphany", "evince",
    "glib", "gio", "xdg-",
)


def strip_mnemonic(text: str) -> str:
    """Normalise a UI label by removing GTK mnemonic markers like (S) or _S."""
    s = unicodedata.normalize("NFKC", text or "").strip()
    s = _MNEMONIC_TAIL_RE.sub("", s).strip()
    s = s.replace("_", "")
    return " ".join(s.split())


def has_japanese(text: str) -> bool:
    return bool(_JA_CHAR_RE.search(text or ""))


def is_english_task(task: str) -> bool:
    """True when the task prompt is English (Latin letters, no Japanese)."""
    return bool(_LATIN_RE.search(task or "")) and not has_japanese(task)


def _domain_priority(path: str) -> tuple[int, str]:
    base = os.path.basename(path).casefold()
    for idx, hint in enumerate(_UI_DOMAIN_HINTS):
        if hint in base:
            return (idx, base)
    return (len(_UI_DOMAIN_HINTS), base)


def _load_mo_entries(mo_paths: Sequence[str]) -> dict[str, str]:
    """Load ``normalized_msgstr -> english_msgid`` with exact-match priority.

    Two-pass merge so an exact non-mnemonic UI title like ``設定 -> Settings``
    or ``設定 -> Preferences`` is never clobbered by a mnemonic-stripped menu
    variant like ``設定(_O) -> C_onfiguration`` that happens to sort earlier.
    Within exact collisions in the same catalog, prefer shorter plain English
    words (e.g. ``Settings`` / ``Preferences`` over ``Configuration``).
    """
    exact: dict[str, tuple[int, int, str]] = {}
    fuzzy: dict[str, str] = {}
    for file_idx, mf in enumerate(mo_paths):
        try:
            with open(mf, "rb") as fh:
                tr = gettext.GNUTranslations(fh)
        except Exception:
            continue
        catalog = getattr(tr, "_catalog", None) or {}
        for msgid, msgstr in catalog.items():
            if not isinstance(msgid, str) or not isinstance(msgstr, str):
                continue
            if not msgid or not msgstr:
                continue
            if "\x04" in msgid:
                msgid = msgid.split("\x04", 1)[1]
            if "\n" in msgid or len(msgid) > 100:
                continue
            raw_v = unicodedata.normalize("NFKC", msgstr).strip()
            nv = strip_mnemonic(msgstr)
            nk = strip_mnemonic(msgid)
            if not nv or not nk or nv == nk:
                continue
            has_mnem = (raw_v != nv) or ("_" in msgid)
            if not has_mnem:
                # Exact non-mnemonic match: prefer earlier domain, then shorter
                # clean word ("Settings" over "Preferences"/"Configuration").
                rank = (file_idx, len(nk), nk.casefold())
                prev = exact.get(nv)
                if prev is None or rank < prev[:2] + (prev[2].casefold(),):
                    exact[nv] = (file_idx, len(nk), nk)
            elif nv not in fuzzy:
                fuzzy[nv] = nk
    rev: dict[str, str] = dict(fuzzy)
    for k, (_fi, _ln, val) in exact.items():
        rev[k] = val
    return rev


def load_reverse_catalog(
    locale_dir: str = "/usr/share/locale/ja/LC_MESSAGES",
) -> dict[str, str]:
    """Load ``normalized_msgstr -> english_msgid`` from local ``.mo`` files."""
    if not locale_dir or not os.path.isdir(locale_dir):
        return {}
    mo_files = sorted(
        glob.glob(os.path.join(locale_dir, "*.mo")),
        key=_domain_priority,
    )
    return _load_mo_entries(mo_files)


@lru_cache(maxsize=4)
def default_catalog(
    locale_dir: str = "/usr/share/locale/ja/LC_MESSAGES",
) -> dict[str, str]:
    return load_reverse_catalog(locale_dir)


_GENERIC_APP_TOKENS = frozenset({
    "org", "com", "net", "io", "gnome", "gtk", "freedesktop",
    "fedora", "app", "bin", "desktop", "usr", "the", "for",
})


def _compact_id(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text or "").casefold())


def _meaningful_tokens(text: str) -> tuple[str, ...]:
    toks = [
        t for t in re.findall(r"[a-z0-9]+", str(text or "").casefold())
        if len(t) >= 3 and t not in _GENERIC_APP_TOKENS
    ]
    return tuple(dict.fromkeys(toks))


@lru_cache(maxsize=32)
def _app_catalog(
    app_tokens: tuple[str, ...],
    locale_dir: str = "/usr/share/locale/ja/LC_MESSAGES",
) -> dict[str, str]:
    """Load ``.mo`` catalogs matching the active application's name first.

    100% generic: for any installed Linux app (seen or fresh unseen, including
    reverse-DNS IDs like ``org.gnome.Weather`` or ``org.gnome.Loupe``),
    matching its own ``/usr/share/locale/ja/LC_MESSAGES/<app>*.mo`` gives exact
    domain terminology ahead of library catalogs.
    """
    if not app_tokens or not locale_dir or not os.path.isdir(locale_dir):
        return {}
    all_mo = sorted(glob.glob(os.path.join(locale_dir, "*.mo")))
    hint_compacts = [_compact_id(t) for t in app_tokens if len(_compact_id(t)) >= 3]
    hint_words: list[str] = []
    for t in app_tokens:
        for w in _meaningful_tokens(t):
            if w not in hint_words:
                hint_words.append(w)
    scored: list[tuple[int, str]] = []
    for mf in all_mo:
        stem = os.path.splitext(os.path.basename(mf))[0].casefold()
        s_compact = _compact_id(stem)
        s_words = _meaningful_tokens(stem)
        rank: Optional[int] = None
        for hc in hint_compacts:
            if s_compact == hc:
                rank = 0
                break
            if hc in s_compact or s_compact in hc:
                rank = min(rank, 1) if rank is not None else 1
        if rank is None and hint_words and s_words:
            # Exact tail-word match (e.g. "weather" -> "org.gnome.Weather.mo"
            # ahead of "gweather-locations.mo" / "libgweather-4.0.mo").
            if s_words[-1] in hint_words:
                rank = 2
            elif any(w in s_words for w in hint_words):
                rank = 3
        if rank is not None:
            scored.append((rank, mf))
    if not scored:
        return {}
    scored.sort(key=lambda pair: (pair[0], os.path.basename(pair[1]).casefold()))
    return _load_mo_entries([mf for _, mf in scored])


def _norm_app_hints(
    app_hints: Optional[Sequence[str]],
    fallback_catalog: Optional[Mapping[str, str]] = None,
) -> tuple[str, ...]:
    if not app_hints:
        return ()
    out = []
    for a in app_hints:
        raw = str(a or "").strip()
        if not raw:
            continue
        cands = [raw]
        if has_japanese(raw) and fallback_catalog:
            en = _lookup_in(raw, fallback_catalog)
            if en:
                cands.append(en)
        for cand in cands:
            s = re.sub(r"[^a-z0-9.-]+", "-", cand.casefold()).strip("-.")
            if s and s not in out:
                out.append(s)
    return tuple(out)


def _lookup_in(label: str, cat: Mapping[str, str]) -> Optional[str]:
    norm = strip_mnemonic(label)
    if not norm:
        return None
    hit = cat.get(norm)
    if hit:
        return hit
    # Doubled labels occasionally appear in AT-SPI ("ホーム ホーム" /
    # "パスワード(A) パスワード(A)").
    parts = norm.split()
    if len(parts) >= 2 and len(parts) % 2 == 0:
        half = strip_mnemonic(" ".join(parts[: len(parts) // 2]))
        second = strip_mnemonic(" ".join(parts[len(parts) // 2 :]))
        if half and half == second:
            hit = cat.get(half)
            if hit:
                return hit
    # Strip trailing punctuation (ellipsis / colon / period) and retry.
    trimmed = norm.rstrip("….:：。")
    if trimmed and trimmed != norm:
        hit = cat.get(trimmed)
        if hit:
            return hit
    return None


def translate_label(
    label: str,
    catalog: Optional[Mapping[str, str]] = None,
    app_hints: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """Return the English original for a localized UI label, or None."""
    if not label or not has_japanese(label):
        return None
    if catalog is None:
        base_cat = default_catalog()
        hints = _norm_app_hints(app_hints, fallback_catalog=base_cat)
        if hints:
            app_cat = _app_catalog(hints)
            if app_cat:
                hit = _lookup_in(label, app_cat)
                if hit:
                    return hit
        cat = base_cat
    else:
        cat = catalog
    if not cat:
        return None
    return _lookup_in(label, cat)


def match_option_label(
    wanted: str,
    real_options: Sequence[str],
    catalog: Optional[Mapping[str, str]] = None,
    app_hints: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """Match a model-requested option (JA or EN) to a real localized option.

    Priority:
      1. Exact match (case-folded, mnemonic-stripped) against raw option
      2. Exact match against English .mo translation of option
      3. Whole-word / substring match against raw option or English translation
         (only when unique across real_options, never guessing on ambiguity)
    """
    want = strip_mnemonic(wanted).casefold()
    if not want or not real_options:
        return None
    # 1. Exact raw match
    for opt in real_options:
        if strip_mnemonic(opt).casefold() == want:
            return opt
    # 2. Exact translated match
    translated = [
        (opt, (translate_label(opt, catalog=catalog, app_hints=app_hints) or "").casefold())
        for opt in real_options
    ]
    for opt, en in translated:
        if en and en == want:
            return opt
    # 3. Unique token/substring match (e.g. "Spaces" vs "Spaces", "space" vs
    # "Spaces", "Single" vs "Single Click", "5 minutes" vs "5 minutes")
    want_stem = want.rstrip("s") if len(want) > 3 else want
    hits = []
    for opt, en in translated:
        raw_norm = strip_mnemonic(opt).casefold()
        cands = [x for x in (raw_norm, en) if x]
        for c in cands:
            c_tokens = set(re.findall(r"[a-z0-9]+", c))
            c_stems = {t.rstrip("s") if len(t) > 3 else t for t in c_tokens}
            if want in c or (want_stem and want_stem in c_stems):
                hits.append(opt)
                break
    if len(hits) == 1:
        return hits[0]
    return None
