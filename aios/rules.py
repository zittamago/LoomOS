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
                      native_file_action, native_gtk_action_action,
                      native_app_setting_action,
                      native_panel_action,
                      native_text_action, validate)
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
                   max_opens=1, toggle=None):
    toggles = _menu_toggles(view, window_id)
    if not toggles:
        return None
    toggle = toggle or toggles[0]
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


def _menu_open_rule(task, view, history, dialog_pages=()):
    """Open the menu hiding 置換 / 新規フォルダー / (save-only) 保存."""
    if _prefs_arrived(view, dialog_pages):
        return None      # dialog interior owns it (set AU)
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
    "キーボード", "keyboard", "ユーザー", "users",
    # Probe 2026-12-18 sidebar spellings: privacy/mouse/
    # multitasking window titles were not Settings proof.
    "プライバシーとセキュリティ", "privacy",
    "マウスとタッチパッド", "mouse & touchpad",
    "マルチタスク", "multitasking", "通知", "notifications")


def _settings_context(view: _View) -> bool:
    # Window title is 設定 at the overview but the panel name
    # (外観 / 電源 / アクセシビリティ…) once a deep link lands;
    # either is Settings proof.  Sidebar labels are the fallback
    # when the title is something else entirely.
    wins = view.snapshot.windows
    if any(core_label(w.label) in _SETTINGS_SIDEBAR
           for w in wins):
        return True
    # Post-AB Ptyxis: an app preferences dialog is also titled
    # 設定; with the main window beside it that is not GNOME
    # Settings proof, and the wm audible-bell native misfired.
    # Title-only proof requires the sole window.
    if len(wins) == 1 and core_label(wins[0].label) in (
            "設定", "settings"):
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
                r"テキストを大きく|文字を大きく", re.I),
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
    # Accessibility subpages (toggle-flip probe 2026-12-18):
    # subpage row press (Tab walk + Enter in live) enters the
    # subpage; the wall was choosing the wrong subpage, not
    # pressing it.  Target->subpage is pack-style knowledge.
    (re.compile(r"screen keyboard|sticky keys|slow keys|"
                r"bounce keys|toggle keys|スクリーンキーボード|"
                r"スティッキーキー|スローキー|バウンスキー|"
                r"トグルキー", re.I),
     ("スクリーンキーボード", "screen keyboard",
      "スティッキーキー", "sticky keys", "スローキー",
      "slow keys", "バウンスキー", "bounce keys",
      "トグルキー", "toggle keys"),
     (("タイピング", "typing"),
      ("アクセシビリティ", "universal access",
       "accessibility"))),
    # Value-control family (sets DM/DN seam, probe
    # 2026-12-19): cursor-size radio page sits under
    # 見る, mag-factor under 拡大 (not 見る -- the
    # magnifier route below would misroute "magnifier
    # zoom factor"), week-start combo under 日付と時刻.
    (re.compile(r"cursor size|カーソルの大きさ", re.I),
     ("カーソルの大きさ", "cursor size"),
     (("見る", "視覚", "seeing", "vision"),
      ("アクセシビリティ", "universal access",
       "accessibility"))),
    (re.compile(r"zoom factor|magnification factor|拡大率",
                re.I),
     ("拡大率", "magnification factor"),
     (("拡大", "zoom"),
      ("アクセシビリティ", "universal access",
       "accessibility"))),
    (re.compile(r"week start|first day of the week|"
                r"週の始まり", re.I),
     ("週の始まりの曜日", "first day of the week"),
     (("日付と時刻", "date & time"),
      ("システム", "system"))),
    (re.compile(r"cross hairs|magnifier|text caret|"
                r"status shapes|high contrast|十字線|拡大鏡|"
                r"テキストカーソル|オン・オフの形状|"
                r"ハイコントラスト", re.I),
     ("十字線", "cross hairs", "拡大鏡", "magnifier",
      "テキストカーソル", "text caret",
      "オン・オフの形状", "status shapes",
      "ハイコントラスト", "high contrast"),
     (("見る", "視覚", "seeing", "vision"),
      ("アクセシビリティ", "universal access",
       "accessibility"))),
    (re.compile(r"dwell click|secondary click|mouse keys|"
                r"ドウェルクリック|セカンダリクリック|"
                r"マウスキー", re.I),
     ("ホバークリック", "ドウェルクリック", "dwell click",
      "副クリック", "セカンダリクリック", "secondary click",
      "マウスキー", "mouse keys"),
     (("ポインターとクリック", "pointing & clicking",
       "pointing and clicking"),
      ("アクセシビリティ", "universal access",
       "accessibility"))),
    (re.compile(r"visual bell|audible bell|視覚ベル|警告音",
                re.I),
     ("視覚ベル", "visual bell", "警告音", "audible bell"),
     (("聞く", "hearing"),
      ("アクセシビリティ", "universal access",
       "accessibility"))),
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


# --------------------------------- Settings panel navigation
#
# Probe 2026-12-17 night (eval/probe_settings_panel.py):
# sidebar rows are n_actions=0; do_action/select_child/
# grab_focus/generate_keyboard_event never switch panels.
# Two routes DO switch, verified by SHOWING markers:
#   GUI:    ctrl+f focuses the (unnamed) search entry,
#           set_text_contents(panel label), Enter switches
#           -- including subpanels with no sidebar Tab stop
#           (calendar).
#   native: CLI deep-link re-invoke / GAction launch-panel
#           (settings-panel:<id> allowlisted spec).
# Search-entry is the GUI route and goes first; the native
# spec is the fallback when search was already tried and
# the panel still has not switched.  Route labelling:
# "settings-search-entry" = GUI, "settings-panel-native"
# = native, never conflated.
# (panel id, ja label, en label, task intent terms)
_SETTINGS_PANELS = (
    ("sound", "サウンド", "sound", ("sound", "サウンド")),
    ("network", "ネットワーク", "network",
     ("network", "wi-fi", "wifi", "ネットワーク")),
    ("bluetooth", "Bluetooth", "bluetooth", ("bluetooth",)),
    ("display", "ディスプレイ", "display",
     ("display", "ディスプレイ")),
    ("power", "電源", "power", ("power", "電源")),
    ("appearance", "外観", "appearance",
     ("appearance", "外観", "color scheme")),
    ("multitasking", "マルチタスク", "multitasking",
     ("multitasking", "マルチタスク")),
    ("notifications", "通知", "notifications",
     ("notifications", "通知")),
    ("search", "検索", "search", ("search settings", "検索設定")),
    ("background", "背景", "background",
     ("background", "背景")),
    ("applications", "アプリケーション", "applications",
     ("applications", "アプリケーション")),
    ("privacy", "プライバシーとセキュリティ", "privacy",
     ("privacy", "プライバシー")),
    ("online-accounts", "オンラインアカウント",
     "online accounts", ("online accounts",)),
    ("sharing", "共有", "sharing", ("sharing", "共有")),
    ("mouse", "マウス", "mouse",
     ("mouse", "touchpad", "マウス", "タッチパッド")),
    ("keyboard", "キーボード", "keyboard",
     ("keyboard", "キーボード")),
    ("color", "カラー", "color", ("color", "カラー")),
    ("printers", "プリンター", "printers",
     ("printer", "printers", "プリンター")),
    ("universal-access", "アクセシビリティ", "accessibility",
     ("accessibility", "universal access", "アクセシビリティ")),
    ("system", "システム", "system", ("system", "システム")),
    ("datetime", "日付と時刻", "date & time",
     ("date & time", "date and time", "datetime", "日付と時刻",
      # Set DO/DP: week-start combo lives on the datetime
      # panel; the subpage route pressed the システム
      # sidebar row, which never switches panels.
      "week start", "first day of the week", "週の始まり",
      # Set DW: clock-format radio pair lives on datetime;
      # without the term the subpage route pressed the
      # システム sidebar row, which never switches panels.
      "clock format", "時刻形式")),
    ("calendar", "カレンダー", "calendar",
     ("calendar", "カレンダー")),
    ("about", "情報", "about", ("about", "情報")),
    ("wellbeing", "ウェルビーイング", "wellbeing",
     ("wellbeing", "well-being", "ウェルビーイング")),
    ("removable-media", "リムーバブルメディア",
     "removable media", ("removable media",)),
    ("children", "子どもの安全", "parental controls",
     ("parental", "children settings")),
)

# Set CQ sidebar fold: known Settings subpage -> host panel.
# CO search-by-claim-label did not jump (subpage labels are
# not search-indexed) and the sidebar walk cannot cross the
# fold to システム.  Host identification is the missing
# step: search / native deep-link to the HOST panel, where
# the subpage entry row is visible for prefs-explore.
# Only subpages whose host is unambiguous on current GNOME
# Settings; unknown claim pages keep the CO search path.
_SUBPAGE_HOST = {
    "リモートデスクトップ": ("system", "システム", "system"),
    "remote desktop": ("system", "システム", "system"),
    "日付と時刻": ("system", "システム", "system"),
    "date & time": ("system", "システム", "system"),
    "地域と言語": ("system", "システム", "system"),
    "region & language": ("system", "システム", "system"),
    "画面ロック": ("privacy", "プライバシーとセキュリティ",
                   "privacy"),
    "screen lock": ("privacy", "プライバシーとセキュリティ",
                    "privacy"),
    "位置情報": ("privacy", "プライバシーとセキュリティ",
                 "privacy"),
    "location": ("privacy", "プライバシーとセキュリティ",
                 "privacy"),
    "ファイル履歴とゴミ箱": (
        "privacy", "プライバシーとセキュリティ", "privacy"),
    "file history & trash": (
        "privacy", "プライバシーとセキュリティ", "privacy"),
    "使用状況と履歴": ("privacy",
                       "プライバシーとセキュリティ", "privacy"),
    "usage & history": ("privacy",
                        "プライバシーとセキュリティ", "privacy"),
}


def _panel_for_task(task):
    """Unique (panel, ja, en) named by the task, or None.

    Conservative: the task must name the panel AND carry a
    settings context ("in the sound settings", サウンド設定),
    so a bare target noun ("turn on night light") never
    triggers panel navigation.  Longest intent term wins;
    a tie across panels declines.
    """
    low = _norm(task)
    if "settings" not in low and "設定" not in task:
        return None
    best = []
    for panel, ja, en, terms in _SETTINGS_PANELS:
        for term in terms:
            if _label_in(term, task) or term in task:
                best.append((len(term), panel, ja, en))
    if not best:
        return None
    best.sort(reverse=True)
    if len(best) > 1 and best[0][0] == best[1][0] \
            and best[0][1] != best[1][1]:
        return None            # ambiguous panels: model
    _, panel, ja, en = best[0]
    return panel, ja, en


def _all_dialog_rows(dp):
    """(key_words, labels) for summary rows + explored rows.

    Set CW: explored_rows carry the dconf-diff-verified
    schema/key identity behind a backend-qualified key
    ("rdp enable"); for identification they are rows like
    any other, only their labels were observed live."""
    for kw, labels in getattr(dp, "rows", ()) or ():
        yield kw, labels
    for kw, labels, _schema, _key in \
            getattr(dp, "explored_rows", ()) or ():
        yield kw, labels


def _panel_for_pack(task, dialog_pages=()):
    """Settings panel named by the pack page claiming the task.

    Set BX (BW seam): fresh Settings tasks name only the
    key ("Turn on scroll at edges in the Settings
    preferences."), never the panel, so _panel_for_task
    declined and main-window arrival never reached the
    target panel -- pack rows existed but were never
    reached.  Setup exploration records which dialog page
    a row lives on; when that page_label is a known
    Settings panel (ja/en label or panel id) and the pack
    row map uniquely claims the task key, the page is the
    arrival target.  Ambiguous panels/keys decline.
    """
    claims = []
    for dp in dialog_pages or ():
        page = core_label(getattr(dp, "page_label", ""))
        panel = next(
            ((pid, ja, en) for pid, ja, en, _t
             in _SETTINGS_PANELS
             if page.casefold() in (core_label(ja).casefold(),
                                    core_label(en).casefold(),
                                    pid)),
            None)
        if panel is None:
            continue
        for kw, _labels in _all_dialog_rows(dp):
            score = _row_key_match(task, kw)
            if score is not None:
                claims.append((score, panel))
    if not claims:
        return None
    top = max(c[0] for c in claims)
    panels = {c[1] for c in claims if c[0] == top}
    return panels.pop() if len(panels) == 1 else None


def _claim_page_for_pack(task, dialog_pages=()):
    """Unique non-panel pack page claiming the task, or None.

    Set CO (CM seam): the pack claims page
    リモートデスクトップ, a subpage of システム below the
    sidebar fold; _panel_for_pack declines (not a panel)
    and the prefs-explore sidebar walk exhausts the ~5
    visible panels without ever revealing システム.
    The claim page label itself is a Settings search
    query: search filters by panel name/keywords, so the
    subpage label jumps to (or filters down to) its host
    panel, where the entry row becomes visible for
    prefs-explore rank 70.  Ambiguous claim pages decline.
    """
    panel_labels = {core_label(x).casefold()
                    for _pid, ja, en, _t in _SETTINGS_PANELS
                    for x in (_pid, ja, en)}
    claims = []
    for dp in dialog_pages or ():
        page = core_label(getattr(dp, "page_label", ""))
        if not page or page.casefold() in panel_labels \
                or page.casefold() in ("general", "一般"):
            continue
        for kw, _labels in _all_dialog_rows(dp):
            score = _row_key_match(task, kw)
            if score is not None:
                claims.append((score, page))
    if not claims:
        return None
    top = max(c[0] for c in claims)
    pages = {c[1] for c in claims if c[0] == top}
    return pages.pop() if len(pages) == 1 else None


def searched_entry_visible(view, claim, history):
    return "key ctrl+f" not in history and bool(
        _core_nodes(view, (claim,), kinds=("btn", "lnk")))


def _inside_claim_subpage(view, claim):
    """Already inside the claiming subpage (set CU).

    CS live probe: entry row is btn リモートデスクトップ(E)
    (n_actions=0, focusable/sensitive/showing/visible,
    aid=remote_desktop_row) and prefs-explore pressed it at
    step 0, landing INSIDE the subpage (grp claim label +
    戻る row, entry gone).  searched_entry_visible then
    read "entry not visible" and host-panel search burned
    5 steps (ctrl+f/set/act/wait/native) navigating away
    from the page already reached.  Back row + claim label
    on a grp/win (not the entry btn itself, which has no
    back row beside it on the host panel) is inside proof.
    """
    claim_cf = core_label(claim).casefold()
    back = any(
        view.pressable(n)
        and core_label(n.label).casefold() in ("戻る", "back")
        for n in view.nodes(("btn",)))
    if not back:
        return False
    return any(
        n.kind in ("grp", "win")
        and core_label(n.label).casefold() == claim_cf
        for n in view.snapshot.walk())


_TARGET_PHRASE_RE = re.compile(
    r"\b(?:turn|switch)\s+(?:on|off)\s+(.+?)\s+in\s+the\s+"
    r".+?\s+settings\b"
    r"|\b(?:enable|disable)\s+(.+?)\s+in\s+the\s+.+?\s+settings\b",
    re.I)
_SETTLE_WAIT_MS = 1200


def _settings_target_phrase(task):
    """Target noun phrase of a Settings toggle task, or None.

    "Turn on sticky keys in the accessibility settings." ->
    "sticky keys".  Conservative: only the explicit
    turn/enable ... in the <panel> settings shape.
    """
    m = _TARGET_PHRASE_RE.search(task or "")
    if not m:
        return None
    phrase = (m.group(1) or m.group(2) or "").strip(" .")
    if not phrase or len(phrase) > 60:
        return None
    return phrase


# Japanese target-label search vocabulary (set T lesson):
# the target phrase parsed from an English task ("sticky
# keys") does not match GNOME Settings search on a ja UI,
# so the search query must be the Japanese row label.
# Two layers, both conservative:
#   phrase table: known Settings row names, exact match;
#   word table: compositional translation, only when every
#     content word is known (one unknown word -> decline,
#     caller falls back to the English phrase).
# Queries are search substrings, deliberately short: GNOME
# search indexes row titles, and a short core term jumps
# even when the full row label carries qualifiers.
_JA_TARGET_PHRASES = {
    "sticky keys": "スティッキーキー",
    "slow keys": "スローキー",
    "mouse keys": "マウスキー",
    "toggle keys": "トグルキー",
    "bounce keys": "バウンスキー",
    "high contrast": "ハイコントラスト",
    "screen reader": "スクリーンリーダー",
    "screen magnifier": "拡大鏡",
    "visual bell": "視覚ベル",
    "audible bell": "警告音",
    "night light": "夜間モード",
    "dark style": "ダーク",
    "light style": "ライト",
    "screen blank": "画面のブランク",
    "automatic screen brightness": "画面の明るさ",
    "screen brightness": "画面の明るさ",
    "ambient light": "周囲光",
    "battery percentage": "バッテリー",
    "show battery percentage": "バッテリー",
    "notification banners": "通知バナー",
    "lock screen notifications": "ロック画面",
    "remember app usage": "アプリの使用状況",
    "app usage": "アプリの使用状況",
    "software usage stats": "ソフトウェアの使用状況",
    "usage stats": "使用状況",
    "recent files": "最近使用したファイル",
    "file history": "ファイルの履歴",
    "hide identity": "個人情報",
    "location services": "位置情報",
    "automatic timezone": "タイムゾーン",
    "two finger scrolling": "2本指スクロール",
    "two-finger scrolling": "2本指スクロール",
    "edge scrolling": "エッジスクロール",
    "natural scroll": "ナチュラルスクロール",
    "natural scrolling": "ナチュラルスクロール",
    "tap to click": "タップでクリック",
    "tap and drag": "タップしてドラッグ",
    "disable while typing": "入力中",
    "middle click emulation": "中クリック",
    "left handed": "左利き",
    "hot corners": "ホットコーナー",
    # Probe 2026-12-18 (multitasking panel): the edge-tiling
    # row is ウィンドウの大きさを変更(W) under スクリーンエッジ,
    # visible chk from entry; タイル表示 matched nothing, so
    # set Z reveal walked past a visible target.
    "edge tiling": "ウィンドウの大きさを変更",
    "dynamic workspaces": "動的ワークスペース",
    "center new windows": "中央",
    "primary paste": "プライマリペースト",
    "locate pointer": "ポインターの位置",
    "clock seconds": "秒",
    "show seconds": "秒",
    "show date": "日付",
    "show weekday": "曜日",
    "week date": "週番号",
    "event sounds": "イベントサウンド",
    "input feedback sounds": "入力フィードバック",
    "volume above 100 percent": "音量",
    "external search": "外部検索",
    "disable external": "外部",
    "status shapes": "オン・オフの形状",
    "show status shapes": "オン・オフの形状",
    "screen keyboard": "スクリーンキーボード",
    "cross hairs": "十字線",
    "show cross hairs": "十字線",
    "dwell click": "ホバークリック",
    "secondary click": "副クリック",
    "cursor blink": "カーソル",
    "text caret": "テキストカーソル",
    "always show text caret": "テキストカーソル",
    "auto maximize": "自動最大化",
    "raise on click": "クリック",
}
_JA_TARGET_WORDS = {
    "accessibility": "アクセシビリティ", "ambient": "周囲光",
    "animations": "アニメーション", "animation": "アニメーション",
    "app": "アプリ", "apps": "アプリ", "automatic": "自動",
    "banner": "バナー", "banners": "バナー",
    "battery": "バッテリー", "bell": "ベル",
    "brightness": "明るさ", "calendar": "カレンダー",
    "click": "クリック", "clock": "時計",
    "contrast": "コントラスト", "cursor": "カーソル",
    "date": "日付", "display": "ディスプレイ",
    "drag": "ドラッグ", "edge": "エッジ",
    "external": "外部", "file": "ファイル", "files": "ファイル",
    "finger": "指", "history": "履歴", "identity": "個人情報",
    "keyboard": "キーボード", "key": "キー", "keys": "キー",
    "light": "ライト", "location": "位置情報",
    "lock": "ロック", "magnifier": "拡大鏡",
    "mouse": "マウス", "natural": "ナチュラル",
    "night": "夜間", "notification": "通知",
    "notifications": "通知", "percentage": "割合",
    "pointer": "ポインター", "power": "電源",
    "primary": "プライマリ", "privacy": "プライバシー",
    "reader": "リーダー", "recent": "最近",
    "remember": "記憶", "screen": "画面",
    "scroll": "スクロール", "scrolling": "スクロール",
    "search": "検索", "seconds": "秒", "sound": "サウンド",
    "sounds": "サウンド", "tap": "タップ",
    "time": "時刻", "timezone": "タイムゾーン",
    "touchpad": "タッチパッド", "trash": "ゴミ箱",
    "two": "2", "usage": "使用状況", "volume": "音量",
    "weekday": "曜日", "window": "ウィンドウ",
    "windows": "ウィンドウ", "workspace": "ワークスペース", "status": "状態",
    "shape": "形状", "shapes": "形状", "caret": "カーソル",
    "blink": "点滅", "dwell": "ドウェル",
    "workspaces": "ワークスペース",
}
_JA_STOPWORDS = {"the", "a", "an", "of", "on", "in", "for",
                 "show", "hide", "enable", "disable"}


