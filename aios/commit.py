"""Deterministic commit-button classification (runtime-side gating).

Gemini design review (2026-12-16): gate classification belongs in the
runtime, not in the planner's gate[] ids -- a planner at turn 0 cannot
predict node ids/labels of dialogs that are not open yet, and may omit
the gate entirely.  So the runtime classifies commit buttons from the
live snapshot (kind + label) and unions them with any planner-supplied
gate ids.  When AT-SPI lands, role/default-button attributes should
feed this same function; label matching is the mock-era stand-in.

Two tiers:
- STRONG verbs (Save/Apply/Submit/...): auto-gated in every non-final
  subgoal.  Pressing one early is the measured failure mode.
- WEAK verbs (OK/Yes/Confirm/...): NOT auto-gated.  An intermediate
  dialog's OK is often a legitimate mid-task step (file picker), and
  over-blocking it deadlocks the checklist.  Weak buttons are gated
  only when the planner explicitly lists them.

Never auto-gated: cancel/close/back-style buttons (escaping a dialog
must always stay possible), destructive buttons (separate confirmation
policy), links, and effectively-disabled nodes.
"""
from __future__ import annotations

import re
import unicodedata

from .model import Snapshot

STRONG_COMMIT = {
    "save", "save changes", "apply", "apply changes", "submit",
    "send", "create", "add", "update", "install", "buy", "purchase",
    "checkout", "place order", "confirm order", "publish", "post",
    "upload", "finish",
    "保存", "保存する", "変更を保存", "適用", "適用する", "送信",
    "送信する", "作成", "追加", "更新", "インストール", "購入",
    "購入する", "注文する", "投稿", "投稿する", "公開", "完了",
    "アップロード",
}

WEAK_COMMIT = {
    "ok", "yes", "confirm", "continue", "next", "proceed", "accept",
    "allow", "はい", "確認", "続行", "次へ", "許可", "承認",
}

NEVER_GATE = {
    "cancel", "close", "back", "dismiss", "no", "skip", "later",
    "キャンセル", "閉じる", "戻る", "いいえ", "スキップ", "後で",
    "取り消し", "中止",
    # Negated save is an escape, not a commit: without these,
    # prefix matching classified 保存しない as strong family 保存
    # and the exactly-once gate could block discarding.
    "保存しない", "保存せず", "保存しないで", "don't save",
    "do not save", "discard changes",
}

_PUNCT = re.compile(r"[\s\-_·•:：/／()（）\[\]【】.!！?？…]+")


def normalize_label(label: str) -> str:
    """NFKC + casefold + strip accelerator/punctuation noise."""
    text = unicodedata.normalize("NFKC", label or "")
    text = text.replace("&", "").replace("_", " ")
    return _PUNCT.sub(" ", text).strip().casefold()


_SHORTCUT_TAIL = re.compile(
    r"[\s\t]+(?:ctrl|control|alt|shift|super|cmd|command|⌘)"
    r"(?:\s*\+\s*(?:ctrl|control|alt|shift|super|cmd|command))*"
    r"\s*\+\s*[a-z0-9]$", re.I)
_MNEMONIC_TAIL = re.compile(r"\s*\(\s*[a-z0-9]\s*\)\s*$", re.I)


def core_label(label: str) -> str:
    """Normalised label with menu decoration stripped.

    Real GTK menu items carry a mnemonic suffix and often an
    accelerator: 保存(S), 保存（S）, _保存(_S), 保存(S) Ctrl+S,
    ダーク(R), 24時制(2), Save (S)…  Exact-match code that compared
    the raw normalised form ("保存 s") missed every decorated
    variant except the one spelling it was written against, so
    the editor-save rule declined on live menus (round 6).
    core_label reduces all of those to the verb itself, while
    lookalikes stay distinct: 保存しない / 保存のコピー / Save a copy
    do not reduce to 保存 / save.
    """
    text = unicodedata.normalize("NFKC", label or "")
    text = " ".join(text.split())
    # GTK mnemonic underscores: _保存(_S) -> 保存(S).  Only strip an
    # underscore that introduces a word/paren, not snake_case data.
    text = re.sub(r"(?<![\w])_(?=[^\s_])", "", text)
    text = text.rstrip("…").removesuffix("...").rstrip()
    prev = None
    while prev != text:
        prev = text
        text = _SHORTCUT_TAIL.sub("", text).rstrip()
        text = _MNEMONIC_TAIL.sub("", text).rstrip()
        text = text.rstrip("…").removesuffix("...").rstrip()
    return normalize_label(text)


