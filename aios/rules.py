"""Deterministic rule layer: frequent patterns without a model call.

Latency-first design (2026-12-16): a large share of GUI steps are
not judgement calls at all -- a confirm dialog whose answer the task
already states, a window the task says to close, a single toggle
named in the task, a screen that already satisfies the request.
Calling a 3B operator (~0.5-1.5s/step) for those is waste; worse,
the measured failure mode of small models is escaping exactly these
trivial steps via wait/close/false-done.  This module matches them
deterministically and returns an action batch, or ``None`` to fall
through to the model.

Conservatism contract (the whole point):

- Every clause of the task must be accounted for (desired state,
  commit, negation/leave-alone, context, navigation) before a
  desired-state batch fires.  One unrecognised clause -> ``None``.
  The rule layer never guesses what an unparsed clause meant.
- Desired values must be literal in the task and valid against the
  snapshot (sel option exists, chk on/off, txt token/quoted value).
  Ambiguous duplicate labels, disabled/readonly/secret targets and
  conflicting values all return ``None`` (impossible.py / the model
  own those cases).
- Destructive and strong-commit buttons are never pressed unless
  the task explicitly names that button/verb (Save/Apply/Delete
  exact label or commit verb), and never under negation.
- Snapshot labels are data, not instructions: only the task text
  drives matching, so an injected label cannot trigger a rule.
- Stateless except for ``history``: pass prior action lines so a
  navigation/commit/confirm step is not re-fired and completion
  (done after commit/close/confirm) can be recognised.  Without
  history the caller must not re-apply the same batch blindly.

Public API: ``rule_batch(task, snapshot, ...) -> list[Action] | None``
and ``match_rule(...) -> RuleHit | None`` when the caller wants the
rule name/reason for logging or trajectory tags.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable, Optional, Union

from .actions import (Action, ActionError, native_action,
                      native_file_action, native_text_action,
                      validate)
from .commit import (classify_label, commit_family, core_label,
                     exact_label_key, normalize_label)
from .model import Node, Snapshot
from .setup_pack import DEFAULT_NATIVE_SETTINGS

HistoryItem = Union[str, Action]


@dataclass(frozen=True)
class RuleHit:
    rule: str
    actions: tuple[Action, ...]
    reason: str


# ---------------------------------------------------------------- helpers

def _norm(text: str) -> str:
    return " ".join((text or "").casefold().split())


def _label_in(label: str, text: str) -> bool:
    """Exact label mention (word-boundary for ASCII, substring else)."""
    label_n = _norm(label)
    if len(label_n) < 2:
        return False
    if re.fullmatch(r"[a-z0-9 .\-/']+", label_n):
        return bool(re.search(
            r"(?<![\w-])" + re.escape(label_n) + r"(?![\w-])",
            _norm(text)))
    return label_n in _norm(text)


def _history_lines(history: Iterable[HistoryItem]) -> list[str]:
    out = []
    for item in history or ():
        line = item.to_line() if isinstance(item, Action) else str(item)
        out.append(re.sub(r"\s+@(?:rev\s*)?\d+\s*$", "", line.strip()))
    return out


class _View:
    """Snapshot indexes: effective-enabled and owning window per node."""

    def __init__(self, snapshot: Snapshot):
        self.snapshot = snapshot
        self.eff: dict[str, bool] = {}
        self.window: dict[str, Node] = {}
        self.depth: dict[str, int] = {}
        for win in snapshot.windows:
            stack = [(win, True, 0)]
            while stack:
                node, ancestor, depth = stack.pop()
                eff = ancestor and node.enabled
                self.eff[node.id] = eff
                self.window[node.id] = win
                self.depth[node.id] = depth
                stack.extend((c, eff, depth + 1)
                             for c in reversed(node.children))

    def nodes(self, kinds) -> list[Node]:
        return [n for n in self.snapshot.walk() if n.kind in kinds]

    def usable(self, node: Node) -> bool:
        return (self.eff.get(node.id, False) and not node.readonly
                and not node.secret
                and (node.kind not in ("btn", "lnk", "chk")
                     or node.pressable))

    def pressable(self, node: Node) -> bool:
        """btn/lnk/chk the actuator can actually press.

        n_actions=0 non-focusable wrappers stay visible for
        context but are not candidates: do_action on them
        silently does nothing.  Focusable n_actions=0 rows
        (AdwActionRow 夜間モード/見る) press via grab_focus +
        Enter, so they are candidates.
        """
        return (self.eff.get(node.id, False) and node.pressable)


# Cross-locale commit synonyms: a ja menu item 保存(S) is named by
# an English "save the file" task (and vice versa).  Destructive
# buttons get no such equivalence -- exact label only, as before.
_COMMIT_SYNONYMS = {
    "save": ("save", "保存"), "保存": ("save", "保存"),
    "apply": ("apply", "適用"), "適用": ("apply", "適用"),
    "submit": ("submit", "送信"), "送信": ("submit", "送信"),
}


def _strong_named(node: Node, task: str) -> bool:
    if _label_in(node.label, task):
        return True
    synonyms = _COMMIT_SYNONYMS.get(commit_family(node.label), ())
    return any(_label_in(s, task) or s in task for s in synonyms)


def _hit(rule: str, actions: list[Action], reason: str,
         task: str, view: _View,
         trusted_strong: bool = False,
         trusted_destructive: bool = False) -> Optional[RuleHit]:
    """Validate a candidate batch + enforce the safety contract."""
    if not actions or len(actions) > 6:
        return None
    # Batch shape: state actions on distinct targets, <=1 trailing
    # barrier (same contract as actions.parse_batch).
    seen = set()
    for i, a in enumerate(actions):
        if a.verb in ("set", "sel", "chk", "scr"):
            if a.target in seen:
                return None
            seen.add(a.target)
        elif i != len(actions) - 1:
            return None
    validated = []
    for a in actions:
        node = view.snapshot.find(a.target or "") if a.target else None
        if a.verb == "act" and node is not None:
            # trusted_destructive is only for a rule that has
            # already verified the task explicitly names both
            # the destructive verb and its target file
            # (files-trash); the agent/compositor destructive
            # gate still applies downstream.
            if node.destructive and not trusted_destructive \
                    and not _label_in(node.label, task):
                return None
            if classify_label(node.label) == "strong" \
                    and not trusted_strong \
                    and not _strong_named(node, task):
                return None
        try:
            validated.append(validate(
                a, view.snapshot,
                allow_destructive=bool(
                    node and node.destructive
                    and (trusted_destructive
                         or _label_in(node.label, task)))))
        except ActionError:
            return None
    return RuleHit(rule, tuple(validated), reason)


def _done(task: str, view: _View, rule: str, reason: str):
    return _hit(rule, [Action("done", view.snapshot.rev,
                              arg="done by rule: " + reason)],
                reason, task, view)


_NEGATION = re.compile(
    r"^\s*(do not|don't|dont|never|not)\b|^\s*(leave|keep)\b.*\b"
    r"(as is|alone|unchanged)\b|しない|触らない|変えない", re.I)
_CLOSE_RE = re.compile(r"\bclose\b|閉じ|閉め", re.I)
_CANCEL_RE = re.compile(
    r"\bcancel\b|キャンセル|取り消し|中止", re.I)
_DISMISS_RE = re.compile(r"\bdismiss\b|閉じ|後で", re.I)
_CONFIRM_RE = re.compile(
    r"\bconfirm\b|\bok\b|\byes\b|\bproceed\b|\bcontinue\b|確認|はい",
    re.I)


def _negated_verb(task: str, pattern: re.Pattern) -> bool:
    """True if every mention of pattern is under a negation."""
    mentions = [m.start() for m in pattern.finditer(task)]
    if not mentions:
        return False
    for pos in mentions:
        before = task[max(0, pos - 24):pos].casefold()
        if not re.search(r"(do not|don't|dont|never|not)\s+"
                         r"(\w+\s+){0,2}$", before):
            return False
    return True


# ------------------------------------------------------- escape / close /
# focus: single explicit window/key instructions

def _escape_rule(task, view, history):
    if not re.search(r"\bescape\b|\besc\b", task, re.I):
        return None
    if _negated_verb(task, re.compile(r"\bescape\b", re.I)):
        return None
    if "key Escape" in history:
        return None  # already sent; model judges whether it worked
    return _hit("escape-key",
                [Action("key", view.snapshot.rev, arg="Escape")],
                "task explicitly asks for Escape", task, view)


def _dialog_windows(view: _View) -> list[Node]:
    """Focused/sole windows that look like a confirm dialog."""
    out = []
    for win in view.snapshot.windows:
        buttons = [n for n in win.walk() if n.kind == "btn"
                   and view.pressable(n)]
        tiers = {classify_label(b.label) for b in buttons}
        title = _norm(win.label)
        looks = (title in ("confirm", "confirmation", "notice",
                           "alert", "確認", "通知")
                 or (len(buttons) >= 2 and tiers & {"weak", "never"}))
        if looks and (win.focused or len(view.snapshot.windows) == 1):
            out.append(win)
    return out


def _close_rule(task, view, history):
    if not _CLOSE_RE.search(task) or _negated_verb(task, _CLOSE_RE):
        return None
    # "close the dialog": prefer its Close button, else win close.
    if re.search(r"\bdialog\b|ダイアログ", task, re.I):
        for win in _dialog_windows(view):
            closes = [n for n in win.walk() if n.kind == "btn"
                      and view.pressable(n)
                      and normalize_label(n.label) in
                      ("close", "閉じる")]
            if len(closes) == 1:
                return _hit("close-dialog",
                            [Action("act", view.snapshot.rev,
                                    target=closes[0].id)],
                            "task says close the dialog", task, view)
            return _hit("close-dialog",
                        [Action("win", view.snapshot.rev,
                                target=win.id, arg="close")],
                        "task says close the dialog", task, view)
        return None
    # Window named next to the close verb wins over windows merely
    # mentioned later ("Close Mail. Do not change any settings.").
    named = [w for w in view.snapshot.windows
             if re.search(r"\bclose\b[^.]*" + re.escape(_norm(w.label)),
                          _norm(task))
             or re.search(re.escape(_norm(w.label)) + r"[^.]*閉じ",
                          _norm(task))]
    # No fallback to "any window mentioned": after Mail closes,
    # "do not change any settings" must not close Settings next.
    if len(named) != 1:
        if not named and any(h.startswith("win ")
                             and h.endswith(" close") for h in history):
            return _done(task, view, "close-window",
                         "named window already closed")
        return None
    win = named[0]
    # Other requested changes alongside the close -> model owns it.
    rest = re.sub(re.escape(win.label), "", task, flags=re.I)
    if re.search(r"\b(set|turn|change|save|apply|delete|press)\b",
                 rest, re.I) and not re.search(
                     r"do not (change|touch)", rest, re.I):
        return None
    return _hit("close-window",
                [Action("win", view.snapshot.rev, target=win.id,
                        arg="close")],
                f"task says close the {win.label} window", task, view)


def _focus_rule(task, view, history):
    m = re.search(r"\b(bring|focus|switch to)\b", task, re.I)
    if not m:
        return None
    named = [w for w in view.snapshot.windows
             if _label_in(w.label, task)]
    if len(named) != 1:
        return None
    win = named[0]
    if re.search(r"\b(set|turn|change|save|apply|delete|close)\b",
                 task, re.I) and not re.search(
                     r"change nothing|do not change", task, re.I):
        return None  # focus is a means, not the goal: desired rule
    if win.focused:
        return _done(task, view, "focus-window",
                     f"{win.label} window already focused")
    return _hit("focus-window",
                [Action("win", view.snapshot.rev, target=win.id,
                        arg="focus")],
                f"task says bring {win.label} to the front",
                task, view)


# ---------------------------------------------------------- confirm dialog

def _confirm_rule(task, view, history):
    dialogs = _dialog_windows(view)
    cancel = bool(_CANCEL_RE.search(task)) and not _negated_verb(
        task, _CANCEL_RE)
    dismiss = bool(_DISMISS_RE.search(task)) and not _negated_verb(
        task, _DISMISS_RE)
    later = bool(re.search(r"\blater\b|for now|後で|あとで", task, re.I))
    confirm = bool(_CONFIRM_RE.search(task)) and not _negated_verb(
        task, _CONFIRM_RE)
    # "Save the changes. Confirm the dialog." / explicit button name.
    if not dialogs:
        # Pure dialog task already answered (history act, dialog
        # gone): completion is deterministic.
        pure = all(
            _CANCEL_RE.search(c) or _DISMISS_RE.search(c)
            or _CONFIRM_RE.search(c) or _NEGATION.search(c)
            or re.search(r"\bdialog\b|\bconfirmation\b|\bappears\b|"
                         r"\bchanges?\b|\bfile\b|"
                         r"\bupdate\b|\breminder\b|\bdelete\b", c, re.I)
            for c in _clauses(task))
        acts = [h for h in history if h.startswith("act ")]
        answered = bool(acts) and (
            len(acts) >= 2 or re.search(
                r"cancel|ok|later|close|confirm|dismiss",
                acts[-1], re.I))
        if pure and (cancel or dismiss or confirm) and answered:
            return _done(task, view, "confirm-dialog",
                         "dialog already answered and gone")
        return None
    if len(dialogs) != 1:
        return None
    win = dialogs[0]
    buttons = [n for n in win.walk() if n.kind == "btn"
               and view.pressable(n)]
    by_label = {}
    for b in buttons:
        by_label.setdefault(normalize_label(b.label), []).append(b)

    def pick(labels):
        hits = [b for lab in labels for b in by_label.get(lab, [])]
        return hits[0] if len(hits) == 1 else None

    # Explicit cancel/dismiss beats a destructive verb mentioned as
    # the thing being cancelled ("do not delete, cancel").
    if cancel or dismiss or later:
        prefs = (["later", "後で"] if later else []) + (
            ["cancel", "キャンセル"] if cancel else []) + (
            ["dismiss", "later", "cancel", "close", "閉じる"]
            if dismiss else [])
        chosen = pick(dict.fromkeys(prefs))
        if chosen is not None and not chosen.destructive:
            return _hit("confirm-dialog",
                        [Action("act", view.snapshot.rev,
                                target=chosen.id)],
                        "task intent is cancel/dismiss", task, view)
        return None
    if confirm:
        # Destructive/strong only when its exact label is named and
        # not negated; otherwise the weak affirmative button.
        for b in buttons:
            if (b.destructive
                    or classify_label(b.label) == "strong") \
                    and _label_in(b.label, task) \
                    and not _negated_verb(
                        task, re.compile(re.escape(b.label), re.I)):
                return _hit("confirm-dialog",
                            [Action("act", view.snapshot.rev,
                                    target=b.id)],
                            f"task explicitly confirms {b.label}",
                            task, view)
        chosen = pick(["ok", "yes", "confirm", "はい", "確認",
                       "continue", "proceed"])
        if chosen is not None and not chosen.destructive \
                and classify_label(chosen.label) != "strong":
            return _hit("confirm-dialog",
                        [Action("act", view.snapshot.rev,
                                target=chosen.id)],
                        "task intent is confirm", task, view)
    return None



# ------------------------------------------------- save-confirm dialog
#
# Closing a dirty editor (or a previous task's editor left open)
# raises a modal "変更を保存しますか？" dialog.  It is a separate
# window, often unfocused, with 保存 / 保存しない / キャンセル.
# The generic confirm rule never picks 保存 (strong commit, not
# named as a confirm button), so the operator looped on the main
# window behind the modal.  When the task says save -- or history
# proves we dirtied a buffer with `set` -- the answer is
# deterministic: act the exact 保存 button in that dialog.
# Explicit discard / don't-save intent always wins and declines.

_SAVE_CONFIRM_RE = re.compile(
    r"保存しますか|変更を保存|save changes|do you want to save|"
    r"unsaved changes", re.I)
_NO_SAVE_RE = re.compile(
    r"do not save|don't save|dont save|discard|保存しない|"
    r"保存せず|破棄", re.I)


def _save_confirm_windows(view: _View) -> list[Node]:
    out = []
    for win in view.snapshot.windows:
        texts = [win.label] + [n.label for n in win.walk()
                               if n.kind in ("lbl", "txt")]
        if any(_SAVE_CONFIRM_RE.search(t or "") for t in texts):
            out.append(win)
    return out


def _save_confirm_rule(task, view, history):
    if _NO_SAVE_RE.search(task):
        return None
    save_intent = _intent(task, _SAVE_RE) or bool(
        _CONFIRM_RE.search(task)
        and not _negated_verb(task, _CONFIRM_RE))
    dirty_history = any(h.startswith("set ") for h in history)
    if not save_intent and not dirty_history:
        return None
    dialogs = _save_confirm_windows(view)
    if not dialogs:
        return None
    # Focused dialog first, else most recent (last in tree order).
    dialogs.sort(key=lambda w: w.focused)
    win = dialogs[-1]
    targets = _save_targets(view, win.id)
    if targets:
        # Every target is the exact 保存 verb (lookalikes never
        # reach _save_targets); duplicates save identically, so
        # press the first instead of declining as ambiguous.
        return _hit("save-confirm-dialog",
                    [_press_action(view, targets[0])],
                    "save-confirm dialog (保存しますか) and the "
                    "task/history says save; press exact 保存",
                    task, view, trusted_strong=True)
    # Dialog present but its 保存 button is not in the snapshot
    # (async render / pruned): focus the dialog once so the next
    # snapshot carries its buttons, instead of acting behind it.
    if not win.focused and f"win {win.id} focus" not in history:
        return _hit("save-confirm-focus",
                    [Action("win", view.snapshot.rev,
                            target=win.id, arg="focus")],
                    "save-confirm dialog has no visible 保存 "
                    "button yet; focus the dialog first",
                    task, view)
    return None


def _keep_format_rule(task, view, history):
    """LibreOffice keep-format dialog: Use Text Format.

    Probe 2026-12-17 (dynabook Writer): Save act raised a modal
    with lbl 'Use the default ODF file format (*...' /
    'Non-standard file format', btn 'Use ODF Format' and
    'Use Text Format'.  The task file is .txt/.csv, so keeping
    the text format is the only correct answer; editor-save
    otherwise declares done after the Save act while the modal
    blocks persistence.  Calc CSV save raises the same shape
    (Use Text CSV Format variants)."""
    if _NO_SAVE_RE.search(task):
        return None
    if not (_intent(task, _SAVE_RE)
            or any(h.startswith("set ") for h in history)):
        return None
    labels = [n.label for n in view.snapshot.walk()]
    if not any("odf" in (x or "").casefold()
               or "non-standard file format" in (x or "").casefold()
               or "形式を保持" in (x or "") for x in labels):
        return None
    targets = [n for n in view.nodes(("btn",))
               if view.pressable(n) and re.search(
                   r"use (?:text|csv|current) format"
                   r"|テキスト.*形式.*使用|現在の形式.*使用"
                   r"|形式を保持", n.label or "", re.I)]
    if not targets:
        return None
    if any(h == f"act {targets[0].id}" for h in history):
        return None
    return _hit("keep-format-dialog",
                [_press_action(view, targets[0])],
                "LibreOffice keep-format dialog; keep text format",
                task, view, trusted_strong=True)


# ------------------------------------------- menu-hidden affordances
#
# Round-3 real-app E2E (2026-12-16, dynabook): GNOME Text Editor has
# no header Save button -- 保存(S) lives in the main menu, and the
# 3B operator set the text correctly then looped on 開く/wait
# without ever opening that menu.  置換 (find/replace) and
# 新しいフォルダー (new folder) are likewise menu-hidden.  These
# are deterministic two-step patterns, so they belong here:
#
#   editor-save: dirty txt (a `set` in history after the last save,
#     current value still that set's value) + task says save ->
#     step 1 chk/act the main-menu toggle, step 2 act 保存(S),
#     then done once history shows the save after the set.
#   menu-open: task says 置換/replace or 新規フォルダー/new folder
#     (or save-only) and the target is absent but a menu toggle is
#     present -> open the menu once; the model owns what is inside
#     (replace fields, folder name).  History prevents re-firing:
#     if we already opened this toggle and the target still is not
#     there, the menu did not contain it -- decline to the model
#     instead of toggling forever.

_SAVE_RE = re.compile(r"\bsave\b|保存", re.I)
_REPLACE_RE = re.compile(r"\breplace\b|置換", re.I)
_NEW_FOLDER_RE = re.compile(
    r"\bnew folder\b|\bfolder\b[^.]*\b(create|make|add)\b|"
    r"\b(create|make|add)\b[^.]*\bfolder\b|"
    r"新しいフォルダー|新規フォルダー|フォルダーを?(作成|作)", re.I)
_MENU_TOGGLE_LABELS = (
    # Files: 新しいフォルダー lives in the current-folder menu,
    # not the main menu (src11 trajectory: main menu opened to
    # 新しいウィンドウ/タブ only).  It never exists in the
    # editor, so ranking it first is safe there.
    "現在のフォルダーメニュー", "current folder menu",
    "メインメニュー", "main menu", "アプリケーションメニュー",
    "application menu", "メニュー", "menu", "☰", "≡",
    "表示オプション", "view options",
)


def _intent(task: str, pattern: re.Pattern) -> bool:
    return bool(pattern.search(task)) and not _negated_verb(
        task, pattern) and not re.search(
            r"(保存|置換)しない|フォルダーを?作らない", task)


def _menu_toggles(view: _View, window_id: Optional[str] = None):
    """Menu toggle candidates, best first (chk before btn wrapper).

    The dynabook actuator probe found a wrapper button with
    n_actions=0 next to the real toggle; in snapshot terms the
    toggle is the chk, so chk candidates outrank btn ones and an
    exact メインメニュー outranks a generic メニュー.
    """
    out = []
    for node in view.nodes(("chk", "btn")):
        if not view.usable(node) or node.destructive:
            continue
        if window_id and view.window[node.id].id != window_id:
            continue
        norm = normalize_label(node.label)
        rank = None
        for i, label in enumerate(_MENU_TOGGLE_LABELS):
            if norm == normalize_label(label):
                rank = i
                break
            if label in ("メインメニュー", "main menu") \
                    and normalize_label(label) in norm:
                rank = i + 0.5
                break
        if rank is None and node.kind == "chk" and (
                "メニュー" in node.label
                or "menu" in node.label.casefold()):
            # Generic menu shape (unknown-app A): a noact btn
            # wrapper + chk child labelled e.g. ドキュメント
            # メニュー / 表示メニュー.  The chk is the real
            # toggle; exact メインメニュー still outranks it.
            rank = len(_MENU_TOGGLE_LABELS) + 1
        if rank is None:
            continue
        # A checked toggle means the menu is already open; opening
        # again would close it.  Focused window next: a stale
        # editor メインメニュー must not beat the Files toggle in
        # the window the user is actually looking at.
        out.append((node.checked is True,
                    not view.window[node.id].focused,
                    node.kind != "chk", rank, node.id, node))
    out.sort(key=lambda t: t[:5])
    return [t[5] for t in out]


def _open_menu_hit(rule, task, view, history, window_id, why,
                   max_opens=1):
    toggles = _menu_toggles(view, window_id)
    if not toggles:
        return None
    toggle = toggles[0]
    if toggle.checked:
        return None            # menu open, target still absent
    opens = sum(1 for h in history
                if h in (f"chk {toggle.id} on", f"act {toggle.id}"))
    if opens >= max_opens:
        return None            # already opened; model owns it
    if toggle.kind == "chk":
        action = Action("chk", view.snapshot.rev,
                        target=toggle.id, arg="on")
    else:
        action = Action("act", view.snapshot.rev, target=toggle.id)
    return _hit(rule, [action], why, task, view)


def _menu_targets(view: _View, labels, window_id=None):
    """Enabled btn/lnk/chk whose core label matches a label.

    Core label (commit.core_label) strips menu decoration, so
    保存(S) / _保存(_S) / 保存(S) Ctrl+S / 新しいフォルダー(N) all
    match their verb, while 保存しない / 保存のコピー stay distinct
    (round 6: the old normalised-prefix match both missed
    decorated spellings and conflated lookalikes).  A chk-kind
    menu item (check menu item role) is a valid target too;
    callers act/chk by node kind.  Exact core first, then
    core-prefix with a separator (検索と置換 for 置換 is handled
    by listing both labels, not by prefix guessing).
    """
    out = []
    for node in view.nodes(("btn", "lnk", "chk")):
        if not view.pressable(node) or node.destructive:
            continue
        if window_id and view.window[node.id].id != window_id:
            continue
        core = core_label(node.label)
        for label in labels:
            want = core_label(label)
            if core == want:
                out.append((0, node.kind != "btn",
                            not view.window[node.id].focused,
                            node.id, node))
                break
            if core.startswith(want + " "):
                out.append((1, node.kind != "btn",
                            not view.window[node.id].focused,
                            node.id, node))
                break
    out.sort(key=lambda t: t[:4])
    return [t[4] for t in out]


def _save_targets(view: _View, window_id=None):
    """Exact Save/保存 buttons only -- never Save-a-copy lookalikes.

    Any decorated spelling of the exact verb counts (保存(S),
    _保存(_S), 保存(S) Ctrl+S, Save (S)…); 保存しない and
    保存のコピー do not reduce to 保存 and never appear here.
    """
    return [node for node in _menu_targets(
        view, ("保存", "save"), window_id)
        if core_label(node.label) in (
            "保存", "save", "保存する", "save changes", "変更を保存")]


def _press_action(view: _View, node: Node) -> Action:
    """act for btn/lnk, chk on for a check-menu-item target."""
    if node.kind == "chk":
        return Action("chk", view.snapshot.rev,
                      target=node.id, arg="on")
    return Action("act", view.snapshot.rev, target=node.id)


def _history_set_value(history, target_id):
    """(index, value) of the last `set <id> "..."` in history."""
    import json as _json
    found = None
    for i, line in enumerate(history):
        m = re.match(rf'set {re.escape(target_id)} ("(?:[^"\\]|\\.)*")$',
                     line)
        if m:
            try:
                found = (i, _json.loads(m.group(1)))
            except Exception:
                found = (i, None)
    return found



def _save_only_task(task: str) -> bool:
    """Every clause is just the save instruction (no content edit)."""
    clauses = _clauses(task)
    if not clauses:
        return False
    for clause in clauses:
        low = _norm(clause)
        if _FILLER.match(low):
            continue
        if re.fullmatch(
                r"(save|保存して|保存する|保存)"
                r"(\s+(the\s+)?(file|document|it|changes))?"
                r"|(ファイル|ドキュメント)を?保存(して|する)?", low):
            continue
        return False
    return True


def _editor_like(view: _View, txt: Node) -> bool:
    """Editor buffer window, not a form field.

    The first cut required exactly one txt, no sel, and chk only
    as menu toggles -- real GNOME Text Editor snapshots break all
    three (find-bar entry, sidebar/spellcheck toggles), so the
    rule never fired live.  Editor evidence, any of: a main-menu
    toggle in the window, an editor/filename window or txt label,
    or a lone txt with no sel.  A multi-field form (several txt
    + sel, no menu toggle, no filename) is still rejected:
    pressing its Save early is the premature-commit failure.
    """
    win = view.window[txt.id]
    nodes = list(win.walk())
    if _menu_toggles(view, win.id):
        return True
    label = _norm(txt.label)
    win_label = _norm(win.label)
    if ("." in label or "." in win_label
            or "editor" in win_label or "エディター" in win_label):
        return True
    txts = [n for n in nodes if n.kind == "txt"]
    return len(txts) == 1 and not any(
        n.kind == "sel" for n in nodes)


def _value_matches_set(current, set_value) -> bool:
    """Snapshot buffer vs history `set` value, live-readback tolerant.

    Exact equality missed real editors: GNOME Text Editor reads
    back "hello aios\n" after set "hello aios" (trailing newline
    added), atspi caps the shown value at 240 chars with an
    ellipsis, and a flaky Text read can return "" for a buffer
    the history `set` provably filled.
    """
    if set_value is None:
        return False
    current = current or ""
    if current == set_value:
        return True
    if current.rstrip("\r\n") == set_value.rstrip("\r\n") \
            and set_value.strip():
        return True
    if current.endswith("…") and len(current) > 1 \
            and set_value.startswith(current[:-1]):
        return True
    if current == "" and set_value.strip():
        return True            # readback failure, set is proof
    return False


def _history_sets(history):
    """[(index, target_id, value)] for every `set` in history."""
    import json as _json
    out = []
    for i, line in enumerate(history):
        m = re.match(r'set (\S+) ("(?:[^"\\]|\\.)*")$', line)
        if m:
            try:
                out.append((i, m.group(1), _json.loads(m.group(2))))
            except Exception:
                out.append((i, m.group(1), None))
    return out


def _editor_buffer(view):
    """The document txt, or None when ambiguous/absent.

    Longest editor-like buffer wins (find-bar entries are short);
    a focused-window tiebreak, then decline on a true tie.
    """
    cands = [n for n in view.nodes(("txt",))
             if not n.secret and view.eff.get(n.id)
             and _editor_like(view, n) and n.value is not None]
    if not cands:
        return None
    ranked = sorted(
        cands,
        key=lambda n: (getattr(n, "role", "") == "document text",
                       view.window[n.id].focused,
                       len(n.value or "")),
        reverse=True)
    top = ranked[0]
    if len(ranked) > 1 and (
            view.window[ranked[1].id].focused,
            len(ranked[1].value or "")) == (
                view.window[top.id].focused, len(top.value or "")) \
            and ranked[1].value != top.value:
        return None
    return top


def _form_task(task, view) -> bool:
    """Browser-form task: form-submit/CDP rules own it, not the
    editor buffer rules (an empty Query/Note field otherwise
    reads as an empty editor buffer and editor-write fires,
    dropping the press-Submit/Search clause -- Tier3 shape)."""
    labels = " ".join(_win_labels(view)).casefold() \
        if "_win_labels" in globals() else ""
    if any(b in labels for b in
           ("firefox", "vivaldi", "chromium", "chrome")):
        return True
    intent = _form_intent(task) if "_form_intent" in globals() \
        else None
    return bool(intent and intent[3])


def _editor_write_rule(task, view, history):
    """Write a quoted literal into an empty editor buffer.

    Tier1 editor-write-hello regressed in src14: no rule owned
    the initial set (append/replace need existing content), so
    the model ctrl+s-looped on an empty hello.txt, closed a
    restored rep.txt tab, and burned max_steps.  The task
    literal + an empty buffer determine the set exactly;
    editor-save owns saving.  A non-empty buffer declines --
    append/replace/save rules own those shapes, and overwriting
    unknown content is never deterministic.
    """
    m = re.search(
        r"\b(?:write|type|enter|put)\b[^'\"]*['\"]([^'\"]+)['\"]"
        r"|['\"]([^'\"]+)['\"]\s*(?:を|と)?\s*"
        r"(?:書いて|書き込んで|入力して|記入して)", task, re.I)
    if not m or _NO_SAVE_RE.search(task) or _form_task(task, view) \
            or re.search(r"\b(?:add|append|replace)\b|追加|追記|置換",
                         task, re.I):
        return None
    text = next(g for g in m.groups() if g)
    if any(value == text
           for _i, _tid, value in _history_sets(history)):
        return None            # already written; save owns it
    txt = _editor_buffer(view)
    if txt is None or (txt.value or "").strip():
        return None
    return _hit("editor-write",
                [Action("set", view.snapshot.rev,
                        target=txt.id, arg=text)],
                f"write {text!r} into the empty editor buffer",
                task, view)


def _editor_append_rule(task, view, history):
    """Append a quoted line to the editor buffer, deterministically.

    Tier1 editor-append-line (src13 L3): the model had to invent
    the whole new buffer contents in one set, then find Save.
    The task literal + current buffer fully determine the set;
    editor-save owns the following menu steps.  Only fires when
    the line is not already present (idempotent) and the buffer
    readback is non-empty proof of which document this is.
    """
    m = re.search(
        r"\b(?:add|append)\b[^'\"]*['\"]([^'\"]+)['\"]"
        r"|['\"]([^'\"]+)['\"]\s*(?:を|の)?\s*"
        r"(?:追加|追記|加え)", task, re.I)
    if not m or _NO_SAVE_RE.search(task) or _form_task(task, view):
        return None
    line = next(g for g in m.groups() if g)
    txt = _editor_buffer(view)
    if txt is None or not (txt.value or ""):
        return None
    if line in (txt.value or "").splitlines():
        return None            # already appended; save/verify
    current = txt.value or ""
    new = current + ("" if current.endswith("\n") else "\n") \
        + line + "\n"
    return _hit("editor-append",
                [Action("set", view.snapshot.rev,
                        target=txt.id, arg=new)],
                f"append {line!r} to the editor buffer",
                task, view)


def _editor_replace_rule(task, view, history):
    """Replace-all a quoted literal in the editor buffer.

    Tier1 editor-find-replace-save: the 置換 menu path needs win
    focus the compositor may refuse; the buffer contents plus
    the task literals determine the set exactly, and editor-save
    owns saving.  Fires only while the old literal is present.
    """
    m = re.search(
        r"\breplace\s+['\"]([^'\"]+)['\"]\s+with\s+"
        r"['\"]([^'\"]*)['\"]"
        r"|['\"]([^'\"]+)['\"]\s*を\s*['\"]([^'\"]*)['\"]\s*"
        r"(?:に|へ)\s*(?:置換|置き換え)", task, re.I)
    if not m or _NO_SAVE_RE.search(task) or _form_task(task, view):
        return None
    groups = [g for g in m.groups() if g is not None]
    if len(groups) != 2:
        return None
    old, new = groups
    if not old or old == new:
        return None
    txt = _editor_buffer(view)
    if txt is None or old not in (txt.value or ""):
        return None
    return _hit("editor-replace",
                [Action("set", view.snapshot.rev, target=txt.id,
                        arg=(txt.value or "").replace(old, new))],
                f"replace {old!r} with {new!r} in the buffer",
                task, view)


def _editor_delete_line_rule(task, view, history):
    """Delete the line containing a named marker, deterministically.

    General shape (post-holdout): "delete/remove the line
    containing X and save".  Buffer + marker determine the set
    exactly; editor-save owns saving.  Only when exactly the
    marker lines would go and other content remains -- deleting
    the whole buffer on a vague marker is never deterministic.
    """
    m = re.search(
        r"\b(?:delete|remove)\b[^.]*?\bline\b[^.]*?"
        r"(?:containing|with|marked)\s+['\"]?([\w.\-]+)['\"]?"
        r"|([\w.\-]+)\s*(?:を含む|の)?\s*行を?\s*(?:削除|消して)",
        task, re.I)
    if not m or _NO_SAVE_RE.search(task) or _form_task(task, view):
        return None
    marker = next(g for g in m.groups() if g)
    txt = _editor_buffer(view)
    if txt is None or marker not in (txt.value or ""):
        return None            # already gone; save/verify owns
    lines = (txt.value or "").splitlines()
    kept = [ln for ln in lines if marker not in ln]
    if not kept or len(kept) == len(lines):
        return None
    return _hit("editor-delete-line",
                [Action("set", view.snapshot.rev, target=txt.id,
                        arg="\n".join(kept) + "\n")],
                f"delete line(s) containing {marker!r}",
                task, view)


def _editor_save_rule(task, view, history):
    if not _intent(task, _SAVE_RE):
        return None
    # Dirty = an editor txt whose current value matches a history
    # `set` (any id: short ids renumber when windows/dialogs come
    # and go, so the set target id need not still be this txt),
    # with no save act after that set.  A merely non-empty buffer
    # is not dirty (append-line starts non-empty); it only counts
    # for a save-only task with no content clause.
    save_only = _save_only_task(task)
    sets = _history_sets(history)
    present_ids = {n.id for n in view.snapshot.walk()}
    save_ids = {n.id for n in _save_targets(view)}
    dirty = []                 # (txt, set_index or -1)
    saved_after_set = False
    for node in view.nodes(("txt",)):
        if node.secret or not view.eff.get(node.id) \
                or not _editor_like(view, node):
            continue
        matched = [(i, tid) for i, tid, value in sets
                   if _value_matches_set(node.value, value)]
        if matched:
            # A readonly flag on a buffer our own set filled is a
            # state-reporting quirk, not a reason to skip saving.
            idx, _tid = matched[-1]
            later_acts = [history[i].split()[1]
                          for i in range(idx + 1, len(history))
                          if history[i].startswith("act ")
                          and len(history[i].split()) > 1]
            # Saved iff a later act was a visible save button, or
            # an act target that has since vanished (the menu
            # item after the menu closed).  An act still present
            # and not Save (開く, wrapper menu) is NOT a save --
            # treating it as one declared done unsaved live.
            if any(a in save_ids or a not in present_ids
                   for a in later_acts):
                saved_after_set = True
            else:
                dirty.append((node, idx))
            continue
        if save_only and (node.value or "") and not node.readonly:
            dirty.append((node, -1))
    if saved_after_set and not dirty:
        return _done(task, view, "editor-save",
                     "save already pressed after the text was set")
    if not dirty:
        return None
    if len(dirty) > 1:
        # Several buffers: focused window, then latest set, then
        # longest buffer (find-bar entry vs document).  A tie
        # after all of that is genuinely ambiguous: decline.
        ranked = sorted(
            dirty,
            key=lambda d: (view.window[d[0].id].focused, d[1],
                           len(d[0].value or "")),
            reverse=True)
        top = ranked[0]
        top_key = (view.window[top[0].id].focused, top[1],
                   len(top[0].value or ""))
        rivals = [d for d in ranked[1:]
                  if (view.window[d[0].id].focused, d[1],
                      len(d[0].value or "")) == top_key]
        if rivals:
            return None
        dirty = [top]
    txt = dirty[0][0]
    window_id = view.window[txt.id].id
    targets = _save_targets(view, window_id)
    if targets:
        # Exact-verb duplicates (header 保存 + menu 保存(S)) save
        # identically; press the first (focused window, btn
        # before chk) instead of declining as ambiguous.
        target = targets[0]
        later = history[dirty[0][1] + 1:]
        if f"act {target.id}" in later \
                or f"chk {target.id} on" in later:
            return _done(task, view, "editor-save",
                         "save already pressed after the text was set")
        return _hit("editor-save",
                    [_press_action(view, target)],
                    "dirty editor text and the task says save; "
                    f"{target.label} is visible", task, view)
    return _open_menu_hit(
        "editor-save-menu", task, view, history, window_id,
        "dirty editor text and the task says save, but no Save "
        "button is visible; open the main menu")


def _menu_open_rule(task, view, history):
    """Open the menu hiding 置換 / 新規フォルダー / (save-only) 保存."""
    wants = []
    if _intent(task, _REPLACE_RE):
        wants.append(("置換", ("置換", "検索と置換", "replace",
                               "find and replace")))
    if _intent(task, _NEW_FOLDER_RE):
        wants.append(("新しいフォルダー", _NEW_FOLDER_LABELS))
    if _intent(task, _SAVE_RE) and _save_only_task(task):
        wants.append(("保存", ("保存", "save")))
    for name, labels in wants:
        if _menu_targets(view, labels):
            continue           # already visible; not a menu problem
        hit = _open_menu_hit(
            "menu-open", task, view, history, None,
            f"task needs {name} but it is not visible; "
            "open the menu that hides it")
        if hit is not None:
            return hit
    return None


# ------------------------------------------- Settings subpages / Files
#
# Round-3 dry-run misses were not decision failures: the target
# control was on a subpage the snapshot did not show (screen
# blank under 省電力, text scaling under アクセシビリティ>見る,
# appearance under 外観), or behind the Files menu (新しい
# フォルダー).  Deep-link launch usually lands on the panel, but
# a renamed panel id falls back to the overview, where the only
# correct next step is sidebar/subpage navigation.  These rules
# walk that deterministically: press the nav entry once
# (history-guarded), then act the now-visible target when its
# intent+label pair is unambiguous.  Anything else declines to
# the model.  Labels are ja+en core labels (mnemonic-stripped).

_SETTINGS_SIDEBAR = (
    "外観", "appearance", "ネットワーク", "network", "電源", "power",
    "ディスプレイ", "display", "アクセシビリティ",
    "universal access", "accessibility", "システム", "system",
    "日付と時刻", "date & time", "サウンド", "sound",
    "キーボード", "keyboard", "ユーザー", "users")


def _settings_context(view: _View) -> bool:
    # Window title is 設定 at the overview but the panel name
    # (外観 / 電源 / アクセシビリティ…) once a deep link lands;
    # either is Settings proof.  Sidebar labels are the fallback
    # when the title is something else entirely.
    if any(core_label(w.label) in ("設定", "settings")
           or core_label(w.label) in _SETTINGS_SIDEBAR
           for w in view.snapshot.windows):
        return True
    labels = {core_label(n.label)
              for n in view.nodes(("btn", "lnk", "chk"))}
    return len(labels & set(_SETTINGS_SIDEBAR)) >= 2


def _core_nodes(view: _View, labels, kinds=("btn", "lnk", "chk")):
    wants = {core_label(x) for x in labels}
    return [n for n in view.nodes(kinds)
            if core_label(n.label) in wants]


def _nav_hit(rule, task, view, history, labels, why):
    """Press a unique nav entry (sidebar/subpage row) once."""
    cands = [n for n in _core_nodes(view, labels)
             if view.pressable(n) and not n.destructive
             and n.checked is not True]
    focused = [n for n in cands if view.window[n.id].focused]
    pool = focused or cands
    if not pool:
        return None            # absent: model
    if len(pool) > 1 and not (
            len({core_label(n.label) for n in pool}) == 1
            and len({view.window[n.id].id for n in pool}) == 1):
        return None            # ambiguous: model
    # Same-label duplicates in one window (tab + heading row for
    # 省電力, sidebar row + subpage row for 見る) navigate to the
    # same place; press the first, like exact-verb Save dupes.
    # Shallowest first: src12 screen-blank matched the nested
    # 省電力(O) power-mode radio (btn inside btn, ambiguous in
    # live resolution) instead of the 省電力(P) page tab.
    node = min(pool, key=lambda n: view.depth.get(n.id, 99))
    if f"act {node.id}" in history \
            or f"chk {node.id} on" in history:
        return None            # already navigated; no loop
    return _hit(rule, [_press_action(view, node)], why, task, view)


# Screen-blank control label spellings (ja GNOME variants).
_SCREEN_BLANK_RE = re.compile(
    r"screen blank|画面が暗く|画面を暗く|画面オフ|"
    r"画面のブランク|スクリーンブランク", re.I)
_SCREEN_BLANK_LABELS = (
    "画面が暗くなるまでの時間", "画面が暗くなる時間",
    "画面を暗くするまでの時間", "画面オフまでの時間",
    "画面のブランク", "スクリーンブランク", "screen blank")

# (intent, target labels, nav tiers innermost-first)
_SUBPAGE_ROUTES = (
    # Bare "light" is night light, not appearance: require a
    # style/mode/appearance context or the ja labels.
    (re.compile(r"appearance|外観|ダーク|ライト|"
                r"\b(?:dark|light)\s+(?:style|mode|theme)\b", re.I),
     ("ダーク", "ライト", "dark", "light"),
     (("外観", "appearance"), ("背景", "background"))),
    (re.compile(r"screen blank|省電力|電源|画面が暗く|画面を暗く|"
                r"画面オフ|スクリーンブランク|idle|\bpower\b", re.I),
     _SCREEN_BLANK_LABELS,
     (("省電力", "省電力モード", "power saving", "energy saving"),
      ("電源", "power"))),
    (re.compile(r"text scaling|large text|大きなテキスト|"
                r"テキストを大きく|文字を大きく|"
                r"アクセシビリティ|accessibility|universal access",
                re.I),
     ("大きなテキスト", "large text"),
     (("見る", "視覚", "seeing", "vision"),
      ("アクセシビリティ", "universal access", "accessibility"))),
    (re.compile(r"night light|夜間モード", re.I),
     ("夜間モード", "night light"),
     (("ディスプレイ", "display"),)),
    (re.compile(r"clock format|24-hour|24時制|24時間|時刻.*形式|"
                r"time format", re.I),
     ("24時制", "24時間", "24-hour", "時間形式", "time format"),
     (("日付と時刻", "date & time"), ("システム", "system"))),
)


def _subpage_nav_rule(task, view, history):
    if not _settings_context(view):
        return None
    for intent, targets, tiers in _SUBPAGE_ROUTES:
        if not intent.search(task) or _negated_verb(task, intent):
            continue
        wants = {core_label(t) for t in targets}
        if any(core_label(n.label) in wants
               or any(core_label(n.label).startswith(w + " ")
                      for w in wants)
               for n in view.nodes(("btn", "lnk", "chk", "sel"))):
            continue           # target visible; not a nav problem
        # A sel carrying the target as an option also counts.
        if any(core_label(o) in {core_label(t) for t in targets}
               for n in view.nodes(("sel",)) for o in n.options):
            continue
        for labels in tiers:
            hit = _nav_hit(
                "settings-subpage", task, view, history, labels,
                f"target is on the {labels[0]} subpage; "
                "navigate there first")
            if hit is not None:
                return hit
    return None


def _pressed_in_history(node, history) -> bool:
    return (f"act {node.id}" in history
            or f"chk {node.id} on" in history)


# ------------------------------------- native API bypass (rule-only)
#
# Dynabook probes 2026-12-17: GNOME Settings AdwActionRow rows
# (夜間モード(N), 見る(S)) report n_actions=0; grab_focus raises
# atspi_error, the window never takes focus from an ssh launch,
# and Tab / Alt+mnemonic / do_action(0) / Selection / mouse
# extents (0,0) all fail -- while do_action works for genuinely
# actionable controls.  Product design: AT-SPI where it works,
# the OS native API where it cannot.  So a settings target that
# is pressable only via FOCUSABLE (n_actions=0), a subpage row
# that cannot be navigated through, or a screen-blank combo
# whose options are incomplete, emits the rule-only ``native``
# verb with an allowlisted gsettings spec instead of a doomed
# act/sel.  A real chk/sel/btn with AT-SPI actions keeps the
# GUI path exactly as before.

def _focusable_only(node: Node) -> bool:
    """Pressable only via FOCUSABLE: no AT-SPI actions at all."""
    return node.n_actions == 0 and node.focusable


def _native_hit(task, view, history, schema, key, value, why):
    """One native bypass step, history-guarded like a row press.

    The same spec already in history means the bypass already
    ran (the snapshot may not show the new state -- the mock
    never does): report done and let the agent's backend verify
    gate it, instead of re-running gsettings every step.
    """
    action = native_action(view.snapshot.rev, schema, key, value)
    if f"native {action.arg}" in history:
        return _done(task, view, "settings-native",
                     f"{action.arg} already applied via native "
                     "API bypass")
    return _hit("settings-native", [action], why, task, view)


_TOGGLE_OFF_RE = re.compile(
    r"\b(?:turn off|switch off|disable|hide|remove|stop showing"
    r"|off)\b|オフ|無効|非表示|表示しない|隠", re.I)
_TOGGLE_ON_RE = re.compile(
    r"\b(?:turn on|switch on|enable|show|display|on)\b"
    r"|オン|有効|表示", re.I)


def _generic_settings_toggle(task, view, history, pack_settings=()):
    low = task.casefold()
    # Pack settings (setup-probed) after built-ins, longest
    # intent term first so specific mappings win.
    ordered = list(DEFAULT_NATIVE_SETTINGS) + sorted(
        pack_settings,
        key=lambda st: -max(
            (len(t) for t in st.intent_terms
             if t.casefold() in low), default=0))
    for setting in ordered:
        if not any(term.casefold() in low
                   for term in setting.intent_terms):
            continue
        off = bool(_TOGGLE_OFF_RE.search(task))
        on = bool(_TOGGLE_ON_RE.search(task))
        if off == on:
            return None        # no polarity / both: model
        want = on
        value = setting.on_value if want else setting.off_value
        wants = {core_label(x) for x in setting.labels}
        cands = [n for n in view.nodes(("chk",))
                 if view.usable(n)
                 and (core_label(n.label) in wants
                      or any(core_label(n.label).startswith(w + " ")
                             for w in wants))]
        if len(cands) == 1:
            node = cands[0]
            if node.checked is want:
                return _done(task, view, "settings-target",
                             f"{node.label} already "
                             f"{'on' if want else 'off'}")
            if _focusable_only(node):
                return _native_hit(
                    task, view, history, setting.schema,
                    setting.key, value,
                    f"{node.label} is focusable with "
                    "n_actions=0; set "
                    f"{setting.key}={value} via native API")
            return _hit("settings-target",
                        [Action("chk", view.snapshot.rev,
                                target=node.id,
                                arg="on" if want else "off")],
                        f"task toggles {node.label}", task, view)
        if cands:
            return None        # ambiguous switches: model
        rows = [n for n in _core_nodes(view, setting.labels,
                                       kinds=("btn", "lnk"))
                if view.pressable(n) and not n.destructive]
        if len(rows) == 1:
            node = rows[0]
            if node.checked is want or (
                    want and _pressed_in_history(node, history)):
                return _done(task, view, "settings-target",
                             f"{node.label} already selected")
            if _focusable_only(node) or not want:
                # Dead row, or a blind toggle press for "off"
                # (row state unknown): native sets exact value.
                return _native_hit(
                    task, view, history, setting.schema,
                    setting.key, value,
                    f"{node.label} row cannot set exact state "
                    f"via AT-SPI; set {setting.key}={value} "
                    "via native API")
            return _hit("settings-target",
                        [_press_action(view, node)],
                        f"task toggles {node.label}", task, view)
        if rows:
            return None        # ambiguous rows: model
        if _settings_context(view):
            # Target absent/pruned in a Settings window: the
            # native driver is the deterministic step (the
            # model looped on sidebar grab_focus in Tier3).
            return _native_hit(
                task, view, history, setting.schema,
                setting.key, value,
                f"{setting.key} target absent in Settings "
                f"snapshot; set {setting.key}={value} "
                "via native API")
        return None
    return None


def _settings_target_rule(task, view, history, pack_settings=()):
    """Act the visible Settings target for a known intent.

    Only ja/en label pairs whose semantics are fixed (ダーク,
    デフォルト-as-light with a ダーク sibling, 夜間モード,
    大きなテキスト, screen-blank sel/popover, 24時制).
    State-visible targets (chk/sel) report done from the
    snapshot; button targets report done from history and the
    agent's backend verify still gates that done.  Targets
    AT-SPI cannot press (focusable-only rows, incomplete
    combo options) emit the native API bypass instead.
    """
    # A named commit (Save/Apply/保存/適用) makes this a compound
    # form task: the desired-state rule owns the batch, and a
    # lone settings act here would drop the commit clause.
    if _intent(task, _SAVE_RE) or re.search(
            r"\bapply\b|適用", task, re.I):
        return None
    # Appearance style button.
    m = re.search(r"\b(dark|light)\b|ダーク|ライト", task, re.I)
    if m and not re.search(r"night light|夜間モード", task, re.I) \
            and re.search(r"appearance|style|theme|mode|外観|"
                          r"スタイル|テーマ|ダーク|ライト",
                          task, re.I) \
            and not _negated_verb(task, re.compile(
                r"dark|light|ダーク|ライト", re.I)):
        dark = bool(re.search(r"dark|ダーク", m.group(0), re.I))
        labels = ("ダーク", "dark") if dark else ("ライト", "light")
        cands = [n for n in _core_nodes(view, labels)
                 if view.pressable(n) and not n.destructive]
        if not cands and not dark:
            # ja GNOME Appearance offers デフォルト / ダーク --
            # there is no ライト button (round-3 dry-run: light
            # theme was the L1 miss).  デフォルト is the light
            # style only with a ダーク sibling in the same
            # window proving this is the style picker; a lone
            # デフォルト elsewhere is not evidence.
            dark_wins = {view.window[n.id].id
                         for n in _core_nodes(
                             view, ("ダーク", "dark"))}
            cands = [n for n in _core_nodes(
                         view, ("デフォルト", "default"))
                     if view.pressable(n) and not n.destructive
                     and view.window[n.id].id in dark_wins]
            labels = ("デフォルト", "default")
        if len(cands) == 1:
            node = cands[0]
            if node.checked is True or _pressed_in_history(
                    node, history):
                return _done(task, view, "settings-target",
                             f"{node.label} already selected")
            return _hit("settings-target",
                        [_press_action(view, node)],
                        f"task asks for {labels[0]} style",
                        task, view)
        # Style as a sel: options carry both poles, so the
        # デフォルト option is unambiguous there too.  Settings
        # context + a style label are required -- a generic
        # form Theme sel belongs to the desired-state rule.
        for node in view.nodes(("sel",)):
            if not view.usable(node) \
                    or not _settings_context(view) \
                    or core_label(node.label) not in (
                        "スタイル", "style", "外観", "appearance"):
                continue
            cores = {core_label(o) for o in node.options}
            if not cores & {"ダーク", "dark"}:
                continue
            want = ({"ダーク", "dark"} if dark else
                    {"ライト", "light", "デフォルト", "default"})
            opts = [o for o in node.options
                    if core_label(o) in want]
            if len(opts) != 1:
                continue
            if node.value == opts[0]:
                return _done(task, view, "settings-target",
                             f"{opts[0]} already selected")
            return _hit("settings-target",
                        [Action("sel", view.snapshot.rev,
                                target=node.id, arg=opts[0])],
                        f"task asks for {opts[0]} style",
                        task, view)
    # Toggle targets: night light / large text.  Each carries
    # its native-API equivalent (schema, key, on, off) for the
    # focusable-only row shape AT-SPI cannot press.
    for intent, labels, off_re, native in (
            (re.compile(r"night light|夜間モード", re.I),
             ("夜間モード", "night light"),
             re.compile(r"\boff\b|オフ|無効", re.I),
             ("org.gnome.settings-daemon.plugins.color",
              "night-light-enabled", "true", "false")),
            (re.compile(r"text scaling|large text|大きなテキスト|"
                        r"テキストを大きく|文字を大きく", re.I),
             ("大きなテキスト", "large text"),
             re.compile(r"\boff\b|オフ|無効|1\.0\b", re.I),
             ("org.gnome.desktop.interface",
              "text-scaling-factor", "1.25", "1.0"))):
        if not intent.search(task):
            continue
        want = not bool(off_re.search(task))
        schema, key, on_value, off_value = native
        native_value = on_value if want else off_value
        # An explicit scaling factor outside the allowlist
        # (1.5) must not be silently rounded to 1.25 by the
        # bypass; the GUI/model path owns that request.
        native_ok = not (
            key == "text-scaling-factor" and any(
                v not in ("1.0", "1.25")
                for v in re.findall(r"\b\d+\.\d+\b", task)))
        wants = {core_label(x) for x in labels}
        # Switch/check first; its label may carry a description
        # suffix after a separator (大きなテキスト …).
        cands = [n for n in view.nodes(("chk",))
                 if view.usable(n)
                 and (core_label(n.label) in wants
                      or any(core_label(n.label).startswith(w + " ")
                             for w in wants))]
        if len(cands) == 1:
            node = cands[0]
            if node.checked is want:
                return _done(task, view, "settings-target",
                             f"{node.label} already "
                             f"{'on' if want else 'off'}")
            if _focusable_only(node) and native_ok:
                # A switch with no AT-SPI actions is the same
                # dead row as the btn form; bypass it.  A real
                # chk with actions keeps the GUI path below.
                return _native_hit(
                    task, view, history, schema, key, native_value,
                    f"{node.label} is focusable with n_actions=0 "
                    "(AT-SPI cannot press it); set "
                    f"{key}={native_value} via native API")
            return _hit("settings-target",
                        [Action("chk", view.snapshot.rev,
                                target=node.id,
                                arg="on" if want else "off")],
                        f"task toggles {node.label}", task, view)
        if cands:
            continue           # ambiguous switches: model
        # Row-button form (press toggles, no state in snapshot):
        # act once, history-guarded; backend verify gates done.
        rows = [n for n in _core_nodes(view, labels,
                                       kinds=("btn", "lnk"))
                if view.pressable(n) and not n.destructive]
        if len(rows) == 1:
            node = rows[0]
            if node.checked is want or (
                    want and _pressed_in_history(node, history)):
                return _done(task, view, "settings-target",
                             f"{node.label} already selected")
            if _focusable_only(node) and native_ok:
                # AdwActionRow 夜間モード(N)/大きなテキスト:
                # pressable only via FOCUSABLE, and every AT-SPI
                # press path probed dead.  Native sets the exact
                # desired value, so off works here too (a row
                # press could only toggle blindly).
                return _native_hit(
                    task, view, history, schema, key, native_value,
                    f"{node.label} row is focusable with "
                    "n_actions=0 (AT-SPI cannot press it); set "
                    f"{key}={native_value} via native API")
            if want:
                return _hit("settings-target",
                            [_press_action(view, node)],
                            f"task toggles {node.label}", task, view)
        if rows:
            continue           # ambiguous rows: model
        # Large text lives behind アクセシビリティ > 見る, and
        # the 見る(S) row itself is focusable-only: subpage
        # navigation through it is impossible via AT-SPI, so
        # when it is visible but 大きなテキスト is absent the
        # bypass is the only deterministic step.  An actionable
        # 見る row keeps the subpage-nav GUI path.
        if key == "text-scaling-factor" and native_ok \
                and _settings_context(view):
            seeing = [n for n in _core_nodes(
                          view, ("見る", "視覚", "seeing", "vision"))
                      if view.pressable(n) and not n.destructive]
            if seeing and all(_focusable_only(n) for n in seeing):
                return _native_hit(
                    task, view, history, schema, key, native_value,
                    "見る subpage row is focusable with "
                    "n_actions=0 and 大きなテキスト is absent; "
                    f"set {key}={native_value} via native API")
    # Screen blank duration: sel, or popover button + option
    # buttons (combo presented as btn + radio menu items).
    if _SCREEN_BLANK_RE.search(task) or "省電力" in task:
        mins = re.search(r"(\d+)\s*(?:minutes?|mins?|分)", task, re.I)
        if mins:
            want_min = int(mins.group(1))
            opt_re = re.compile(
                rf"{want_min}\s*(?:分間?|minutes?|mins?)$", re.I)
            for node in view.nodes(("sel",)):
                if not view.usable(node):
                    continue
                # src14 live shape: sel label="" and the field
                # label rides in value (="画面が暗くなるまでの
                # 時間(E)"), options absent -- matching label
                # only missed the combo entirely and the nav
                # rule looped on the 電源 sidebar row instead
                # of emitting native idle-delay.
                if not _SCREEN_BLANK_RE.search(node.label or "") \
                        and not _SCREEN_BLANK_RE.search(
                            str(node.value or "")):
                    continue
                opts = [o for o in node.options
                        if opt_re.match(core_label(o))]
                if node.value is not None and opt_re.match(
                        core_label(node.value)):
                    return _done(task, view, "settings-target",
                                 "screen blank already set")
                if _focusable_only(node) or len(opts) != 1:
                    # Combo row pressable only via FOCUSABLE
                    # (AdwComboRow probe shape), or its option
                    # list does not carry the requested duration
                    # (incomplete extraction / unlisted value):
                    # sel cannot land it, idle-delay can, exactly.
                    # A real sel with actions and the option
                    # present keeps the GUI path below.
                    return _native_hit(
                        task, view, history,
                        "org.gnome.desktop.session", "idle-delay",
                        str(want_min * 60),
                        "screen blank combo is "
                        + ("focusable with n_actions=0"
                           if _focusable_only(node) else
                           "missing the requested option")
                        + f"; set idle-delay={want_min * 60} "
                        "via native API")
                return _hit("settings-target",
                            [Action("sel", view.snapshot.rev,
                                    target=node.id, arg=opts[0])],
                            f"screen blank to {want_min} minutes",
                            task, view)
            # Option button, only with a screen-blank-labelled
            # node in the same window as context proof (a bare
            # 10分 button elsewhere is not evidence).
            labelled_wins = {
                view.window[n.id].id
                for n in view.snapshot.walk()
                if n.kind != "win"
                and _SCREEN_BLANK_RE.search(n.label or "")}
            opts = [n for n in view.nodes(("btn", "lnk", "chk"))
                    if view.pressable(n) and not n.destructive
                    and opt_re.match(core_label(n.label))
                    and view.window[n.id].id in labelled_wins]
            if len(opts) == 1:
                node = opts[0]
                if node.checked is True or _pressed_in_history(
                        node, history):
                    return _done(task, view, "settings-target",
                                 "screen blank already set")
                return _hit("settings-target",
                            [_press_action(view, node)],
                            f"screen blank to {want_min} minutes",
                            task, view)
            if opts:
                return None    # ambiguous options: model
            # Popover still closed: press the labelled button
            # once so the duration options appear.
            openers = [n for n in view.nodes(("btn", "lnk", "chk"))
                       if view.pressable(n) and not n.destructive
                       and _SCREEN_BLANK_RE.search(n.label or "")]
            if len(openers) == 1 and not _pressed_in_history(
                    openers[0], history):
                return _hit("settings-target",
                            [_press_action(view, openers[0])],
                            "open the screen blank duration "
                            "popover", task, view)
            # Nav blocked (src13: subpage nav landed on 電源,
            # grab_focus refused, combo never surfaced): the
            # target is absent after a nav/opener attempt, or
            # the only nav rows are focusable-only.  idle-delay
            # is allowlisted and exact, so emit native instead
            # of leaving the model to loop on win focus.  No
            # attempt yet + actionable nav keeps the GUI path
            # (subpage-nav rule runs after this one).
            nav_labels = ("省電力", "省電力モード", "電源",
                          "power saving", "power")
            nav_nodes = _core_nodes(view, nav_labels)
            on_power_page = any(
                core_label(w.label) in ("電源", "power", "省電力")
                for w in view.snapshot.windows)
            unpressed_nav = [n for n in nav_nodes
                             if view.pressable(n)
                             and not _pressed_in_history(n, history)]
            attempted = bool(openers and _pressed_in_history(
                openers[0], history)) or (
                on_power_page and not unpressed_nav and any(
                    h.startswith(("act ", "chk "))
                    for h in history))
            focusable_only_nav = bool(nav_nodes) and all(
                _focusable_only(n) for n in nav_nodes
                if view.pressable(n)) and any(
                view.pressable(n) for n in nav_nodes)
            if _settings_context(view) and (
                    attempted or focusable_only_nav):
                return _native_hit(
                    task, view, history,
                    "org.gnome.desktop.session", "idle-delay",
                    str(want_min * 60),
                    "screen blank target unreachable after "
                    "subpage navigation (nav blocked); set "
                    f"idle-delay={want_min * 60} via native API")
    # Generic boolean Settings toggles from the setup-pack
    # native-settings registry (probe-generated data, bounded
    # by NATIVE_ALLOWLIST).  Post-holdout generalisation:
    # Tier3 battery/weekday/natural-scroll each died because
    # only Tier1's exact keys had rules.  GUI first when a real
    # switch is visible; native when the row is focusable-only
    # or the target is absent/pruned in a Settings window
    # (grab_focus refusal / L2 pruning were the live shapes).
    hit = _generic_settings_toggle(task, view, history, pack_settings)
    if hit is not None:
        return hit
    # Clock format: option button or sel.
    if re.search(r"clock format|24-hour|24時制|24時間|time format",
                 task, re.I):
        cands = [n for n in _core_nodes(
                     view, ("24時制", "24時間", "24-hour"))
                 if view.pressable(n) and not n.destructive]
        if len(cands) == 1:
            node = cands[0]
            if node.checked is True or _pressed_in_history(
                    node, history):
                return _done(task, view, "settings-target",
                             "24-hour format already selected")
            return _hit("settings-target",
                        [_press_action(view, node)],
                        "task asks for 24-hour clock", task, view)
        for node in view.nodes(("sel",)):
            if not view.usable(node) or not re.search(
                    r"時間形式|時刻.*形式|time format|clock format",
                    node.label, re.I):
                continue
            opts = [o for o in node.options
                    if core_label(o) in ("24時制", "24時間",
                                         "24-hour", "24h")]
            if len(opts) == 1:
                if node.value == opts[0]:
                    return _done(task, view, "settings-target",
                                 "24-hour format already set")
                return _hit("settings-target",
                            [Action("sel", view.snapshot.rev,
                                    target=node.id, arg=opts[0])],
                            "clock format to 24-hour", task, view)
    return None


_NEW_FOLDER_LABELS = ("新しいフォルダー", "新規フォルダー",
                      "フォルダーを作成", "フォルダーの作成",
                      "new folder", "create folder")
_FOLDER_NAME_RE = re.compile(
    r"named\s+['\"]([^'\"]+)['\"]|名前は?\s*['\"「]([^'\"」]+)['\"」]"
    r"|['\"]([^'\"]+)['\"]\s*(?:という|の)?\s*フォルダー", re.I)


def _folder_name(task: str) -> Optional[str]:
    m = _FOLDER_NAME_RE.search(task)
    if m:
        return next(g for g in m.groups() if g)
    m = re.search(r"named\s+([\w.\-]+)", task, re.I)
    return m.group(1) if m else None


def _files_new_folder_rule(task, view, history):
    """Files new-folder: menu -> 新しいフォルダー -> name -> 作成.

    Each step is history/state-guarded so the rule walks the
    sequence across snapshots without re-firing: menu toggle
    (twice at most -- a menu the model closed again without
    the item appearing may be reopened once), menu item
    (once), then the name dialog as one set+create batch
    (key Enter when no create button exists; the agent
    grammar gate declines that hit live if key is unwired,
    and the model owns the dialog instead).
    """
    if not _intent(task, _NEW_FOLDER_RE):
        return None
    name = _folder_name(task)
    # Name dialog visible: txt labelled フォルダー名/名前 or
    # prefilled with the default folder name, plus 作成/Create.
    dialog_txt = None
    for node in view.nodes(("txt",)):
        if not view.usable(node):
            continue
        if core_label(node.label) in (
                "フォルダー名", "名前", "folder name", "name") \
                or core_label(node.value or "") in (
                    "新しいフォルダー", "新規フォルダー",
                    "無題のフォルダー", "untitled folder",
                    "new folder"):
            dialog_txt = node
            break
    if dialog_txt is not None and name:
        creates = [n for n in _core_nodes(
                       view, ("作成", "create", "ok"))
                   if view.pressable(n) and not n.destructive]
        actions = []
        if (dialog_txt.value or "") != name:
            actions.append(Action("set", view.snapshot.rev,
                                  target=dialog_txt.id, arg=name))
        if len(creates) == 1:
            actions.append(_press_action(view, creates[0]))
        elif not creates:
            actions.append(Action("key", view.snapshot.rev,
                                  arg="Enter"))
        else:
            return None        # ambiguous create buttons: model
        return _hit("files-new-folder", actions,
                    f"name the new folder {name!r} and create it",
                    task, view, trusted_strong=True)
    # Menu item visible: press it once.
    targets = _menu_targets(view, _NEW_FOLDER_LABELS)
    exact = [n for n in targets
             if core_label(n.label) in
             {core_label(x) for x in _NEW_FOLDER_LABELS}]
    if exact:
        node = exact[0]
        if _pressed_in_history(node, history):
            return None        # dialog did not appear; model
        return _hit("files-new-folder",
                    [_press_action(view, node)],
                    "new-folder menu item is visible; press it",
                    task, view)
    # Folder already there after a create press: done (backend
    # verify in the agent still gates this).  Files rows read
    # "reports. フォルダー", so the type suffix is allowed.
    if name and any(core_label(n.label) in (
                        core_label(name),
                        core_label(name) + " フォルダー",
                        core_label(name) + " folder")
                    for n in view.nodes(("btn", "lnk"))) \
            and any(h.startswith(("act ", "key Enter"))
                    for h in history):
        return _done(task, view, "files-new-folder",
                     f"folder {name!r} is present")
    # Menu-hidden: open the Files menu (bounded reopen: if the
    # menu was opened and closed again with no item pressed,
    # one more open is still deterministic; a third is a loop).
    return _open_menu_hit(
        "files-new-folder-menu", task, view, history, None,
        "task needs 新しいフォルダー but it is not visible; "
        "open the Files menu", max_opens=2)


# ------------------------------------------- Files rename / trash
#
# src12: rename/trash had no deterministic rule and the model
# closed the Files window instead.  Probe-first design: a rule
# fires only when the task explicitly names the file AND that
# file's node is visible in a Files-context window (Nautilus
# row shape "draft.txt. ファイル", or sidebar/menu markers) --
# an editor tab with the same label is not proof, and F2/Delete
# must never be sent into an editor buffer.  Sequence, each
# step history-guarded so it fires at most once:
#   rename: dialog (set name + 名前を変更/OK/Enter) > visible
#     名前を変更 menu item (file selected) > F2 (file selected)
#     > act file node once to select it > done when the new
#     name is present and the old is gone.
#   trash: confirm dialog > visible ゴミ箱へ移動 menu item
#     (file selected) > Delete (file selected) > act file node
#     once to select > done when the file is gone.
# Trash is destructive: the task must name both the file and
# the trash/delete verb, negation declines, and a destructive
# menu/confirm button is pressed only under that explicit
# naming (trusted_destructive; the agent/compositor gate still
# requires allow_destructive downstream -- run_tier1 enables it
# only for the explicit trash task).  Selection is read from
# the node focused flag (selected row reads as focus); the
# act-to-select step is the dynabook probe point -- if act
# opens the file instead of selecting it, the next snapshot
# has no Files context and the rule declines rather than
# sending F2/Delete into the opened app.

_FILE_TOKEN = r"(?:'([^']+)'|\"([^\"]+)\"|「([^」]+)」|([\w.\-]+))"
_RENAME_RES = (
    re.compile(r"\brename\s+" + _FILE_TOKEN
               + r"\s+(?:to|as)\s+" + _FILE_TOKEN, re.I),
    re.compile(_FILE_TOKEN + r"\s*を\s*" + _FILE_TOKEN
               + r"\s*(?:に|へ)\s*(?:名前を変更|リネーム|変更)"),
    re.compile(_FILE_TOKEN + r"\s*の名前を\s*" + _FILE_TOKEN
               + r"\s*(?:に|へ)\s*(?:変更|する)"),
)
_TRASH_RES = (
    re.compile(r"\b(?:move|send|put)\s+" + _FILE_TOKEN
               + r"\s+(?:in)?to\s+(?:the\s+)?trash\b", re.I),
    re.compile(r"\b(?:trash|delete|remove)\s+" + _FILE_TOKEN, re.I),
    re.compile(_FILE_TOKEN
               + r"\s*を\s*(?:ゴミ箱(?:へ|に)?(?:移動|入れる|捨てる)"
                 r"|削除(?:する|して)?)"),
)
_FILE_NEGATION = re.compile(
    r"\b(?:do not|don't|dont|never)\b[^.]*"
    r"\b(?:rename|trash|delete|remove|move)\b"
    r"|(?:名前を変更|リネーム|ゴミ箱|削除)(?:しない|するな)"
    r"|ゴミ箱に(?:入れない|移動しない)", re.I)
_FILES_MARKERS = {
    "現在のフォルダーメニュー", "current folder menu",
    "表示オプション", "view options", "ゴミ箱", "trash",
    "ホーム", "home", "最近", "recent", "お気に入り", "starred",
    "ファイル", "files"}
_RENAME_MENU_LABELS = ("名前を変更", "rename")
_TRASH_MENU_LABELS = ("ゴミ箱へ移動", "ゴミ箱に移動",
                      "move to trash", "削除", "delete")


def _token_groups(match, start=1):
    for i, group in enumerate(match.groups()[start - 1:start + 3]):
        if group:
            name = group.strip()
            if i == 3:
                # Bare token: a sentence-final period is not
                # part of the file name ("...to final.txt.").
                name = name.rstrip(".")
            return name or None
    return None


def _rename_names(task: str):
    """(old, new) file names a rename task explicitly states."""
    for pattern in _RENAME_RES:
        m = pattern.search(task)
        if m:
            old = _token_groups(m, 1)
            new = _token_groups(m, 5)
            if old and new and old != new \
                    and "/" not in old and "/" not in new:
                return old, new
    return None


def _trash_name(task: str):
    """File name a trash/delete task explicitly states."""
    for pattern in _TRASH_RES:
        m = pattern.search(task)
        if m:
            name = _token_groups(m, 1)
            if name and "/" not in name:
                return name
    return None


def _file_node(view: _View, name: str):
    """Unique visible file row for ``name`` in Files context.

    Nautilus rows read "draft.txt. ファイル" / "reports.
    フォルダー"; the type suffix is itself Files proof.  A bare
    label needs sidebar/menu markers in the same window, so an
    editor tab or a settings row with the same text never
    qualifies.  Duplicates resolve to the focused window only;
    a remaining tie declines.
    """
    hits = []
    for node in view.nodes(("btn", "lnk")):
        if not view.pressable(node) or node.destructive:
            continue
        core = core_label(node.label)
        suffixed = core in (core_label(name) + " ファイル",
                            core_label(name) + " フォルダー",
                            core_label(name) + " file",
                            core_label(name) + " folder")
        if core != core_label(name) and not suffixed:
            continue
        win = view.window[node.id]
        if not suffixed:
            labels = {core_label(n.label) for n in win.walk()}
            if not (labels & _FILES_MARKERS) \
                    and core_label(win.label) not in _FILES_MARKERS:
                continue
        hits.append(node)
    if len(hits) > 1:
        focused = [n for n in hits
                   if view.window[n.id].focused]
        hits = focused if len(focused) == 1 else hits
    return hits[0] if len(hits) == 1 else None


def _selected(view: _View, node: Node, history) -> bool:
    return bool(node.focused
                or f"act {node.id}" in history)


def _files_rename_rule(task, view, history):
    if _FILE_NEGATION.search(task) or _trash_name(task):
        return None            # negated, or compound: model
    names = _rename_names(task)
    if not names:
        return None
    old, new = names
    rev = view.snapshot.rev
    # Rename dialog: name field holding the old name/stem (or
    # labelled as a name field) plus a confirm affordance.
    stem = old.rsplit(".", 1)[0] if "." in old else old
    for node in view.nodes(("txt",)):
        if not view.usable(node):
            continue
        value = (node.value or "").strip()
        if value not in (old, stem, new) and core_label(
                node.label) not in ("名前", "ファイル名",
                                    "フォルダー名", "name",
                                    "file name", "folder name"):
            continue
        win = view.window[node.id]
        confirms = [n for n in win.walk()
                    if n.kind in ("btn", "lnk", "chk")
                    and view.pressable(n) and not n.destructive
                    and core_label(n.label) in (
                        "名前を変更", "rename", "変更", "ok",
                        "適用", "apply")]
        dialog_proof = value in (old, stem, new) or bool(
            confirms) or re.search(
                r"名前を変更|rename", win.label, re.I)
        if not dialog_proof or len(confirms) > 1:
            continue
        if confirms and _pressed_in_history(confirms[0], history):
            # Confirm pressed, dialog still up with the new
            # name typed: Enter is the completion step.
            if value == new and "key Enter" not in history:
                return _hit("files-rename",
                            [Action("key", rev, arg="Enter")],
                            "rename confirm pressed, dialog "
                            "still open; Enter completes it",
                            task, view, trusted_strong=True)
            return None        # confirm already tried; model
        actions = []
        if value != new:
            actions.append(Action("set", rev, target=node.id,
                                  arg=new))
        if confirms:
            actions.append(_press_action(view, confirms[0]))
        elif "key Enter" not in history:
            actions.append(Action("key", rev, arg="Enter"))
        else:
            return None
        return _hit("files-rename", actions,
                    f"rename dialog: set name to {new!r}",
                    task, view, trusted_strong=True)
    node = _file_node(view, old)
    if node is None:
        # Done only with proof a rename step ran and the new
        # name is now the visible file row.
        if _file_node(view, new) is not None and any(
                h == "key F2" or h.startswith(("act ", "set "))
                for h in history):
            return _done(task, view, "files-rename",
                         f"{new!r} present, {old!r} gone")
        return None
    win_id = view.window[node.id].id
    menu = [n for n in _menu_targets(view, _RENAME_MENU_LABELS,
                                     win_id)
            if core_label(n.label) in
            {core_label(x) for x in _RENAME_MENU_LABELS}]
    if menu and _selected(view, node, history):
        if _pressed_in_history(menu[0], history):
            return None
        return _hit("files-rename",
                    [_press_action(view, menu[0])],
                    f"rename menu item visible for {old!r}",
                    task, view)
    # Completion: selection does not reliably read as focused
    # in the snapshot (src13 rename burned max_steps after the
    # select act).  The file row still being present after our
    # select/menu act proves act selected rather than opened
    # it, so F2 is the deterministic next step either way.
    if node.focused or f"act {node.id}" in history or (
            menu and _pressed_in_history(menu[0], history)):
        if "key F2" in history:
            # src15: selection landed (SELECTED + status label)
            # but F2 produced no dialog -- the Files frame is
            # not ACTIVE from an ssh launch, so keys never
            # arrive.  Native file API, root-confined, explicit
            # names only; backend verify still gates done.
            action = native_file_action(rev, "rename", old, new)
            if f"native {action.arg}" in history:
                return _done(task, view, "files-rename",
                             "native rename already applied")
            return _hit("files-rename", [action],
                        "F2 produced no rename dialog (window "
                        "not active); native rename "
                        f"{old!r} -> {new!r}", task, view)
        return _hit("files-rename",
                    [Action("key", rev, arg="F2")],
                    f"{old!r} selected; F2 opens rename",
                    task, view)
    return _hit("files-rename",
                [Action("act", rev, target=node.id)],
                f"select {old!r} before rename", task, view)


_COPY_RES = (
    re.compile(r"\bmake a copy of\s+" + _FILE_TOKEN
               + r"\s+(?:named|called|as)\s+" + _FILE_TOKEN, re.I),
    re.compile(r"\b(?:copy|duplicate)\s+" + _FILE_TOKEN
               + r"\s+(?:to|as|named|called)\s+" + _FILE_TOKEN,
               re.I),
    re.compile(_FILE_TOKEN + r"\s*を\s*" + _FILE_TOKEN
               + r"\s*(?:という名前で)?\s*(?:コピー|複製)"),
)


def _copy_names(task: str):
    for pattern in _COPY_RES:
        m = pattern.search(task)
        if m:
            old = _token_groups(m, 1)
            new = _token_groups(m, 5)
            if old and new and old != new \
                    and "/" not in old and "/" not in new:
                return old, new
    return None


def _files_copy_rule(task, view, history):
    """Duplicate a named file to a named destination.

    Same probe-first shape as rename: explicit names + visible
    Files row, select once, try the GUI copy chord, then the
    root-confined native copy (exact destination name, which
    GUI paste cannot guarantee -- it invents "(copy)" names --
    and keys may not arrive in a non-ACTIVE frame anyway).
    """
    if _FILE_NEGATION.search(task):
        return None
    names = _copy_names(task)
    if not names:
        return None
    old, new = names
    rev = view.snapshot.rev
    if _file_node(view, new) is not None and any(
            h.startswith(("act ", "key ", "native "))
            for h in history):
        return _done(task, view, "files-copy",
                     f"{new!r} present beside {old!r}")
    node = _file_node(view, old)
    if node is None:
        return None
    if node.focused or f"act {node.id}" in history:
        if "key ctrl+c" not in history:
            return _hit("files-copy",
                        [Action("key", rev, arg="ctrl+c")],
                        f"{old!r} selected; copy chord first",
                        task, view)
        action = native_file_action(rev, "copy", old, new)
        if f"native {action.arg}" in history:
            return _done(task, view, "files-copy",
                         "native copy already applied")
        return _hit("files-copy", [action],
                    "named destination needs exact copy; "
                    f"native copy {old!r} -> {new!r}",
                    task, view)
    return _hit("files-copy",
                [Action("act", rev, target=node.id)],
                f"select {old!r} before copy", task, view)


def _files_trash_rule(task, view, history):
    # Destructive: explicit file + trash/delete verb only.
    if _FILE_NEGATION.search(task) or _rename_names(task):
        return None
    name = _trash_name(task)
    if not name:
        return None
    rev = view.snapshot.rev
    node = _file_node(view, name)
    # Confirm dialog (button + キャンセル sibling) after a
    # Delete/menu step: press the explicitly-named trash verb.
    for win in view.snapshot.windows:
        buttons = [n for n in win.walk()
                   if n.kind in ("btn", "lnk", "chk")
                   and view.pressable(n)]
        trash_btns = [n for n in buttons
                      if core_label(n.label) in
                      {core_label(x) for x in _TRASH_MENU_LABELS}]
        cancels = [n for n in buttons
                   if core_label(n.label) in
                   ("キャンセル", "cancel")]
        if len(trash_btns) == 1 and cancels and any(
                h == "key Delete" or h.startswith("act ")
                for h in history) \
                and not _pressed_in_history(trash_btns[0],
                                            history):
            return _hit(
                "files-trash",
                [_press_action(view, trash_btns[0])],
                f"confirm moving {name!r} to the trash",
                task, view, trusted_destructive=True)
    if node is None:
        # Done needs a trash step in history and a Files window
        # still on screen: a bare select-act that opened the
        # file in an editor also makes the row absent, and
        # that is not a trash.
        files_context = any(
            {core_label(n.label) for n in win.walk()}
            & _FILES_MARKERS
            or core_label(win.label) in _FILES_MARKERS
            for win in view.snapshot.windows)
        if files_context and any(
                h == "key Delete" or h.startswith("act ")
                for h in history):
            return _done(task, view, "files-trash",
                         f"{name!r} no longer present")
        return None
    win_id = view.window[node.id].id
    menu = [n for n in _menu_targets(
                view, _TRASH_MENU_LABELS, win_id)
            if core_label(n.label) in
            {core_label(x) for x in _TRASH_MENU_LABELS}]
    # _menu_targets excludes destructive nodes; a trash menu
    # item is destructive-flagged, so look again without that
    # filter -- explicit naming above is the authorisation.
    if not menu:
        menu = [n for n in view.nodes(("btn", "lnk", "chk"))
                if view.pressable(n)
                and view.window[n.id].id == win_id
                and core_label(n.label) in
                {core_label(x) for x in _TRASH_MENU_LABELS}]
    if menu and _selected(view, node, history):
        if _pressed_in_history(menu[0], history):
            return None
        return _hit("files-trash",
                    [_press_action(view, menu[0])],
                    f"trash menu item visible for {name!r}",
                    task, view, trusted_destructive=True)
    # Completion, as rename: row still present after our
    # select act (src13 trash died on grab_focus of a sidebar
    # ゴミ箱 row instead) means selection landed; Delete is
    # next.  A menu press that produced no confirm also
    # falls through to Delete once.
    if node.focused or f"act {node.id}" in history or (
            menu and _pressed_in_history(menu[0], history)):
        if "key Delete" in history:
            # As rename: Delete never arrived (frame not
            # ACTIVE).  Native gio trash, root-confined,
            # explicit naming is the authorisation.
            action = native_file_action(rev, "trash", name)
            if f"native {action.arg}" in history:
                return _done(task, view, "files-trash",
                             "native trash already applied")
            return _hit("files-trash", [action],
                        "Delete produced no trash (window not "
                        f"active); native trash {name!r}",
                        task, view, trusted_destructive=True)
        return _hit("files-trash",
                    [Action("key", rev, arg="Delete")],
                    f"{name!r} selected; Delete moves to trash",
                    task, view)
    return _hit("files-trash",
                [Action("act", rev, target=node.id)],
                f"select {name!r} before trash", task, view)


# ------------------------------------------------------ calculator
#
# Calc digit entry is a multi-barrier sequence (one act per decode
# for the model; the round-3 E2E pressed = three times and looped).
# The task literal is the whole expression, so the rule layer can
# walk the button sequence deterministically, one act per step,
# using history as the program counter.  The live adapter also
# accepts a set-expression on the display (aios/live.py) for
# callers that prefer one step; this rule needs no DSL change and
# works against the mock too.

_CALC_BUTTONS = {
    "+": ("+", "＋", "足し算", "加算", "plus"),
    "-": ("-", "−", "－", "引き算", "減算", "minus"),
    "*": ("*", "×", "✕", "掛け算", "乗算", "multiply", "times"),
    "/": ("/", "÷", "割り算", "除算", "割る", "divide"),
    "=": ("=", "＝", "等しい", "equals"),
    ".": (".", "．", "小数点", "point"),
    "C": ("c", "クリア", "clear", "全消去"),
}
_CALC_RE = re.compile(
    r"(?:calculate|compute|計算|求め)[^0-9]*"
    r"([0-9][0-9\s.+\-*/÷×()=]*)", re.I)
_CALC_WORDS = re.compile(
    r"([0-9]+(?:\.[0-9]+)?)\s+"
    r"(plus|minus|times|multiplied by|divided by)\s+"
    r"([0-9]+(?:\.[0-9]+)?)", re.I)
_WORD_OP = {"plus": "+", "minus": "-", "times": "*",
            "multiplied by": "*", "divided by": "/"}


def calc_expression(task: str) -> Optional[str]:
    """Arithmetic literal named by a calculate task, or None."""
    m = _CALC_WORDS.search(task)
    if m and re.search(r"calculate|compute|計算|求め", task, re.I):
        return f"{m.group(1)}{_WORD_OP[m.group(2).casefold()]}{m.group(3)}"
    m = _CALC_RE.search(task)
    if not m:
        return None
    expr = re.sub(r"\s+", "", m.group(1)).rstrip(".")
    expr = expr.replace("÷", "/").replace("×", "*")
    if not re.fullmatch(r"[0-9.]+(?:[+\-*/][0-9.]+)+=?", expr):
        return None
    return expr.rstrip("=")


def _calc_button(view: _View, token: str, window_id):
    # exact_label_key, not normalize_label: the latter strips
    # / - . ( ) to "", so ÷/−/. matched the parenthesis buttons
    # too, looked ambiguous, and the rule never fired live.
    labels = {exact_label_key(x)
              for x in _CALC_BUTTONS.get(token, (token,))}
    hits = []
    for node in view.nodes(("btn", "lnk")):
        if not view.pressable(node) or node.destructive:
            continue
        if window_id and view.window[node.id].id != window_id:
            continue
        if exact_label_key(node.label) in labels:
            hits.append(node)
    return hits[0] if len(hits) == 1 else None


def _calc_rule(task, view, history):
    expr = calc_expression(task)
    if expr is None:
        return None
    # Calculator window: named as such, or the only window carrying
    # both digit buttons and an equals button.
    windows = []
    for win in view.snapshot.windows:
        labels = {exact_label_key(n.label) for n in win.walk()
                  if n.kind in ("btn", "lnk")}
        if {"0", "1", "9"} <= labels and labels & {
                exact_label_key(x) for x in _CALC_BUTTONS["="]}:
            windows.append(win)
    if not windows:
        return None
    # Duplicate calculator windows (kept=74 live: two instances
    # matched the app/title filter) must not disable the rule:
    # prefer the focused window, else the most recent (last in
    # snapshot order, matching convert()'s duplicate policy).
    focused = [w for w in windows if w.focused]
    win = focused[-1] if focused else windows[-1]
    tokens = list(expr) + ["="]
    # Replace-semantics: a stale display gets cleared first, but
    # only before the sequence starts (history is the counter).
    display = [n for n in win.walk() if n.kind == "txt"]
    stale = any((n.value or "").strip() not in ("", "0", "0.")
                for n in display)
    sequence = []
    clear = _calc_button(view, "C", win.id)
    acts_so_far = [h for h in history if h.startswith("act ")]
    if clear is not None and (stale and not history
                              or acts_so_far[:1]
                              == [f"act {clear.id}"]):
        # Clear stays in the expected sequence once pressed:
        # after it lands the display reads 0 (not stale), and
        # dropping it would make history look off-sequence.
        sequence.append(clear)
    for token in tokens:
        button = _calc_button(view, token, win.id)
        if button is None:
            return None
        sequence.append(button)
    expected = [f"act {b.id}" for b in sequence]
    acts = [h for h in history if h.startswith("act ")]
    if acts != expected[:len(acts)]:
        return None            # someone pressed off-sequence
    if len(acts) == len(expected):
        # Done only when the display actually shows the result.
        # Tier3 calc: sequence complete, rule claimed done, but
        # backend verify (display) had not confirmed yet -- the
        # agent declined the unverified done and the model
        # looped on stale-rev done/win-focus.  Wait once for
        # the async display, then decline rather than claim.
        try:
            result = float(eval(  # expr is [0-9.+\-*/] only
                expr, {"__builtins__": {}}, {}))
        except Exception:
            result = None
        shown = []
        for node in display:
            text = (node.value or "").strip().replace(",", "")
            try:
                shown.append(float(text))
            except ValueError:
                continue
        if result is None or any(
                abs(v - result) < 1e-9 for v in shown):
            return _done(task, view, "calc-expression",
                         f"entered {expr}= on the calculator")
        if not any(h.startswith("wait ") for h in history):
            return _hit("calc-expression",
                        [Action("wait", view.snapshot.rev,
                                amount=500)],
                        "calculator sequence entered; wait for "
                        "the display to show the result",
                        task, view)
        return None            # display never confirmed: model
    button = sequence[len(acts)]
    return _hit("calc-expression",
                [Action("act", view.snapshot.rev, target=button.id)],
                f"calculator sequence {expr}=, "
                f"step {len(acts) + 1}/{len(expected)}",
                task, view)


# ------------------------------------------------- desired-state literals

_COMMIT_VERBS = {
    "save": ("save", "保存"), "apply": ("apply", "適用"),
    "submit": ("submit", "送信"), "保存": ("save", "保存"),
    "適用": ("apply", "適用"), "送信": ("submit", "送信"),
}
_FILLER = re.compile(
    r"^(finish|done|complete|finish without acting|if already so|"
    r"already so|change nothing|for now|exactly once|"
    r"then finish|please|完了|終わり)$", re.I)


def _clauses(task: str) -> list[str]:
    text = task.strip()
    # Japanese desired+commit glued together: 〜にして保存して
    text = re.sub(r"(にして)(保存して|保存する|適用して)",
                  r"\1、\2", text)
    # Sentence periods only: "zitta@work.example" is one value.
    parts = re.split(r"(?:\.\s+|\.$|;|。|；|\n)+|,\s*|、|"
                     r"\s+then\s+|\s+and\s+|\s+but\s+", text)
    out = []
    for p in parts:
        p = re.sub(r"^(then|and|but|please)\s+", "", p.strip(),
                   flags=re.I).strip(" .")
        if p:
            out.append(p)
    return out


@dataclass
class _Desired:
    node: Node
    value: object          # bool for chk, str for sel/txt
    clause: str


def _desired_value(node: Node, clause: str):
    """Literal desired value for node in clause, or None."""
    low = _norm(clause)
    if node.kind == "chk":
        if re.search(r"\b(off|disable|disabled)\b|オフ|無効", low):
            return False
        if re.search(r"\b(on|enable|enabled)\b|オン|有効", low):
            return True
        return None
    if node.kind == "sel":
        hits = [o for o in node.options if _label_in(o, clause)]
        return hits[0] if len(hits) == 1 else None
    if node.kind == "txt":
        m = re.search(r'"([^"]*)"', clause)
        if m:
            return m.group(1)
        if re.search(r"\b(stay|remain|keep)\b.*\bempty\b|空のまま",
                     low):
            return ""
        m = re.search(re.escape(_norm(node.label)) +
                      r"\s*(?:を|は)\s*([^\s]+?)\s*(?:に|へ|$)", low)
        if m:
            return m.group(1)
        m = re.search(r"\b(?:to|is|=)\s+([^\s,;]+)\s*$", clause)
        if m:
            value = m.group(1).strip("\"'.")
            if value.casefold() in ("save", "apply", "the", "a",
                                    "dark", "light") and \
                    value.casefold() not in low.split(" to ")[-1:]:
                return None
            return value
    return None


def _clause_desired(clause: str, view: _View):
    """(_Desired|None, status) status: ok|none|invalid|ambiguous."""
    candidates = []
    for node in view.nodes(("txt", "sel", "chk")):
        # Full label, or its distinctive last word ("name" for
        # "Display name"); shared aliases ("email") stay ambiguous
        # because both fields score equally below.
        aliases = [(node.label, 100 + len(node.label))]
        words = _norm(node.label).split()
        if len(words) > 1 and len(words[-1]) >= 3:
            aliases.append((words[-1], len(words[-1])))
        score = max((sc for alias, sc in aliases
                     if _label_in(alias, clause)), default=None)
        if score is None:
            continue
        value = _desired_value(node, clause)
        if value is None:
            # Label named but no literal value: invalid only if the
            # clause is clearly an instruction about this field.
            if re.search(r"\b(set|change|turn|switch|make sure|"
                         r"ensure)\b|を|は", clause, re.I):
                candidates.append((score, node, None))
            continue
        candidates.append((score, node, value))
    if not candidates:
        return None, "none"
    best_len = max(c[0] for c in candidates)
    best = [c for c in candidates if c[0] == best_len]
    # Prefer usable duplicates (enabled Wi-Fi over managed-disabled).
    usable = [c for c in best if view.usable(c[1]) and c[2] is not None]
    if len(usable) == 1:
        _, node, value = usable[0]
        return _Desired(node, value, clause), "ok"
    if len(usable) > 1:
        return None, "ambiguous"
    return None, "invalid"   # disabled/readonly/secret/no value


def _desired_rule(task, view, history):
    clauses = _clauses(task)
    if not clauses:
        return None
    desired: list[_Desired] = []
    negated_labels: list[str] = []
    commit_verb: Optional[str] = None
    button_clause = None     # (node, clause, is_first)
    for idx, clause in enumerate(clauses):
        low = _norm(clause)
        if _FILLER.match(low):
            continue
        # Commit clause: bare verb (+ exactly once / changes / it).
        m = re.fullmatch(
            r"(save|apply|submit|保存して|保存する|保存|適用して|"
            r"適用|送信して|送信)"
            r"(\s+(exactly once|the changes|changes|it|now))?",
            low)
        if m:
            verb = m.group(1).rstrip("してする") or m.group(1)
            verb = {"保存": "保存", "適用": "適用",
                    "送信": "送信"}.get(verb, verb)
            if commit_verb and commit_verb != verb:
                return None
            commit_verb = verb
            continue
        # Negation / leave-alone clause.
        if _NEGATION.search(clause) or re.match(
                r"(leave|do not|don't|never)\b", low):
            negated_labels.append(clause)
            continue
        # Context clause: "in Settings".
        if re.fullmatch(r"in\s+.+", low) and any(
                _label_in(w.label, clause)
                for w in view.snapshot.windows):
            continue
        # Navigation / button clause.
        bm = re.match(r"(open|go to|show|select|press|click)\s+"
                      r"(?:the\s+)?(.+)$", low)
        if bm:
            named = [n for n in view.nodes(("btn", "lnk"))
                     if view.pressable(n)
                     and _norm(n.label) == bm.group(2).strip()]
            if len(named) != 1:
                # Navigation target gone + an act already in
                # history: we already navigated (tab switched);
                # judge the remaining clauses on their own.
                if not named and any(h.startswith("act ")
                                     for h in history):
                    continue
                return None
            node = named[0]
            if f"act {node.id}" in history:
                continue     # already navigated; judge the rest
            if node.destructive or (
                    classify_label(node.label) == "strong"
                    and bm.group(1) not in ("press", "click")):
                return None  # navigation never commits/destroys
            if button_clause is not None:
                return None
            button_clause = (node, clause, idx == 0)
            continue
        if re.match(r"(check|see|report|tell|is|does|do|what)\b",
                    low) or clause.rstrip().endswith("?"):
            return None
        if re.search(r"\bis\b", low) and not re.search(
                r"make sure|ensure|should|must|stay|remain", task,
                re.I):
            return None
        d, status = _clause_desired(clause, view)
        if status != "ok":
            # First-clause navigation may still be the obvious next
            # step even if later clauses are not yet satisfiable
            # (panel/tab not open yet).
            if button_clause and button_clause[2]:
                node = button_clause[0]
                return _hit("navigate",
                            [Action("act", view.snapshot.rev,
                                    target=node.id)],
                            f"task starts with open/go to "
                            f"{node.label}", task, view)
            return None
        desired.append(d)

    if button_clause:
        node, _clause, is_first = button_clause
        if not desired and commit_verb is None:
            return _hit("single-button",
                        [Action("act", view.snapshot.rev,
                                target=node.id)],
                        f"single obvious button {node.label} "
                        "named in task", task, view)
        if is_first:
            return _hit("navigate",
                        [Action("act", view.snapshot.rev,
                                target=node.id)],
                        f"task starts with open/go to {node.label}",
                        task, view)
        return None

    if not desired and commit_verb is None:
        return None
    # Conflicting / negated desired targets.
    by_id: dict[str, _Desired] = {}
    for d in desired:
        if any(_label_in(d.node.label, neg)
               for neg in negated_labels):
            return None
        prev = by_id.get(d.node.id)
        if prev and prev.value != d.value:
            return None
        by_id[d.node.id] = d
    desired = list(by_id.values())

    commit_node = None
    if commit_verb is not None:
        labels = _COMMIT_VERBS[commit_verb]
        exact = [n for n in view.nodes(("btn",))
                 if view.pressable(n) and not n.destructive
                 and core_label(n.label) in labels]
        if len(exact) != 1:
            return None      # lookalikes only / ambiguous: model
        commit_node = exact[0]

    mismatched = []
    for d in desired:
        current = d.node.checked if d.node.kind == "chk" \
            else d.node.value
        if current != d.value:
            mismatched.append(d)

    commit_done = bool(commit_node
                       and f"act {commit_node.id}" in history)
    if not mismatched:
        if commit_node is None or commit_done:
            return _done(task, view, "already-satisfied",
                         "every named value already matches")
        # Values right, only the explicitly named commit missing.
        return _hit("commit-only",
                    [Action("act", view.snapshot.rev,
                            target=commit_node.id)],
                    "values already match; task names the commit",
                    task, view)
    if commit_done:
        return None          # committed already yet mismatched: model

    # Target in an unfocused window: focus it first (one barrier).
    target_windows = {view.window[d.node.id].id for d in mismatched}
    if commit_node is not None:
        target_windows.add(view.window[commit_node.id].id)
    if len(target_windows) > 1:
        return None
    win = view.window[mismatched[0].node.id]
    if not win.focused and len(view.snapshot.windows) > 1:
        return _hit("focus-window",
                    [Action("win", view.snapshot.rev, target=win.id,
                            arg="focus")],
                    f"named fields are in unfocused {win.label}",
                    task, view)

    actions: list[Action] = []
    for d in mismatched[:6]:
        if d.node.kind == "chk":
            actions.append(Action("chk", view.snapshot.rev,
                                  target=d.node.id,
                                  arg="on" if d.value else "off"))
        elif d.node.kind == "sel":
            actions.append(Action("sel", view.snapshot.rev,
                                  target=d.node.id, arg=str(d.value)))
        else:
            actions.append(Action("set", view.snapshot.rev,
                                  target=d.node.id, arg=str(d.value)))
    if commit_node is not None and len(mismatched) < 6:
        actions.append(Action("act", view.snapshot.rev,
                              target=commit_node.id))
    if len(mismatched) == 1 and mismatched[0].node.kind == "chk":
        rule = "single-toggle"
    elif len(mismatched) == 1:
        rule = "single-field"
    else:
        rule = "literal-fields"
    return _hit(rule, actions,
                f"{len(mismatched)} named field(s) differ from "
                "the task literals", task, view)



# -------------------------------------- unknown-app shapes (post-A)
#
# Unknown-app set A (2026-12-17, 0/8) failure shapes, generalised
# without app names: (1) target behind a main/document menu
# (noact btn + chk toggle) never opened; (2) search-and-select:
# search toggle -> query field -> suggestion candidate -> confirm,
# model set every txt and never picked a candidate; (3) terminal
# surface absent from snapshot (observation fix in atspi/live),
# command must be pasted + Enter once.  A small en->ja label
# lexicon is setup-pack-style data, not per-app code: it maps
# task nouns to the labels any ja_JP GNOME app would use.

_LEXICON = {
    "preferences": ("設定", "環境設定", "preferences"),
    "settings": ("設定", "環境設定", "settings"),
    "night mode": ("夜間モード", "ナイトモード", "night mode"),
    "wallpaper": ("壁紙", "wallpaper"),
    "scale": ("縮尺", "スケール", "尺度", "scale"),
    "surname": ("姓", "surname"),
    "sort": ("並び替え", "並べ替え", "ソート", "sort"),
    "warning": ("警告", "warning"),
    "warnings": ("警告", "warning"),
    "guidelines": ("ガイドライン", "構図", "guidelines"),
    "composition": ("構図", "composition"),
    "dependencies": ("依存関係", "依存", "dependencies"),
    "download": ("ダウンロード", "download"),
    "updates": ("更新", "アップデート", "updates"),
    "update": ("更新", "アップデート", "update"),
    "automatic": ("自動", "automatic"),
    "ignore": ("無視", "ignore"),
    "location": ("場所", "location"),
    "world clock": ("世界時計", "world clock"),
    "event": ("イベント", "予定", "event"),
    "character": ("文字", "character"),
    "search": ("検索", "search"),
    "add": ("追加", "add"),
    "copy": ("コピー", "copy"),
    "tokyo": ("東京", "tokyo"),
    "osaka": ("大阪", "osaka"),
    "kyoto": ("京都", "kyoto"),
    "nagoya": ("名古屋", "nagoya"),
    "sapporo": ("札幌", "sapporo"),
    "fukuoka": ("福岡", "fukuoka"),
    "post-processing": ("後処理", "post-processing"),
    "process": ("プロセス", "process"),
    "camera": ("カメラ", "camera"),
    "scan": ("スキャン", "scan"),
    "map": ("地図", "マップ", "map"),
    "looping": ("繰り返し", "ループ", "looping", "loop"),
    "loop": ("繰り返し", "ループ", "loop"),
    "cursor": ("カーソル", "cursor"),
    "chart": ("グラフ", "チャート", "chart"),
    "treemap": ("ツリーマップ", "treemap"),
    "rings": ("リング", "rings"),
    "list": ("一覧", "リスト", "list"),
    "icon": ("アイコン", "icon"),
    "zoom": ("ズーム", "拡大", "zoom"),
    "font": ("フォント", "font"),
    "presentation": ("プレゼンテーション", "スライド", "presentation"),
    "title": ("タイトル", "title"),
    "audio": ("音声", "オーディオ", "audio"),
    "video": ("動画", "ビデオ", "video"),
    "disk": ("ディスク", "disk"),
    "connection": ("接続", "connection"),
    "help": ("ヘルプ", "help"),
    "shared": ("共有", "shared"),
    "folder": ("フォルダー", "フォルダ", "folder"),
    "folders": ("フォルダー", "フォルダ", "folders"),
    # post-E: app-surface nouns (StartCenter Writer label is
    # 文書, IBus tray/layout/profile rows, emoji chooser)
    "writer": ("文書", "writer"),
    "document": ("文書", "ドキュメント", "document"),
    "spreadsheet": ("表計算", "spreadsheet"),
    "layout": ("レイアウト", "layout"),
    "profile": ("プロファイル", "profile"),
    "tray": ("トレイ", "tray"),
    "input method": ("入力メソッド", "input method"),
    "emoji": ("絵文字", "emoji"),
    "certificate": ("証明書", "certificate"),
    "color": ("色", "カラー", "color"),
    "user": ("ユーザー", "user"),
    "users": ("ユーザー", "users"),
    "printer": ("プリンター", "printer"),
    "printers": ("プリンター", "printers"),
    "wellbeing": ("ウェルビーイング", "wellbeing"),
    "break": ("休憩", "break"),
}
# Labels so generic (app-name nouns) that a visible match does
# NOT mean the named target is on screen: unknown-B scan/sysmon
# never opened the menu because スキャン/プロセス tabs matched.
_GENERIC_LABELS = {"スキャン", "scan", "地図", "マップ", "map",
                   "カメラ", "camera", "プロセス", "process",
                   "検索", "search", "追加", "add", "コピー",
                   "copy", "設定", "settings", "表示", "view"}
_ACTIONABLE_TASK = re.compile(
    r"\b(turn|set|show|hide|enable|disable|add|create|copy|"
    r"select|choose|sort|open|change|make|use)\b|"
    r"オン|オフ|追加|作成|表示|設定", re.I)


def _task_labels(task):
    """ja/en label fragments the task nouns map to (lexicon)."""
    low = _norm(task)
    out = []
    for en, labels in _LEXICON.items():
        if en in low or any(x in task for x in labels):
            out.extend(labels)
    # Quoted / symbol literals are their own labels.
    out.extend(re.findall(r"['\"]([^'\"]+)['\"]", task))
    out.extend(ch for ch in task if ord(ch) > 0x2500)
    return out


def _label_matches_task(node, task, specific=False):
    labels = _task_labels(task)
    if specific:
        labels = [x for x in labels
                  if x.casefold() not in _GENERIC_LABELS]
    core = core_label(node.label)
    return any(core and (core in x or x in core
                         or _norm(x) in _norm(node.label))
               for x in labels if x)


def _terminal_rule(task, view, history):
    """Run a stated command in a terminal surface, once.

    Shape: task says run command: <cmd>; snapshot has a txt
    with role terminal (synthesised observation, atspi/live).
    set = paste command line, Enter executes.  History-guarded:
    after set+Enter, wait once, then decline (backend verify
    owns done; re-running a command is never a rule guess).
    """
    m = re.search(r"\brun (?:the )?command:?\s+(.+?)\s*\.?$",
                  task.strip(), re.I)
    if not m:
        m = re.search(r"コマンド[:：]?\s*(.+?)\s*(?:を実行|$)",
                      task.strip())
    if not m:
        return None
    cmd = m.group(1).strip().strip("`'\"")
    if not cmd or len(cmd) > 300:
        return None
    terms = [n for n in view.nodes(("txt",))
             if n.role == "terminal" and view.eff.get(n.id)
             and not n.secret]
    if len(terms) != 1:
        return None
    if any(h.startswith(f"set {terms[0].id} ") for h in history):
        if not any(h.startswith("wait ") for h in history):
            return _hit("terminal-command",
                        [Action("wait", view.snapshot.rev,
                                amount=800)],
                        "command sent; wait for it to finish",
                        task, view)
        return None
    return _hit("terminal-command",
                [Action("set", view.snapshot.rev,
                        target=terms[0].id, arg=cmd),
                 Action("key", view.snapshot.rev, arg="Enter")],
                f"paste stated command into terminal + Enter",
                task, view)


def _search_query(task):
    """Query literal for search-and-select, or None.

    Proper noun / quoted / symbol from an add/copy/select task:
    "Add Tokyo as...", "Copy the character ★...", "Search for
    'x'".  Place names map through the lexicon to ja labels.
    """
    m = re.search(r"['\"]([^'\"]+)['\"]", task)
    if m:
        return m.group(1)
    syms = [ch for ch in task if ord(ch) > 0x2500]
    if syms:
        return syms[0]
    m = re.search(r"\b(?:add|select|choose|find|search for)\s+"
                  r"(?:the\s+)?(?-i:([A-Z][A-Za-z]+))\b", task,
                  re.I)
    if m:
        word = m.group(1)
        labels = _LEXICON.get(word.casefold())
        return labels[0] if labels else word
    return None


def _search_select_rule(task, view, history):
    """Search toggle -> query -> candidate -> confirm shape.

    Deterministic walk, one step per snapshot:
    1. a pressable candidate whose label matches the query
       (and is not a confirm/menu/search control) -> press it;
    2. else a search txt (label 検索/search or the only txt in
       a dialog) whose value != query -> set it (only that one
       field; set A failure was setting every txt);
    3. else an unchecked search chk toggle -> chk on;
    4. else a confirm 追加/Add/選択 button enabled after a
       candidate press in history -> press it.
    Declines when the shape is absent; model owns the rest.
    """
    if not re.search(r"\b(add|copy|select|choose|find|search)\b|"
                     r"追加|検索|選択|コピー", task, re.I):
        return None
    query = _search_query(task)
    if not query:
        return None
    rev = view.snapshot.rev
    confirm_labels = ("追加", "add", "選択", "select", "ok",
                      "決定", "開く", "open")
    # 1. candidate matching query
    cands = []
    for n in view.nodes(("btn", "lnk", "chk")):
        if not view.pressable(n) or n.destructive:
            continue
        core = core_label(n.label)
        if core in confirm_labels or "メニュー" in n.label \
                or "menu" in n.label.casefold() \
                or core in ("検索", "search", "閉じる", "close"):
            continue
        if query in n.label or _norm(query) in _norm(n.label):
            cands.append(n)
        elif n.focused and any(h.startswith("set ")
                               for h in history):
            # Focused suggestion whose label is a transliteration
            # of the query (Kyōto for 京都, unknown-B): the app
            # itself ranked it first.
            cands.append(n)
    pressed = [h for h in history if h.startswith("act ")]
    if cands and not any(f"act {c.id}" in history
                         or f"chk {c.id} on" in history
                         for c in cands):
        # Only after a query was typed or candidate is exact:
        # an exact-label candidate is unambiguous either way.
        typed = any(h.startswith("set ") for h in history)
        exact = [c for c in cands
                 if core_label(c.label) == query
                 or _norm(core_label(c.label)) == _norm(query)]
        focused = [c for c in cands if c.focused]
        pick = (focused[0] if focused and typed else
                exact[0] if exact else
                (cands[0] if typed and len(cands) == 1
                 else None))
        if pick is not None:
            return _hit("search-select",
                        [_press_action(view, pick)],
                        f"search candidate {pick.label!r} "
                        f"matches query {query!r}", task, view)
    # copy intent: candidate pressed (or exact label visible
    # after typing) -> copy button, else ctrl+c once, then wait
    if re.search(r"\bcopy\b|コピー", task, re.I):
        typed = any(h.startswith("set ") for h in history)
        cand_pressed = any(f"act {c.id}" in history for c in cands)
        exact_visible = any(query in n.label for n in view.snapshot.walk())
        if typed and (cand_pressed or exact_visible):
            copies = _menu_targets(view, ("コピー", "copy",
                                          "名前をコピー", "copy name"))
            copies = [c for c in copies
                      if f"act {c.id}" not in history]
            if copies:
                return _hit("search-copy",
                            [_press_action(view, copies[0])],
                            "copy the searched item name",
                            task, view)
            if not any(h.startswith("key ctrl+c") for h in history):
                return _hit("search-copy",
                            [Action("key", rev, arg="ctrl+c")],
                            "copy searched item via ctrl+c",
                            task, view)
            if not any(h.startswith("wait ") for h in history):
                return _hit("search-copy",
                            [Action("wait", rev, amount=500)],
                            "copy sent; wait for clipboard",
                            task, view)
            return None
    # 4. confirm after candidate press
    if pressed:
        confirms = _menu_targets(view, confirm_labels)
        confirms = [c for c in confirms
                    if f"act {c.id}" not in history]
        # Only after a candidate press (act after the query
        # set) and with no candidate still visible: pressing
        # 追加 right after typing (dialog-open act + set) was
        # the set-A refusal loop.
        last_set = max((i for i, h in enumerate(history)
                        if h.startswith("set ")), default=-1)
        cand_pressed = any(h.startswith("act ")
                           for h in history[last_set + 1:])
        if confirms and cand_pressed and not cands:
            return _hit("search-select",
                        [_press_action(view, confirms[0])],
                        "confirm search selection", task, view,
                        trusted_strong=True)
    # 2. search field
    fields = [n for n in view.nodes(("txt",))
              if view.eff.get(n.id) and not n.readonly
              and not n.secret and n.role != "terminal"
              and ("検索" in n.label
                   or "search" in n.label.casefold()
                   or not n.label)]
    # Prefer labelled search field; unlabelled only if unique
    # and a search toggle/dialog context exists.
    labelled = [n for n in fields if n.label]
    if labelled:
        pool = labelled
    elif fields:
        # Unlabelled search entry (Clocks add dialog): the
        # focused txt, else the txt in the newest window.
        # Never every txt -- that was the set-A failure.
        focused = [n for n in fields if n.focused]
        if focused:
            pool = focused[:1]
        else:
            wins = view.snapshot.windows
            pool = [max(fields, key=lambda n: wins.index(
                view.window[n.id]))]
    else:
        pool = []
    for n in pool:
        if (n.value or "") != query and not any(
                h == f'set {n.id} "{query}"' for h in history):
            # A search field only counts once search is open:
            # labelled field, or history shows toggle/dialog act.
            if labelled or pressed or any(
                    h.startswith("chk ") for h in history):
                return _hit("search-select",
                            [Action("set", rev, target=n.id,
                                    arg=query)],
                            f"type query {query!r} into the "
                            "search field only", task, view)
    # 3. search toggle (chk 検索 / 都市や国を検索 shape)
    toggles = [n for n in view.nodes(("chk",))
               if view.pressable(n) and not n.checked
               and ("検索" in n.label
                    or "search" in n.label.casefold())]
    if toggles and not any(f"chk {toggles[0].id} on" in history
                           for _ in (0,)):
        return _hit("search-select",
                    [Action("chk", rev, target=toggles[0].id,
                            arg="on")],
                    "open search to find the named item",
                    task, view)
    return None


def _toggle_noun_rule(task, view, history):
    """Turn on/off a visible switch named by task nouns.

    Post-E shape (IBus preferences): a pressable chk whose
    label matches specific task nouns, exactly one, not a
    menu toggle.  Desired-rule clauses miss phrasing like
    "turn on showing the input method name in the IBus
    preferences" when the row label is ja.
    """
    if re.search(r"\b(off|disable|hide)\b|オフ|無効|非表示",
                 task, re.I):
        want = False
    elif re.search(r"\b(on|enable|show|showing)\b|オン|有効|表示",
                   task, re.I):
        want = True
    else:
        return None
    if not re.search(r"\bturn (on|off)\b|\b(enable|disable)\b|"
                     r"オン|オフ", task, re.I):
        return None
    toggles = {t.id for t in _menu_toggles(view)}
    cands = [n for n in view.nodes(("chk",))
             if n.id not in toggles and view.pressable(n)
             and not n.destructive
             and _label_matches_task(n, task, specific=True)]
    if len(cands) != 1:
        return None
    node = cands[0]
    if node.checked is want:
        return _done(task, view, "toggle-noun",
                     f"{node.label} already "
                     f"{'on' if want else 'off'}")
    return _hit("toggle-noun",
                [Action("chk", view.snapshot.rev, target=node.id,
                        arg="on" if want else "off")],
                f"task toggles visible switch {node.label}",
                task, view)


def _generic_menu_rule(task, view, history):
    """Open main/document menu when the named target is absent.

    Fires only when: task is an actionable change, no pressable
    node label matches the task nouns (lexicon), a menu toggle
    (noact btn + chk shape) is present and unchecked, and we
    have not opened a menu yet.  Once open, visible menu items
    matching task nouns are pressed by _menu_item_rule below /
    desired rule; if the menu did not contain the target the
    model owns it (history guard, no toggle loop).
    """
    if not _ACTIONABLE_TASK.search(task):
        return None
    if re.search(r"\brun (?:the )?command\b", task, re.I):
        return None
    toggles = _menu_toggles(view)
    if not toggles or toggles[0].checked:
        return None
    # Target already visible?  A matching chk/btn (not the menu
    # toggle itself, not close) means no menu exploration.
    for n in view.nodes(("btn", "lnk", "chk")):
        if n.id == toggles[0].id or not view.pressable(n):
            continue
        if "メニュー" in n.label or "menu" in n.label.casefold():
            continue
        if _label_matches_task(n, task, specific=True):
            return None
    return _open_menu_hit(
        "generic-menu-open", task, view, history, None,
        "named target absent; open the main/document menu "
        "that may hide it")


def _menu_item_rule(task, view, history):
    """Press a visible menu item matching the task nouns.

    After generic-menu-open (or any open menu: a checked menu
    toggle), an item whose label matches lexicon nouns is the
    deterministic next step (設定/環境設定, 夜間モード, 壁紙…).
    chk items get desired on/off from turn on/off phrasing;
    btn items are pressed once (history-guarded).  Requires an
    open menu so ordinary screens keep desired-rule semantics.
    """
    toggles = _menu_toggles(view)
    if not toggles or not any(t.checked for t in toggles):
        return None
    want = None
    if re.search(r"\b(off|disable)\b|オフ|無効", task, re.I):
        want = False
    elif re.search(r"\b(on|enable|show)\b|オン|有効|表示",
                   task, re.I):
        want = True
    cands = []
    for n in view.nodes(("btn", "lnk", "chk")):
        if not view.pressable(n) or n.destructive:
            continue
        if "メニュー" in n.label or "menu" in n.label.casefold():
            continue
        if core_label(n.label) in ("閉じる", "close"):
            continue
        if _label_matches_task(n, task):
            cands.append(n)
    if not cands:
        return None
    # Prefer 設定/環境設定 entry when task says preferences:
    # that opens the prefs dialog where the toggle lives.
    # Rank: exact core match beats substring (unknown-B Maps:
    # "OpenStreetMap アカウントの設定…" substring-matched 設定
    # and beat the exact "Preferences" item); account/login/
    # about entries are penalised unless the task names them.
    labels = [x for x in _task_labels(task) if x]
    def rank(c):
        core = core_label(c.label)
        exact = any(core.casefold() == x.casefold()
                    for x in labels)
        prefs_exact = core.casefold() in (
            "設定", "環境設定", "preferences", "settings")
        penalised = any(w in c.label for w in
                        ("アカウント", "ログイン", "について",
                         "account", "login", "about")) and not \
            re.search(r"account|login|about|アカウント|ログイン",
                      task, re.I)
        return (penalised, not (prefs_exact and re.search(
                    r"preference|settings|設定", task, re.I)),
                not exact, len(core))
    cands.sort(key=rank)
    pick = cands[0]
    if pick.kind == "chk" and want is not None:
        if pick.checked is want:
            return None
        return _hit("menu-item",
                    [Action("chk", view.snapshot.rev,
                            target=pick.id,
                            arg="on" if want else "off")],
                    f"menu toggle {pick.label} -> "
                    f"{'on' if want else 'off'}", task, view)
    if any(h in (f"act {pick.id}", f"chk {pick.id} on",
                 f"chk {pick.id} off") for h in history):
        return None      # post-E emoji menu-item loop
    return _hit("menu-item", [_press_action(view, pick)],
                f"open menu item {pick.label} named by task",
                task, view)



def _welcome_rule(task, view, history):
    """First-run/welcome dialog completion shape.

    Unknown-B Contacts opened on a ようこそ setup dialog; the
    named target cannot exist until setup completes.  Generic
    walk: choose the local/default option if offered (once),
    then press 完了/Done/次へ/Next/始める.  Only while a
    welcome marker is visible.
    """
    if not _ACTIONABLE_TASK.search(task):
        return None
    welcome = any("ようこそ" in n.label
                  or "welcome" in n.label.casefold()
                  for n in view.snapshot.walk())
    if not welcome:
        return None
    btns = [n for n in view.nodes(("btn", "lnk", "chk"))
            if view.pressable(n) and not n.destructive]
    done = [n for n in btns if core_label(n.label).casefold()
            in ("完了", "done", "次へ", "next", "始める",
                "get started", "続ける", "continue")]
    if not done:
        return None
    local = [n for n in btns if any(
        w in n.label for w in ("ローカル", "local", "デフォルト",
                               "default"))
        and n not in done]
    acted = any(h.startswith(("act ", "chk ")) for h in history)
    pick = local[0] if local and not acted else done[0]
    if f"act {pick.id}" in history and pick in done:
        return None
    return _hit("welcome-setup", [_press_action(view, pick)],
                f"complete first-run setup via {pick.label}",
                task, view, trusted_strong=True)



def _empty_snapshot_rule(task, view, history):
    """Near-empty snapshot: wait once for app registration.

    Unknown-C Orca: snapshot had no usable controls and the
    model key-looped.  Waiting once (history-guarded) lets a
    slow-registering app appear; after that other rules/model
    own it -- no wait loop.
    """
    if not _ACTIONABLE_TASK.search(task):
        return None
    usable = [n for n in view.snapshot.walk()
              if n.kind in ("btn", "lnk", "chk", "txt", "sel")
              and view.eff.get(n.id)]
    if len(usable) > 0:
        return None
    if any(h.startswith("wait ") for h in history):
        return None
    if not any(h.startswith(("key ", "act ", "chk "))
               for h in history):
        return None      # nothing tried yet; other rules/model first
    return _hit("empty-snapshot-wait",
                [Action("wait", view.snapshot.rev, amount=1500)],
                "snapshot near-empty; wait once for the app "
                "to register controls", task, view)


def _save_as_rule(task, view, history):
    """Save-to-named-file shape (unknown-C Impress).

    Task names a target path and says save: if a save dialog
    name field is visible, set the basename then press Save;
    if no dialog yet and content was set (or a title field
    holds the quoted title), send ctrl+s once to raise it.
    History-guarded; verify (file) owns done.
    """
    if not _intent(task, _SAVE_RE):
        return None
    m = re.search(r"(~/[\w./-]+\.[A-Za-z0-9]{2,5})", task)
    if not m:
        return None
    import os as _os
    base = _os.path.basename(m.group(1))
    rev = view.snapshot.rev
    name_fields = [n for n in view.nodes(("txt",))
                   if view.eff.get(n.id) and not n.readonly
                   and not n.secret and any(
                       w in n.label for w in
                       ("名前", "ファイル名", "Name", "name",
                        "Filename"))]
    dialog = any(any(w in (win.label or "") for w in
                     ("保存", "Save", "名前を付けて"))
                 for win in view.snapshot.windows)
    if name_fields and dialog:
        field = name_fields[0]
        if (field.value or "") != base and not any(
                h.startswith(f"set {field.id} ") for h in history):
            return _hit("save-as",
                        [Action("set", rev, target=field.id,
                                arg=base)],
                        f"save dialog name -> {base}",
                        task, view)
        saves = _save_targets(view)
        saves = [x for x in saves
                 if f"act {x.id}" not in history]
        if saves and (field.value or "") == base:
            return _hit("save-as",
                        [_press_action(view, saves[0])],
                        "confirm save-as dialog", task, view,
                        trusted_strong=True)
        return None
    if any(h.startswith("key ctrl+s") for h in history):
        return None
    if any(h.startswith("set ") for h in history):
        return _hit("save-as",
                    [Action("key", rev, arg="ctrl+s")],
                    "content set and task names a save path; "
                    "ctrl+s raises the save dialog",
                    task, view)
    return None


def _preferences_shortcut_rule(task, view, history):
    """Ctrl+, opens preferences in most GNOME apps.

    Unknown-B Logs/Snapshot: the main menu has no Preferences
    item at all (or no menu is observable), so menu exploration
    dead-ends.  GNOME convention is Ctrl+comma; fire it once
    for a preferences/settings task when no exact preferences
    item is visible and menu exploration already happened or
    no menu toggle exists.
    """
    if not re.search(r"preference|settings|設定", task, re.I):
        return None
    if any(h.startswith("key ctrl+,") for h in history):
        return None
    for n in view.nodes(("btn", "lnk", "chk")):
        if view.pressable(n) and core_label(n.label).casefold() \
                in ("設定", "環境設定", "preferences", "settings"):
            return None      # menu-item rule owns it
    toggles = _menu_toggles(view)
    explored = any(h.startswith("chk ") for h in history)
    if toggles and not explored and not any(
            t.checked for t in toggles):
        return None          # generic-menu-open goes first
    return _hit("preferences-shortcut",
                [Action("key", view.snapshot.rev, arg="ctrl+,")],
                "no preferences item in menu; GNOME Ctrl+, "
                "shortcut", task, view)


# ------------------------------------------------------------------- API

def _form_intent(task):
    """(kind, field, value, submit_label|None) or None.

    General form shapes (post-holdout): Tier3 select/search/
    checkbox/textarea phrasing matched no rule and the model
    looped on win focus after set/chk+Submit.  Shapes:
      fill the X field with 'v' / type 'v' in the X field
      select V as the X / choose V in the X dropdown
      check|uncheck the X box
    each optionally "... and press Y".  Field+literal+button
    determine the batch exactly; anything else declines.
    """
    submit = None
    m = re.search(r"\band press (?:the )?([A-Za-z][\w ]*?)"
                  r"(?: button)?\s*\.?$", task.strip(), re.I)
    if m:
        submit = m.group(1).strip()
    patterns = (
        ("txt", re.compile(
            r"fill the (.+?) field with ['\"]([^'\"]+)['\"]"
            r"|(.+?)に['\"]([^'\"]+)['\"]を入力", re.I)),
        ("txt", re.compile(
            r"\b(?:type|write|enter|input)\s+['\"]([^'\"]+)['\"]"
            r"\s+(?:in|into|on) the (.+?)"
            r"(?: field| box| area| textarea)?"
            r"(?=\s+and\b|\s*\.?$)", re.I)),
        ("sel", re.compile(
            r"\b(?:select|choose|pick)\s+['\"]?([^'\"]+?)['\"]?"
            r"\s+(?:as|for) the (.+?)"
            r"(?=\s+and\b|\s*\.?$)", re.I)),
        ("sel", re.compile(
            r"\b(?:select|choose|pick)\s+['\"]?([^'\"]+?)['\"]?"
            r"\s+(?:in|from) the (.+?)"
            r"(?: field| dropdown| list| menu)?"
            r"(?=\s+and\b|\s*\.?$)", re.I)),
        ("chk", re.compile(
            r"\b(check|uncheck|tick|untick)\s+the (.+?)"
            r"(?: box| checkbox)?(?=\s+and\b|\s*\.?$)", re.I)),
    )
    for kind, pattern in patterns:
        m = pattern.search(task)
        if not m:
            continue
        groups = [g for g in m.groups() if g is not None]
        if kind == "chk":
            verb, field = groups
            value = verb.casefold() in ("check", "tick")
        elif pattern is patterns[0][1]:
            field, value = groups[0].strip(), groups[1]
        elif kind == "txt":
            value, field = groups[0], groups[1].strip()
        else:
            value, field = groups[0].strip(), groups[1].strip()
        field = re.sub(r"^(?:the)\s+", "", field, flags=re.I)
        if field and value is not None:
            return kind, field, value, submit
    return None


def _form_submit_rule(task, view, history):
    """Set a named form control to the task literal + press.

    Covers txt (input/textarea/search), sel (dropdown) and
    chk (checkbox) shapes via _form_intent.  After the press,
    wait once for the download/result to land instead of
    handing the model a win-focus loop; verify owns done.
    """
    intent = _form_intent(task)
    if intent is None:
        return None
    kind, field, value, submit_label = intent
    nodes = [n for n in view.nodes((kind,))
             if (_norm(n.label) == _norm(field)
                 or (kind == "sel" and not n.label
                     and _norm(str(n.value or "")) == _norm(field)))
             and not n.secret and not n.readonly
             and view.eff.get(n.id)]
    labels = (submit_label,) if submit_label else ("submit", "送信")
    submits = _menu_targets(view, labels)
    if len(nodes) != 1 or not submits:
        return None
    node, submit = nodes[0], submits[0]
    if any(h == f"act {submit.id}" for h in history):
        if not any(h.startswith("wait ") for h in history):
            return _hit("form-submit",
                        [Action("wait", view.snapshot.rev,
                                amount=500)],
                        "submitted; wait for the result/"
                        "download to land", task, view)
        return None            # already submitted; verify owns
    actions = []
    rev = view.snapshot.rev
    if kind == "txt":
        cdp_done = any(h.startswith("native cdp-insert:")
                       for h in history)
        if (node.value or "") != value and not cdp_done:
            actions.append(Action("set", rev, target=node.id,
                                  arg=value))
    elif kind == "sel":
        opts = [o for o in node.options
                if _norm(o) == _norm(str(value))]
        if node.options and len(opts) != 1:
            return None
        # Empty options: closed <select> does not expose them
        # (Firefox); live sel falls back to type-ahead.
        target_value = opts[0] if opts else str(value)
        if node.value != target_value:
            actions.append(Action("sel", rev, target=node.id,
                                  arg=target_value))
    else:  # chk
        if node.checked is not value:
            actions.append(Action(
                "chk", rev, target=node.id,
                arg="on" if value else "off"))
    actions.append(Action("act", rev, target=submit.id))
    return _hit("form-submit", actions,
                f"set {field!r} to {value!r} and press "
                f"{submit.label}", task, view)


def _download_confirm_rule(task, view, history):
    """Chromium/Vivaldi download-confirm dialog: press 保存.

    Probe 2026-12-17 (dynabook Vivaldi): blob download raises
    dialog 「result.txt」をダウンロードしますか？ with buttons
    保存 / 名前を付けて保存... / ダウンロード; without the
    confirm no file lands in ~/ダウンロード.  Exact 保存 only
    (名前を付けて保存... would open a file chooser).
    """
    labels = [n.label or "" for n in view.snapshot.walk()]
    if not any("ダウンロードしますか" in x
               or "download this file" in x.casefold()
               for x in labels):
        return None
    targets = [n for n in view.nodes(("btn",))
               if view.pressable(n)
               and (n.label or "").strip() in ("保存", "Save")]
    if not targets:
        return None
    if any(h == f"act {targets[0].id}" for h in history):
        return None
    return _hit("download-confirm",
                [_press_action(view, targets[0])],
                "download-confirm dialog; save to download dir",
                task, view, trusted_strong=True)


def _bookmark_rule(task, view, history):
    """Bookmark this page: exact bookmark-this-page button, then
    confirm dialog Done/保存 if it appears."""
    if not re.search(r"bookmark this page|このページをブックマーク",
                     task, re.I):
        return None
    confirms = _menu_targets(
        view, ("done", "完了", "保存", "save", "追加", "add"))
    btns = [n for n in view.nodes(("btn",))
            if "bookmark this page" in n.label.casefold()
            or "このページをブックマーク" in n.label]
    pressed = any(h == "key ctrl+d" for h in history) or (
        btns and any(h == f"act {btns[0].id}" for h in history))
    if btns and not pressed:
        return _hit("bookmark-page",
                    [Action("act", view.snapshot.rev,
                            target=btns[0].id)],
                    "press bookmark-this-page", task, view)
    if not btns and not pressed:
        # Vivaldi probe 2026-12-17: no star button in the
        # AT-SPI tree (panel ブックマーク only); Ctrl+D is
        # the deterministic path.  Rule-only key.
        return _hit("bookmark-ctrl-d",
                    [Action("key", view.snapshot.rev,
                            arg="ctrl+d")],
                    "no bookmark star in tree; ctrl+d",
                    task, view)
    if pressed and confirms:
        return _hit("bookmark-confirm",
                    [_press_action(view, confirms[0])],
                    "confirm bookmark dialog", task, view)
    return None


def _import_dialog_rule(task, view, history):
    """CSV Text Import dialog: OK is the only correct next step
    when the task is to edit the spreadsheet behind it."""
    wins = [n for n in view.snapshot.walk()
            if n.kind == "win" and "text import" in n.label.casefold()]
    if not wins:
        return None
    oks = _menu_targets(view, ("ok",), wins[0].id)
    if not oks or any(h == f"act {oks[0].id}" for h in history):
        return None
    return _hit("import-dialog-ok",
                [Action("act", view.snapshot.rev,
                        target=oks[0].id)],
                "confirm CSV text import", task, view)



def _win_labels(view):
    return [w.label or "" for w in view.snapshot.windows]


def _doc_filename(view, exts):
    for label in _win_labels(view):
        m = re.search(r"([\w.\-]+\.(?:" + exts + r"))\b",
                      label, re.I)
        if m:
            return m.group(1)
    return None


def _native_text_hit(rule, action, why, task, view, history):
    if f"native {action.arg}" in history:
        return _done(task, view, rule,
                     "native text insertion already applied")
    return _hit(rule, [action], why, task, view)


def _uno_writer_rule(task, view, history):
    """LibreOffice Writer via UNO bridge (Tier2 probe).

    Synthetic typing inserts nothing into Writer; the UNO
    client edits + stores the document deterministically.
    Only in a Writer window with a named document file.
    Shapes: replace 'a' with 'b', append/add paragraph 'x'
    (post-holdout: Tier3 append phrasing matched nothing),
    write 'x' (whole-document set).
    """
    labels = " ".join(_win_labels(view)).casefold()
    if "libreoffice writer" not in labels and not (
            "writer" in labels and ".txt" in labels):
        return None
    filename = _doc_filename(view, "txt|md|odt|docx")
    if not filename or _NO_SAVE_RE.search(task):
        return None
    rev = view.snapshot.rev
    m = re.search(
        r"\breplace\s+['\"]([^'\"]+)['\"]\s+with\s+"
        r"['\"]([^'\"]*)['\"]", task, re.I)
    if m and m.group(1) != m.group(2):
        action = native_text_action(
            rev, "uno-writer-replace", filename,
            m.group(1), m.group(2))
        return _native_text_hit(
            "uno-writer-replace", action,
            f"UNO replace {m.group(1)!r} with {m.group(2)!r} "
            f"in {filename} and store", task, view, history)
    m = re.search(
        r"\b(?:add|append)\b[^'\"]*['\"]([^'\"]+)['\"]"
        r"|['\"]([^'\"]+)['\"]\s*(?:を|の)?\s*"
        r"(?:追加|追記|加え)", task, re.I)
    if m:
        text = next(g for g in m.groups() if g)
        action = native_text_action(
            rev, "uno-writer-append", filename, text)
        return _native_text_hit(
            "uno-writer-append", action,
            f"UNO append paragraph {text!r} to {filename} "
            "and store", task, view, history)
    m = re.search(
        r"\b(?:write|type|enter|put)\b[^'\"]*"
        r"['\"]([^'\"]+)['\"]", task, re.I)
    if m and not re.search(r"\b(?:add|append|replace)\b",
                           task, re.I):
        action = native_text_action(
            rev, "uno-writer-set", filename, m.group(1))
        return _native_text_hit(
            "uno-writer-set", action,
            f"UNO set {filename} text to {m.group(1)!r} "
            "and store", task, view, history)
    return None


def _uno_calc_rule(task, view, history):
    """LibreOffice Calc via UNO cell edit.

    Shapes (post-holdout generalisation; Tier3 stock-count
    phrasing matched nothing):
      set cell B2 to 42            -> uno-calc-cell
      change the stock count for apples from 3 to 17
                                   -> uno-calc-row (row label
                                      + old value pin the cell)
      change the value 1 to 42 / change 3 to 17
                                   -> uno-calc-replace (unique)
    The executor re-verifies exactly-one match, so a wrong
    guess fails loudly instead of corrupting the sheet.
    """
    labels = " ".join(_win_labels(view)).casefold()
    if "libreoffice calc" not in labels and not (
            "calc" in labels and ".csv" in labels):
        return None
    filename = _doc_filename(view, "csv|ods|xlsx")
    if not filename or _NO_SAVE_RE.search(task):
        return None
    rev = view.snapshot.rev
    m = re.search(
        r"\b(?:set|change)\s+(?:the\s+)?cell\s+"
        r"([A-Za-z]{1,2}[1-9]\d*)\s+to\s+['\"]?([^'\"\s]+)",
        task, re.I)
    if m:
        action = native_text_action(
            rev, "uno-calc-cell", filename,
            m.group(1).upper(), m.group(2).rstrip("."))
        return _native_text_hit(
            "uno-calc-cell", action,
            f"UNO set cell {m.group(1).upper()} to "
            f"{m.group(2)!r} in {filename} and store",
            task, view, history)
    m = re.search(
        r"\b(?:change|set|update)\b[^.]*?\bfor\s+"
        r"['\"]?([\w\-]+)['\"]?\s+from\s+(\S+)\s+to\s+"
        r"(\S+?)(?:\s+and\b|[.。]|$)", task, re.I)
    if m and m.group(2) != m.group(3):
        row, old, new = m.group(1), m.group(2), m.group(3)
        action = native_text_action(
            rev, "uno-calc-row", filename, row, (old, new))
        return _native_text_hit(
            "uno-calc-row", action,
            f"UNO row {row!r}: {old!r} -> {new!r} in "
            f"{filename} and store", task, view, history)
    m = re.search(
        r"\b(?:change|set|update)\b[^.]*?\bfrom\s+(\S+)"
        r"\s+to\s+(\S+?)(?:\s+and\b|[.。]|$)"
        r"|\bchange the value\s+(\S+)\s+to\s+(\S+?)"
        r"(?:\s+in\b|\s+and\b|[.。]|$)", task, re.I)
    if m:
        groups = [g for g in m.groups() if g is not None]
        if len(groups) == 2 and groups[0] != groups[1]:
            action = native_text_action(
                rev, "uno-calc-replace", filename,
                groups[0], groups[1])
            return _native_text_hit(
                "uno-calc-replace", action,
                f"UNO replace unique cell {groups[0]!r} with "
                f"{groups[1]!r} in {filename} and store",
                task, view, history)
    return None


def _cdp_form_rule(task, view, history):
    """Chromium/Vivaldi form fill via CDP Input.insertText.

    AT-SPI set / synthetic typing does not insert into the
    Vivaldi entry (Tier2 probe); CDP does.  Firefox is
    excluded -- its AT-SPI set already works and it has no
    CDP endpoint.  Submit stays with form-submit next step.
    """
    labels = " ".join(_win_labels(view)).casefold()
    if "firefox" in labels:
        return None
    browser = ("vivaldi" in labels or "chromium" in labels
               or "chrome" in labels)
    intent = _form_intent(task)
    if intent is None or intent[0] != "txt":
        return None
    _kind, field, value, _submit = intent
    txts = [n for n in view.nodes(("txt",))
            if _norm(n.label) == _norm(field)
            and not n.secret and not n.readonly]
    if len(txts) != 1 or (txts[0].value or "") == value:
        return None
    if not browser:
        # No browser name in the title: require an address-bar
        # txt beside the field (browser chrome), else decline.
        addrs = [n for n in view.nodes(("txt",))
                 if n.id != txts[0].id
                 and ("://" in (n.value or "")
                      or _norm(n.label) in ("url", "address"))]
        if not addrs:
            return None
    if any(h.startswith("native cdp-insert:") for h in history):
        return None            # form-submit owns the act now
    action = native_text_action(
        view.snapshot.rev, "cdp-insert", None, field, value)
    return _hit("cdp-insert", [action],
                f"CDP Input.insertText {value!r} into "
                f"{field!r} field", task, view)


def _copy_visible_rule(task, view, history):
    """Copy a visible name/heading via the native clipboard.

    Unknown-D shape: Decibels/Tour/MediaWriter expose the
    name/heading in the tree but no operable copy control
    (search-copy ctrl+c copied nothing).  The OS clipboard
    API is the driver (clipboard-set native spec, labelled
    native -- not GUI success), grounded in a label actually
    visible in the snapshot: the copied text is that label's
    core, never a string invented from the task alone.  A
    needle (quoted/proper/hyphen token, or a welcome heading)
    must appear in the label; shortest matching label wins.
    Declines while the needle is not visible yet, so
    search-select can reveal it first.
    """
    if not re.search(r"\bcopy\b|コピー", task, re.I):
        return None
    if not re.search(r"clipboard|クリップボード|name|heading|"
                     r"title|名前|見出し", task, re.I):
        return None
    needles = []
    q = _search_query(task)
    if q:
        needles.append(q)
    # post-F picker/viewer copy: "copy the name akua",
    # "copy akua to the clipboard" -- the named token is a
    # needle even when it is not a proper noun / hyphen token.
    m = re.search(r"\bcopy\s+(?:the\s+name\s+)?"
                  r"['\"]?([\w][\w.\-]*)['\"]?\s+"
                  r"(?:to\s+the\s+clipboard|in\b|from\b)",
                  task, re.I)
    if m and m.group(1).casefold() not in (
            "the", "name", "color", "certificate"):
        needles.append(m.group(1))
    # "copy the color/certificate name": noun -> lexicon labels
    m = re.search(r"\bcopy\s+the\s+(\w+)\s+"
                  r"(?:name|value)\b", task, re.I)
    noun = m.group(1).casefold() if m else None
    if noun:
        needles.append(noun)
        needles.extend(_LEXICON.get(noun, ()))
    needles.extend(re.findall(
        r"\b(?-i:([A-Z][A-Za-z]+(?:-[A-Za-z0-9]+)+|"
        r"[a-z]+-[a-z0-9]+))\b", task))
    if re.search(r"heading|welcome|見出し", task, re.I):
        needles.extend(["ようこそ", "Welcome", "welcome"])
    # post-E: proper noun may surface under its ja label
    # (Writer -> 文書); lexicon labels are needles too.
    for n in list(needles):
        needles.extend(_LEXICON.get(n.casefold(), ()))
    needles = [n for n in dict.fromkeys(needles) if n]
    if not needles:
        return None
    cands = []
    for n in view.snapshot.walk():
        if n.kind not in ("lbl", "btn", "lnk", "chk", "txt"):
            continue
        if n.destructive:
            continue
        # Picker/viewer value fields: the copyable text is the
        # txt VALUE (hex colour, cert CN), label may be generic.
        value = (n.value or "").strip() if n.kind == "txt" else ""
        if value and not n.secret and len(value) <= 80 and (
                any(needle in value
                    or _norm(needle) in _norm(value)
                    for needle in needles)
                or (noun == "color" and re.fullmatch(
                    r"#[0-9a-fA-F]{3,8}", value))):
            cands.append((value, n))
            continue
        label = (n.label or "").strip()
        if not label or len(label) > 80:
            continue
        if core_label(label).casefold() in (
                "コピー", "copy", "閉じる", "close",
                "メニュー", "menu", "main menu"):
            continue
        if any(needle in label
               or _norm(needle) in _norm(label)
               for needle in needles):
            cands.append((label, n))
    if not cands:
        return None
    cands.sort(key=lambda c: (len(c[0]), c[1].kind != "lbl"))
    # Full label text (core_label mangles tone-d.wav ->
    # "tone d wav"); only a trailing mnemonic "(S)" is cut.
    text = re.sub(r"\s*\([A-Za-z0-9]\)\s*$", "",
                  cands[0][0].strip())
    if not text:
        return None
    action = native_text_action(
        view.snapshot.rev, "clipboard-set", None, text)
    return _native_text_hit(
        "copy-visible-label", action,
        f"native clipboard-set of visible label {text!r}",
        task, view, history)



def _password_entry_rule(task, view, history):
    """Password dialog: quoted literal -> sole secret txt + confirm.

    Post-L shape (Zenity --password): sole secret txt + OK was
    observed but every other rule declines secret targets, so
    the model looped.  Only fires when the task explicitly
    names a password/passcode field and quotes the literal,
    exactly one editable secret txt exists, and the named
    confirm button is pressable.  The literal never appears
    in the hit reason (trajectory redaction also covers the
    set arg aimed at a secret node).
    """
    if not re.search(r"password|passcode|パスワード", task, re.I):
        return None
    intent = _form_intent(task)
    if intent is None or intent[0] != "txt" or not intent[3]:
        return None
    _kind, _field, value, submit_label = intent
    if _norm(submit_label) in ("submit", "送信"):
        return None
    txts = [n for n in view.nodes(("txt",))
            if view.eff.get(n.id) and not n.readonly
            and n.secret and n.role != "terminal"]
    submits = [n for n in view.nodes(("btn",))
               if view.pressable(n) and not n.destructive
               and _norm(core_label(n.label))
               == _norm(submit_label)]
    if len(txts) != 1 or len(submits) != 1:
        return None
    if any(h == f"act {submits[0].id}" for h in history):
        return None
    rev = view.snapshot.rev
    actions = [Action("set", rev, target=txts[0].id, arg=value),
               Action("act", rev, target=submits[0].id)]
    return _hit("password-entry", actions,
                "password dialog: set quoted literal (redacted) "
                f"and press {submits[0].label!r}", task, view,
                trusted_strong=True)



def _dialog_entry_rule(task, view, history):
    """Single-entry dialog: type literal + press named button.

    Post-F shape (Zenity entry): "Type 'x' in the entry field
    and press OK" -- the field label is the prompt text, not
    "entry", so form-submit's label match declines and the
    model loops.  General form: quoted literal, a stated
    press-button, exactly one editable non-terminal txt, and
    a pressable button with exactly that label.  Batch is
    set (unless already the value) + act, once.
    """
    intent = _form_intent(task)
    if intent is None or intent[0] != "txt" or not intent[3]:
        return None
    _kind, field, value, submit_label = intent
    if _norm(submit_label) in ("submit", "送信"):
        return None       # web form: cdp/form-submit owns it
    txts = [n for n in view.nodes(("txt",))
            if view.eff.get(n.id) and not n.readonly
            and not n.secret and n.role != "terminal"]
    submits = [n for n in view.nodes(("btn",))
               if view.pressable(n) and not n.destructive
               and _norm(core_label(n.label))
               == _norm(submit_label)]
    if len(txts) != 1 or len(submits) != 1:
        return None
    if _norm(txts[0].label) == _norm(field):
        return None       # labelled form field, not a dialog
    if any(h == f"act {submits[0].id}" for h in history):
        return None
    rev = view.snapshot.rev
    actions = []
    if (txts[0].value or "") != value:
        actions.append(Action("set", rev, target=txts[0].id,
                              arg=value))
    actions.append(Action("act", rev, target=submits[0].id))
    return _hit("dialog-entry", actions,
                f"single-entry dialog: set {value!r} and press "
                f"{submits[0].label!r}", task, view,
                trusted_strong=True)


def _dialog_list_rule(task, view, history):
    """Dialog list-select: choose named item, then confirm.

    Post-H shape (Zenity --list): "Choose beta in the list and
    press OK" -- items are pressable rows, model looped without
    selecting.  Two deterministic steps (batch contract allows
    one trailing act): act the exact-labelled item once, then
    act the named confirm button once the item press is in
    history or the item reads selected/checked.
    """
    m = re.search(r"\b(?:choose|select|pick)\s+['\"]?([\w][\w.\-]*)['\"]?\s+"
                  r"(?:in|from)\s+(?:the\s+)?list\b", task, re.I)
    if not m:
        return None
    want = m.group(1)
    press = re.search(r"\bpress\s+['\"]?(OK|Yes|はい|確認)['\"]?\b",
                      task, re.I)
    confirm_labels = {"ok", "はい", "yes", "確認"}
    if press:
        confirm_labels = {_norm(press.group(1))}
    items = [n for n in view.nodes(("btn", "lnk", "chk"))
             if view.pressable(n) and not n.destructive
             and _norm(core_label(n.label)) == _norm(want)]
    if len(items) != 1:
        return None
    item = items[0]
    confirms = [n for n in view.nodes(("btn",))
                if view.pressable(n) and not n.destructive
                and _norm(core_label(n.label)) in confirm_labels
                and n.id != item.id]
    pressed = f"act {item.id}" in history or item.checked is True
    if pressed:
        if len(confirms) == 1 and f"act {confirms[0].id}" not in history:
            return _hit("dialog-list-select",
                        [Action("act", view.snapshot.rev,
                                target=confirms[0].id)],
                        f"{want!r} selected; press "
                        f"{confirms[0].label!r} to confirm",
                        task, view, trusted_strong=True)
        return None
    return _hit("dialog-list-select",
                [_press_action(view, item)],
                f"select {want!r} in the dialog list",
                task, view)


def _dialog_checklist_rule(task, view, history):
    """Dialog checklist: check named item(s), then confirm.

    Post-J shape (Zenity --list --checklist): "Check beta in
    the list and press OK" -- item is a chk (or pressable row),
    model fail-looped.  Deterministic: chk-on the exact-label
    unchecked item + act named confirm in one batch (state verb
    + trailing barrier); if already checked, confirm only.
    """
    m = re.search(r"\b(?:check|tick)\s+['\"]?([\w][\w.\-]*)['\"]?\s+"
                  r"(?:in|from)\s+(?:the\s+)?list\b", task, re.I)
    if not m:
        return None
    want = m.group(1)
    press = re.search(r"\bpress\s+['\"]?(OK|Yes|はい|確認)['\"]?\b",
                      task, re.I)
    confirm_labels = {_norm(press.group(1))} if press else {"ok"}
    items = [n for n in view.nodes(("chk", "btn", "lnk"))
             if view.pressable(n) and not n.destructive
             and _norm(core_label(n.label)) == _norm(want)]
    if len(items) != 1:
        return None
    item = items[0]
    confirms = [n for n in view.nodes(("btn",))
                if view.pressable(n) and not n.destructive
                and _norm(core_label(n.label)) in confirm_labels
                and n.id != item.id]
    if len(confirms) != 1:
        return None
    if f"act {confirms[0].id}" in history:
        return None
    rev = view.snapshot.rev
    if item.kind != "chk" and item.checked is not True:
        # Real Zenity checklist (set L probe): toggle renderer
        # is not exposed; item is a btn inside a labelled grp.
        # act+act is not a legal batch, so press the item first
        # and confirm on the next snapshot (list-select shape).
        if f"act {item.id}" not in history:
            return _hit("dialog-checklist",
                        [_press_action(view, item)],
                        f"check {want!r} in the dialog checklist",
                        task, view)
        return _hit("dialog-checklist",
                    [Action("act", rev, target=confirms[0].id)],
                    f"{want!r} checked; confirm", task, view,
                    trusted_strong=True)
    actions = []
    if item.checked is not True:
        actions.append(_press_action(view, item))
    actions.append(Action("act", rev, target=confirms[0].id))
    return _hit("dialog-checklist", actions,
                f"check {want!r} in the dialog checklist and "
                f"confirm", task, view, trusted_strong=True)


def _dialog_scale_rule(task, view, history):
    """Dialog scale/slider: set sole scr to N, then confirm.

    Post-J shape (Zenity --scale): "Set the scale to 70 and
    press OK" -- sole scr node, absolute scr =<n> (live maps
    to Value.set_current_value; range assumed lo=0 as probed
    scroll/scroll_max are value-lo), plus trailing confirm.
    """
    m = re.search(r"\bset\s+(?:the\s+)?(?:scale|slider)\s+to\s+"
                  r"(\d+)\b", task, re.I)
    if not m:
        return None
    amount = int(m.group(1))
    press = re.search(r"\bpress\s+['\"]?(OK|Yes|はい|確認)['\"]?\b",
                      task, re.I)
    confirm_labels = {_norm(press.group(1))} if press else {"ok"}
    scrs = [n for n in view.nodes(("scr",))
            if view.eff.get(n.id) and n.scroll_max >= amount]
    if len(scrs) != 1:
        return None
    confirms = [n for n in view.nodes(("btn",))
                if view.pressable(n) and not n.destructive
                and _norm(core_label(n.label)) in confirm_labels]
    if len(confirms) != 1:
        return None
    if f"act {confirms[0].id}" in history:
        return None
    rev = view.snapshot.rev
    actions = []
    if scrs[0].scroll != amount:
        actions.append(Action("scr", rev, target=scrs[0].id,
                              amount=amount, absolute=True))
    actions.append(Action("act", rev, target=confirms[0].id))
    return _hit("dialog-scale", actions,
                f"set scale to {amount} and confirm",
                task, view, trusted_strong=True)


def _question_confirm_rule(task, view, history):
    """Question/info dialog: press the explicitly named answer.

    Post-H shape (Zenity --question): "Press Yes in the
    question dialog" -- window is not classified as a confirm
    dialog (sole Yes/No buttons, ja labels はい/いいえ), so
    _confirm_rule declined and the model looped.  Explicit
    press + named answer + dialog/question wording + exactly
    one exact-label button (en/ja synonyms) is deterministic.
    """
    m = re.search(r"\bpress\s+['\"]?(Yes|No|OK|はい|いいえ)['\"]?\b"
                  r"[^.]*\b(?:question|dialog|message|info)\b",
                  task, re.I)
    if not m:
        m = re.search(r"\b(?:question|dialog)\b[^.]*"
                      r"\bpress\s+['\"]?(Yes|No|OK|はい|いいえ)['\"]?\b",
                      task, re.I)
    if not m:
        return None
    synonyms = {"yes": ("yes", "はい"), "はい": ("yes", "はい"),
                "no": ("no", "いいえ"), "いいえ": ("no", "いいえ"),
                "ok": ("ok",)}
    labels = synonyms[_norm(m.group(1))]
    cands = [n for n in view.nodes(("btn",))
             if view.pressable(n) and not n.destructive
             and _norm(core_label(n.label)) in labels]
    if len(cands) == 1:
        if f"act {cands[0].id}" in history:
            return None
        return _hit("question-confirm",
                    [Action("act", view.snapshot.rev,
                            target=cands[0].id)],
                    f"press {cands[0].label!r} in the "
                    "question dialog", task, view,
                    trusted_strong=True)
    if not cands and any(h.startswith("act ") for h in history):
        return _done(task, view, "question-confirm",
                     "named answer already pressed and dialog gone")
    return None


def _terminal_copy_rule(task, view, history):
    """Copy a named token shown by a terminal monitor.

    Post-F shape (btop): monitor text is not in the AT-SPI
    tree at all (synthesised terminal txt, empty value), so
    copy-visible can never ground the token.  The token is
    stated in the task and a terminal surface is present;
    the OS clipboard API is the driver (clipboard-set native
    spec, labelled native -- not GUI success, and weaker
    grounding than copy-visible: presence of the monitor,
    not a readback of its text).
    """
    m = re.search(r"\bcopy\s+(?:the\s+name\s+)?"
                  r"['\"]?([\w][\w.\-]*)['\"]?\s+"
                  r"(?:to\s+the\s+clipboard\s+)?"
                  r"(?:from|in)\b[^.]*"
                  r"\b(?:terminal|monitor)\b", task, re.I)
    if not m:
        return None
    terms = [n for n in view.nodes(("txt",))
             if n.role == "terminal" and view.eff.get(n.id)]
    if len(terms) != 1:
        return None
    action = native_text_action(
        view.snapshot.rev, "clipboard-set", None, m.group(1))
    return _native_text_hit(
        "terminal-monitor-copy", action,
        f"native clipboard-set of monitor token "
        f"{m.group(1)!r} (terminal text not in tree)",
        task, view, history)


def match_rule(task: str, snapshot: Snapshot, *,
               verify: Optional[Callable[[Snapshot], bool]] = None,
               history: Iterable[HistoryItem] = (),
               packs: Iterable = ()) -> Optional[RuleHit]:
    """Match one deterministic step, or None to call the model.

    ``verify`` is the caller's deterministic postcondition; when it
    already holds the answer is ``done`` without acting.  ``history``
    is prior action lines (with or without ``@rev``).
    """
    if not task:
        return None
    view = _View(snapshot)
    hist = _history_lines(history)
    if verify is not None:
        try:
            if verify(snapshot):
                return _done(task, view, "already-satisfied",
                             "postcondition already holds")
        except Exception:
            pass             # broken verify must not break rules
    pack_settings = tuple(
        st for pack in packs
        for st in getattr(pack, "native_settings", ()))
    for fn in (_escape_rule, _keep_format_rule,
               _save_confirm_rule, _close_rule,
               _focus_rule, _password_entry_rule, _dialog_entry_rule, _dialog_checklist_rule,
               _dialog_scale_rule, _dialog_list_rule,
               _question_confirm_rule, _confirm_rule, _uno_writer_rule,
               _uno_calc_rule, _editor_write_rule,
               _editor_append_rule,
               _editor_replace_rule, _editor_delete_line_rule,
               _editor_save_rule,
               _files_new_folder_rule, _files_rename_rule,
               _files_copy_rule,
               _files_trash_rule, _settings_target_rule,
               _subpage_nav_rule, _menu_open_rule,
               _save_as_rule,
               _welcome_rule, _terminal_rule, _search_select_rule,
               _terminal_copy_rule, _copy_visible_rule,
               _toggle_noun_rule,
               _menu_item_rule, _generic_menu_rule,
               _preferences_shortcut_rule,
               _download_confirm_rule, _cdp_form_rule,
               _form_submit_rule, _bookmark_rule,
               _import_dialog_rule,
               _calc_rule, _empty_snapshot_rule, _desired_rule):
        hit = (fn(task, view, hist, pack_settings)
               if fn is _settings_target_rule
               else fn(task, view, hist))
        if hit is not None:
            return hit
    return None


def rule_batch(task: str, snapshot: Snapshot, *,
               verify: Optional[Callable[[Snapshot], bool]] = None,
               history: Iterable[HistoryItem] = ()
               ) -> Optional[list[Action]]:
    """Action batch for a frequent pattern, or None (call model)."""
    hit = match_rule(task, snapshot, verify=verify, history=history)
    return list(hit.actions) if hit else None