def _ja_target_query(phrase):
    """English target phrase -> Japanese Settings search query.

    Exact phrase table first; otherwise compositional word
    translation when every content word is known.  Returns
    None when any content word is unknown, so the caller
    keeps the English phrase rather than searching a
    half-translated guess.
    """
    if not phrase:
        return None
    norm = " ".join(_norm(phrase).replace("-", " ").split())
    hit = _JA_TARGET_PHRASES.get(norm) \
        or _JA_TARGET_PHRASES.get(_norm(phrase))
    if hit:
        return hit
    words = [w for w in norm.split() if w not in _JA_STOPWORDS]
    if not words or any(w not in _JA_TARGET_WORDS for w in words):
        return None
    return "".join(_JA_TARGET_WORDS[w] for w in words)


def _target_visible(view, phrase):
    """True if a node label plausibly is the target control.

    English word containment (en UI) or the Japanese search
    vocabulary term as a label substring (ja UI, set T: the
    English phrase never matches the arrived ja row, so the
    rule kept searching after arrival).
    """
    ja = _ja_target_query(phrase)
    words = [w for w in re.split(r"[^0-9a-z]+", _norm(phrase))
             if len(w) > 2]
    if not words and not ja:
        return False
    for n in view.nodes(("btn", "chk", "sel", "lnk")):
        lab = _norm(core_label(n.label))
        if not lab:
            continue
        if ja and ja in n.label:
            return True
        if words and all(w in lab for w in words):
            return True
    return False


def _settings_panel_rule(task, view, history, dialog_pages=()):
    """Navigate to the task target inside Settings.

    Target-label search jump (set S lesson): searching the
    panel label lands on the panel top, where the target
    toggle is still unreached (subpanel rows).  GNOME
    Settings search indexes subpanel rows, so when the task
    names a target phrase and it is not visible, search the
    target phrase itself; Enter jumps to its subpanel.
    Panel-label search remains the fallback shape when no
    target phrase parses.

    Switch settle detection: after Enter / the native
    deep-link, the snapshot may still show the old panel
    for a step.  Emit one settle wait (marker amount)
    before declaring the switch failed / declining, so the
    next decision reads a settled tree instead of firing
    the native fallback (or the model) on a stale panel.

    State machine: key ctrl+f -> set search entry -> key
    Enter -> wait settle -> native fallback once -> wait
    settle -> decline (no loop).
    """
    if not _settings_context(view) or _NEGATION.search(task):
        return None
    # Set CA: pack claim wins over a panel term that is
    # merely part of the target phrase (BZ titlebar-uses-
    # system-font: "system" routed to the system panel,
    # never 外観 where the pack row lives).
    found = _panel_for_pack(task, dialog_pages) \
        or _panel_for_task(task)
    # Set CO: no panel, but the pack claims a subpage
    # (リモートデスクトップ under システム, below the
    # sidebar fold in CM).  Search the claim page label
    # itself; panel=None marks no native deep-link exists
    # for a subpage, so failure declines to explore.
    _subpage_search = False
    _host_mapped = False
    if found is None:
        # Only GNOME Settings itself: app prefs dialogs
        # (Ptyxis プロファイル, Chewing) also claim non-panel
        # pages and are titled 設定, but have no Settings
        # search.  Task must name Settings and the snapshot
        # must show sidebar panels (or search already open).
        _sidebar_seen = len(
            {core_label(n.label)
             for n in view.nodes(("btn", "lnk"))}
            & set(_SETTINGS_SIDEBAR))
        if not re.search(r"in the Settings\b|Settings "
                         r"preferences|GNOME Settings", task) \
                or (_sidebar_seen < 2
                    and "key ctrl+f" not in history):
            return None
        _claim = _claim_page_for_pack(task, dialog_pages)
        if _claim is None:
            return None
        if _inside_claim_subpage(view, _claim):
            return None    # CU: already inside; interior owns
        _host = _SUBPAGE_HOST.get(
            core_label(_claim).casefold())
        if _host is not None:
            # Set CQ: host panel identification crosses the
            # sidebar fold (search host label, native
            # deep-link fallback); entry row then belongs
            # to prefs-explore rank 70.
            if not searched_entry_visible(view, _claim, history):
                found = _host
                _host_mapped = True
            else:
                return None
        else:
            found = (None, _claim, _claim)
            _subpage_search = True
    panel, ja, en = found
    titles = {core_label(w.label)
              for w in view.snapshot.windows}
    # Set BX index-on-battery: a checked chk carrying the
    # panel word (検索 toggle in the header) read as "on
    # the search panel" and arrival stopped after ctrl+f.
    # Only a sidebar btn/lnk row proves the current panel.
    on_panel = core_label(ja) in titles \
        or core_label(en) in titles \
        or any(n.checked is True
               for n in _core_nodes(view, (ja, en),
                                    kinds=("btn", "lnk")))
    phrase = _settings_target_phrase(task)
    # Set T: the English phrase does not jump on a ja UI;
    # search the Japanese row-label vocabulary term when
    # one is known, English phrase only as fallback.
    ja_query = (_ja_target_query(phrase) or phrase) \
        if phrase else None
    searched = "key ctrl+f" in history
    def _was_set(q):
        return bool(q) and any(
            h.startswith("set ") and f'"{q}"' in h
            for h in history)
    # A visible search-result row label contains the query,
    # which _target_visible reads as "target arrived" and
    # would flip the query back to the panel label before
    # the result is selected (set U bouncekeys raw-absent).
    # A pending query confirmation therefore pins the query.
    if _subpage_search:
        # Query is the claim page label, never the target
        # phrase (row labels are not search-indexed, W).
        use_target, query = False, ja
        # Entry row already visible (host panel reached):
        # prefs-explore rank 70 owns pressing it.  After
        # ctrl+f the same label is a search result row,
        # which _confirm_search must select instead.
        if not searched and _core_nodes(
                view, (ja,), kinds=("btn", "lnk")):
            return None
    elif _host_mapped:
        # Search the host label, never the target phrase:
        # row labels are not indexed and the entry row is
        # reached from the host panel interior.
        use_target, query = False, ja
    elif _was_set(ja_query):
        use_target, query = True, ja_query
    elif _was_set(ja) and not phrase:
        use_target, query = False, ja
    else:
        use_target = bool(phrase) and not _target_visible(
            view, phrase)
        query = ja_query if use_target else ja
    if on_panel and not use_target and not _was_set(query):
        return None
    rule = ("settings-target-search" if use_target
            else "settings-search-entry")
    rev = view.snapshot.rev
    query_set = _was_set(query)
    # Result-row selection counts as confirmation, like
    # Enter: an act after the search opened (ids churn, so
    # position in history is the guard, not the target id).
    _after_search = history[history.index("key ctrl+f") + 1:] \
        if searched else []
    result_acted = any(
        h.startswith("act ") for h in _after_search)
    entered = result_acted or (
        query_set and "key Enter" in history)
    settled = f"wait {_SETTLE_WAIT_MS}" in history
    native_done = any(
        h.startswith("native settings-panel:") for h in history)
    if native_done:
        if not settled:
            return _hit("settings-switch-settle",
                        [Action("wait", rev,
                                amount=_SETTLE_WAIT_MS)],
                        "native panel switch issued; wait for "
                        "the panel to settle before deciding",
                        task, view)
        return None
    if entered and on_panel and phrase \
            and _target_visible(view, phrase):
        return None    # arrived: toggle rule/model owns it
    if entered and on_panel and not phrase:
        # Set BX: panel-label search landed on the panel;
        # the interior (dialog-row / explore) owns the row,
        # not a redundant native deep-link to the same panel.
        return None
    if entered:
        if not settled:
            return _hit("settings-switch-settle",
                        [Action("wait", rev,
                                amount=_SETTLE_WAIT_MS)],
                        f"search for {query} confirmed; wait "
                        "for the switch to settle before "
                        "declaring it failed",
                        task, view)
        if panel is None:
            # Subpage search settled without arrival:
            # no native deep-link for a subpage; decline
            # to the sidebar walk / explore.
            return None
        # Settled and still not there: native deep-link once.
        action = native_panel_action(rev, panel)
        return _hit("settings-panel-native", [action],
                    f"search-entry did not switch to {ja}; "
                    f"native settings-panel:{panel} deep link",
                    task, view)
    def _result_row():
        """Unique search-result row for the query, or None.

        GNOME Settings search lists matching rows (btn/lnk,
        focusable list items) under the entry; Enter alone
        did not jump to subpanel rows (set U).  Select the
        row whose label carries the query instead.  Sidebar
        panel rows are excluded (they are not results), an
        exact core-label match outranks substring matches,
        and ambiguity declines to the Enter fallback.
        """
        panel_labels = {core_label(x) for _p, _ja, _en, _t
                        in _SETTINGS_PANELS
                        for x in (_ja, _en)}
        cands = [n for n in view.nodes(("btn", "lnk"))
                 if view.pressable(n) and not n.destructive
                 and query in n.label
                 and core_label(n.label) not in panel_labels]
        exact = [n for n in cands
                 if core_label(n.label) == core_label(query)]
        pool = exact or cands
        return pool[0] if len(pool) == 1 else None

    def _confirm_search():
        # Probe (set W): GNOME Settings search only filters
        # the sidebar by panel name/keywords; subpanel row
        # labels are not indexed, so no result rows exist.
        # Enter with no match does nothing, and a keyword
        # match on another panel (状態 -> 電源 description)
        # mis-navigates.  Confirm only when the target panel
        # row survived filtering; otherwise native fallback.
        row = _result_row()
        if row is not None:
            return _hit(
                "settings-search-result",
                [Action("act", rev, target=row.id)],
                f"select Settings search result {row.label} "
                f"for {query}", task, view)
        if panel is None:
            # Subpage-label search: Enter activates the
            # first filtered match (host panel), exposing
            # the entry row for prefs-explore.
            return _hit(rule, [Action("key", rev, arg="Enter")],
                        f"confirm Settings search for {query}",
                        task, view)
        panel_rows = {core_label(n.label)
                      for n in view.nodes(("btn", "lnk"))}
        if core_label(ja) in panel_rows or \
                core_label(en) in panel_rows:
            return _hit(rule, [Action("key", rev, arg="Enter")],
                        f"confirm Settings search for {query}",
                        task, view)
        action = native_panel_action(rev, panel)
        return _hit("settings-panel-native", [action],
                    f"search for {query} left no {ja} panel "
                    "row (row labels are not indexed); native "
                    f"settings-panel:{panel} deep link",
                    task, view)
    if searched and query_set:
        return _confirm_search()
    if searched:
        cands = [n for n in view.nodes(("txt",))
                 if view.usable(n)
                 and core_label(n.label) in ("", "検索", "search")]
        if len(cands) != 1:
            if panel is None:
                return None
            action = native_panel_action(rev, panel)
            return _hit("settings-panel-native", [action],
                        f"no unique Settings search entry; "
                        f"native settings-panel:{panel}",
                        task, view)
        node = cands[0]
        if _norm(node.value) == _norm(query):
            return _confirm_search()
        return _hit(rule,
                    [Action("set", rev, target=node.id,
                            arg=query)],
                    f"type {query} into Settings search entry",
                    task, view)
    return _hit(rule, [Action("key", rev, arg="ctrl+f")],
                f"open Settings search to reach {query} "
                "(sidebar rows are not AT-SPI pressable)",
                task, view)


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
    # Schema-context disambiguation (set V): pack intent
    # "lock screen" (break-reminders.eyesight) misfired on a
    # notifications task.  Rank every candidate (built-in +
    # pack) by schema context named in the task, then by
    # longest matched intent term; skip a bare-key match when
    # the task names a different schema/panel context.
    _CTX = {"notifications": ("notification", "通知"),
            "sound": ("sound", "サウンド"),
            "mouse": ("mouse", "マウス"),
            "touchpad": ("touchpad", "タッチパッド"),
            "keyboard": ("keyboard", "キーボード"),
            "eyesight": ("eye", "eyesight", "休憩", "目"),
            "movement": ("movement", "move", "運動"),
            "screensaver": ("screensaver", "screen saver",
                            "スクリーンセーバー"),
            "privacy": ("privacy", "プライバシー"),
            "power": ("power", "電源"),
            "interface": ("appearance", "interface", "外観")}
    def _ctx_words(schema):
        tail = schema.rsplit(".", 1)[-1]
        return _CTX.get(tail, (tail,))
    def _rank(st):
        match = max((len(t) for t in st.intent_terms
                     if t.casefold() in low), default=0)
        ctx = any(w in low for w in _ctx_words(st.schema))
        return (ctx, match)
    named_ctx = {tail for tail, words in _CTX.items()
                 if any(w in low for w in words)}
    ordered = sorted(
        list(DEFAULT_NATIVE_SETTINGS) + list(pack_settings),
        key=_rank, reverse=True)
    for setting in ordered:
        matched = [t for t in setting.intent_terms
                   if t.casefold() in low]
        if not matched:
            continue
        tail = setting.schema.rsplit(".", 1)[-1]
        bare = setting.key.replace("-", " ")
        if (max(matched, key=len).casefold() == bare
                and named_ctx and tail not in named_ctx):
            continue  # bare key, task names another context
        off = bool(_TOGGLE_OFF_RE.search(task))
        on = bool(_TOGGLE_ON_RE.search(task))
        # Explicit "turn/switch on|off" wins over polarity
        # words inside the key name itself: "turn on
        # microphone disable" (set Z) matched both on and
        # disable->off and declined forever.
        explicit = re.search(
            r"\b(?:turn|switch)\s+(on|off)\b", task, re.I)
        if explicit:
            on = explicit.group(1).casefold() == "on"
            off = not on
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



def _reveal_walk_state(task, view, history):
    """Settings toggle reveal state, or None.

    Set Y lesson: reveal fired, then menu-open flipped a
    wrong chk after the bounded Tab walk, and in other tasks
    menu/model steps took over before reveal was eligible.
    This state lets menu-family rules stand down while a
    reveal walk is in progress or just finished with the
    target still absent, and lets the flip rule identify
    the target by focus after the walk.
    """
    if not _settings_context(view):
        return None
    phrase = _settings_target_phrase(task)
    if not phrase:
        return None
    off = bool(_TOGGLE_OFF_RE.search(task))
    on = bool(_TOGGLE_ON_RE.search(task))
    if off == on:
        return None
    ja = _ja_target_query(phrase)
    words = [w for w in re.split(r"[^0-9a-z]+", _norm(phrase))
             if len(w) > 2]
    def matches(n):
        lab = _norm(core_label(n.label))
        return bool((ja and ja in n.label) or
                    (words and all(w in lab for w in words)))
    chks = [n for n in view.nodes(("chk",)) if view.usable(n)]
    tabs = sum(1 for h in history if h == "key Tab")
    arrived = any(h.startswith(("act ", "chk ", "native ",
                                 "key Enter", "key ctrl+f",
                                 "set ", "wait "))
                  for h in history)
    return {"phrase": phrase, "ja": ja, "words": words,
            "want": on, "chks": chks, "tabs": tabs,
            "arrived": arrived,
            "target_present": any(matches(n) for n in chks),
            "matches": matches}


def _reveal_owns(task, view, history):
    """True while reveal/flip, not menu exploration, owns."""
    st = _reveal_walk_state(task, view, history)
    if st is None or st["target_present"]:
        return False
    if st["tabs"] >= 3:
        return True        # walk in progress / just finished
    return bool(st["arrived"] and (st["chks"] or any(
        n.role == "scroll bar" for n in view.nodes(("scr",)))))


def _visible_toggle_flip_rule(task, view, history):
    """Flip a visible Settings switch the task names.

    Toggle-flip probe 2026-12-18 (dynabook): the inner switch
    (n_actions=1, action "toggle") flips via do_action, and
    Tab walk + Enter flips too; grab_focus is refused on
    switch/row/subpage button alike and Space does not flip.
    Live resolution already ranks the inner switch above the
    dead outer twin (-n_actions), so emitting chk on the
    unique visible target switch is the whole execution
    layer.  Sets S-W never emitted it: panel arrival worked,
    then menu-open/shortcut rules burned the budget.
    Conservative: explicit turn/enable phrase, unique chk
    whose label matches the ja vocab term or every English
    content word, polarity unambiguous.
    """
    if not _settings_context(view):
        return None
    phrase = _settings_target_phrase(task)
    if not phrase:
        return None
    off = bool(_TOGGLE_OFF_RE.search(task))
    on = bool(_TOGGLE_ON_RE.search(task))
    if off == on:
        return None
    want = on
    ja = _ja_target_query(phrase)
    words = [w for w in re.split(r"[^0-9a-z]+", _norm(phrase))
             if len(w) > 2]
    cands = []
    for n in view.nodes(("chk",)):
        if not view.usable(n) or n.destructive:
            continue
        lab = _norm(core_label(n.label))
        if (ja and ja in n.label) or \
                (words and all(w in lab for w in words)):
            cands.append(n)
    tabs = sum(1 for h in history if h == "key Tab")
    if len(cands) > 1:
        focused = [n for n in cands if n.focused]
        if len(focused) == 1:
            cands = focused
    if not cands and tabs >= 2:
        # Post-walk identification: focus landed on the
        # target row but its label only partially matches
        # the vocab term (qualifiers / subtitle split).
        # A unique focused chk sharing a ja substring or
        # at least half the English words is the target;
        # an unfocused partial match never fires.
        partial = []
        for n in view.nodes(("chk",)):
            if not view.usable(n) or n.destructive \
                    or not n.focused:
                continue
            lab = _norm(core_label(n.label))
            ja_hit = bool(ja and len(ja) >= 2 and any(
                ja[i:i+2] in n.label
                for i in range(len(ja) - 1)))
            word_hits = sum(1 for w in words if w in lab)
            if ja_hit or (words and word_hits * 2 >= len(words)):
                partial.append(n)
        if len(partial) == 1:
            cands = partial
    if len(cands) > 1:
        # Same-name chk twins (AD/AF Text Editor: menu check
        # item + prefs check box, same label and state, bound
        # to one setting): flipping either flips the backend,
        # so pick deterministically instead of declining into
        # a live-resolution ambiguity refusal.  Differing
        # states are genuinely ambiguous: decline.
        if len({(core_label(c.label).casefold(), c.checked)
                for c in cands}) != 1:
            return None
        cands.sort(key=lambda c: (
            core_label(view.window[c.id].label).casefold()
            not in _PREFS_TITLES,
            not view.window[c.id].focused, c.id))
    if not cands:
        return None
    node = cands[0]
    if node.checked is want:
        return _done(task, view, "settings-toggle-flip",
                     f"{node.label} already "
                     f"{'on' if want else 'off'}")
    if f"chk {node.id} {'on' if want else 'off'}" in history:
        return None        # already flipped once; no loop
    return _hit("settings-toggle-flip",
                [Action("chk", view.snapshot.rev,
                        target=node.id,
                        arg="on" if want else "off")],
                f"visible switch {node.label} flips via "
                "inner-switch do_action", task, view)