def exact_label_key(label: str) -> str:
    """NFKC + casefold only: punctuation IS the label.

    normalize_label strips / - . ( ) as noise, which is right for
    commit verbs but fatal for calculator buttons: "/" and "-"
    normalise to "" and then match "(" / ")" (also ""), so the
    divide/minus/point buttons look ambiguous and the calc rule
    never fires on a real calculator.  Symbol-button matching
    must use this key instead.
    """
    text = unicodedata.normalize("NFKC", label or "")
    return " ".join(text.split()).casefold()


def classify_label(label: str) -> str:
    """Return 'strong' | 'weak' | 'never' | 'none' for a button label."""
    norm = core_label(label)
    if not norm:
        return "none"
    compact = norm.replace(" ", "")
    for tier, words in (("never", NEVER_GATE), ("strong", STRONG_COMMIT),
                        ("weak", WEAK_COMMIT)):
        if norm in words or compact in {w.replace(" ", "") for w in words}:
            return tier
    # Prefix match: "Save and close" / "保存して閉じる" are strong,
    # unless a never-verb leads.
    if any(compact.startswith(w.replace(" ", "")) for w in NEVER_GATE):
        return "never"
    for word in STRONG_COMMIT:
        if norm.startswith(word + " ") or compact.startswith(word):
            return "strong"
    return "none"


def auto_gate_ids(snapshot: Snapshot) -> frozenset:
    """Ids of strong-commit buttons in the live snapshot.

    Recomputed per subgoal, so a commit button that appears mid-task
    (new dialog) is gated as soon as it exists -- the case planner
    gate[] cannot cover.
    """
    ids = set()
    for node, eff_enabled in snapshot.walk_effective():
        if node.kind != "btn" or not eff_enabled or node.destructive \
                or not node.pressable:
            continue
        if classify_label(node.label) == "strong":
            ids.add(node.id)
    return frozenset(ids)


def gate_for_subgoal(snapshot: Snapshot, planner_gate,
                     *, is_final: bool) -> frozenset:
    """Blocked act ids: planner gate union runtime auto-gate.

    The final subgoal unlocks everything (its job is to commit).
    """
    if is_final:
        return frozenset()
    return frozenset(planner_gate or ()) | auto_gate_ids(snapshot)


def commit_family(label: str) -> str:
    """Family key for a strong-commit label, '' if not strong.

    FAILURE-V2 fix 3: Save / Save a copy / Save as... are one family
    for gating + exactly-once; per-id exactly-once let the model
    press every lookalike.  Family = the strong verb that matched
    (longest first so 保存する beats 保存), so Apply stays distinct
    from Save.
    """
    if classify_label(label) != "strong":
        return ""
    norm = core_label(label)
    compact = norm.replace(" ", "")
    for word in sorted(STRONG_COMMIT, key=len, reverse=True):
        if norm == word or norm.startswith(word + " ") \
                or compact.startswith(word.replace(" ", "")):
            return word[:-2] if word.endswith("する") else word
    return norm


def commit_family_ids(snapshot: Snapshot) -> dict:
    """{node_id: family} for strong-commit buttons in the snapshot."""
    out = {}
    for node, eff_enabled in snapshot.walk_effective():
        if node.kind != "btn" or not eff_enabled or node.destructive \
                or not node.pressable:
            continue
        fam = commit_family(node.label)
        if fam:
            out[node.id] = fam
    return out