def _settings_scroll_reveal_rule(task, view, history):
    """Reveal a below-fold Settings toggle (set X wall).

    Probe 2026-12-18 (ポインターとクリック subpage): the
    target switch is raw+SHOWING from entry and Tab focus
    reaches it (focus scrolls it into view), but it sat
    below the fold and out of the pruned snapshot, so the
    flip rule could not fire and menu-open burned budget.
    Two reveal steps, one per snapshot so the flip rule
    re-evaluates after each: (1) a real scroll-bar scr node
    (role "scroll bar", never a slider) not yet at max is
    scrolled to max once; (2) bounded Tab walk (<=12),
    focus movement being the scroll-into-view mechanism.
    Conservative: Settings context, explicit toggle
    polarity, target chk absent, some chk already visible
    (panel/subpage arrival), arrival evidence in history.
    """
    if not _settings_context(view):
        return None
    phrase = _settings_target_phrase(task)
    if not phrase:
        return None
    off = bool(_TOGGLE_OFF_RE.search(task))
    on = bool(_TOGGLE_ON_RE.search(task))
    if off == on:
        return None
    ja = _ja_target_query(phrase)
    words = [w for w in re.split(r"[^0-9a-z]+", _norm(phrase))
             if len(w) > 2]
    chks = [n for n in view.nodes(("chk",)) if view.usable(n)]
    if not chks and not any(
            n.role == "scroll bar"
            for n in view.nodes(("scr",))):
        return None            # not arrived yet
    for n in chks:
        lab = _norm(core_label(n.label))
        if (ja and ja in n.label) or \
                (words and all(w in lab for w in words)):
            return None        # visible; flip rule owns it
    arrived = any(h.startswith(("act ", "chk ", "native ",
                                 "key Enter"))
                  for h in history)
    if not arrived:
        return None
    rev = view.snapshot.rev
    bars = [n for n in view.nodes(("scr",))
            if n.role == "scroll bar"
            and n.scroll_max > n.scroll
            and view.eff.get(n.id)]
    for bar in bars:
        if not any(h.startswith(f"scr {bar.id} ")
                   for h in history):
            return _hit(
                "settings-scroll-reveal",
                [Action("scr", rev, target=bar.id,
                        amount=bar.scroll_max, absolute=True)],
                "target toggle below fold; scroll bar to max "
                "to reveal it", task, view)
    tabs = sum(1 for h in history if h == "key Tab")
    if tabs >= 12:
        return None            # bounded walk; model next
    return _hit("settings-scroll-reveal",
                [Action("key", rev, arg="Tab")],
                "target toggle below fold; Tab walk scrolls "
                "rows into view", task, view)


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
        if not cands and not dark and not re.search(
                r"prefer-light", task, re.I):
            # ja GNOME Appearance offers デフォルト / ダーク --
            # probe 2026-12-19 (set DW): デフォルト sets
            # color-scheme='default', NOT 'prefer-light', so
            # an exact prefer-light task has no GUI row and
            # must decline here instead of pressing it.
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
        schema, key, on_value, off_value = native
        if key == "night-light-enabled" and re.search(
                r"schedule|automatic|temperature|"
                r"スケジュール|自動|色温度", task, re.I):
            # Schedule/temperature are different settings from
            # the night-light on/off toggle; never native-set
            # night-light-enabled for them.
            continue
        want = not bool(off_re.search(task))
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
    # Clock format: option button or sel.  This branch
    # only ever selects 24-hour, so an explicit 12h task
    # must not enter it (set DW: it pressed 24時制 for a
    # 12h task; value-control radio-pair owns both poles).
    if re.search(r"clock format|24-hour|24時制|24時間|time format",
                 task, re.I) and not re.search(
                     r"\b12h\b|12-hour|午前", task, re.I):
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



def _anchored_fields_rule(task, view, history):
    """Multi-field set where a value is itself a sentence.

    "set File name to report.md and Body to Weekly report.
    Status: green. then Save." -- clause splitting cuts the
    Body value at its internal period, the desired-state rule
    declines, and the model truncates the value the same way
    (editor-report regression, practical-v2 10/12).  Anchor on
    the field labels instead: each value runs until the next
    "and <Label> to" anchor or the trailing named commit, so
    periods/colons inside a value survive.  Narrow on purpose:
    a named commit is required and at least one value must
    contain a sentence break, else _desired_rule owns it.
    """
    if "?" in task or _NEGATION.search(task):
        return None
    m = re.search(r"\bthen\s+(save|apply|submit)\.?\s*$",
                  task.strip(), re.I)
    if not m:
        return None
    commit_verb = m.group(1).casefold()
    body = task.strip()[:m.start()].rstrip()
    anchors = []
    for node in view.nodes(("txt",)):
        if not view.usable(node) or len(_norm(node.label)) < 2:
            continue
        pat = re.compile(
            r"\b(?:set|and)\s+" + re.escape(node.label) +
            r"\s+to\s+", re.I)
        for hit in pat.finditer(body):
            anchors.append((hit.start(), hit.end(), node))
    if not anchors:
        return None
    anchors.sort(key=lambda a: a[0])
    # One anchor per field, no overlaps.
    seen = set()
    for start, end, node in anchors:
        if node.id in seen:
            return None
        seen.add(node.id)
    if len(anchors) > 5:
        return None
    # Prefix before the first anchor is context only
    # ("In the editor "), never another instruction.
    prefix = body[:anchors[0][0]].strip()
    if len(prefix.split()) > 6 or re.search(
            r"\b(set|press|click|open|delete|remove)\b",
            prefix, re.I):
        return None
    desired = []
    for i, (start, end, node) in enumerate(anchors):
        stop = anchors[i + 1][0] if i + 1 < len(anchors) \
            else len(body)
        value = body[end:stop].strip()
        value = re.sub(r"\s+(and|then)$", "", value).strip()
        if not value or len(value) > 500:
            return None
        desired.append((node, value))
    if not any(". " in v for _, v in desired):
        return None     # no sentence value: desired rule owns it
    labels = _COMMIT_VERBS[commit_verb]
    exact = [n for n in view.nodes(("btn",))
             if view.pressable(n) and not n.destructive
             and core_label(n.label) in labels]
    if len(exact) != 1:
        return None
    commit_node = exact[0]
    windows = {view.window[n.id].id for n, _ in desired}
    windows.add(view.window[commit_node.id].id)
    if len(windows) > 1:
        return None
    mismatched = [(n, v) for n, v in desired if n.value != v]
    commit_done = any(
        h.startswith(f"act {commit_node.id}")
        for h in history)
    if not mismatched:
        if commit_done:
            return _done(task, view, "already-satisfied",
                         "anchored field values already match "
                         "and the named commit already applied")
        return _hit("commit-only",
                    [Action("act", view.snapshot.rev,
                            target=commit_node.id)],
                    "anchored values already match; task names "
                    "the commit", task, view)
    if commit_done:
        return None     # committed with wrong values: model
    actions = [Action("set", view.snapshot.rev, target=n.id,
                      arg=v) for n, v in mismatched]
    actions.append(Action("act", view.snapshot.rev,
                          target=commit_node.id))
    return _hit("anchored-fields", actions,
                f"{len(mismatched)} anchored field(s) differ; "
                "sentence values kept whole", task, view)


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
    # post-N: settings panel nouns for transition-map matching
    "privacy": ("プライバシー", "privacy"),
    "calendar": ("カレンダー", "calendar"),
    "location services": ("位置情報", "location services"),
    "recent files": ("最近使ったファイル", "最近のファイル",
                     "recent files"),
    "trash": ("ゴミ箱", "trash"),
    "timezone": ("タイムゾーン", "timezone", "time zone"),
    "week date": ("週番号", "week date", "weekdate"),
    "automount": ("自動マウント", "automount"),
    "about": ("情報", "about"),
    # post-AB: app-preference nouns (arrival worked, target
    # toggle label was not in the lexicon: 行番号/シャッター音)
    "line numbers": ("行番号", "line numbers"),
    "line number": ("行番号", "line number"),
    "shutter": ("シャッター", "shutter"),
    "sound": ("サウンド", "音", "sound"),
    "thousands": ("桁区切り", "桁", "thousands"),
    "separator": ("区切り", "separator"),
    "hidden": ("隠しファイル", "隠し", "hidden"),
    "measurement": ("測量単位", "測定単位", "単位",
                    "measurement"),
    "metric": ("メートル法", "メートル", "metric"),
    "bell": ("ベル", "警告音", "bell"),
    "bits": ("ビット", "bits"),
    "network speed": ("ネットワーク速度", "network speed"),
    "notification": ("通知", "notification"),
    "notifications": ("通知", "notifications"),
    "notify": ("通知", "notify"),
    "link": ("リンク", "link"),
    "create": ("作成", "create"),
    "zeroes": ("ゼロ", "zeroes", "zeros"),
    "zeros": ("ゼロ", "zeros"),
    "snippets": ("スニペット", "snippets"),
    "snippet": ("スニペット", "snippet"),
    "free apps": ("フリー", "free apps"),
    "properties": ("プロパティ", "properties"),
    "visual bell": ("視覚ベル", "visual bell"),
    # post-AC: prefs-dialog interior nouns (subpage/below-fold
    # targets); generic ja renderings of preference key nouns
    "sidebar": ("サイドバー", "sidebar"),
    "restore": ("復元", "restore"),
    "session": ("セッション", "session"),
    "spelling": ("スペルチェック", "スペル", "spelling"),
    "spellcheck": ("スペルチェック", "スペル", "spellcheck"),
    "highlight": ("ハイライト", "強調", "highlight"),
    "current line": ("現在の行", "current line"),
    "margin": ("マージン", "余白", "margin"),
    "smooth": ("滑らか", "スムーズ", "smooth"),
    "geolocation": ("位置情報", "geolocation"),
    "week": ("週", "week"),
    "ratings": ("評価", "レーティング", "ratings"),
    "rating": ("評価", "レーティング", "rating"),
    # post-AH: arrived prefs dialog, target chk visible, but
    # its noun was not in the lexicon (wrap/adblock/kill), so
    # toggle-noun declined and the model burned max_steps.
    # Generic ja/en renderings of preference key nouns.
    "grid": ("グリッド", "grid"),
    "wrap": ("折り返す", "折り返し", "wrap"),
    "wrapping": ("折り返す", "折り返し", "wrapping"),
    "adblock": ("広告", "advertisements", "adblock"),
    "advertisements": ("広告", "advertisements"),
    "kill": ("終了", "強制停止", "kill"),
    "dialog": ("ダイアログ", "dialog"),
    "reverse": ("逆順", "逆", "reverse"),
    "logout": ("ログアウト", "logout"),
    "inhibit": ("抑制", "inhibit"),
    "nonfree": ("非フリー", "プロプライエタリ", "nonfree",
                "proprietary"),
}
# Labels so generic (app-name nouns) that a visible match does
# NOT mean the named target is on screen: unknown-B scan/sysmon
# never opened the menu because スキャン/プロセス tabs matched.
_GENERIC_LABELS = {"スキャン", "scan", "地図", "マップ", "map",
                   "カメラ", "camera", "プロセス", "process",
                   "検索", "search", "追加", "add", "コピー",
                   "copy", "設定", "settings", "表示", "view",
                   "環境設定", "preferences"}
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
    # Post-AB Calculator: core_label("f(x)") == "f" and
    # "f" in "preferences" made toggle-noun press f(x) twice,
    # blocking preferences arrival.  A short core contained in
    # a fragment is not a match; fragment-in-label still is
    # (音 in シャッター音).
    return any(core and (x in core or core == x
                         or (len(core) >= 3 and core in x)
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
    if _reveal_owns(task, view, history):
        return None
    toggles = {t.id for t in _menu_toggles(view)}
    cands = [n for n in view.nodes(("chk",))
             if n.id not in toggles and view.pressable(n)
             and not n.destructive
             and _label_matches_task(n, task, specific=True)]
    if len(cands) > 1:
        # Same-name chk twins (AD/AF Text Editor: menu check
        # item + prefs check box, same label and state, bound
        # to one setting): flipping either flips the backend,
        # so pick deterministically instead of declining into
        # a live-resolution ambiguity refusal.  Differing
        # states are genuinely ambiguous: decline.
        if len({(core_label(c.label).casefold(), c.checked)
                for c in cands}) != 1:
            return None
        cands.sort(key=lambda c: (
            core_label(view.window[c.id].label).casefold()
            not in _PREFS_TITLES,
            not view.window[c.id].focused, c.id))
    if not cands:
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


def _generic_menu_rule(task, view, history, rule_history=(), dialog_pages=()):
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
    if _reveal_owns(task, view, history):
        return None
    if _prefs_arrived(view, dialog_pages):
        # Set AT: gtk-action dialog arrived (Preferences window
        # with rows in snapshot) but target row is on another
        # page; opening the main menu behind the dialog
        # derailed every Web pack task.  Prefs-explore/model
        # own the dialog interior.
        return None
    if list(rule_history).count("generic-menu-open") >= 1:
        return None      # id renumbering defeats the id guard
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


def _menu_item_rule(task, view, history, rule_history=(), dialog_pages=()):
    """Press a visible menu item matching the task nouns.

    After generic-menu-open (or any open menu: a checked menu
    toggle), an item whose label matches lexicon nouns is the
    deterministic next step (設定/環境設定, 夜間モード, 壁紙…).
    chk items get desired on/off from turn on/off phrasing;
    btn items are pressed once (history-guarded).  Requires an
    open menu so ordinary screens keep desired-rule semantics.
    """
    if _reveal_owns(task, view, history):
        return None
    if _prefs_arrived(view, dialog_pages):
        # Set AU: menu items behind an arrived prefs dialog
        # derail the interior exploration; prefs-explore /
        # toggle-noun own the dialog.
        return None
    if list(rule_history).count("menu-item") >= 2:
        return None      # reopened-menu press loop (AD-AF)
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
    # Readiness/empty separation (post-AK): an explicitly
    # not-ready snapshot (no-window / shell-only /
    # dialog-empty) is a loading state, not an observed empty
    # UI.  Wait boundedly (3x) before any model decode, even
    # with nothing tried yet and even if chrome controls
    # (close) are usable; native rules earlier in match_rule
    # already had their chance, so this never blocks a
    # decode-0 native pass.  A merely target-absent ready
    # snapshot keeps the old once-after-action behaviour.
    readiness = getattr(view.snapshot, "readiness", "ready")
    waits = sum(1 for h in history if h.startswith("wait "))
    if readiness != "ready":
        if waits >= 3:
            return None
        return _hit("empty-snapshot-wait",
                    [Action("wait", view.snapshot.rev,
                            amount=1500)],
                    f"snapshot readiness={readiness}; wait "
                    "for the app/dialog to finish loading "
                    "instead of operating an empty shell",
                    task, view)
    if len(usable) > 0:
        return None
    if waits:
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


_PREFS_TITLES = ("設定", "環境設定", "preferences", "settings")
# Set AZ: terminal-class apps name the preferences entry by
# the profile it edits (Ptyxis menu: プロファイルを編集,
# probe-verified 2026-12-18; app.preferences also exists but
# the AY pack carried no gtk-action seed, so arrival hunted
# a 設定 item that is not in the menu).  Entry labels only --
# dialog titles stay _PREFS_TITLES.
_PREFS_ENTRY_LABELS = _PREFS_TITLES + (
    "プロファイルを編集", "edit profile",
    "プロファイル設定", "profile settings")


def _pack_window_hints(dialog_pages=()):
    return tuple(h.strip().casefold()
                 for dp in dialog_pages
                 for h in str(getattr(dp, "window", "")).split(",")
                 if h.strip())


_IDENTITY_GENERIC = {"org", "gnome", "freedesktop", "app",
                     "application", "setup", "preferences",
                     "settings"}


def _identity_tokens(text):
    return {t for t in re.findall(r"[a-z0-9]+",
                                  str(text or "").casefold())
            if len(t) >= 3 and t not in _IDENTITY_GENERIC}


def _identity_matches(identity, *hints) -> bool:
    """App identity vs pack hint / bus name / schema (set BF).

    Empty Web/Maps snapshots carry the application name
    (epiphany / gnome-maps) but no window title, while pack
    hints are localised titles (ウェブ / マップ) and bus names
    are reverse-DNS (org.gnome.Epiphany).  Match on normalised
    substring either way (ja titles) or on a shared specific
    token (epiphany, maps, contacts); generic tokens
    (org/gnome/app) never identify an app by themselves.
    """
    ident = _norm(str(identity or ""))
    if not ident:
        return False
    ident_tok = _identity_tokens(ident)
    for hint in hints:
        h = _norm(str(hint or ""))
        if not h:
            continue
        if h in ident or ident in h:
            return True
        if ident_tok & _identity_tokens(h):
            return True
    return False


def _snapshot_apps(view):
    return tuple(getattr(view.snapshot, "apps", ()) or ())


_SIDEBAR_TAB_ROLES = ("page tab", "list item", "tree item")
_SIDEBAR_TAB_EXCLUDE = (
    "検索", "search", "メニュー", "menu", "ヘルプ", "help",
    "について", "about", "閉じる", "close", "戻る", "back",
    "保存", "save", "適用", "apply", "キャンセル", "cancel",
    "追加", "add", "削除", "delete", "remove", "ok")


def _sidebar_page_tabs(view, nodes):
    """Sidebar page tabs of a setup dialog (set BP).

    Typing Booster (set BO) arrives on a page with no chk
    rows at all: only noact sidebar page tabs
    (辞書と入力メソッド/オプション/外見...) plus a close
    button, so the >=2 chk/sel arrival shape never held,
    prefs-explore/dialog-row never fired, and the model
    closed the window.  Labelled enabled page-tab /
    list-item / tree-item btns are the walkable pages;
    commit/close/search labels are not pages.
    """
    return [n for n in nodes
            if n.kind == "btn"
            and (n.role in _SIDEBAR_TAB_ROLES
                 or (n.role in ("", "button") and n.focusable
                     and 2 <= len(core_label(n.label)) <= 24))
            and n.label and not n.destructive
            and view.eff.get(n.id)
            and core_label(n.label).casefold()
            not in _SIDEBAR_TAB_EXCLUDE]


def _prefs_dialog_windows(view, dialog_pages=()):
    """Preferences dialog windows present in the snapshot.

    Broader than the old pressable-controls test (set AU:
    dialog arrived with rows, yet generic-menu-open /
    preferences-arrival still fired 4+6 times because the
    arrived test missed snapshots whose rows were not
    pressable yet).  A prefs-titled window carrying any
    chk/sel row, or any pressable control, is an arrived
    dialog: its interior owns the task, menus behind it
    do not.
    """
    out = []
    # Set AV trajectory: the prefs dialog is a win node
    # nested inside the main window (win w2 under win w1),
    # not a top-level snapshot window -- top-level-only
    # detection read "dialog never arrived" while the
    # dialog rows were in the snapshot, so explore fired
    # 0 times and menu rules kept the step.
    hints = _pack_window_hints(dialog_pages)
    for w in view.snapshot.walk():
        if w.kind != "win":
            continue
        title = core_label(w.label).casefold()
        titled = any(t in title for t in _PREFS_TITLES)
        hinted = any(h in title for h in hints)
        # Set BX: after panel arrival the GNOME Settings
        # window title becomes the panel name (プライバシー
        # とセキュリティ), which carries neither a prefs
        # title nor the pack window hint (設定), so
        # dialog-row/explore read "not arrived" on exactly
        # the panel they navigated to.  A sidebar-panel
        # title plus a Settings pack hint is arrival proof;
        # without the hint a lone 外観-titled app dialog
        # must not count as Settings.
        settings_panel = (
            title in {core_label(s).casefold()
                      for s in _SETTINGS_SIDEBAR}
            and any(h in ("設定", "settings",
                          "gnome-control-center",
                          "control-center") for h in hints))
        # Set BZ (BY seam): inside a Settings subpage the
        # window title becomes the subpage name (タイピング /
        # 見る), neither panel nor prefs title, so dialog-row
        # read "not arrived" exactly where the beep/magnifier
        # rows live.  Settings context (sidebar labels) plus
        # a Settings pack hint plus chk/sel rows is arrival
        # proof for a top-level window.
        settings_subpage = (
            w in view.snapshot.windows
            and any(h in ("設定", "settings",
                          "gnome-control-center",
                          "control-center") for h in hints)
            and _settings_context(view))
        if not titled and not hinted and not settings_panel \
                and not settings_subpage:
            continue
        nodes = list(w.walk())
        rows = [n for n in nodes if n.kind in ("chk", "sel")]
        if (settings_panel or settings_subpage) and rows:
            out.append(w)
            continue
        if titled and (rows or any(
                n.kind in ("btn", "txt")
                and (n.kind == "txt" or view.pressable(n))
                for n in nodes)):
            out.append(w)
        elif hinted and len(rows) >= 2 and (
                len(rows) >= 3
                or any(n.role == "page tab" for n in nodes)
                or any(core_label(n.label).casefold() in
                       ("ok", "apply", "適用", "閉じる", "close")
                       for n in nodes if n.kind == "btn")):
            # Set BD (BC Hangul): standalone setup window
            # titled "IBusHangul Setup" carries no prefs
            # title, so arrival/explore/row rules declined
            # while both target rows sat visible.  A pack
            # window hint matching the title plus a setup-
            # dialog shape (>=2 chk/sel rows and OK/Apply/
            # page-tab or >=3 rows) is dialog proof.  The
            # shape guard keeps a hint naming the app main
            # window (menu chk only) from counting.
            out.append(w)
        elif hinted and len(_sidebar_page_tabs(view, nodes)) >= 2 \
                and (rows
                     or any(n.role == "page tab" for n in nodes)
                     or any(core_label(n.label).casefold() in
                            ("ok", "apply", "適用", "閉じる",
                             "close")
                            for n in nodes if n.kind == "btn")):
            # Set BP (BO Typing Booster): page 1 carries no
            # chk/sel rows, only sidebar page tabs + close.
            # Pack window hint + >=2 sidebar tabs + dialog
            # furniture (close/OK, a real page tab, or some
            # row) is arrival proof; the furniture guard
            # keeps a hinted main window with a plain
            # sidebar list from counting as a dialog.
            out.append(w)
    return out


def _prefs_arrived(view, dialog_pages=()) -> bool:
    """A preferences dialog window with controls is present."""
    return bool(_prefs_dialog_windows(view, dialog_pages))


def _preferences_arrival_rule(task, view, history,
                              rule_history=(), dialog_pages=()):
    """Deterministic preferences arrival (post-AB).

    AB measured arrival itself mostly worked (menu -> 設定 item
    or Ctrl+,) but the chain broke at the seams: a false
    toggle-noun press opened the wrong menu, Ctrl+, burned its
    once-only guard on a still-loading empty snapshot, and a
    menu that opened a snapshot late was never followed by the
    exact 設定 item.  State machine over history, general
    GNOME shape, no app names:
      exact 設定/Preferences item visible -> press it;
      near-empty snapshot -> wait once (do not burn Ctrl+,);
      menu open without the item -> Escape, then Ctrl+,;
      menu never opened -> open the main menu;
      menu opened and closed without the item -> Ctrl+,;
      Ctrl+, sent, still no dialog -> reopen menu once.
    Arrival (設定 dialog with controls) ends the rule; toggle
    rules/model own the inside.
    """
    if _reveal_owns(task, view, history):
        return None
    if not re.search(r"preference|settings|設定", task, re.I):
        return None
    if getattr(view.snapshot, "readiness", "ready") != "ready":
        # Readiness/empty separation: a loading shell/dialog
        # is owned by empty-snapshot-wait; arrival must not
        # burn its total-step cap waiting on it.
        return None
    if _settings_context(view) or _prefs_arrived(view, dialog_pages):
        return None
    if list(rule_history).count("preferences-arrival") >= 4:
        return None      # total cap: id renumbering loop guard
    rev = view.snapshot.rev
    # AD-AF: after the prefs item was pressed, arrival kept
    # cycling (reopen menu / Escape / Ctrl+,) when the dialog
    # was not recognised as arrived.  An act after the menu
    # was opened (or a menu-item rule step) is that press:
    # from then on, never reopen or shortcut -- wait once
    # for the dialog, close a reopened menu once, else
    # decline to explore/model.
    _open_idx = [i for i, h in enumerate(history)
                 if h.startswith("chk ")
                 and h.endswith(" on")]
    item_pressed = "menu-item" in rule_history or bool(
        _open_idx and any(
            h.startswith("act ")
            for h in history[_open_idx[-1] + 1:]))
    items = [n for n in view.nodes(("btn", "lnk", "chk"))
             if view.pressable(n) and not n.destructive
             and core_label(n.label).casefold()
             in _PREFS_ENTRY_LABELS]
    if items:
        pick = items[0]
        if item_pressed or f"act {pick.id}" in history:
            if history and not history[-1].startswith(
                    "key Escape"):
                return _hit(
                    "preferences-arrival",
                    [Action("key", rev, arg="Escape")],
                    "menu reopened after preferences item "
                    "press; close it, do not press again",
                    task, view)
            return None
        return _hit("preferences-arrival",
                    [_press_action(view, pick)],
                    f"press {pick.label} to open preferences",
                    task, view)
    usable = [n for n in view.snapshot.walk()
              if n.kind in ("btn", "lnk", "chk", "txt", "sel")
              and view.eff.get(n.id)]
    if len(usable) <= 1:
        if any(h.startswith("wait ") for h in history):
            return None
        return _hit("preferences-arrival",
                    [Action("wait", rev, amount=1500)],
                    "app still loading; wait before spending "
                    "the Ctrl+, shortcut", task, view)
    toggles = _menu_toggles(view)
    main = next((t for t in toggles
                 if core_label(t.label).casefold() in
                 ("メインメニュー", "main menu")), None)
    menu_open = any(t.checked for t in toggles)
    opens = sum(1 for h in history
                if h.startswith("chk ") and h.endswith(" on"))
    ctrl_sent = any(h.startswith("key ctrl+,")
                    for h in history)
    if menu_open:
        if item_pressed:
            if history and not history[-1].startswith(
                    "key Escape"):
                return _hit(
                    "preferences-arrival",
                    [Action("key", rev, arg="Escape")],
                    "menu reopened after preferences item "
                    "press; close it once", task, view)
            return None
        if ctrl_sent:
            return None
        if history and history[-1].startswith("key Escape"):
            return _hit("preferences-arrival",
                        [Action("key", rev, arg="ctrl+,")],
                        "menu has no preferences item; Ctrl+,",
                        task, view)
        return _hit("preferences-arrival",
                    [Action("key", rev, arg="Escape")],
                    "close menu without preferences item "
                    "before Ctrl+,", task, view)
    if item_pressed:
        if not any(h.startswith("wait ") for h in history):
            return _hit(
                "preferences-arrival",
                [Action("wait", rev, amount=1500)],
                "preferences item pressed; wait once for "
                "the dialog instead of reopening the menu",
                task, view)
        return None
    if opens == 0 and main is not None:
        return _open_menu_hit(
            "preferences-arrival", task, view, history, None,
            "open main menu to reach preferences",
            toggle=main)
    if not ctrl_sent:
        return _hit("preferences-arrival",
                    [Action("key", rev, arg="ctrl+,")],
                    "menu route gave no preferences item; "
                    "GNOME Ctrl+, shortcut", task, view)
    if opens < 2 and main is not None:
        return _open_menu_hit(
            "preferences-arrival", task, view, history, None,
            "Ctrl+, gave no dialog; reopen main menu",
            max_opens=3, toggle=main)
    return None



_ROW_KEY_GENERIC = {"enable", "disable", "show", "hide",
                    "use", "allow", "visible", "enabled"}


def _row_key_match(task, key_words):
    """Score a pack row/negative key against the task.

    Set AY generalization: AX tasks named the full key
    ('col 16 visible'); other apps' keys carry generic
    verbs the task may drop ('enable adblock' vs 'turn on
    adblock', 'show location marker' vs 'turn on location
    marker').  Match when the key tokens minus generic
    verbs are all in the task; score by the specific-token
    count so the most specific key wins and ties decline.
    Returns score or None."""
    task_tok = set(re.findall(r"[a-z0-9]+", task.casefold()))
    kt = set(re.findall(r"[a-z0-9]+",
                        str(key_words).casefold()))
    specific = kt - _ROW_KEY_GENERIC
    if not specific:
        specific = kt
    if specific and specific <= task_tok:
        # Set CW: total matched tokens break the tie between
        # a generic key ("enable", CU duplicate) and a
        # backend-qualified explored key ("rdp enable")
        # naming the same row family -- the qualified key
        # is the more specific identification and must win,
        # while true ties (two generic enables) still
        # decline downstream.
        return len(specific) * 10 + len(kt & task_tok)
    return None


def _turn_want(task):
    """(want_bool) for an explicit turn on/off prefs task."""
    if not re.search(r"preference|settings|設定", task, re.I):
        return None
    if not re.search(r"\bturn (on|off)\b|\b(enable|disable)\b",
                     task, re.I):
        return None
    # Explicit turn on/off wins over key-name polarity:
    # "turn on disable printing" wants the disable-* key
    # true (set AW lockdown tasks read exactly like that).
    m = re.search(r"\bturn (on|off)\b", task, re.I)
    if m:
        return m.group(1).casefold() == "on"
    if re.search(r"\b(disable|hide)\b", task, re.I):
        return False
    if re.search(r"\b(enable|show)\b", task, re.I):
        return True
    return None

# Set CG aid+label identification: AccessibleId coverage
# is ~half of actionable labelled nodes (CF spike) and
# semantic ids (enable_adblock_switch, showLineNumbers)
# are locale-independent, while row labels are ja and
# often differ from the gschema summary translation.
# Neither signal alone is complete -- generic/template
# ids and duplicate ids exist -- so identification uses
# both: aid tokens must carry every specific key token,
# and the label must not belong to a sibling key.
_AID_GENERIC = {
    "switch", "toggle", "button", "btn", "row", "check",
    "checkbox", "checkbutton", "adw", "gtk", "cc",
    "object", "preferences", "settings", "setting",
    "enable", "disable", "show", "hide", "use", "allow",
    "visible", "enabled", "the", "a", "an"}


def _aid_tokens(node):
    """AccessibleId -> content tokens (camel/snake/kebab
    split, generic widget suffixes dropped).  Template
    ids (___object_4___, AdwViewSwitcherButton) reduce
    to empty/generic and never identify a row."""
    aid = str(getattr(node, "accessible_id", "") or "")
    if not aid or aid.startswith("___"):
        return set()
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", aid)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    toks = {t for t in re.findall(r"[a-z0-9]+",
                                  spaced.casefold())
            if t not in _AID_GENERIC and not t.isdigit()}
    return toks


def _aid_matches_key(node, key_words):
    """True when the node's AccessibleId carries every
    specific token of the pack key (generic verbs dropped
    on both sides, as in _row_key_match)."""
    kt = set(re.findall(r"[a-z0-9]+",
                        str(key_words).casefold()))
    specific = kt - _ROW_KEY_GENERIC
    if not specific:
        specific = kt
    at = _aid_tokens(node)
    return bool(specific) and bool(at) and specific <= at


def _nav_graph_rule(task, view, history, rule_history=(),
                    nav_graph=()):
    """Follow an L0 nav-graph route deterministically.

    OS-exposure arrival, fork-free: setup exploration
    materialized the panels once and recorded panel id ->
    subpage entry label+aid -> row label+aid, the row tied
    to its schema/key by dconf-diff (probe_nav_graph).
    Runtime walks that graph instead of searching: row
    visible -> flip it (exact label, or aid when labels
    collide); subpage entry visible -> press it; else
    native panel deep-link + one settle wait.  Anything
    the graph cannot prove (ambiguous key, wrong app,
    entry/row absent after arrival) declines to the
    existing arrival patches, which stay as fallback.
    Identification is exact-only -- the labels were
    observed live, fuzzy matching is what dconf-diff
    identity exists to prevent.  Rule name/reason carry
    the attribution (panel/subpage/row/schema key) so
    trajectory separates nav-graph flips from native and
    from dialog-row identification."""
    if not nav_graph:
        return None
    if sum(1 for r in rule_history if r == "nav-graph") >= 6:
        return None          # graph walk budget; fallback owns
    want = _turn_want(task)
    if want is None:
        return None
    best = []
    for e in nav_graph:
        score = _row_key_match(task, getattr(e, "key_words", ""))
        if score is not None:
            best.append((score, e))
    if not best:
        return None
    top = max(b[0] for b in best)
    best = [b[1] for b in best if b[0] == top]
    if len({(e.schema, e.key_name) for e in best}) != 1:
        return None          # ambiguous key identification
    entry = best[0]
    titles = [core_label(w.label).casefold()
              for w in view.snapshot.walk() if w.kind == "win"]
    apps = _snapshot_apps(view)
    if entry.panel:
        if not _settings_context(view):
            return None      # not in Settings; launch/search owns
    else:
        hints = [h.strip().casefold()
                 for h in str(entry.window or "").split(",")
                 if h.strip()]
        if hints and not (
                any(h in t for h in hints for t in titles)
                or any(_identity_matches(a, h)
                       for a in apps for h in hints)):
            return None      # another app's graph route
    route = (f"panel={entry.panel or '-'} "
             f"subpage={entry.subpage_label or '-'} "
             f"row={entry.row_label} "
             f"key={entry.schema} {entry.key_name}")
    rev = view.snapshot.rev
    # 1. Row visible: flip / done.  A same-label row claimed
    # by a different backend key is indistinguishable by
    # label alone; only a recorded aid may separate them.
    label_cf = core_label(entry.row_label).casefold()
    collide = any(
        (o.schema, o.key_name) != (entry.schema, entry.key_name)
        and core_label(o.row_label).casefold() == label_cf
        for o in nav_graph)
    # Generic template aids repeat across rows (DC probe:
    # enable_switch on bounce/sticky/slowkeys rows alike);
    # a non-unique aid identifies nothing and must not
    # outrank the exact label.
    _aid_counts = {}
    for n in view.snapshot.walk():
        aid = getattr(n, "accessible_id", "") or ""
        if aid and n.kind in ("chk", "btn"):
            _aid_counts[aid] = _aid_counts.get(aid, 0) + 1
    # Template aids observed live (DC/DD): suffixes,
    # enable_switch -- they name the widget shape, not the
    # row, and a unique occurrence in one snapshot is
    # coincidence (DD rdp flip hit a header chk carrying
    # suffixes on the panel top).  Generic aids may only
    # corroborate an exact label, never identify alone.
    _generic_aid = entry.row_aid.casefold() in (
        "suffixes", "enable_switch", "switch", "toggle",
        "check", "checkbox", "row", "button")
    def _row_match(n, kinds):
        if n.kind not in kinds or not view.pressable(n) \
                or n.destructive:
            return False
        label_ok = core_label(n.label).casefold() == label_cf
        if entry.row_aid and \
                getattr(n, "accessible_id", "") == entry.row_aid \
                and (label_ok
                     or (not _generic_aid
                         and _aid_counts.get(entry.row_aid, 0)
                         == 1)):
            return True
        return not collide and label_ok
    cands = [n for n in view.snapshot.walk()
             if _row_match(n, ("chk",))]
    if cands and len({c.checked for c in cands}) == 1:
        node = cands[0]
        via = "aid" if entry.row_aid and getattr(
            node, "accessible_id", "") == entry.row_aid \
            else "label"
        if node.checked is want:
            return _done(task, view, "nav-graph",
                         f"nav-graph {route} already "
                         f"{'on' if want else 'off'} via {via}")
        if any(h in (f"chk {node.id} on", f"chk {node.id} off")
               for h in history):
            return None      # flipped once; verify/model owns
        return _hit("nav-graph",
                    [Action("chk", rev, target=node.id,
                            arg="on" if want else "off")],
                    f"nav-graph {route} flip via {via}",
                    task, view)
    btns = [n for n in view.snapshot.walk()
            if _row_match(n, ("btn",))
            and n.role in ("list item", "button",
                           "toggle button", "")]
    if len(btns) == 1 and f"act {btns[0].id}" not in history:
        # Btn-kind switch row: state unknown, press once,
        # backend verify owns the verdict (dialog-row shape).
        return _hit("nav-graph",
                    [Action("act", rev, target=btns[0].id)],
                    f"nav-graph {route} btn-row press",
                    task, view)
    # 2. Subpage entry visible (and we are not inside it):
    # press it.  Inside proof is the subpage as window
    # title with the entry gone -- then row/reveal own it.
    if entry.subpage_label:
        sub_cf = core_label(entry.subpage_label).casefold()
        entries = [n for n in view.snapshot.walk()
                   if n.kind in ("btn", "lnk")
                   and view.pressable(n) and not n.destructive
                   and n.checked is not True
                   and (core_label(n.label).casefold() == sub_cf
                        or (entry.subpage_aid and getattr(
                            n, "accessible_id", "")
                            == entry.subpage_aid))]
        if len({core_label(n.label).casefold()
                for n in entries}) == 1:
            node = entries[0]
            if f"act {node.id}" in history:
                return None  # pressed, still here; fallback
            _entry_tries = sum(
                1 for r in rule_history if r == "nav-graph") \
                - (1 if any(h.startswith(
                    "native settings-panel:") for h in history)
                   else 0) \
                - (1 if f"wait {_SETTLE_WAIT_MS}" in history
                   else 0)
            if _entry_tries >= 2:
                # DD slowkeys: entry press grab_focus-
                # refused, errors never enter history, and
                # the rule refired until the error breaker.
                # Two entry presses (deep-link/settle firings
                # discounted) with the entry still visible
                # and the row absent means the press is not
                # landing; fallback owns the step.
                return None
            return _hit("nav-graph",
                        [Action("act", rev, target=node.id)],
                        f"nav-graph {route} press subpage entry "
                        f"{node.label}", task, view)
        if sub_cf in titles:
            return None      # inside; row absent/pruned, fallback
    # 3. Panel deep-link (Settings routes only), once +
    # settle, mirroring _settings_panel_rule's state shape.
    if entry.panel:
        panel = next(((pid, ja, en) for pid, ja, en, _t
                      in _SETTINGS_PANELS
                      if pid == entry.panel), None)
        if panel is None:
            return None      # unknown panel id; fallback
        _pid, ja, en = panel
        on_panel = core_label(ja).casefold() in titles \
            or core_label(en).casefold() in titles \
            or any(n.checked is True
                   for n in _core_nodes(view, (ja, en),
                                        kinds=("btn", "lnk")))
        native_done = any(
            h.startswith(f"native settings-panel:{entry.panel}")
            for h in history)
        if on_panel and native_done:
            return None      # arrived; entry/row fallback owns
        # DC rdp: already on the host panel top with the
        # subpage entry below the fold/pruned -- declining
        # handed the step to the model, which looped.  One
        # deep-link to the same panel is the reveal attempt
        # (panel reposition); if the entry is still absent
        # after settle, native_done declines to fallback.
        if native_done:
            if f"wait {_SETTLE_WAIT_MS}" not in history:
                return _hit("nav-graph",
                            [Action("wait", rev,
                                    amount=_SETTLE_WAIT_MS)],
                            f"nav-graph {route} panel switch "
                            "issued; wait to settle", task, view)
            return None      # settled, still absent; fallback
        return _hit("nav-graph",
                    [native_panel_action(rev, entry.panel)],
                    f"nav-graph {route} native panel deep-link",
                    task, view)
    return None


def _dialog_negative_rule(task, view, history, dialog_pages=()):
    """Set a negative-map key natively (set AY).

    The setup probe verified this bool key has no
    preferences row (lockdown/disable/no-summary), so
    dialog exploration cannot close the task -- AW burned
    86 explore firings on exactly these.  The driver layer
    sets it via the native app-setting spec (bool only,
    sensitive schemas denied in actions), labelled native,
    never GUI success.  Guards: explicit turn on/off
    preferences task, exactly one maximal negative key
    named, the pack page window hint visible in the
    snapshot (packs for several apps load together; another
    app's key must not fire), fired once."""
    if not dialog_pages:
        return None
    want = _turn_want(task)
    if want is None:
        return None
    titles = [core_label(w.label).casefold()
              for w in view.snapshot.walk() if w.kind == "win"]
    apps = _snapshot_apps(view)
    best = []
    for dp_index, dp in enumerate(dialog_pages):
        hints = [h.strip().casefold()
                 for h in str(getattr(dp, "window", "")).split(",")
                 if h.strip()]
        # Set BE ownership: a negative key needs no UI, so an
        # empty/not-ready snapshot (no titles observed) must
        # not hand the step to readiness wait -- BD Epiphany
        # burned empty-snapshot-wait x3 exactly here.
        # Set BF identification: the empty snapshot now names
        # its application, so proof is title match, app-vs-hint
        # match, or app-vs-schema match (localised hint vs
        # epiphany identity).  Observed identity that matches
        # none of these blocks -- another app's key must not
        # fire just because the snapshot is empty.  No identity
        # observed at all keeps the BE allowance; cross-pack
        # ambiguity is still guarded below by the
        # exactly-one-maximal-key check.
        title_proof = any(h in t for h in hints
                          for t in titles)
        # Set CA: on a leftover Settings panel the title is
        # the panel name (共有), not 設定, and the app
        # identity (gnome-control-center) shares no token
        # with the hint -- BZ disable-lock-screen negative
        # never fired.  Settings sidebar context plus a
        # Settings pack hint is ownership proof.
        if any(h in ("設定", "settings",
                     "gnome-control-center",
                     "control-center") for h in hints) \
                and _settings_context(view):
            title_proof = True
        app_hint_proof = any(
            _identity_matches(a, h)
            for a in apps for h in hints)
        for kw, schema, key_name in getattr(
                dp, "negative_rows", ()):
            proof = (not hints or title_proof
                     or app_hint_proof
                     or (not titles and not apps)
                     or any(_identity_matches(a, schema)
                            for a in apps))
            if not proof:
                continue
            score = _row_key_match(task, kw)
            if score is not None:
                best.append((score, kw, schema, key_name,
                             dp_index))
    if not best:
        return None
    top = max(b[0] for b in best)
    best = [b for b in best if b[0] == top]
    targets = sorted({(b[2], b[3]) for b in best})
    if len(targets) != 1:
        # Set BV: the same key name duplicated across
        # schemas of ONE pack page (Papers Previewer +
        # Default window-maximized in BU) is one app's
        # window state recorded twice, not ambiguity
        # between apps -- set every duplicate.  Duplicates
        # spanning pages/apps still decline.
        if (len({b[4] for b in best}) != 1
                or len({b[3] for b in best}) != 1
                or len(targets) > 4):
            return None      # ambiguous key identification
    kw = best[0][1]
    specs = [(f"native app-setting:{schema}:{key_name}="
              f"{'true' if want else 'false'}")
             for schema, key_name in targets]
    # Native is a barrier verb (one per batch), so
    # same-page duplicates are set one per step; history
    # tracks which duplicates already fired.
    pending = [t for t, spec in zip(targets, specs)
               if not any(h.startswith(spec)
                          for h in history)]
    if not pending:
        return None          # set once; verify/model owns
    schema, key_name = pending[0]
    try:
        actions = [native_app_setting_action(
            view.snapshot.rev, schema, key_name, want)]
    except Exception:
        return None
    return _hit("dialog-negative", actions,
                f"negative map: {kw} has no preferences row; "
                f"native app-setting "
                + ", ".join(f"{s} {k}" for s, k in targets),
                task, view)


def _dialog_row_rule(task, view, history, dialog_pages=()):
    """Flip the dialog row a pack row map identifies (set AX).

    AW: prefs-explore walked the nested dialog (86 firings)
    but no task closed -- 'col 10 visible' names no row
    label, toggle-noun saw dozens of generic matches and
    declined, and the flat dialog_pages entry list had lost
    which label belongs to which key.  The pack now carries
    structured rows (key words -> candidate row labels from
    local gschema summary + .mo, incl. the quoted column
    name).  Shape: explicit turn on/off preferences task,
    prefs dialog arrived (nested win counts), exactly one
    maximal row key whose tokens are all in the task, and
    pressable chk row(s) in the dialog whose core label
    exactly equals a row label.  Duplicated pages repeat
    the same row (Sysmon tabs each carry the column list):
    same label + same state twins are one setting, flip
    the first in tree order; differing states decline.
    Already in the wanted state -> done (backend verify
    still owns the verdict).  No pack rows -> decline, so
    the no-pack condition is unchanged.
    """
    if not dialog_pages:
        return None
    want = _turn_want(task)
    if want is None:
        return None
    best = []
    for dp in dialog_pages:
        for key_words, labels in _all_dialog_rows(dp):
            score = _row_key_match(task, key_words)
            if score is not None:
                best.append((score, key_words, tuple(labels),
                             core_label(getattr(
                                 dp, "page_label", ""))))
    if not best:
        return None
    top = max(b[0] for b in best)
    best = [b for b in best if b[0] == top]
    if len({b[1] for b in best}) != 1:
        return None          # ambiguous key identification
    key_words, labels = best[0][1], best[0][2]
    # Set CW attribution: a backend-qualified key can only
    # come from an explored (dconf-diff) row; name it so
    # trajectory proves which identification fired.
    _explored_kw = {
        kw for dp in dialog_pages
        for kw, _labs, _s, _k in
        getattr(dp, "explored_rows", ()) or ()}
    claim_pages = {b[3] for b in best if b[3]}
    prefs = _prefs_dialog_windows(view, dialog_pages)
    if not prefs:
        return None
    in_prefs = {n.id for w in prefs for n in w.walk()}
    # Set BD sibling guard (BC LibPinyin): containment
    # matched sibling row 'Show raw input of Double
    # Pinyin' for key double-pinyin and flipped it.
    # A node whose label is exactly another pack row's
    # label belongs to that sibling key; never flip it
    # via containment/bigram fallback for this key.
    sibling_labels = {
        core_label(lab).casefold()
        for dp in dialog_pages
        for kw, labs in _all_dialog_rows(dp)
        if kw != key_words for lab in labs if lab}
    label_set = {core_label(x).casefold() for x in labels if x}
    # Set CK: identification attribution.  CJ show-map
    # flipped via dialog-row but trajectory could not say
    # whether aid or pack label identified it; track the
    # path that produced cands and name it in the reason
    # (trajectory now records rule_reason + accessible_id).
    # Explored labels were observed live, so identification
    # is exact-only: fuzzy fallbacks (aid/containment/
    # token-subset/bigram) are disabled for explored keys
    # -- bigram flipped リモートコントロール for the
    # explored リモートログイン tab label in CW unit
    # testing, exactly the wrong-row failure dconf-diff
    # identity exists to prevent.
    via = "explored-label" if key_words in _explored_kw \
        else "label"
    cands = [n for n in view.nodes(("chk",))
             if n.id in in_prefs and view.pressable(n)
             and not n.destructive
             and core_label(n.label).casefold() in label_set]
    # Set CG aid+label: exact-label twins in differing
    # states used to decline; an aid carrying the key
    # tokens picks the twin that is this setting.
    if len({c.checked for c in cands}) > 1:
        aid_cands = [c for c in cands
                     if _aid_matches_key(c, key_words)]
        if aid_cands and len({c.checked
                              for c in aid_cands}) == 1:
            cands = aid_cands
            via = "aid-twin"
    if not cands and key_words not in _explored_kw:
        # Set CG aid+label: label differs from every pack
        # label (ja row vs summary translation) but the
        # AccessibleId names the key.  Unique aid match
        # among pressable chk rows whose label is not a
        # sibling key's exact label; a sibling key whose
        # tokens also fit the aid makes it ambiguous.
        sibling_keys = {
            kw for dp in dialog_pages
            for kw, _labs in _all_dialog_rows(dp)
            if kw != key_words}
        pool = [n for n in view.nodes(("chk",))
                if n.id in in_prefs and view.pressable(n)
                and not n.destructive and core_label(n.label)
                and core_label(n.label).casefold()
                not in sibling_labels
                and _aid_matches_key(n, key_words)
                and not any(_aid_matches_key(n, kw)
                            for kw in sibling_keys)]
        if len({(core_label(n.label).casefold(), n.checked)
                for n in pool}) == 1:
            cands = pool
            via = "aid"
    if not cands and key_words not in _explored_kw:
        # Set AY: other apps' row labels carry a prefix/
        # suffix around the summary label (or vice versa).
        # Unique containment only; ambiguity declines.
        pool = [n for n in view.nodes(("chk",))
                if n.id in in_prefs and view.pressable(n)
                and not n.destructive and core_label(n.label)
                and core_label(n.label).casefold()
                not in sibling_labels]
        hits = [n for n in pool
                if any(len(lab) >= 3 and (
                    lab in core_label(n.label).casefold()
                    or core_label(n.label).casefold() in lab)
                    for lab in label_set)]
        if len({core_label(n.label).casefold()
                for n in hits}) == 1:
            cands = hits
            via = "containment"
    if not cands and key_words not in _explored_kw:
        # Set BL page-internal arrival: GtkNotebook setup
        # dialogs carry every page's rows in one snapshot
        # (inactive pages nested under their page tab), so
        # the target row was already observed in BK -- but
        # its .ui label is a symbol pair ("gn => ng",
        # "g <=> k") or a shortened form ("Table Mode")
        # while the pack label is the gschema summary
        # ("Enable correct pinyin for gn and ng"), so exact
        # and containment matching both declined and
        # prefs-explore burned the run pressing noact page
        # tabs.  Token-subset identification: a pressable
        # chk whose >=2 content tokens all appear in a
        # pack label for this key, and in no sibling key's
        # labels, uniquely identifies the row.  Stopwords
        # (of/in/the/for/and...) are dropped on both sides
        # ("Show raw input of Double Pinyin" vs summary
        # "...in the double pinyin auxiliary text").
        # NB: "in"/"on"/"an" are content tokens here
        # (fuzzy "in <=> ing" / "an <=> ang", correct
        # "on => ong"), not stopwords.  Set BL: "an" as a
        # stopword left "an <=> ang" with one token and
        # that task alone failed pack 7/8.
        _stop = {"of", "the", "for", "and", "to", "a",
                 "etc"}

        def _tokens(text):
            return {t for t in re.findall(
                r"[a-z0-9]+", text.casefold())
                if t not in _stop}

        _label_tokens = [_tokens(lab) for lab in label_set]
        _sibling_tokens = [
            _tokens(lab)
            for dp in dialog_pages
            for kw, labs in _all_dialog_rows(dp)
            if kw != key_words for lab in labs if lab]
        pool = [n for n in view.nodes(("chk",))
                if n.id in in_prefs and view.pressable(n)
                and not n.destructive and core_label(n.label)
                and core_label(n.label).casefold()
                not in sibling_labels]
        hits = []
        for n in pool:
            nt = _tokens(core_label(n.label))
            if len(nt) < 2:
                continue
            if not any(nt <= lt for lt in _label_tokens):
                continue
            if any(nt <= st for st in _sibling_tokens):
                continue      # sibling key claims it too
            hits.append(n)
        if len({core_label(n.label).casefold()
                for n in hits}) == 1:
            cands = hits
            via = "token-subset"
    if not cands and key_words not in _explored_kw:
        # Set BB: the .ui row label can differ from the
        # gschema summary translation (太字テキストを明るく
        # vs 太字に明るい色を使用) with neither containing
        # the other.  Unique character-bigram overlap with
        # a clear margin identifies the row; ties decline.
        def _bigrams(s):
            s = re.sub(r"\s+", "", s)
            return {s[i:i + 2] for i in range(len(s) - 1)}
        pool = [n for n in view.nodes(("chk",))
                if n.id in in_prefs and view.pressable(n)
                and not n.destructive and core_label(n.label)
                and core_label(n.label).casefold()
                not in sibling_labels
                and not core_label(n.label).isascii()]
        scored = []
        for n in pool:
            nb = _bigrams(core_label(n.label).casefold())
            best_lab = max(
                (len(nb & _bigrams(lab)) /
                 max(1, min(len(nb), len(_bigrams(lab))))
                 for lab in label_set
                 if len(lab) >= 4 and not lab.isascii()),
                default=0.0)
            scored.append((best_lab, n))
        scored.sort(key=lambda x: -x[0])
        if scored and scored[0][0] >= 0.2 and (
                len(scored) == 1
                or scored[0][0] >= scored[1][0] + 0.15):
            cands = [scored[0][1]]
            via = "bigram"
    if not cands:
        # Set CU page-enable row: inside the claiming
        # subpage the main enable switch is named after the
        # page/tab, not the gschema summary (CS live:
        # rdp enable = chk デスクトップ共有(D), aid
        # suffixes, pack labels are summary translations;
        # exact/containment/bigram/aid all decline, reveal
        # churned 8x).  Shape: generic enable key, unique
        # pressable chk in prefs whose core label equals a
        # focused view-switcher btn / ancestor grp label,
        # and the label belongs to no sibling key.
        _enable_rows = sum(
            1 for dp in dialog_pages
            for kw, _labs in _all_dialog_rows(dp)
            if set(re.findall(r"[a-z0-9]+", kw.casefold()))
            <= {"enable", "enabled"})
        if not cands and _enable_rows == 1 and set(re.findall(
                r"[a-z0-9]+", key_words.casefold())) \
                <= {"enable", "enabled"}:
            # Duplicate enable rows (RDP+VNC on one page,
            # identical task text) are indistinguishable:
            # flipping the visible tab's switch could be
            # the wrong backend.  Decline to model/verify.
            _tab_labels = {
                core_label(n.label).casefold()
                for n in view.nodes(("btn",))
                if n.id in in_prefs and n.focused
                and core_label(n.label)}
            _parents = {}
            def _walk_parents(node, anc):
                _parents[node.id] = anc
                for c in node.children:
                    _walk_parents(c, anc + (node,))
            for w in view.snapshot.windows:
                _walk_parents(w, ())
            pool = []
            for n in view.nodes(("chk",)):
                if not (n.id in in_prefs
                        and view.pressable(n)
                        and not n.destructive
                        and core_label(n.label)
                        and core_label(n.label).casefold()
                        not in sibling_labels
                        and core_label(n.label).casefold()
                        not in label_set):
                    continue
                anc_labels = {
                    core_label(a.label).casefold()
                    for a in _parents.get(n.id, ())
                    if a.kind == "grp" and core_label(a.label)}
                if core_label(n.label).casefold() in \
                        (_tab_labels | anc_labels):
                    pool.append(n)
            if len({(core_label(n.label).casefold(),
                     n.checked) for n in pool}) == 1:
                cands = pool
                via = "page-enable"
        # Set BB btn-kind switch row: some AdwSwitchRows
        # surface as a pressable list-item btn with no chk
        # child in the snapshot.  Exact pack-label match
        # only, pressed once via act (row activation
        # toggles); checked state is unknown, so no
        # already-satisfied done -- backend verify owns
        # the verdict and history prevents a second flip.
        # Set BH: plain button / toggle-button rows carry
        # the same shape in GtkNotebook setup dialogs.
        # Table cells are excluded: their activate action
        # does not flip the row setting (Anthy probe --
        # the toggle lives in the adjacent cell, now
        # observed as chk via its toggle action), and
        # page tabs / menu items are navigation, not rows.
        btns = [n for n in view.nodes(("btn",))
                if not cands
                and n.id in in_prefs and view.pressable(n)
                and not n.destructive
                and n.role in ("list item", "button",
                               "toggle button", "")
                and core_label(n.label).casefold() in label_set
                and core_label(n.label).casefold()
                not in sibling_labels]
        if len({core_label(n.label).casefold()
                for n in btns}) == 1:
            node = btns[0]
            if any(h == f"act {node.id}" for h in history):
                return None
            return _hit(
                "dialog-row",
                [Action("act", view.snapshot.rev,
                        target=node.id)],
                f"pack row map: {key_words} is btn dialog "
                f"row {node.label} via "
                + ("explored-tab"
                   if key_words in _explored_kw
                   else "btn-label")
                + (f" aid={node.accessible_id}"
                   if getattr(node, "accessible_id", "")
                   else ""), task, view)
        # Set BX raw-only row: the pack page claiming the
        # key is already the current page (window title or
        # focused/checked page tab carries its label), yet
        # no candidate row is in the pruned snapshot -- the
        # row is below the fold / pruned (BW show-full-name
        # funnel raw-only, dialog-row fired once, no flip).
        # Declining handed the step to prefs-explore page
        # presses, which walk AWAY from the claiming page.
        # Reveal in place instead: scroll bar to max, then
        # mid stop, then a bounded Tab walk (focus scrolls
        # rows into view), each once per history.  When the
        # claiming page is not current the row is simply on
        # another page: decline to explore as before.
        _titles = {core_label(w.label).casefold()
                   for w in view.snapshot.walk()
                   if w.kind == "win"}
        _current = {core_label(n.label).casefold()
                    for n in view.snapshot.walk()
                    if n.focused or n.checked is True}
        # Set CK raw-only reach: BX restricted reveal to
        # Settings-panel claims, so CI negotiate-port
        # (remote-desktop subpage, claim page not a panel)
        # and CJ Text Editor pruned rows (claim page is a
        # prefs sidebar page, not a Settings panel) never
        # revealed.  Generalise: any claiming page that is
        # current (title / focused / checked tab), or a
        # Settings subpage we are already inside (back row
        # present, pack claims the key).  The subpage-entry
        # yield below still protects the BB Ptyxis walk:
        # reveal only steals Tabs when no unvisited entry
        # remains at this level, or we are already inside
        # a subpage (bounded scroll/Tab, then decline).
        if any(n.id in in_prefs
               and core_label(n.label).casefold()
               in label_set
               for n in view.snapshot.walk()):
            # Row label is observed but unactionable (BH
            # table-cell btn): not raw-only, reveal Tabs
            # would only churn.  Explore/model own it.
            return None
        _back_early = any(
            n.id in in_prefs and view.pressable(n)
            and core_label(n.label).casefold()
            in ("戻る", "back")
            for n in view.nodes(("btn",)))
        if not cands and claim_pages and (
                any(p.casefold() in _titles | _current
                    # CJ pack page_label is "General" (whole
                    # dialog, probe default): arrived prefs
                    # dialog is the claiming page.
                    or p.casefold() in ("general", "一般")
                    for p in claim_pages)
                or (_back_early
                    and _settings_context(view))):
            # Set BZ (BY seam): the row may live one subpage
            # down (a11y beep rows under タイピング).  Reveal
            # Tabs on the panel top never enter the subpage
            # and preempt prefs-explore, whose page walk
            # does.  Unvisited subpage list-item rows (not
            # sidebar panels, not excluded furniture) hand
            # the step to prefs-explore first; reveal resumes
            # once they are visited.
            _sidebar = {core_label(s).casefold()
                        for s in _SETTINGS_SIDEBAR}
            _pressed = {h.split()[1] for h in history
                        if h.startswith(("act ", "chk "))
                        and len(h.split()) > 1}
            _subpages = [
                n for n in view.nodes(("btn",))
                if n.id in in_prefs and view.pressable(n)
                and not n.destructive
                and _subpage_entry_shape(n)
                and 2 <= len(core_label(n.label)) <= 24
                and not any(x in core_label(n.label).casefold()
                            for x in _PREFS_EXPLORE_EXCLUDE)
                and core_label(n.label)
                and core_label(n.label).casefold()
                not in _sidebar
                and core_label(n.label).casefold()
                not in _SIDEBAR_TAB_EXCLUDE
                and n.id not in _pressed
                and not n.focused and n.checked is not True]
            # Set CA: yield unconditionally while subpage
            # entries are unvisited -- BZ reveal scr/Tab ran
            # 11 steps first (the no-Tab guard expired after
            # the first Tab) and prefs-explore got one late
            # turn.  Pressed entries leave _subpages, so
            # reveal resumes once the walk is exhausted.
            _back_present = any(
                n.id in in_prefs and view.pressable(n)
                and core_label(n.label).casefold()
                in ("戻る", "back")
                for n in view.nodes(("btn",)))
            # Set CK: back present means we are INSIDE the
            # subpage -- yielding there (BZ) made raw-only
            # rows in a subpage unreachable forever.  Yield
            # only at a level with unvisited entries and no
            # back row (panel top / dialog top).
            # Set CS: CQ host panel reached, entry row
            # visible (often focused, which excluded it
            # from _subpages and put the claim label in
            # _current), yet dialog-row reveal scr/Tab
            # outranked prefs-explore's rank-70 entry
            # press for 8 steps.  A visible pressable
            # entry row for the claiming subpage itself
            # always yields, focused or not, back row or
            # not: pressing it enters the claiming page,
            # reveal on the host panel never does.  Once
            # pressed (history) or inside (title is the
            # claim page, entry gone) reveal resumes.
            _claim_cf = {p.casefold() for p in claim_pages}
            if any(n.id in in_prefs and view.pressable(n)
                   and not n.destructive
                   and core_label(n.label).casefold()
                   in _claim_cf
                   and core_label(n.label).casefold()
                   not in {t.casefold() for t in _titles}
                   and n.checked is not True
                   and n.id not in _pressed
                   for n in view.nodes(("btn", "lnk"))):
                return None
            if _subpages and not _back_present:
                return None
            if _back_present and not any(
                    n.id in in_prefs and n.scroll_max > 0
                    for n in view.nodes(("scr",))):
                # Inside a subpage with nothing scrollable:
                # row is not below a fold here -- this is
                # the wrong subpage (CA 見る vs タイピング),
                # prefs-explore return owns the step.
                return None
            rev = view.snapshot.rev
            # Set CO reveal renumber: CN dialog-row churned
            # 10x because bar ids renumber across snapshots
            # and tried-amounts were keyed by bar id, so
            # max/mid looked untried every snapshot.  Key
            # tried amounts globally (amount values, not
            # ids); a same-max second bar skipping reveal
            # is the bounded cost, Tab still follows.
            _scr_amounts = set()
            _scr_count = 0
            for h in history:
                m = re.match(r"scr (\S+) =?(\d+)", h)
                if m:
                    _scr_amounts.add(int(m.group(2)))
                    _scr_count += 1
            bars = [n for n in view.nodes(("scr",))
                    if n.id in in_prefs
                    and (n.role == "scroll bar" or not n.label)
                    and n.scroll_max > 0
                    and view.eff.get(n.id)]
            for bar in bars:
                if _scr_count >= 4:
                    break    # reveal budget spent; Tab next
                tried = _scr_amounts
                if bar.scroll_max not in tried:
                    return _hit(
                        "dialog-row",
                        [Action("scr", rev, target=bar.id,
                                amount=bar.scroll_max,
                                absolute=True)],
                        f"pack row {key_words} raw-only on "
                        "current page; scroll to max to "
                        "reveal it", task, view)
                mid = bar.scroll_max // 2
                if mid and mid not in tried:
                    return _hit(
                        "dialog-row",
                        [Action("scr", rev, target=bar.id,
                                amount=mid, absolute=True)],
                        f"pack row {key_words} raw-only on "
                        "current page; scroll mid stop to "
                        "reveal it", task, view)
            # Set CM reveal churn: CK show-grid fired
            # dialog-row 14x (scr max, scr mid, 12 Tabs) on a
            # row absent from the snapshot, eating the step
            # budget explore/model needed.  When a scroll bar
            # already revealed max+mid and the row is still
            # absent, Tab focus-scroll is low-yield: cap at
            # 6.  No bar -> Tab is the only reveal, keep 12.
            _tab_cap = 6 if bars else 12
            # Set CU: inside a subpage (back row) with
            # pressable chk rows already observed, the row
            # is either among them unidentified (CS enable
            # shape) or below the fold scr already exposed;
            # Tab focus-scroll only churns.  Cap at 0 and
            # hand the step to explore/model.
            if _back_present and any(
                    n.id in in_prefs and view.pressable(n)
                    and not n.destructive
                    and core_label(n.label)
                    for n in view.nodes(("chk",))):
                _tab_cap = 0
            if sum(1 for h in history
                   if h == "key Tab") < _tab_cap:
                return _hit(
                    "dialog-row",
                    [Action("key", rev, arg="Tab")],
                    f"pack row {key_words} raw-only on "
                    "current page; Tab walk scrolls rows "
                    "into view", task, view)
        if not cands:
            return None      # row not on this page; explore
    if len({(core_label(c.label).casefold(), c.checked)
            for c in cands}) != 1:
        # Differing labels can still be the same row via
        # en/ja aliases; differing states cannot.
        if len({c.checked for c in cands}) != 1:
            return None
        # Prefer the shortest exact label (column name over
        # a long summary-shaped row).
        cands.sort(key=lambda c: (len(core_label(c.label)), c.id))
        cands = [c for c in cands
                 if core_label(c.label).casefold()
                 == core_label(cands[0].label).casefold()]
    node = cands[0]
    _via = f" via {via}" + (
        f" aid={node.accessible_id}"
        if getattr(node, "accessible_id", "") else "")
    if node.checked is want:
        return _done(task, view, "dialog-row",
                     f"row {node.label} ({key_words}) already "
                     f"{'on' if want else 'off'}{_via}")
    if any(h in (f"chk {node.id} on", f"chk {node.id} off")
           for h in history):
        return None          # flipped once; verify/model owns
    return _hit("dialog-row",
                [Action("chk", view.snapshot.rev, target=node.id,
                        arg="on" if want else "off")],
                f"pack row map: {key_words} is dialog row "
                f"{node.label}{_via}", task, view)


_PREFS_PAGE_ROLES = ("page tab", "list item", "tree item")
_PREFS_EXPLORE_EXCLUDE = (
    "選択", "choose", "browse", "追加", "add", "開く", "open",
    "検索", "search", "メニュー", "menu", "ヘルプ", "help",
    "について", "about", "閉じる", "close", "戻る", "back",
    "保存", "save", "適用", "apply", "キャンセル", "cancel",
    "リセット", "reset", "デフォルト", "default", "ok",
    "削除", "delete", "remove", "編集", "edit")


_PREFS_EXPLORE_MAX_STEPS = 8


def _subpage_entry_shape(n):
    """True subpage-entry row vs content row (set CD).

    CA live: カーソルの大きさ(C), a content (combo) row on
    the a11y panel top, ranked equal to the タイピング(T)
    subpage entry (both short focusable btn), was pressed
    first, grab_focus refused, and -- errors not entering
    history -- refired until the explore cap.  Structural
    discrimination, no labels: a subpage entry is a plain
    navigation row (list/tree item, or focusable btn with
    n_actions=0, the AdwActionRow shape) carrying no value
    and no embedded control; a content row carries a value
    or wraps a chk/sel/scr/txt control, or is an actionable
    plain button (combo/spin opener).
    """
    if n.kind != "btn" or n.value:
        return False
    if any(d is not n and d.kind in ("chk", "sel", "scr", "txt")
           for d in n.walk()):
        return False
    if n.role in ("list item", "tree item"):
        return True
    return (n.role in ("", "button") and n.focusable
            and n.n_actions == 0)


def _prefs_explore_rule(task, view, history, rule_history=(),
                        dialog_pages=()):
    """Explore inside an arrived preferences dialog (post-AC).

    AC measured arrival deterministic but the target toggle
    sat on another prefs page/subpage or below the fold
    (snippets / solaris / visual bell in 振る舞い): the model
    then burned the budget.  General dialog shape, no app
    names, one deterministic step per snapshot:
      1. a real scroll bar in the prefs window not at max ->
         scroll to max once per bar (below-fold reveal);
      2. no scroll bar -> bounded Tab walk (focus scrolls
         rows into view), <=3 Tabs per page visited;
      3. press the first unvisited page button: toggle-button
         chk currently off (Adw view switcher), unfocused
         page-tab/list/tree btn (notebook/sidebar), else --
         only when >=2 short plain btn rows form a page list --
         the first unvisited row.  Visited = id in history
         (atspi ids are path-based, stable across snapshots);
      4. pages exhausted -> 戻る/back once per page pressed
         (subpage return), else decline to the model.
    Conservative: explicit turn on/off preferences task,
    prefs dialog arrived with controls, target chk/sel not
    visible (toggle-noun owns the visible case, earlier in
    the chain), not GNOME Settings (its own panel rules),
    destructive/commit/excluded labels never pressed, page
    presses bounded at 6, and total prefs-explore steps
    bounded at _PREFS_EXPLORE_MAX_STEPS (post-AE: per-kind
    caps still let scroll+Tab+page+back sum to 18 of 20
    steps; the cap is on the sum, counted exactly from
    rule_history when the caller supplies it, else proxied
    from explore-shaped history lines).
    """
    # Set BZ: a Settings panel+subpage walk (sidebar arrival
    # already spent, subpage entries + in-subpage reveal)
    # needs more than the generic dialog budget; pack-claimed
    # Settings exploration caps at 14 of the 20 steps.
    _explore_cap = 14 if (dialog_pages
                          and _settings_context(view)) \
        else _PREFS_EXPLORE_MAX_STEPS
    if rule_history:
        if sum(1 for r in rule_history
               if r == "prefs-explore") >= _explore_cap:
            return None
    else:
        proxy = sum(1 for h in history
                    if h.startswith("scr ")
                    or h == "key Tab")
        proxy += max(0, sum(1 for h in history
                            if h.startswith("chk ")
                            and h.endswith(" on")) - 1)
        proxy += max(0, sum(1 for h in history
                            if h.startswith("act ")) - 1)
        if proxy >= _PREFS_EXPLORE_MAX_STEPS:
            return None
    if not re.search(r"preference|settings|設定", task, re.I):
        return None
    if not re.search(r"\bturn (on|off)\b|\b(enable|disable)\b|"
                     r"オン|オフ", task, re.I):
        return None
    # Post-AH: an app prefs dialog whose page buttons happen
    # to read Appearance/Privacy/... tripped _settings_context
    # (>=2 sidebar labels) and explore never ran (Web prefs).
    # Settings panel/search rules run earlier in the chain;
    # if they declined, bounded page exploration is still the
    # safe fallback, so do not decline here.
    # Set AT target-row reach: gtk-action dialogs often carry
    # a qualified title (Web の設定 / System Monitor Preferences)
    # that _prefs_arrived accepts by substring but exact-title
    # matching here rejected, so explore never ran inside them.
    # Set BP: a hinted dialog whose current page has no
    # chk/sel rows yet (BO Typing Booster page 1) is still
    # explorable when it carries >=2 sidebar page tabs --
    # walking the tabs is how the rows get observed.
    prefs = [w for w in _prefs_dialog_windows(
                 view, dialog_pages)
             if any(n.kind in ("chk", "sel")
                    for n in w.walk())
             or (dialog_pages
                 and len(_sidebar_page_tabs(
                     view, list(w.walk()))) >= 2)]
    if not prefs:
        return None
    if len(view.snapshot.windows) == 1 and _settings_context(view):
        # Sole 設定 window: GNOME Settings or a standalone
        # prefs dialog are indistinguishable by title; the
        # Settings panel/search rules (earlier) own the former,
        # and exploring page buttons is still the safe shape
        # for the latter.  Only explore when no Settings
        # sidebar label is present.
        labels = {core_label(n.label)
                  for n in view.nodes(("btn", "lnk", "chk"))}
        # Set AZ: Ptyxis 設定 dialog is the sole window and
        # its 外観 page button is a Settings sidebar label,
        # so explore declined inside the arrived dialog.
        # A gtk-action seed firing, or a pack dialog-page
        # label present as a page button, proves this is an
        # app preferences dialog, not GNOME Settings.
        proven_app_dialog = any(
            h.startswith("native gtk-action:")
            for h in history) or any(
            core_label(dp.page_label) in labels
            for dp in dialog_pages) or any(
            h in core_label(w.label).casefold()
            for w in prefs
            for h in _pack_window_hints(dialog_pages))
        if labels & set(_SETTINGS_SIDEBAR) \
                and not proven_app_dialog:
            return None
    in_prefs = {n.id for w in prefs for n in w.walk()}
    # Narrow visible-target decline (set AU: explore fired
    # 0 times; a loose noun match on some row -- sync / col /
    # visible / disable -- read as "target visible" while
    # toggle-noun declined the same row as ambiguous or
    # non-pressable, so neither rule owned the dialog).
    # Decline only when toggle-noun/sel handling can actually
    # own it: a unique pressable matching chk (or same-name
    # same-state twins), or a unique matching sel.
    _vis_chk = [n for n in view.nodes(("chk",))
                if n.id in in_prefs and view.pressable(n)
                and not n.destructive
                and _label_matches_task(n, task, specific=True)]
    if len(_vis_chk) == 1 or (len(_vis_chk) > 1 and len(
            {(core_label(c.label).casefold(), c.checked)
             for c in _vis_chk}) == 1):
        return None    # visible; toggle-noun owns it
    _vis_sel = [n for n in view.nodes(("sel",))
                if n.id in in_prefs and view.eff.get(n.id)
                and _label_matches_task(n, task, specific=True)]
    if len(_vis_sel) == 1 and not _vis_chk:
        return None    # visible sel; sel/desired owns it
    rev = view.snapshot.rev
    pressed = set()
    scrolled = set()
    scroll_amounts = {}
    backs = 0
    for h in history:
        m = re.match(r"(?:act|chk) (\S+)", h)
        if m:
            pressed.add(m.group(1))
        m = re.match(r"scr (\S+) =?(\d+)", h)
        if m:
            scrolled.add(m.group(1))
            scroll_amounts.setdefault(m.group(1), set()).add(
                int(m.group(2)))
    tabs = sum(1 for h in history if h == "key Tab")
    # 1. below-fold scroll
    # Unlabelled scr in a prefs dialog is its scroll bar
    # (labelled scr = slider, never scroll that: it is a
    # value control).  Role alone missed live bars.
    def _is_bar(n):
        return n.role == "scroll bar" or not n.label
    bars = [n for n in view.nodes(("scr",))
            if n.id in in_prefs and _is_bar(n)
            and n.scroll_max > n.scroll
            and view.eff.get(n.id)]
    _sidebar_cf0 = {core_label(x).casefold()
                    for x in _SETTINGS_SIDEBAR}
    # Set CS: claiming subpage entry row, focused or not.
    _claim_cf0 = {
        core_label(dp.page_label).casefold()
        for dp in dialog_pages
        if core_label(dp.page_label)
        and any(_row_key_match(task, kw) is not None
                for kw, _labs in _all_dialog_rows(dp))}
    _claim_entry = any(
        n.kind in ("btn", "lnk") and n.id in in_prefs
        and view.pressable(n) and not n.destructive
        and core_label(n.label).casefold() in _claim_cf0
        and n.checked is not True
        and n.id not in pressed
        for n in view.snapshot.walk())
    _visible_subpage = _claim_entry or any(
        n.kind == "btn" and n.id in in_prefs
        and view.pressable(n) and not n.destructive
        and _subpage_entry_shape(n)
        and 2 <= len(core_label(n.label)) <= 24
        and core_label(n.label).casefold() not in _sidebar_cf0
        and core_label(n.label).casefold()
        not in _SIDEBAR_TAB_EXCLUDE
        and not any(x in core_label(n.label).casefold()
                    for x in _PREFS_EXPLORE_EXCLUDE)
        and n.id not in pressed and not n.focused
        and n.checked is not True
        for n in view.snapshot.walk())
    _all_scr_amounts = set().union(
        *scroll_amounts.values()) if scroll_amounts else set()
    for bar in bars:
        if _visible_subpage and dialog_pages \
                and _settings_context(view):
            break
        # Set CO: bar ids renumber; an amount already
        # scrolled to (any id) counts as tried.
        if bar.id not in scrolled \
                and bar.scroll_max not in _all_scr_amounts:
            return _hit(
                "prefs-explore",
                [Action("scr", rev, target=bar.id,
                        amount=bar.scroll_max, absolute=True)],
                "target toggle below fold in preferences "
                "dialog; scroll bar to max to reveal it",
                task, view)
    # page candidates
    def usable_page(n):
        # Set BB: the dialog search toggle (検索, toggle
        # button) is tier1 by role but is not a page;
        # pressing it opened the shortcut/search surface
        # and burned the explore budget (BA 5/7 tasks).
        core = core_label(n.label).casefold()
        return (n.id in in_prefs and view.pressable(n)
                and not n.destructive and n.label
                and core not in ("検索", "search", "メニュー",
                                 "menu", "ヘルプ", "help")
                and not _label_matches_task(n, task,
                                            specific=True))
    tier1 = [n for n in view.nodes(("chk",))
             if usable_page(n) and n.role == "toggle button"]
    # GtkNotebook page tabs often report n_actions=0 and
    # non-focusable, so pressable() drops them and the
    # dialog interior (inactive pages, pruned invisible)
    # is never observed.  A labelled enabled page tab in
    # an arrived dialog is a page candidate regardless;
    # live act falls back to focus+Enter.
    # Set BL: some notebook dialogs nest every page's
    # content under its tab in one snapshot (LibPinyin:
    # 121 lines, all pages observed, inactive-page chk
    # rows pressable and flippable -- BI/BJ dialog-row).
    # Pressing such a tab reveals nothing and live act
    # errors (grab_focus refused, noact tab); three in a
    # row aborted BK runs before the model decoded.
    # A page tab whose descendant chk/sel controls are
    # already observed pressable is page-internal arrival
    # already done: not an explore candidate.  Tabs with
    # no observed controls (inactive page pruned) stay.
    def _page_observed(n):
        # BL: Shortcuts/About pages carry only btn
        # descendants, so chk/sel-only still pressed those
        # two tabs into grab_focus errors.  Any observed
        # pressable descendant control means the page
        # content is already in the snapshot.
        return n.role == "page tab" and any(
            d is not n and d.kind in ("chk", "sel", "btn")
            and view.pressable(d) for d in n.walk())
    tier1 += [n for n in view.nodes(("btn",))
              if not _page_observed(n)
              if n.id in in_prefs and n.label
              and not n.destructive
              and view.eff.get(n.id)
              and n.role in _PREFS_PAGE_ROLES
              and core_label(n.label).casefold() not in
              ("検索", "search", "メニュー", "menu",
               "ヘルプ", "help")
              and not _label_matches_task(n, task,
                                          specific=True)]
    candidates = tier1
    # Set CA subpage entry priority: live Settings subpage
    # rows (タイピング(T)/見る(S)) are focusable btn with
    # role "" -- not page-tab/list-item -- so they were
    # candidates only when tier1 was empty, and a chk
    # toggle button on the panel top always won the one
    # prefs-explore turn BZ got.  Short focusable btn rows
    # join the candidate list alongside tier1; ranking
    # below puts unvisited subpage entries first in a
    # Settings/pack-claimed context.
    _known_ids = {c.id for c in candidates}
    rows = []
    for n in view.nodes(("btn",)):
        if n.id in _known_ids or not usable_page(n):
            continue
        if n.role not in ("", "button"):
            continue
        core = core_label(n.label)
        if not (2 <= len(core) <= 24):
            continue
        if any(x in core.casefold()
               for x in _PREFS_EXPLORE_EXCLUDE):
            continue
        rows.append(n)
    if len(rows) >= 2 or (rows and _settings_context(view)):
        candidates = candidates + rows
    page_presses = sum(1 for c in candidates
                       if c.id in pressed)
    # AD live: page-toggle ids renumber per page, so the
    # candidate-count bound reset and exploration burned all
    # 20 steps (Ptyxis: 7 page presses + 6 Tabs).  Bound by
    # history totals instead: page presses are chk-on/act,
    # arrival spends ~2, so cap chk-on at 7 and Tabs at 6.
    chk_on = sum(1 for h in history
                 if h.startswith("chk ") and h.endswith(" on"))
    if not rule_history:
        # No exact rule history: proxy from chk-on total.
        # With rule_history, menu/model chk-ons must not
        # exhaust the page-press budget before explore
        # gets its first turn (set AV).
        page_presses = max(page_presses, chk_on - 1)
    unvisited = [c for c in candidates
                 if c.id not in pressed
                 and (not c.focused
                      # Set CS: focused claiming entry is
                      # not the current page; press it.
                      or core_label(c.label).casefold()
                      in _claim_cf0)
                 and c.checked is not True]
    # Explore forward from the current page: the initial
    # page was never pressed (it was current at arrival), so
    # plain order would revisit it before later pages.
    cur = next((i for i, c in enumerate(candidates)
                if c.focused or c.checked is True), -1)
    if cur >= 0:
        order = {c.id: (i - cur) % len(candidates)
                 for i, c in enumerate(candidates)}
        unvisited.sort(key=lambda c: order[c.id])
    # Dialog page transition (set AU): pack dialog_pages from
    # local gschema/po entry+negative map rank unvisited
    # pages -- entry overlap first, negative pages (target
    # known not there) last/skipped while alternatives exist.
    if dialog_pages and unvisited:
        from .gschema_map import page_rank
        by_label = {}
        for dp in dialog_pages:
            by_label.setdefault(
                core_label(dp.page_label).casefold(), dp)

        # Set BB subpage entry: the pack row map identifies
        # the target on a page that is already current
        # (focused page tab), but the row itself lives one
        # level down (Ptyxis profile list -> profile.edit
        # subpage).  List-item rows on the current page are
        # the subpage entries; rank the first unvisited
        # one above other pages.  Add/create rows excluded.
        _cur_labels = {core_label(c.label).casefold()
                       for c in candidates
                       if c.focused or c.checked is True}
        _target_page_current = any(
            core_label(dp.page_label).casefold() in _cur_labels
            and any(_row_key_match(task, kw) is not None
                    for kw, _labels in _all_dialog_rows(dp))
            for dp in dialog_pages)

        # Set BP sidebar walk: the pack page_label is a
        # schema grouping (TypingBooster), not a sidebar
        # tab label (オプション/外見), so by_label misses
        # every tab.  When the pack row/entry map claims
        # the task target at all, sidebar page tabs are
        # the walk order (forward from current, stable);
        # a tab whose label is a known page_label still
        # outranks via page_rank below.
        _pack_claims_task = any(
            _row_key_match(task, kw) is not None
            for dp in dialog_pages
            for kw, _labs in _all_dialog_rows(dp)) or any(
            page_rank(task, dp.page_label, dp.entries,
                      dp.negatives) > 0
            for dp in dialog_pages)

        _sidebar_labels = {core_label(x).casefold()
                           for x in _SETTINGS_SIDEBAR}
        # Only a pack page that IS a GNOME Settings panel
        # gets subpage-entry priority; an app dialog pack
        # (Ptyxis プロファイル page) keeps page_label
        # ranking over its content rows (set AZ).
        _panel_labels = {core_label(x).casefold()
                         for _pid, _ja, _en, _t
                         in _SETTINGS_PANELS
                         for x in (_pid, _ja, _en)}
        _settings_pack_claim = any(
            core_label(dp.page_label).casefold()
            in _panel_labels
            and any(_row_key_match(task, kw) is not None
                    for kw, _labs in _all_dialog_rows(dp))
            for dp in dialog_pages)

        # Set CM subpage arrival: CK negotiate-port pack
        # claims page リモートデスクトップ, a subpage of
        # システム, not a sidebar panel.  _settings_pack_claim
        # was False, sidebar panels ranked -20 and were
        # filtered out, so explore pressed power-profile
        # content rows on the leftover 電源 panel and never
        # walked the sidebar to the panel holding the entry.
        # A claiming page that is not a panel: its entry row
        # (when visible) outranks everything; until the entry
        # is visible, sidebar panels are the walk (searching
        # each panel for the entry) and content rows sink.
        _claim_pages = {
            core_label(dp.page_label).casefold()
            for dp in dialog_pages
            if core_label(dp.page_label)
            and any(_row_key_match(task, kw) is not None
                    for kw, _labs in _all_dialog_rows(dp))}
        _subpage_claim = bool(_claim_pages) and not (
            _claim_pages & _panel_labels) \
            and _settings_context(view)
        _entry_visible = any(
            core_label(c.label).casefold() in _claim_pages
            for c in unvisited)

        def _rank(c):
            core = core_label(c.label).casefold()
            if _subpage_claim and core in _claim_pages:
                return 70
            if _subpage_claim and not _entry_visible:
                _hosts = {
                    core_label(x).casefold()
                    for cp in _claim_pages
                    for x in (_SUBPAGE_HOST.get(cp) or ())[1:]}
                if core in _hosts:
                    return 65
                if core in _sidebar_labels:
                    return 40
                if c.kind == "btn" \
                        and not _subpage_entry_shape(c):
                    return -10
            # Set CA: an unvisited subpage entry row (btn,
            # not a sidebar panel, not a known page label)
            # outranks chk toggle buttons and sidebar
            # panels when the pack claims the task in a
            # Settings context or on the current page --
            # the target row lives one level down, and
            # pressing a panel-top chk / walking to another
            # panel never reaches it.
            if c.kind == "btn" and core not in by_label \
                    and core not in _sidebar_labels \
                    and c.role in ("list item", "tree item",
                                   "", "button") \
                    and (_target_page_current
                         or _settings_pack_claim):
                if any(x in core for x in
                       ("追加", "add", "削除", "delete",
                        "remove", "新規", "new")):
                    return -50
                # Set CD: only a true navigation row gets
                # subpage priority; a content row (value /
                # embedded control / actionable button, CA
                # カーソルの大きさ) ranks below known pages
                # so the walk enters subpages first and only
                # presses content when nothing else remains.
                return 60 if _subpage_entry_shape(c) else 5
            if core in _sidebar_labels and _pack_claims_task:
                return -20
            if c.role == "list item" and _target_page_current:
                if any(x in core for x in
                       ("追加", "add", "削除", "delete",
                        "remove", "新規", "new")):
                    return -50
                if core not in by_label:
                    return 50
            dp = by_label.get(core_label(c.label).casefold())
            if dp is None:
                if _pack_claims_task and \
                        c.role in _SIDEBAR_TAB_ROLES:
                    return 5
                return 0
            # Set AZ: a candidate whose label is a known
            # dialog page (プロファイル) outranks same-dialog
            # content rows (palette/font buttons) even when
            # entry overlap is zero; negative pages still sink.
            return 10 + page_rank(task, dp.page_label,
                                  dp.entries, dp.negatives)
        ranked = sorted(unvisited, key=lambda c: -_rank(c))
        if _rank(ranked[0]) > 0 or _rank(ranked[-1]) < 0:
            unvisited = [c for c in ranked if _rank(c) >= 0] \
                or ranked
        # Set CO sidebar scroll: CM walk exhausted the ~5
        # visible sidebar panels, システム below the fold,
        # then fell back to content rows.  Subpage claim,
        # entry absent, no unvisited sidebar panel left:
        # scroll a bar to max once (amount-keyed, renumber
        # safe) to reveal below-fold sidebar panels before
        # pressing content.  Search jump (settings rule)
        # runs earlier; this is the in-explore fallback.
        if _subpage_claim and not _entry_visible and not any(
                core_label(c.label).casefold()
                in _sidebar_labels for c in unvisited):
            _amounts = set().union(
                *scroll_amounts.values()) \
                if scroll_amounts else set()
            for bar in view.nodes(("scr",)):
                if bar.id in in_prefs and _is_bar(bar) \
                        and bar.scroll_max > 0 \
                        and view.eff.get(bar.id) \
                        and bar.scroll_max not in _amounts:
                    return _hit(
                        "prefs-explore",
                        [Action("scr", rev, target=bar.id,
                                amount=bar.scroll_max,
                                absolute=True)],
                        "subpage entry below sidebar fold; "
                        "scroll to max to reveal sidebar "
                        "panels", task, view)
    # 1b. Below-fold mid-stop reveal (set BD, BC Chewing
    # vertical-lookup-table on_screen but pruned): scroll-
    # to-max jumps past middle rows, which stay pruned.
    # When the bar already hit max, no pack-ranked page
    # claims the target, and the mid stop is untried,
    # scroll to the middle once so middle rows enter the
    # snapshot pressable.  Bounded by history amounts.
    _positive_page = False
    if dialog_pages and unvisited:
        from .gschema_map import page_rank as _pr
        _by = {core_label(dp.page_label).casefold(): dp
               for dp in dialog_pages}
        _positive_page = any(
            (dp := _by.get(core_label(c.label).casefold()))
            is not None and _pr(task, dp.page_label,
                                dp.entries, dp.negatives) > 0
            for c in unvisited)
    _row_known = any(
        _row_key_match(task, kw) is not None
        for dp in dialog_pages
        for kw, _labs in _all_dialog_rows(dp))
    if _row_known and not _positive_page:
        for bar in view.nodes(("scr",)):
            if bar.id not in in_prefs or not _is_bar(bar) \
                    or bar.scroll_max < 2 \
                    or not view.eff.get(bar.id):
                continue
            mid = bar.scroll_max // 2
            # Set CO: amounts global across renumbered ids.
            tried = set().union(
                *scroll_amounts.values()) \
                if scroll_amounts else set()
            if bar.scroll_max in tried and mid not in tried \
                    and bar.scroll >= bar.scroll_max:
                return _hit(
                    "prefs-explore",
                    [Action("scr", rev, target=bar.id,
                            amount=mid, absolute=True)],
                    "target row may sit mid-scroll pruned "
                    "past by scroll-to-max; reveal mid stop",
                    task, view)
    # 1c. Set CA subpage return: inside a subpage (back
    # row present, a page entry was pressed, target row
    # still not visible -- visible case declined above)
    # with no unvisited btn entry deeper, go back to walk
    # the next subpage instead of Tab/chk-pressing rows
    # of the wrong subpage.  Bounded by backs < presses.
    _back = [n for n in view.nodes(("btn",))
             if n.id in in_prefs and view.pressable(n)
             and core_label(n.label).casefold()
             in ("戻る", "back")]
    _backs = sum(1 for h in history
                 if _back and h == f"act {_back[0].id}")
    _sidebar_cf = {core_label(x).casefold()
                   for x in _SETTINGS_SIDEBAR}
    # A back press that did not navigate (same snapshot,
    # no new entry pressed since) must not repeat; a new
    # subpage entry after the last back re-arms it.
    _entry_after_back = True
    if _back and f"act {_back[0].id}" in history:
        _last = len(history) - 1 - history[::-1].index(
            f"act {_back[0].id}")
        _entry_after_back = any(
            h.startswith("act ")
            and h != f"act {_back[0].id}"
            for h in history[_last + 1:])
    if _back and pressed and _backs < len(pressed) \
            and _entry_after_back \
            and not any(c.kind == "btn"
                        and core_label(c.label).casefold()
                        not in _sidebar_cf
                        for c in unvisited):
        return _hit("prefs-explore",
                    [_press_action(view, _back[0])],
                    "target row not in this subpage; go back "
                    "to walk the next subpage entry",
                    task, view)
    # 2a. Notebook interior first: unvisited page tabs
    # reveal whole inactive pages; Tab walk before them
    # burned the explore budget inside page 1 (set BD).
    # Set BP: same for a sidebar walk with no observed
    # rows -- Tab-walking page 1 reveals nothing.
    if unvisited and page_presses < 6 and (
            any(c.role in _PREFS_PAGE_ROLES
                or (c.kind == "btn" and dialog_pages
                    and _settings_context(view))
                for c in unvisited)
            or not any(n.kind in ("chk", "sel")
                       and n.id in in_prefs
                       for n in view.snapshot.walk())):
        pick = unvisited[0]
        return _hit("prefs-explore",
                    [_press_action(view, pick)],
                    f"target toggle not on this preferences "
                    f"page; explore page {pick.label}",
                    task, view)
    # 2. Tab walk when no scroll bar can reveal below-fold
    # (a bar already at max means this page was scrolled;
    # page exploration owns the next step, not more Tabs)
    has_bar = any(n.id in in_prefs and _is_bar(n)
                  for n in view.nodes(("scr",)))
    if not has_bar and tabs < 3 * (page_presses + 1) \
            and tabs < 6:
        return _hit("prefs-explore",
                    [Action("key", rev, arg="Tab")],
                    "target toggle absent in preferences "
                    "dialog; Tab walk scrolls rows into view",
                    task, view)
    # 3. next page
    if unvisited and page_presses < 6:
        pick = unvisited[0]
        return _hit("prefs-explore",
                    [_press_action(view, pick)],
                    f"target toggle not on this preferences "
                    f"page; explore page {pick.label}",
                    task, view)
    # 4. subpage return
    back = [n for n in view.nodes(("btn",))
            if n.id in in_prefs and view.pressable(n)
            and core_label(n.label).casefold()
            in ("戻る", "back")]
    backs = sum(1 for h in history
                if back and h == f"act {back[0].id}")
    _entry_after = True
    if back and f"act {back[0].id}" in history:
        _last = len(history) - 1 - history[::-1].index(
            f"act {back[0].id}")
        _entry_after = any(
            h.startswith("act ")
            and h != f"act {back[0].id}"
            for h in history[_last + 1:])
    if back and backs < len(pressed) and pressed \
            and _entry_after:
        return _hit("prefs-explore",
                    [_press_action(view, back[0])],
                    "preferences subpage exhausted; go back "
                    "to explore the next page", task, view)
    return None


def _hidden_files_rule(task, view, history):
    """Show-hidden-files shape: Ctrl+H in file managers.

    Post-AB Nautilus: generic-menu-open cycled folder/view/
    main menus and the 隠しファイル toggle inside the view
    menu was never observed.  Ctrl+H is the file-manager
    convention; fire once for an explicit show/turn-on hidden
    files task when no hidden toggle is visible (toggle-noun
    owns the visible case, earlier in the chain).
    """
    if not re.search(r"hidden files|隠しファイル", task, re.I):
        return None
    if not re.search(r"\b(show|turn on|enable)\b|表示|オン",
                     task, re.I):
        return None
    if any(h.startswith("key ctrl+h") for h in history):
        return None
    return _hit("hidden-files-shortcut",
                [Action("key", view.snapshot.rev,
                        arg="ctrl+h")],
                "file-manager Ctrl+H shows hidden files",
                task, view)


def _sel_value_rule(task, view, history):
    """Set a named combo to a named value (post-AB Maps).

    "Set the measurement system to metric": the sel is
    visible in the arrived preferences dialog but its options
    are not in the tree (value ""), so desired-rule cannot
    ground it and the model typed into search instead.  A
    unique sel whose label matches the task nouns plus an
    explicit "to <value>" literal determines the sel verb;
    live execution type-aheads the ja lexicon form.
    """
    m = re.search(r"\bset\s+(?:the\s+)?(.+?)\s+to\s+"
                  r"['\"]?([\w][\w-]*)(?:\s+in\b|\s*\.?$)",
                  task.strip(), re.I)
    if not m:
        return None
    value = m.group(2).strip()
    sels = [n for n in view.nodes(("sel",))
            if view.eff.get(n.id) and not n.readonly
            and _label_matches_task(n, task, specific=True)]
    if len(sels) != 1:
        return None
    node = sels[0]
    if any(h.startswith(f"sel {node.id} ") for h in history):
        return None
    arg = value
    for en, labels in _LEXICON.items():
        if en == value.casefold():
            arg = labels[0]
            break
    if (node.value or "").casefold() in (
            value.casefold(), arg.casefold()):
        return None
    return _hit("sel-value",
                [Action("sel", view.snapshot.rev,
                        target=node.id, arg=arg)],
                f"set {node.label} to {arg}", task, view)


# Value-control family (sets DM/DN: 0/8,0/8 -> 0/8,1/8;
# dynabook probe 2026-12-19).  Enum/numeric/slider rows do
# not share the bool-row shape: the combo row label is a
# generic noun (文字 = indent character, aid
# character_row), the cursor-size value is a radio page
# (標準/中/大/特大/最大 = 24/32/48/64/96) behind an entry
# row, Files viewer/sort live in the main window (mode
# button label = target mode; sort items in the view-
# options menu), and tab-width/line-height/mag-factor have
# no observed GUI row at all (prefs + document-properties
# + 拡大 subpage raw trees checked) -- those decline here
# and stay an honest wall, never a guessed native set.
_VALUE_FIELDS = (
    # (field regex, kind, {value: ja option label})
    (r"indent style", "sel",
     {"space": "スペース", "tab": "タブ"}),
    (r"week start day|first day of the week", "sel",
     {"monday": "月曜日", "sunday": "日曜日"}),
    (r"cursor size", "radio",
     {"24": "標準", "32": "中", "48": "大",
      "64": "特大", "96": "最大"}),
    (r"default folder viewer", "mode-btn",
     {"icon-view": "グリッド表示", "list-view": "一覧表示"}),
    (r"default sort order", "sort-menu",
     {"name": "A-Z", "size": "サイズ"}),
    (r"tab width", "spin", {}),
    (r"line height", "spin", {}),
    (r"magnifier zoom factor|magnification factor",
     "slider", {}),
    # Set DW (DU/DV fresh value keys, dynabook probe
    # 2026-12-19): segmented radio pairs in a row/menu --
    # clock-format 時刻形式 row (24時制/午前・午後),
    # Files 項目を開く操作 row (シングル/ダブルクリック),
    # editor main-menu style segment (明るい/暗いスタイル
    # + システムのスタイルに従う sibling; NOT in prefs),
    # Weather main-menu 温度の単位 radio items (摂氏/華氏;
    # the menu toggle itself is unnamed).  Thumbnails and
    # angle-units are AdwComboRow sels (サムネイルを表示
    # options このデバイスのみ/すべてのファイル/しない;
    # 角度の単位 options ラジアン/度/グラジアン, popover
    # items unnamed -- live readback cycle owns that).
    # color-scheme prefer-light has NO GUI row (Appearance
    # offers デフォルト='default' / ダーク='prefer-dark'
    # only) and declines; text-scaling stays native.
    (r"clock format", "radio-pair",
     {"12h": "午前 午後", "24h": "24時制"}),
    (r"click policy", "radio-pair",
     {"single": "シングルクリック",
      "double": "ダブルクリック"}),
    (r"show image thumbnails", "sel",
     {"never": "しない", "always": "すべてのファイル"}),
    (r"style variant", "menu-radio",
     {"dark": "暗いスタイル", "light": "明るいスタイル"}),
    (r"temperature unit", "menu-radio",
     {"fahrenheit": "華氏", "centigrade": "摂氏"}),
    (r"angle units", "sel",
     {"radians": "ラジアン", "degrees": "度"}),
    # Set EA/EB (DY/DZ slider shape, dynabook probe
    # 2026-12-19): slider rows are scr role=slider with a
    # stable AccessibleId; mouse/touchpad share the label
    # ポインターの速さ and differ only by aid + view-
    # switcher tab, night-light temperature slider is
    # unlabelled (aid scale_color_temperature, range
    # 1700-4700) behind the 夜間モード entry, cursor
    # blink slider 点滅速度 (aid blink_time_scale) holds
    # the NEGATIVE of cursor-blink-time (-2500..-100)
    # behind the a11y タイピング entry.  idle-delay is
    # the 画面が暗くなるまでの時間 combo (aid
    # blank_screen_delay_row) on the power 省電力 tab.
    # keyboard delay/repeat-interval and sleep-inactive-
    # ac-timeout have no GUI row in this build (keyboard
    # panel + a11y typing page + power saving tab raw
    # trees checked) -- honest decline, no native guess.
    (r"mouse speed", "slider-row", {}),
    (r"touchpad speed", "slider-row", {}),
    (r"night light temperature", "slider-row", {}),
    (r"cursor blink time", "slider-row", {}),
    (r"idle delay", "idle-sel", {}),
    (r"keyboard repeat delay|keyboard delay",
     "gui-less", {}),
    (r"keyboard repeat interval", "gui-less", {}),
    (r"sleep inactive ac timeout", "gui-less", {}),
    # Set EE/EF (EC/ED string shape, dynabook probe
    # 2026-12-19): Settings has no font-name / gtk-theme /
    # icon-theme / cursor-theme row in this build
    # (background=外観 panel style+accent+wallpaper grid,
    # a11y seeing page text-size/cursor-size only, privacy
    # screen-lock page has no picture row) -- GUI-less,
    # honest decline, no native guess.  Desktop background
    # picture-uri has a wallpaper grid (chk toggles named
    # by wallpaper, n_actions=0); the f45 entries set
    # picture-uri=day (night is picture-uri-dark), so the
    # day value is grid-pressable and the night value has
    # no GUI row that sets picture-uri itself.
    (r"interface font name|monospace font name|"
     r"document font name|gtk theme|icon theme|"
     r"cursor theme|screensaver picture uri",
     "gui-less", {}),
    (r"desktop background picture uri", "bg-grid", {}),
)
# field -> (slider aid, row labels, sign, arrival btn
# labels, arrival aid).  Arrival fires only when the
# entry/tab itself is observed pressable; panel arrival
# (settings-panel rule, later in the chain) owns getting
# to the host panel first.
_VALUE_SLIDERS = {
    "mouse speed": ("mouse_speed_scale",
                    ("ポインターの速さ", "pointer speed"),
                    1.0, ("マウス", "mouse"), None),
    "touchpad speed": ("touchpad_speed_scale",
                       ("ポインターの速さ",
                        "pointer speed"),
                       1.0, ("タッチパッド", "touchpad"),
                       None),
    "night light temperature": (
        "scale_color_temperature", ("色温度",),
        1.0, ("夜間モード", "night light"),
        "night_light_row"),
    "cursor blink time": (
        "blink_time_scale", ("点滅速度", "blink speed"),
        -1.0, ("タイピング", "typing"), "typing_row"),
}
_VALUE_SEL_LABELS = {
    "indent style": ("文字", "character"),
    "week start day": ("週の始まりの曜日",
                       "first day of the week"),
    "first day of the week": ("週の始まりの曜日",
                              "first day of the week"),
    "show image thumbnails": ("サムネイルを表示",
                              "show thumbnails"),
    "angle units": ("角度の単位", "angle units"),
}
# menu-radio arrival shapes: (sibling proof labels,
# arrival kind).  Style segment sits in the editor main
# menu; temperature items sit in Weather's unnamed menu.
_VALUE_MENU_RADIO = {
    "style variant": (("システムのスタイルに従う",),
                      "main-menu"),
    "temperature unit": (("温度の単位",), "unnamed-menu"),
}
_VALUE_SPIN_LABELS = {
    "tab width": ("タブの幅", "tab width"),
    "line height": ("行の高さ", "line height"),
}


def _value_control_rule(task, view, history):
    """Set an enum/radio/mode/sort/spin/slider value row.

    Only the exact "Set the <field> to <value> in the
    <app> preferences." shape, only when the value row
    itself is observed (or, for cursor-size, its entry
    row / radio page), and each target fires once --
    backend verification owns done, so a wrong press
    cannot false-succeed.
    """
    m = re.search(r"\bset\s+(?:the\s+)?(.+?)\s+to\s+"
                  r"['\"]?(-?[\w][\w.\-]*|file://[^\s]+)"
                  r"(?:\s+(?:seconds?|minutes?|ms))?"
                  r"(?:\s+in\b|\s*\.?$)",
                  task.strip(), re.I)
    if not m:
        return None
    field = _norm(m.group(1))
    value = m.group(2).strip().casefold()
    rev = view.snapshot.rev
    for pattern, kind, options in _VALUE_FIELDS:
        if not re.fullmatch(pattern, field):
            continue
        if kind == "sel":
            arg = options.get(value)
            if arg is None:
                return None
            labels = _VALUE_SEL_LABELS.get(field, ())
            sels = [n for n in view.nodes(("sel",))
                    if view.eff.get(n.id) and not n.readonly
                    and (core_label(n.label).casefold()
                         in labels
                         or n.accessible_id
                         == "character_row")]
            if len(sels) != 1:
                return None
            node = sels[0]
            if any(h.startswith(f"sel {node.id} ")
                   for h in history):
                return None
            if core_label(node.value or "") == arg:
                return None
            return _hit(
                "value-control",
                [Action("sel", rev, target=node.id,
                        arg=arg)],
                f"value-control sel {node.label} -> {arg}",
                task, view)
        if kind == "radio":
            arg = options.get(value)
            if arg is None:
                return None
            # Radio page open: grp カーソルの大きさ present.
            on_page = any(
                n.kind == "grp"
                and core_label(n.label) == "カーソルの大きさ"
                for n in view.snapshot.walk())
            if on_page:
                radios = [n for n in view.nodes(("chk",))
                          if view.pressable(n)
                          and core_label(n.label) == arg]
                if len(radios) != 1:
                    return None
                node = radios[0]
                if node.checked is True:
                    return None
                if any(h.startswith(f"chk {node.id} ")
                       for h in history):
                    return None
                return _hit(
                    "value-control",
                    [Action("chk", rev, target=node.id,
                            arg="on")],
                    f"value-control radio {arg} "
                    f"(cursor size {value})", task, view)
            entries = [n for n in view.nodes(("btn",))
                       if view.pressable(n)
                       and core_label(n.label)
                       in ("カーソルの大きさ", "cursor size")]
            if len(entries) == 1 and not any(
                    h.startswith(f"act {entries[0].id}")
                    for h in history):
                return _hit(
                    "value-control",
                    [Action("act", rev,
                            target=entries[0].id)],
                    "value-control entry カーソルの大きさ",
                    task, view)
            return None
        if kind == "mode-btn":
            arg = options.get(value)
            if arg is None:
                return None
            btns = [n for n in view.nodes(("btn",))
                    if view.pressable(n)
                    and core_label(n.label) == arg]
            if len(btns) != 1:
                return None
            if any(h.startswith(f"act {btns[0].id}")
                   for h in history):
                return None
            return _hit(
                "value-control",
                [Action("act", rev, target=btns[0].id)],
                f"value-control mode button {arg}",
                task, view)
        if kind == "sort-menu":
            # Probe 2026-12-19 (sets DO/DP seam): the view-
            # options sort items (A-Z/サイズ) set the current
            # folder's sort metadata, NOT default-sort-order
            # (item already checked サイズ while gsettings
            # stayed 'name'), and the Files preferences
            # dialog has no default-sort row.  GUI-less for
            # the default key: decline, never press the
            # per-folder menu as if it were the default.
            return None
        if kind in ("radio-pair", "menu-radio"):
            arg = options.get(value)
            if arg is None:
                return None
            def _opt_nodes(label):
                return [n for n in view.nodes(("btn", "chk"))
                        if view.pressable(n)
                        and not n.destructive
                        and (core_label(n.label) == label
                             or core_label(n.label).startswith(
                                 label + " ")
                             or core_label(n.label).startswith(
                                 label + "("))]
            # Pair proof: every option of the segment must
            # be visible together -- a lone ダブルクリック
            # elsewhere is not the click-policy row.
            present = {v: _opt_nodes(lbl)
                       for v, lbl in options.items()}
            if all(len(v) == 1 for v in present.values()):
                if kind == "menu-radio":
                    siblings, _arr = _VALUE_MENU_RADIO[field]
                    if not any(
                            core_label(n.label) == sib
                            or sib in n.label
                            for sib in siblings
                            for n in view.snapshot.walk()):
                        return None
                node = present[value][0]
                if node.checked is True:
                    return None    # already selected
                if any(h.startswith(f"act {node.id}")
                       or h.startswith(f"chk {node.id} ")
                       for h in history):
                    return None
                return _hit(
                    "value-control",
                    [_press_action(view, node)],
                    f"value-control radio {node.label} "
                    f"({field} {value})", task, view)
            if kind == "radio-pair":
                return None    # row not arrived yet
            # menu-radio arrival: open the menu carrying
            # the segment, before preferences-arrival
            # spends Ctrl+, / opens a prefs dialog that
            # does not contain the row (editor style,
            # Weather temperature; probe 2026-12-19).
            if any(core_label(w.label) in (
                    "設定", "環境設定", "preferences",
                    "settings")
                   for w in view.snapshot.windows):
                return None    # prefs dialog already open
            opens = sum(1 for h in history
                        if h.startswith("chk ")
                        and h.endswith(" on"))
            if opens >= 2:
                return None
            _siblings, arrival = _VALUE_MENU_RADIO[field]
            if arrival == "main-menu":
                toggles = [n for n in view.nodes(("chk",))
                           if view.pressable(n)
                           and core_label(n.label) in (
                               "メインメニュー", "main menu")
                           and n.checked is not True]
            else:
                # Weather: the only menu toggle is unnamed;
                # require it unique and no named main menu.
                if any(core_label(n.label) in (
                        "メインメニュー", "main menu")
                       for n in view.nodes(("chk",))):
                    return None
                toggles = [n for n in view.nodes(("chk",))
                           if view.pressable(n)
                           and not n.label.strip()
                           and n.checked is not True]
            if len(toggles) != 1:
                return None
            return _hit(
                "value-control",
                [Action("chk", rev, target=toggles[0].id,
                        arg="on")],
                f"value-control arrival: open menu for "
                f"{field}", task, view)
        if kind == "gui-less":
            # Probed GUI-less in this build (set EA/EB,
            # EE/EF string rows): decline here, never a
            # guessed native set.
            return None
        if kind == "bg-grid":
            # Only the day URI is settable from the grid
            # (f45 entries: picture-uri=day, night is
            # picture-uri-dark); night declines.
            if "f45-01-day" not in task:
                return None
            rows = [n for n in view.nodes(("chk",))
                    if view.pressable(n)
                    and core_label(n.label)
                    == "fedora 45 default"]
            if len(rows) == 1:
                node = rows[0]
                if node.checked is True:
                    return None
                if any(h.startswith(f"chk {node.id} ")
                       for h in history):
                    return None
                return _hit(
                    "value-control",
                    [Action("chk", rev, target=node.id,
                            arg="on")],
                    "value-control background grid "
                    "Fedora 45 Default (picture-uri day)",
                    task, view)
            if not any(h.startswith(
                    "native settings-panel:background")
                    for h in history):
                return _hit(
                    "value-control",
                    [native_panel_action(rev, "background")],
                    "value-control arrival: native "
                    "settings-panel:background deep link",
                    task, view)
            if not any(h.startswith("wait ")
                       for h in history):
                return _hit(
                    "value-control",
                    [Action("wait", rev,
                            amount=_SETTLE_WAIT_MS)],
                    "value-control background panel settle",
                    task, view)
            return None
        if kind in ("slider-row", "idle-sel"):
            if kind == "slider-row":
                aid, labels, sign, arr_labels, arr_aid = \
                    _VALUE_SLIDERS[field]
                rows = [n for n in view.nodes(("scr",))
                        if view.eff.get(n.id)
                        and not n.readonly
                        and n.role == "slider"
                        and (n.accessible_id == aid
                             or (not n.accessible_id
                                 and core_label(n.label)
                                 in labels
                                 and field not in (
                                     "mouse speed",
                                     "touchpad speed")))]
            else:
                aid, arr_labels, arr_aid = (
                    "blank_screen_delay_row",
                    ("省電力", "power saving"), None)
                rows = [n for n in view.nodes(("sel",))
                        if view.eff.get(n.id)
                        and not n.readonly
                        and (n.accessible_id == aid
                             or core_label(n.label) in (
                                 "画面が暗くなるまでの時間",
                                 "screen blank"))]
            if len(rows) == 1:
                node = rows[0]
                try:
                    want = float(value)
                except ValueError:
                    return None
                if kind == "idle-sel":
                    if want <= 0 or want % 60:
                        return None
                    arg = f"{int(want // 60)} 分"
                    if core_label(node.value or "") == arg:
                        return None
                    if any(h.startswith(f"sel {node.id} ")
                           for h in history):
                        return None
                    return _hit(
                        "value-control",
                        [Action("sel", rev,
                                target=node.id, arg=arg)],
                        f"value-control idle sel "
                        f"{node.label} -> {arg}",
                        task, view)
                amount = sign * want
                if any(h.startswith(f"scr {node.id} ")
                       for h in history):
                    return None
                return _hit(
                    "value-control",
                    [Action("scr", rev, target=node.id,
                            amount=amount, absolute=True)],
                    f"value-control slider {field} "
                    f"aid={aid} -> {amount:g}",
                    task, view)
            if rows:
                return None    # ambiguous rows: decline
            # Arrival: entry row / view-switcher tab, only
            # when observed pressable and not yet pressed.
            # The sidebar panel row shares some labels
            # (マウスとタッチパッド etc.) -- core_label
            # equality plus aid (when known) keeps the
            # press on the entry/tab, never the sidebar.
            entries = [n for n in view.nodes(("btn",))
                       if view.pressable(n)
                       and not n.destructive
                       and core_label(n.label)
                       in arr_labels
                       and (arr_aid is None
                            or n.accessible_id == arr_aid)]
            if len(entries) == 1 and not any(
                    h.startswith(f"act {entries[0].id}")
                    for h in history):
                return _hit(
                    "value-control",
                    [_press_action(view, entries[0])],
                    f"value-control arrival: "
                    f"{entries[0].label} for {field}",
                    task, view)
            return None
        if kind == "spin":
            labels = _VALUE_SPIN_LABELS.get(field, ())
            spins = [n for n in view.nodes(("txt",))
                     if view.eff.get(n.id)
                     and not n.readonly
                     and core_label(n.label).casefold()
                     in labels]
            if len(spins) != 1:
                return None
            node = spins[0]
            if any(h.startswith(f"set {node.id} ")
                   for h in history):
                return None
            return _hit(
                "value-control",
                [Action("set", rev, target=node.id,
                        arg=value)],
                f"value-control spin {node.label} "
                f"-> {value}", task, view)
        if kind == "slider":
            rows = [n for n in view.nodes(("btn",))
                    if core_label(n.label)
                    in ("拡大率", "magnification factor")]
            for row in rows:
                scrs = [c for c in row.walk()
                        if c.kind == "scr"
                        and c.scroll_max > 0]
                if len(scrs) != 1:
                    continue
                try:
                    amount = int(round(float(value)))
                except ValueError:
                    return None
                if any(h.startswith(f"scr {scrs[0].id} ")
                       for h in history):
                    return None
                return _hit(
                    "value-control",
                    [Action("scr", rev,
                            target=scrs[0].id,
                            amount=amount, absolute=True)],
                    f"value-control slider {row.label} "
                    f"-> {value}", task, view)
            return None
    return None


def _preferences_shortcut_rule(task, view, history, rule_history=(), dialog_pages=()):
    """Ctrl+, opens preferences in most GNOME apps.

    Unknown-B Logs/Snapshot: the main menu has no Preferences
    item at all (or no menu is observable), so menu exploration
    dead-ends.  GNOME convention is Ctrl+comma; fire it once
    for a preferences/settings task when no exact preferences
    item is visible and menu exploration already happened or
    no menu toggle exists.
    """
    if _reveal_owns(task, view, history):
        return None
    if not re.search(r"preference|settings|設定", task, re.I):
        return None
    if any(h.startswith("key ctrl+,") for h in history):
        return None
    if "menu-item" in rule_history or _prefs_arrived(view, dialog_pages):
        return None      # item already pressed / dialog open
    _oi = [i for i, h in enumerate(history)
           if h.startswith("chk ") and h.endswith(" on")]
    if _oi and any(h.startswith("act ")
                   for h in history[_oi[-1] + 1:]):
        return None      # prefs item press already happened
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
        if "key Space" not in history:
            # Set M probe: btn act selects/focuses the row but
            # does not toggle it (backend stayed empty); the
            # GtkTreeView toggle key is Space on the selected
            # row.  One Space, then confirm next snapshot.
            return _hit("dialog-checklist",
                        [Action("key", rev, arg="Space")],
                        f"toggle {want!r} row with Space",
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


def _gtk_action_rule(task, view, history, gtk_actions,
                     rule_history=(), dialog_pages=()):
    """Pack gtk-actions runtime consumption (set AS).

    Setup exploration seeded from the cheap static fetch and
    probe-verified that activating app.preferences opens the
    preferences dialog.  At runtime, when the task wants
    preferences, the dialog has not arrived, and a window
    matching the pack's app hint is present, activate the
    action once (native route, labelled as such) instead of
    hunting the hamburger.  The window hint is mandatory:
    packs for several apps load together and firing another
    app's action would activate the wrong app.  One firing
    per task; arrival/toggle rules own the dialog after.
    """
    if not gtk_actions or _NEGATION.search(task):
        return None
    if not re.search(r"preference|settings|設定", task, re.I):
        return None
    if _settings_context(view) or _prefs_arrived(view, dialog_pages):
        return None
    if any(h.startswith("native gtk-action:") for h in history) \
            or "pack-gtk-action" in rule_history:
        return None
    titles = [_norm(core_label(w.label))
              for w in view.snapshot.windows if w.label]
    apps = _snapshot_apps(view)
    # Set BF: an empty/not-ready main window (Web/Maps in BE)
    # has no title to match, but the snapshot now identifies
    # its application.  App identity matching the hint, the
    # bus name, or the object path is the same proof a title
    # match was; identity matching none of them still blocks,
    # so another app's seed never fires.  Exactly one seed
    # may claim the identity -- ambiguity declines.
    matched = []
    for ga in gtk_actions:
        hints = [_norm(h) for h in
                 (getattr(ga, "window", "") or "").split(",")
                 if _norm(h)]
        if not hints:
            continue
        title_proof = any(
            hint in t or t in hint
            for hint in hints for t in titles if t)
        app_proof = any(
            _identity_matches(
                a, *(hints + [getattr(ga, "bus_name", ""),
                              getattr(ga, "object_path", "")]))
            for a in apps)
        if title_proof or app_proof:
            matched.append(ga)
    if len({(ga.bus_name, ga.action_id)
            for ga in matched}) != 1:
        return None
    for ga in matched:
        try:
            action = native_gtk_action_action(
                view.snapshot.rev, ga.action_id, ga.bus_name,
                ga.object_path)
        except ActionError:
            continue
        return _hit("pack-gtk-action", [action],
                    f"activate {ga.action_id} on {ga.bus_name} "
                    f"(probe-verified preferences arrival)",
                    task, view)
    return None


def _gtk_action_settle_rule(task, view, history,
                            rule_history=(), dialog_pages=()):
    """Verify dialog arrival after pack-gtk-action (set AT).

    AS: the seed fired but the next snapshot was read before
    the dialog rendered / was recognised, arrival rules then
    hunted the hamburger and burned steps.  After a native
    gtk-action, if no preferences dialog has arrived yet,
    settle-wait (bounded, counted by rule_history) instead of
    acting on the pre-dialog tree.  Once arrived, toggle /
    prefs-explore own target-row reach; after the budget,
    ordinary arrival resumes (no wait loop, no refire --
    _gtk_action_rule's once-guard still holds).
    """
    if not any(h.startswith("native gtk-action:")
               for h in history):
        return None
    if _settings_context(view) or _prefs_arrived(view, dialog_pages):
        return None
    if list(rule_history).count("gtk-action-settle") >= 2:
        return None
    return _hit("gtk-action-settle",
                [Action("wait", view.snapshot.rev, amount=1200)],
                "gtk-action fired; waiting to verify "
                "preferences dialog arrival (snapshot diff)",
                task, view)


def _transition_rule(task, view, history, transitions):
    """Pack GUI transition map: target absent, open its 1-hop.

    Setup probing recorded trigger -> revealed labels.  Fire
    only when a revealed label matches the task (directly or
    via the en->ja lexicon), that label is not already on
    screen, and the trigger is uniquely pressable and not
    yet pressed.  Navigation only; the revealed screen is
    then handled by the ordinary rules/model.
    """
    if not transitions or _NEGATION.search(task):
        return None
    visible = {_norm(core_label(n.label))
               for n in view.snapshot.walk() if n.label}
    fragments = [f for f in _task_labels(task) if len(f) >= 2]
    for tr in transitions:
        hit_reveal = None
        for reveal in tr.reveals:
            rn = _norm(core_label(reveal))
            if not rn or rn in visible:
                continue
            if _label_in(reveal, task) or any(
                    _norm(f) in rn or rn in _norm(f)
                    for f in fragments):
                hit_reveal = reveal
                break
        if hit_reveal is None:
            # Task names the panel/menu itself ("about
            # settings"): probing proved this trigger opens
            # it, and its contents are not yet on screen.
            tn = _norm(core_label(tr.trigger_label))
            if tn and any(
                    _norm(f) == tn or _norm(f) in tn
                    for f in fragments) and any(
                    _norm(core_label(r)) not in visible
                    for r in tr.reveals):
                hit_reveal = tr.reveals[0]
            else:
                continue
        triggers = [n for n in view.nodes((tr.trigger_kind,))
                    if view.pressable(n) and not n.destructive
                    and _norm(core_label(n.label))
                    == _norm(core_label(tr.trigger_label))]
        if len(triggers) != 1:
            continue
        trig = triggers[0]
        if f"act {trig.id}" in history or \
                f"chk {trig.id} on" in history:
            continue
        # Ids churn across snapshots (set O: 5 firings);
        # one navigation attempt per task is enough.
        if sum(1 for h in history
               if h.startswith(("act ", "chk "))) >= 2:
            continue
        return _hit("pack-transition",
                    [_press_action(view, trig)],
                    f"transition map: {tr.trigger_label!r} "
                    f"reveals {hit_reveal!r}",
                    task, view)
    return None


def match_rule(task: str, snapshot: Snapshot, *,
               verify: Optional[Callable[[Snapshot], bool]] = None,
               history: Iterable[HistoryItem] = (),
               packs: Iterable = (),
               rule_history: Iterable[str] = ()
               ) -> Optional[RuleHit]:
    """Match one deterministic step, or None to call the model.

    ``verify`` is the caller's deterministic postcondition; when it
    already holds the answer is ``done`` without acting.  ``history``
    is prior action lines (with or without ``@rev``).
    ``rule_history`` is prior rule names (agent's rule_names), used
    for exact per-rule total-step caps.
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
    pack_transitions = tuple(
        tr for pack in packs
        for tr in getattr(pack, "transitions", ()))
    pack_gtk_actions = tuple(
        ga for pack in packs
        for ga in getattr(pack, "gtk_actions", ()))
    pack_dialog_pages = tuple(
        dp for pack in packs
        for dp in getattr(pack, "dialog_pages", ()))
    pack_nav_graph = tuple(
        e for pack in packs
        for e in getattr(pack, "nav_graph", ()) or ())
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
               _visible_toggle_flip_rule,
               # L0 nav graph before Settings search: a
               # recorded route deep-links the panel and
               # presses the subpage entry deterministically;
               # search/explore stay as fallback on decline.
               _nav_graph_rule, _value_control_rule,
               _settings_panel_rule, _subpage_nav_rule,
               _settings_scroll_reveal_rule,
               # Set AU precedence: inside an arrived prefs
               # dialog, toggle-noun/prefs-explore run before
               # menu-open/search/copy rules that used to steal
               # the step and open menus behind the dialog.
               _toggle_noun_rule, _dialog_negative_rule,
               _dialog_row_rule,
               # Set BE: probe-verified gtk-action seed for
               # main-window apps fires before menu hunting /
               # preferences-arrival burns once-only guards.
               _gtk_action_rule, _gtk_action_settle_rule,
               _prefs_explore_rule,
               _menu_open_rule,
               _save_as_rule,
               _welcome_rule, _terminal_rule, _search_select_rule,
               _terminal_copy_rule, _copy_visible_rule,
               _menu_item_rule,
               _preferences_arrival_rule,
               _hidden_files_rule, _sel_value_rule,
               _transition_rule,
               _generic_menu_rule,
               _preferences_shortcut_rule,
               _download_confirm_rule, _cdp_form_rule,
               _form_submit_rule, _bookmark_rule,
               _import_dialog_rule,
               _calc_rule, _empty_snapshot_rule,
               _anchored_fields_rule, _desired_rule):
        # Readiness/empty separation: while explicitly
        # not-ready and the bounded wait budget remains, only
        # the native settings route (needs no UI) and the
        # readiness wait may fire -- GUI rules must not burn
        # once-only guards (Ctrl+, menu open) or operate an
        # inert background behind an empty dialog.  After the
        # budget, normal rules/model resume (no wait loop).
        if getattr(snapshot, "readiness", "ready") != "ready" \
                and sum(1 for h in hist
                        if h.startswith("wait ")) < 3 \
                and fn not in (_settings_target_rule,
                               _dialog_negative_rule,
                               _gtk_action_rule,
                               _empty_snapshot_rule):
            continue
        hit = (fn(task, view, hist, pack_settings)
               if fn is _settings_target_rule
               else fn(task, view, hist, pack_transitions)
               if fn is _transition_rule
               else fn(task, view, hist, pack_gtk_actions,
                       tuple(rule_history), pack_dialog_pages)
               if fn is _gtk_action_rule
               else fn(task, view, hist, tuple(rule_history),
                       pack_nav_graph)
               if fn is _nav_graph_rule
               else fn(task, view, hist, tuple(rule_history),
                       pack_dialog_pages)
               if fn is _prefs_explore_rule
               else fn(task, view, hist, pack_dialog_pages)
               if fn in (_dialog_row_rule,
                         _dialog_negative_rule,
                         _settings_panel_rule)
               else fn(task, view, hist, tuple(rule_history),
                       pack_dialog_pages)
               if fn in (_menu_item_rule,
                         _gtk_action_settle_rule,
                         _preferences_arrival_rule,
                         _preferences_shortcut_rule,
                         _generic_menu_rule)
               else fn(task, view, hist, pack_dialog_pages)
               if fn is _menu_open_rule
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
