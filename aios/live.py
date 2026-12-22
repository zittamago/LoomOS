"""Live AT-SPI compositor scaffold (real-desktop actuator).

The mock compositor owns a semantic tree; this one owns nothing --
it re-reads the live AT-SPI tree through a provider, converts it
with aios.atspi (same pruning the model sees), and maps typed
actions back to AT-SPI calls:

    act  -> do_action(click/press/activate/toggle); a focusable
            n_actions=0 row (AdwActionRow) presses via
            grab_focus + Enter instead
    chk  -> do_action, idempotent (already in state = no-op)
    set  -> EditableText.set_text_contents (full replace);
            refused (LibreOffice/Chromium) falls back to
            clipboard paste (wl-copy + RemoteDesktop ctrl+a/v,
            prior clipboard restored), then to typing
    sel  -> do_action on the option child, else set_text_contents
    scr  -> Value.set_current_value when the object offers it
    win focus -> grab_focus;  win close -> unsupported (gated)
    key  -> AT-SPI generate_keyboard_event via AtspiKeySender
            (provider.send_key / injected key_sender); with no
            sender wired, key_supported=False and the agent
            excludes key from the grammar instead of offering a
            verb that always errors
    native -> OS native-API bypass: allowlisted gsettings spec
            executed as an argv list via the injectable
            native_runner (default subprocess gsettings set,
            no shell); rule-only, never in the model grammar.
            This is the path for controls AT-SPI cannot press
            at all (AdwActionRow 夜間モード/見る probes).
    wait/done/fail -> recorded, no AT-SPI call

Calc primitive: ``set <display> "17+25"`` on a calculator display
is a set-expression -- it expands to digit/operator/equals button
do_action calls (clearing a stale display first), because digit
entry as model actions is one barrier act per decode and the
round-3 E2E looped pressing =.  The rule layer also walks the
same sequence deterministically (aios/rules.py calc-expression);
this expansion is for direct callers / a model that emits the
expression in one line.  It is the one place a readonly txt may
be `set`: the display is not being typed into, its buttons are
being pressed.

Candidate resolution is the load-bearing detail.  Pruning folds
wrappers and reassigns short ids, so a snapshot node does not
carry its AT-SPI object.  Resolution therefore re-matches by
(window, kind, label) against the raw tree and prefers candidates
with n_actions > 0: the dynabook probe found a wrapper button
with 0 actions sitting next to the real main-menu toggle with 1,
and pressing the wrapper silently did nothing.  Duplicate
windows resolve to the focused, else most-recent window; only
two equally actionable identical labels in the same window are
ambiguous and raise instead of guessing.  Every AT-SPI/GI
exception is converted to ActionError so the agent injects it
as an error turn instead of the run dying as model-unavailable.

Provider contract: ``provider() -> list[raw_window_dict]`` in the
aios.atspi raw format, each dict optionally carrying ``obj`` (the
AT-SPI object / fake) and ``n_actions`` / ``actions`` (names).
``AtspiProvider`` below builds those dicts from a live GNOME
session via GI; it is a scaffold -- unverified on hardware until
run on the dynabook -- while LiveCompositor itself is unit-tested
against fake objects.  Snapshot caching: snapshot() re-reads the provider but returns
the cached Snapshot (same rev) while the tree is unchanged, so
rev is stable within a step, async menu rendering is picked up
on the next read, and the agent's optimistic locking keeps its
meaning; apply_batch
resolves every target against the pre-batch tree before acting,
so a set+act batch cannot lose its act target to id renumbering.
"""
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field, replace
from typing import Callable, Optional

from .actions import (Action, ActionError, canonical_key,
                      native_argv, parse_native_text_spec,
                      validate)
from .atspi import (ROLE_KIND, combo_value_and_options, convert,
                    kind_for, window_matches)
from .bilingual import match_option_label, translate_label
from .commit import core_label, exact_label_key, normalize_label
from .compositor import MockCompositor
from .model import Node, Snapshot

_CLICK_NAMES = ("click", "press", "activate", "toggle", "select",
                "loomos.toggle", "loomos.activate")


@dataclass
class Candidate:
    """One raw accessible that a snapshot node might resolve to."""
    obj: object
    role: str
    kind: str
    name: str
    n_actions: int = 0
    actions: tuple = ()
    window: str = ""
    states: frozenset = frozenset()
    children: tuple = field(default_factory=tuple)
    # Owning application + window recency/focus, for resolving
    # duplicate windows deterministically instead of refusing.
    app: str = ""
    window_focused: bool = False
    window_index: int = -1
    # Ancestor context: a タブを閉じる button is identical in every
    # tab; only its page-tab ancestor's selected/active/focused
    # state says which tab it closes (round 6).
    ancestor_states: frozenset = frozenset()
    ancestor_tab_states: frozenset = frozenset()
    ancestor_names: tuple = ()
    ancestor_tab_names: tuple = ()
    order: int = -1
    # Raw value (entry/combo content): label adoption in
    # convert() refuses a lbl that merely echoes the value, so
    # candidate naming needs the same guard or an unnamed txt
    # candidate gains a name its snapshot node never had.
    value: object = None
    # Every ancestor window title, outermost first.  A modal
    # dialog nested inside the frame tree (AdwDialog / file
    # chooser popover) is a win-kind node inside the snapshot's
    # frame window, so the snapshot window label is the frame
    # title while the candidate's innermost window is the
    # dialog title; matching only the innermost title filtered
    # out exactly the dialog controls (save dialog 保存(S),
    # folder-name txt, src12) that were present in the snapshot.
    window_chain: tuple = ()
    # True when a dialog/alert ancestor (or the node itself)
    # owns this candidate: dialog controls outrank identical
    # labels in the frame behind the modal.
    in_dialog: bool = False
    labelled_by: bool = False
    options: tuple = ()
    description: str = ""
    has_popup: bool = False
    accessible_id: str = ""

    @property
    def actionable(self) -> bool:
        return self.n_actions > 0 or bool(self.actions)

    @property
    def focusable(self) -> bool:
        return "focusable" in self.states

    @property
    def pressable(self) -> bool:
        """do_action-able, or focusable (grab_focus + Enter).

        Resolution ranks pressable above the non-focusable
        n_actions=0 wrapper, so a focusable row is never
        refused as ambiguous against its wrapper twin.
        """
        return self.actionable or self.focusable


def _n_actions(raw: dict) -> int:
    if raw.get("n_actions") is not None:
        try:
            return int(raw["n_actions"])
        except (TypeError, ValueError):
            return 0
    obj = raw.get("obj")
    fn = getattr(obj, "get_n_actions", None)
    if callable(fn):
        try:
            return int(fn())
        except Exception:
            return 0
    return len(raw.get("actions") or ())


def _cand_enabled(cand: Candidate) -> bool:
    """convert()'s enabled read, from candidate states."""
    return (not cand.states
            or bool(cand.states
                    & {"enabled", "sensitive", "focusable"}))


def _spliced_children(cand: Candidate) -> list[Candidate]:
    """Children with information-free grp wrappers spliced in.

    Mirrors aios.atspi._convert: an unnamed (or parent-echoing),
    enabled, unfocused grp contributes its children as siblings
    of the parent's other children.  That splicing is what makes
    a lbl inside a wrapper adjacent to the entry it labels, and
    a lbl nested in a button's box a direct label child -- the
    snapshot label derivation candidate naming must reproduce,
    or dialog controls present in the snapshot (folder-name
    txt, save-dialog 保存(S)) have no matching candidate.
    """
    out = []
    for child in cand.children:
        if child.kind == "grp" and _cand_enabled(child) \
                and "focused" not in child.states \
                and "focusable" not in child.states \
                and not (child.states & {"read only", "readonly"}) \
                and (not child.name or child.name == cand.name):
            out.extend(_spliced_children(child))
        else:
            out.append(child)
    return out


def _adopt_candidate_labels(cand: Candidate) -> None:
    """Reproduce convert()'s label derivation on one candidate.

    Two adoptions, both value-guarded exactly as in atspi.py:
    (1) an unnamed btn/chk/lnk/txt adopts a label child (through
    spliced grp wrappers -- a dialog button's text often sits
    in a nested box, not a direct lbl child); (2) an unnamed
    txt/sel/chk/btn/lnk adopts the lbl immediately before it in
    the spliced sibling sequence (label-for adjacency: the
    folder-name dialog's フォルダー名 lbl + unnamed entry became
    snapshot txt フォルダー名 while the raw entry stayed unnamed,
    so resolution found no candidate).  A sel whose name merely
    echoes its value is cleared first, as convert() does, so a
    preceding field lbl can be adopted instead.
    """
    if cand.kind == "sel" and cand.value is not None \
            and cand.name == str(cand.value) \
            and not cand.labelled_by:
        cand.name = ""
    if cand.kind == "sel" and cand.labelled_by \
            and not cand.options and cand.value is not None \
            and cand.name == str(cand.value):
        cand.value = None   # name is field label, selection unknown
    # Sibling adoption first (convert prunes siblings before
    # folding label children): a lbl naming a nested entry must
    # not also name the unnamed button wrapping both.
    siblings = _spliced_children(cand)
    consumed = set()
    # Switch row (set U): labelled row + unnamed chk child
    # (+ lbl subtitle), or unnamed row + lbl title/subtitle
    # + unnamed chk.  Mirror atspi._bind_switch_row: the
    # toggle candidate adopts the row label and inherits
    # row focusability, so the bound snapshot chk resolves
    # to the toggle (kind rank 0), not the row wrapper.
    if cand.kind in ("grp", "btn", "lnk"):
        _sw = [c for c in siblings
               if c.kind == "chk" and not c.name]
        _others = [c for c in siblings
                   if not _sw or c is not _sw[0]]
        if len(_sw) == 1 and all(
                c.kind == "lbl" for c in _others):
            _label = cand.name or next(
                (c.name for c in _others
                 if c.name and len(c.name) <= 40), "")
            if _label and _label.casefold() not in (
                    "true", "false", "はい", "いいえ"):
                _sw[0].name = _label
                if cand.focusable and not _sw[0].focusable:
                    _sw[0].states = frozenset(
                        set(_sw[0].states) | {"focusable"})
    for prev, nxt in zip(siblings, siblings[1:]):
        if prev.kind == "lbl" and prev.name \
                and _cand_enabled(prev) \
                and nxt.kind in ("txt", "sel", "chk", "btn", "lnk") \
                and not nxt.name and len(prev.name) <= 40 \
                and (prev.name != nxt.value
                     or (nxt.kind == "sel" and not nxt.options)):
            nxt.name = prev.name
            if nxt.kind == "sel" and prev.name == nxt.value \
                    and not nxt.options:
                nxt.value = None
            consumed.add(id(prev))
    for prev, nxt in zip(siblings, siblings[1:]):
        if prev.kind in ("btn", "chk") and not prev.name \
                and nxt.kind == "lbl" and nxt.name \
                and _cand_enabled(nxt) and len(nxt.name) <= 40 \
                and id(nxt) not in consumed:
            # Label-after-control (switch row), mirroring
            # atspi._prune_siblings.
            prev.name = nxt.name
            consumed.add(id(nxt))
    # Checklist / radiolist row (post-K + GTK4 Zenity GtkColumnView):
    # toggle cell (chk unnamed or TRUE/FALSE, btn TRUE/FALSE, or an unnamed
    # table cell wrapping an unnamed check box / radio button) + choice cell
    # sibling.  Mirror atspi._merge_checklist_rows so the merged snapshot chk
    # resolves to the actual toggle/radio candidate, not the text cell.
    _bool = {"true", "false", "はい", "いいえ"}
    _unwrapped_siblings = []
    for c in siblings:
        if c.role == "table cell" and not c.name:
            inner_s = _spliced_children(c)
            if len(inner_s) == 1 and not inner_s[0].name and (
                    inner_s[0].kind == "chk"
                    or inner_s[0].role == "radio button"):
                _unwrapped_siblings.append(inner_s[0])
                continue
        _unwrapped_siblings.append(c)
    _toggles = [c for c in _unwrapped_siblings
                if (c.kind == "chk" or c.role == "radio button")
                and (not c.name or c.name.casefold() in _bool)
                or c.kind == "btn" and c.name.casefold() in _bool]
    _choices = [c for c in _unwrapped_siblings
                if c.kind in ("btn", "lbl") and c.name
                and c.name.casefold() not in _bool
                and c not in _toggles]
    if len(_toggles) == 1 and len(_choices) == 1:
        _toggles[0].kind = "chk"
        _toggles[0].name = _choices[0].name
    else:
        # Set BH: a whole table of toggle/label pairs spliced
        # into one sibling sequence (Anthy menu-label table:
        # unnamed toggle cell + label cell, x6).  The
        # exactly-one mirror above never fires there, so the
        # merged snapshot chk had no live candidate.  Adopt
        # pair-wise on exact adjacency, mirroring the
        # convert-side pair merge.
        for prev, nxt in zip(siblings, siblings[1:]):
            if prev.kind == "chk" and not prev.name \
                    and nxt.kind in ("btn", "lbl") and nxt.name \
                    and nxt.name.casefold() not in _bool:
                prev.name = nxt.name
    if not cand.name and cand.kind in ("btn", "chk", "lnk", "txt"):
        for child in siblings:
            if child.kind == "lbl" and child.name \
                    and id(child) not in consumed \
                    and child.name != cand.value:
                cand.name = child.name
                break


def flatten_candidates(raw_windows) -> list[Candidate]:
    """Raw dicts -> candidates with owning-window titles attached.

    Each candidate also carries its application, whether its
    window is focused/active, and the window's index in tree
    order (later = more recent), so duplicate windows resolve
    to the focused / most-recent one instead of "ambiguous".
    Candidate names reproduce convert()'s label adoption
    (child lbl through wrappers, sibling label-for), and the
    window chain records every ancestor window so a dialog
    nested in the frame still matches the frame-titled
    snapshot window that contains it.
    """
    out: list[Candidate] = []
    counter = {"window": -1, "order": -1}

    def walk(raw, window, app="", window_focused=False,
             window_index=-1, ancestor_states=frozenset(),
             ancestor_tab_states=frozenset(), ancestor_names=(),
             ancestor_tab_names=(), window_chain=(),
             in_dialog=False):
        role = str(raw.get("role") or "").lower()
        kind = kind_for(role, raw.get("states") or (),
                        raw.get("actions") or ())
        name = " ".join(str(raw.get("name") or "").split())
        states = frozenset(str(s).lower()
                           for s in raw.get("states") or ())
        if role == "application":
            app = name or app
        if raw.get("app"):
            app = str(raw["app"])
        if kind == "win":
            window_chain = window_chain + (name,)
            # Outermost title: the snapshot window containing a
            # nested dialog is the frame, not the dialog.
            window = window_chain[0]
            counter["window"] += 1
            window_index = counter["window"]
            window_focused = window_focused or bool(
                states & {"focused", "active"})
        in_dialog = in_dialog or role in ("dialog", "alert")
        value = raw.get("value")
        if kind == "sel":
            # AdwComboRow: name is the field label, selection is
            # a descendant list-item; a provider value echoing
            # the name is provisional, not a selection echo to
            # clear (convert() derives the same way).
            item_value, _opts = combo_value_and_options(
                raw.get("children"))
            if item_value is not None and (
                    value is None or str(value) == name):
                value = item_value
        counter["order"] += 1
        cand = Candidate(
            obj=raw.get("obj"), role=role, kind=kind, name=name,
            n_actions=_n_actions(raw),
            actions=tuple(raw.get("actions") or ()),
            window=window, states=states, app=app,
            window_focused=window_focused,
            window_index=window_index,
            ancestor_states=ancestor_states,
            ancestor_tab_states=ancestor_tab_states,
            ancestor_names=ancestor_names,
            ancestor_tab_names=ancestor_tab_names,
            order=counter["order"], value=value,
            window_chain=window_chain, in_dialog=in_dialog,
            labelled_by=bool(raw.get("labelled_by")),
            options=tuple(raw.get("options") or ()),
            description=" ".join(str(raw.get("description") or "").split()),
            has_popup=bool(states & {"has popup", "has-popup"}),
            accessible_id=str(raw.get("accessible_id") or ""))
        out.append(cand)
        cand.children = tuple(
            walk(c, window, app, window_focused, window_index,
                 ancestor_states | states,
                 # Only page-tab ancestors count for tab-close
                 # resolution: the frame's active state is shared
                 # by every tab in the window and would tie them.
                 ancestor_tab_states | states
                 if role == "page tab" else ancestor_tab_states,
                 ancestor_names + ((name,) if name else ()),
                 ancestor_tab_names + ((name,) if name else ())
                 if role == "page tab" else ancestor_tab_names,
                 window_chain, in_dialog)
            for c in raw.get("children") or ())
        _adopt_candidate_labels(cand)
        return cand

    for raw in raw_windows or ():
        walk(raw, "")
    return out


def _label_match(node_label: str, cand_name: str) -> int:
    """0 exact, 1 same core label under menu decoration
    (保存 vs 保存(S) / _保存(_S) / 保存(S) Ctrl+S) or with a
    qualifier suffix (draft.txt. ファイル), 2 node label is the
    head of a truncated candidate, -1 no match.

    The old prefix rule (cand startswith node label) matched
    保存しない / 保存のコピー for a 保存 node at the same tier as
    the real 保存(S), so resolution read as ambiguous and the
    editor save never fired live (round 6).  Prefix now needs a
    separator boundary, and decoration is stripped via
    commit.core_label instead of guessed by prefix.
    """
    a, b = normalize_label(node_label), normalize_label(cand_name)
    if not a or not b:
        # Symbol labels (/ - . ( )) normalise to "": only an
        # exact match counts (÷ != (), but "" == "" for an
        # unnamed txt still matches its unnamed candidate).
        return 0 if exact_label_key(node_label) == \
            exact_label_key(cand_name) else -1
    if a == b:
        return 0
    if core_label(node_label) == core_label(cand_name):
        return 1
    if b.startswith(a + " ") or b.startswith(a + ". "):
        return 1
    if node_label.endswith("…") and cand_name.startswith(
            node_label[:-1].rstrip()):
        return 2
    # convert() caps labels at a segment boundary without an
    # ellipsis (atspi._short_label): the snapshot label is the
    # head segment, the candidate carries the full text after
    # the segment punctuation.
    if len(node_label) >= 12 and cand_name.startswith(node_label) \
            and cand_name[len(node_label):len(node_label) + 1] \
            in "。．.:：;；|｜/／、,，-–—":
        return 2
    return -1


_TAB_CLOSE_LABELS = {"タブを閉じる", "close tab", "close the tab"}
_PRESSABLE_KINDS = ("btn", "lnk", "chk")


def _kind_rank(node_kind: str, cand: Candidate) -> Optional[int]:
    """0 same kind, 1 pressable-kind mismatch, 2 dialog-shape
    mismatch, None incompatible.

    A 保存(S) menu item is btn in the snapshot but a toolkit may
    expose it as check/radio menu item (chk/grp-mapped btn);
    exact kind still wins, cross-kind only fills the gap.  Rank
    2 covers the tree changing shape between snapshot and
    resolution (a name field re-exposed as combo/entry, an
    actionable grp-mapped control): only candidates that can
    actually perform the verb qualify -- an actionable grp for
    a btn, a txt/sel pair for a name field -- never a wrapper.
    """
    if cand.kind == node_kind:
        return 0
    if node_kind in _PRESSABLE_KINDS \
            and cand.kind in _PRESSABLE_KINDS:
        return 1
    if node_kind in ("txt", "sel") and cand.kind in ("txt", "sel"):
        return 2
    if node_kind in _PRESSABLE_KINDS and cand.kind == "grp" \
            and cand.actionable:
        return 2
    return None


_DIALOG_NODE_RE = re.compile(
    r"保存しますか|変更を保存|save changes|do you want to save|"
    r"unsaved changes|新しいフォルダー|new folder|名前を変更|"
    r"rename|確認|confirm", re.I)


def _dialogish(node: Node) -> bool:
    """Snapshot win is a modal dialog, not the editor frame.

    The dialog may carry the file title as its label, exactly
    like the frame behind it; label matching alone then resolves
    win focus to the frame and the modal stays unfocused.
    """
    if node.kind != "win":
        return False
    texts = [node.label or ""] + [n.label or "" for n in node.walk()]
    if any(_DIALOG_NODE_RE.search(t) for t in texts):
        return True
    buttons = {(n.label or "").strip().casefold()
               for n in node.walk()
               if n.kind in ("btn", "lnk", "chk")
               and n.pressable}
    return bool({"保存", "save"} & buttons
                and buttons & {"保存しない", "キャンセル",
                               "cancel", "discard"})


def resolve(node: Node, window_label: str,
            candidates: list[Candidate]) -> Candidate:
    """Best raw candidate for a snapshot node.

    Pressable first (n_actions>0, then focusable n_actions=0
    rows via the -n_actions tiebreak), non-focusable wrappers
    last: a focusable row must not read as ambiguous against
    an identical wrapper.
    """
    tab_close = core_label(node.label) in _TAB_CLOSE_LABELS
    dialogish = _dialogish(node)

    def score(ignore_window=False):
        scored = []
        for cand in candidates:
            kind_rank = _kind_rank(node.kind, cand)
            if kind_rank is None:
                continue
            match = _label_match(node.label, cand.name)
            if match < 0:
                continue
            if window_label and not ignore_window:
                # Any ancestor window may be the snapshot
                # window: a dialog nested in the frame carries
                # the dialog title innermost, the frame title
                # outermost, and the snapshot node sits in the
                # frame window.  Matching only the innermost
                # title dropped dialog 保存(S)/name-txt
                # candidates entirely (src12).
                chain = cand.window_chain or (
                    (cand.window,) if cand.window else ())
                if chain and not any(
                        _label_match(window_label, title) >= 0
                        or _label_match(title, window_label) >= 0
                        for title in chain if title):
                    continue
            if cand.states and "showing" not in cand.states \
                    and "visible" not in cand.states:
                continue
            # Duplicate windows: focused window first, then most
            # recent (highest tree index), then a focused control.
            # タブを閉じる duplicates inside one window resolve to
            # the focused/active/selected tab's button (ancestor
            # state), not to an ambiguity refusal (round 6).
            # Without any selected state, the tab whose name
            # matches the focused window's title is the active
            # one (editor frame title = current file); a
            # remaining tie falls to focused-window order below
            # instead of refusing.  A dialog-owned candidate
            # outranks an identical label in the frame behind
            # the modal (save dialog 保存(S) vs the menu item
            # behind it), and a focused control outranks its
            # unfocused twin (the folder-name entry).
            active_tab = bool(
                (cand.states | cand.ancestor_tab_states)
                & {"selected", "active", "focused"})
            tab_title = bool(tab_close and cand.window and any(
                _label_match(tab_name, cand.window) >= 0
                or _label_match(cand.window, tab_name) >= 0
                for tab_name in cand.ancestor_tab_names))
            dialog_rank = 0 if not dialogish \
                or cand.role in ("dialog", "alert") else 1
            # Same-name chk twins (AD/AF): checked-state and
            # role identity separate the snapshot node from
            # its twin before any ambiguity refusal.
            checked_mismatch = bool(
                node.checked is not None
                and ("checked" in cand.states
                     or "pressed" in cand.states)
                is not node.checked)
            role_mismatch = bool(
                node.role and cand.role != node.role)
            popup_mismatch = bool(
                getattr(node, "has_popup", False) != cand.has_popup)
            desc_mismatch = bool(
                getattr(node, "description", "")
                and _label_match(node.description, cand.description) < 0)
            aid_mismatch = bool(
                getattr(node, "accessible_id", "")
                and cand.accessible_id != node.accessible_id)
            scored.append((dialog_rank, match, kind_rank,
                           checked_mismatch, role_mismatch,
                           popup_mismatch, desc_mismatch, aid_mismatch,
                           not cand.pressable,
                           -cand.n_actions,
                           not cand.in_dialog,
                           "focused" not in cand.states,
                           not (tab_close and active_tab),
                           not tab_title,
                           not cand.window_focused,
                           -cand.window_index,
                           not active_tab, cand))
        return scored

    scored = score()
    if not scored and window_label and node.kind != "win":
        # Window-title mismatch alone must not strand a control
        # that is present and uniquely labelled: the snapshot
        # window label may be truncated/adopted, or the dialog
        # may have been re-parented since the snapshot.  Retry
        # without the window filter; ranking (dialog, focused,
        # recent) and the ambiguity refusal below still apply,
        # so two equally actionable identical labels in other
        # windows refuse instead of guessing.
        scored = score(ignore_window=True)
    if not scored and node.kind == "win":
        # Dialog windows: the snapshot label is the question text
        # (possibly truncated) or empty, and the raw frame name
        # may be the app/file title instead, so label matching
        # finds nothing and win focus could never target the
        # modal blocking the task.  Fall back to role: a sole
        # dialog/alert candidate, else the focused/most-recent
        # dialog, else a sole window.
        wins = [c for c in candidates if c.kind == "win"
                and c.name != "Main stage"]
        dialogs = [c for c in wins
                   if c.role in ("dialog", "alert")]
        pool = dialogs or wins
        if pool:
            pool.sort(key=lambda c: (c.window_focused,
                                     c.window_index))
            return pool[-1]
    if not scored:
        raise ActionError(
            f"live: no AT-SPI candidate for {node.kind} "
            f"{node.id} {node.label!r}")
    scored.sort(key=lambda t: t[:-1])
    best = scored[0]
    tied = [t[-1] for t in scored
            if t[:-1] == best[:-1]
            and t[-1].obj is not best[-1].obj]
    if tied and tab_close:
        # No selected/active state and no title match: focused
        # window first, then window order, then tab order --
        # deterministic active-tab preference, not a refusal
        # that burns the error budget on every editor task.
        pool = [best[-1]] + tied
        return max(pool, key=lambda c: (c.window_focused,
                                        c.window_index, c.order))
    if tied and node.kind in ("btn", "lnk", "chk"):
        pool = [best[-1]] + tied
        # List-like identical duplicates (>=3, same kind+label, e.g. search
        # results all named 京都): identity is already lost in
        # label resolution and the entries are interchangeable
        # for a non-destructive press; refusing burned the
        # whole error budget (unknown-B maps-search).  Pick
        # tree order deterministically.  Destructive or
        # differently-labelled ties still refuse.
        if len(pool) >= 3 and not getattr(node, "destructive", False) and len(
                {(c.kind, c.name.strip().casefold())
                 for c in pool}) == 1:
            return min(pool, key=lambda c: c.order)
        # Same-name chk twin pair (menu check item + prefs
        # check box bound to one setting, AD/AF Text Editor):
        # identical kind+label+checked state, non-destructive
        # -- flipping either flips the backend, so tree
        # order beats refusing every attempt.
        if node.kind == "chk" \
                and not getattr(node, "destructive", False) \
                and len({(c.kind, c.name.strip().casefold(),
                          "checked" in c.states)
                         for c in pool}) == 1:
            return min(pool, key=lambda c: c.order)
        raise ActionError(
            f"live: ambiguous AT-SPI candidates for {node.id} "
            f"{node.label!r} ({len(tied) + 1} equally actionable); "
            "refusing to guess")
    return best[-1]


# ------------------------------------------------------- calc primitive

CALC_BUTTON_LABELS = {
    "+": ("+", "＋", "足し算", "加算", "plus"),
    "-": ("-", "−", "－", "引き算", "減算", "minus"),
    "*": ("*", "×", "✕", "掛け算", "乗算", "multiply", "times"),
    "/": ("/", "÷", "割り算", "除算", "割る", "divide"),
    "=": ("=", "＝", "等しい", "equals"),
    ".": (".", "．", "小数点", "point"),
    "C": ("c", "クリア", "clear", "全消去"),
}
_EXPR_RE = re.compile(r"^[0-9][0-9.+\-*/÷×() ]*=?$")


def is_calc_expression(text: str) -> bool:
    text = (text or "").strip()
    return bool(_EXPR_RE.match(text)) and any(
        c in text for c in "+-*/÷×")


def calc_tokens(expression: str) -> list[str]:
    """Expression -> button tokens, equals appended if missing."""
    expr = re.sub(r"\s+", "", expression or "")
    expr = expr.replace("÷", "/").replace("×", "*")
    if not is_calc_expression(expr):
        raise ActionError(f"live: not a calc expression {expression!r}")
    tokens = [c for c in expr if c not in "()"]
    if tokens[-1] != "=":
        tokens.append("=")
    return tokens


def calc_button_node(token: str, snapshot: Snapshot,
                     window_id: Optional[str] = None) -> Node:
    """Snapshot btn for one calc token (unique, enabled).

    exact_label_key: normalize_label strips / - . ( ) to "", so
    ÷ matched the parenthesis buttons and looked ambiguous.
    Duplicate windows resolve to focused, else most recent.
    """
    labels = {exact_label_key(x)
              for x in CALC_BUTTON_LABELS.get(token, (token,))}
    hits = []          # (window_index, window_focused, node)
    for idx, win in enumerate(snapshot.windows):
        if window_id and win.id != window_id:
            continue
        hits.extend((idx, win.focused, n) for n in win.walk()
                    if n.kind in ("btn", "lnk") and n.enabled
                    and n.pressable
                    and exact_label_key(n.label) in labels)
    if not hits:
        raise ActionError(
            f"live: calc button {token!r}: 0 candidates")
    if len(hits) > 1:
        focused = [h for h in hits if h[1]]
        pool = focused or hits
        latest = max(h[0] for h in pool)
        pool = [h for h in pool if h[0] == latest]
        if len(pool) != 1:
            raise ActionError(
                f"live: calc button {token!r}: {len(hits)} "
                "candidates")
        hits = pool
    return hits[0][2]


def calc_expression_actions(expression: str, snapshot: Snapshot,
                            window_id: Optional[str] = None,
                            clear_stale: bool = True) -> list[Action]:
    """Set-expression expansion as snapshot act actions.

    Internal expansion only: several acts are not a legal model
    batch (barrier uniqueness), they are executed by the adapter
    in one apply.  A stale (non-zero) display is cleared first so
    set-expression has replace semantics.
    """
    actions = []
    if clear_stale:
        displays = [n for w in snapshot.windows
                    if window_id is None or w.id == window_id
                    for n in w.walk() if n.kind == "txt"]
        if any((n.value or "").strip() not in ("", "0", "0.")
               for n in displays):
            try:
                clear = calc_button_node("C", snapshot, window_id)
                actions.append(Action("act", snapshot.rev,
                                      target=clear.id))
            except ActionError:
                pass
    for token in calc_tokens(expression):
        button = calc_button_node(token, snapshot, window_id)
        actions.append(Action("act", snapshot.rev, target=button.id))
    return actions


def _is_calc_display(node: Node, window: Optional[Node]) -> bool:
    if node.kind != "txt":
        return False
    if window is not None and re.search(
            r"電卓|calculator", window.label, re.I):
        return True
    return bool(re.search(r"表示|display|result|結果",
                          node.label, re.I))


# ------------------------------------------------------------- actuator

def _live_error(what: str, exc: BaseException) -> ActionError:
    """AT-SPI/GI failure as ActionError (agent error injection).

    A raw GI exception escaping LiveCompositor killed the whole
    run and tier1 tagged it model-unavailable; as ActionError
    the agent feeds it back to the model, counts it against the
    consecutive-error budget, and tier1 tags it L4-execution.
    """
    return ActionError(
        f"live: AT-SPI {what} failed: "
        f"{type(exc).__name__}: {exc}")


_COMPONENT_GRAB_UNSET = object()
_component_grab_cache = _COMPONENT_GRAB_UNSET


def _component_grab_focus(obj) -> bool:
    """Atspi.Component.grab_focus(obj), False when unavailable.

    The unbound interface call, like Atspi.Text.get_text: some
    GI objects expose grab_focus only through the Component
    interface.  The lookup is cached; any failure (no GI, no
    Component, call refused/raised) is False, never an escape.
    """
    global _component_grab_cache
    if _component_grab_cache is _COMPONENT_GRAB_UNSET:
        fn = None
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi
            fn = getattr(getattr(Atspi, "Component", None),
                         "grab_focus", None)
        except Exception:
            fn = None
        _component_grab_cache = fn if callable(fn) else None
    if _component_grab_cache is None:
        return False
    try:
        return _component_grab_cache(obj) is not False
    except Exception:
        return False


def _grab_focus(obj) -> bool:
    """obj.grab_focus(), else Atspi.Component.grab_focus(obj)."""
    if obj is None:
        return False
    grab = getattr(obj, "grab_focus", None)
    if callable(grab):
        try:
            if grab() is not False:
                return True
        except Exception:
            pass
    return _component_grab_focus(obj)


_selection_select_cache = _COMPONENT_GRAB_UNSET


def _try_select(cand: Candidate) -> bool:
    """Select a list/table row via the AT-SPI Selection iface.

    Nautilus file rows (src14 probe): the row/cell's only
    do_action is ``listitem.scroll-to`` -- act never selected
    the file (no SELECTED state), so the following F2/Delete
    key did nothing and rename/trash burned max_steps.
    ``Atspi.Selection.select_child(list, index)`` does select
    (SELECTED state + "…を選択しました" status).  Returns
    True only when selection actually landed.
    """
    global _selection_select_cache
    obj = cand.obj
    get_parent = getattr(obj, "get_parent", None)
    if not callable(get_parent):
        return False
    try:
        parent = get_parent()
    except Exception:
        return False
    if parent is None:
        return False
    # Row candidate: parent is the list.  Cell candidate:
    # parent is the row, whose parent is the list.
    for container, child in ((parent, obj),
                             (getattr(parent, "get_parent",
                                      lambda: None)(), parent)):
        if container is None:
            continue
        # Only a list-like container selects rows; a table
        # row "selecting" its cell is not file selection.
        role_fn = getattr(container, "get_role_name", None)
        try:
            container_role = role_fn() if callable(role_fn) \
                else ""
        except Exception:
            container_role = ""
        if container_role not in (
                "list", "list box", "tree", "tree table",
                "table", "page tab list", "notebook", ""):
            continue
        if container_role == "" and child is obj \
                and cand.role == "table cell":
            continue
        index = None
        get_count = getattr(container, "get_child_count", None)
        get_child = getattr(container, "get_child_at_index", None)
        if callable(get_count) and callable(get_child):
            try:
                for i in range(int(get_count())):
                    other = get_child(i)
                    if other is child or (
                            other is not None
                            and getattr(other, "get_name",
                                        lambda: None)()
                            == getattr(child, "get_name",
                                       lambda: None)()
                            and getattr(other, "get_role_name",
                                        lambda: None)()
                            == getattr(child, "get_role_name",
                                       lambda: None)()):
                        index = i
                        break
            except Exception:
                index = None
        if index is None:
            continue
        select = getattr(container, "select_child", None)
        if callable(select):
            try:
                if select(index) is not False:
                    return True
            except Exception:
                pass
        if _selection_select_cache is _COMPONENT_GRAB_UNSET:
            fn = None
            try:
                import gi
                gi.require_version("Atspi", "2.0")
                from gi.repository import Atspi
                fn = getattr(getattr(Atspi, "Selection", None),
                             "select_child", None)
            except Exception:
                fn = None
            _selection_select_cache = fn if callable(fn) else None
        if _selection_select_cache is not None:
            try:
                if _selection_select_cache(
                        container, index) is not False:
                    return True
            except Exception:
                pass
    return False


def _sender_supports_cycle(key_sender) -> bool:
    if key_sender is None:
        return False
    if getattr(key_sender, "supports_window_cycle", False):
        return True
    owner = getattr(key_sender, "__self__", None)
    return bool(owner is not None
                and getattr(owner, "supports_window_cycle", False))


def _activate_window_shell_bridge(cand) -> bool:
    """Try deterministic Wayland window activation via LoomOS GNOME Shell bridge.

    Calls local session D-Bus org.loomos.ShellBridge.ActivateWindow(query, 0).
    Returns True only when activation is subsequently proven by AT-SPI state;
    silently returns False when the bridge extension is not running.
    """
    query = (cand.window or cand.app or "").strip()
    if not query:
        return False
    try:
        import gi
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.loomos.ShellBridge",
            "/org/loomos/ShellBridge",
            "org.loomos.ShellBridge",
            "ActivateWindow",
            GLib.Variant("(si)", (query, 0)),
            GLib.VariantType("(b)"),
            Gio.DBusCallFlags.NO_AUTO_START,
            500,
            None,
        )
        ok = bool(res.unpack()[0]) if res is not None else False
    except Exception:
        return False
    if not ok:
        return False
    import time as _time
    deadline = _time.monotonic() + 0.35
    while _time.monotonic() < deadline:
        if _window_activation_proven(cand):
            return True
        _time.sleep(0.05)
    return _window_activation_proven(cand)


def _activate_window_wayland(cand, key_sender,
                             max_cycles: int = 6) -> bool:
    """Wayland fallback when AT-SPI grab_focus cannot raise an inactive window.

    Tries LoomOS ShellBridge D-Bus activation first (5ms, deterministic);
    if unavailable, falls back to cycling with alt+Escape via Mutter
    RemoteDesktop until _window_activation_proven(cand) turns True.
    """
    if _window_activation_proven(cand):
        return True
    if _activate_window_shell_bridge(cand):
        return True
    if not _sender_supports_cycle(key_sender):
        return False
    windows = [anc for anc in _ancestor_chain(cand.obj)
               if _obj_role(anc) in ("dialog", "alert",
                                     "frame", "window")]
    if not windows or not _live_obj_states(windows[-1]):
        return False
    import time as _time
    for _ in range(max_cycles):
        try:
            key_sender("alt+Escape")
        except Exception:
            return False
        deadline = _time.monotonic() + 0.35
        while _time.monotonic() < deadline:
            if _window_activation_proven(cand):
                return True
            _time.sleep(0.05)
    return _window_activation_proven(cand)


def _sibling_arrow_hint(cand, candidates):
    """If a sibling in the same container holds keyboard focus, prefer arrows.

    Check ``focused`` ONLY (never ``selected`` alone): GTK GtkListBox keeps
    ``selected`` on the active sidebar row even while keyboard focus sits in
    the right-hand content pane, so arrowing on ``selected`` wasted 64 arrows
    in the content pane before Tab ever ran.
    """
    if not candidates or cand.role not in (
            "button", "list item", "tree item", "page tab"):
        return None
    if not cand.ancestor_names:
        return None
    for sib in candidates:
        if sib is cand or sib.name == cand.name:
            continue
        if sib.window == cand.window \
                and sib.role == cand.role \
                and sib.ancestor_names == cand.ancestor_names \
                and "focused" in sib.states:
            return ("ArrowUp", "ArrowDown") if cand.order < sib.order \
                else ("ArrowDown", "ArrowUp")
    return None


def _keyboard_walk(name, key_sender, focus_probe,
                   press_key="Enter", arrows=False,
                   max_seconds: float = 15.0,
                   prefer_arrows=None,
                   target_obj=None) -> bool:
    """Tab/Arrow walk to a focusable candidate, Enter on arrival.

    Settings-panel probe 2026-12-17 (dynabook, network->sound):
    sidebar rows are role=button, n_actions=0, FOCUSABLE/
    SELECTABLE; do_action/select_child/grab_focus (obj and
    Component, atspi_error) never switch panels, but Tab from
    panel content reaches the sidebar in order (サウンド at
    Tab 11, deepest システム at Tab 26) and Enter switches.
    The old Tab limit of 16 could not reach deep panels
    (プライバシーとセキュリティ/システム), so walk up to 40
    Tabs / 32 ArrowDowns, breaking a phase when the focused
    label tuple cycles (seen 3x = wrapped past the target).
    Enter only when the candidate itself is focused/selected.

    Set BT (post-BS): a deep appearance-page chk row
    (labeluserdb, c14) sat past the 40-Tab budget from page
    start, so after the forward phase a shift+Tab reverse
    phase retraces the forward segment, wraps past the start
    to the end of the focus ring, and descends to deep rows
    from the other side.  The reverse phase breaks when it
    re-enters a label tuple the forward phase already checked
    after having left that segment (full ring covered), so an
    absent target costs one ring traversal, not the whole
    budget.  ArrowDown stays last for list shapes Tab cannot
    enter.
    """
    visited: set[tuple] = set()
    phases = (("Tab", 40), ("shift+Tab", 160),
              ("ArrowDown", 32), ("ArrowUp", 32))
    if prefer_arrows:
        phases = tuple((k, 16) for k in prefer_arrows) + phases
    if arrows:
        # Set DW: a segmented radio group (editor style
        # segment in the main-menu popover) is one Tab
        # stop; its items are reached by ArrowRight/Left
        # from the checked item, which holds focus when
        # the menu opens (probe 2026-12-19: follow ->
        # ArrowRight -> 明るい -> ArrowRight -> 暗い,
        # Space commits).  Arrow phases run first and
        # again after Tab, in case focus started on the
        # menu toggle and Tab landed in the group.
        phases = (("ArrowRight", 8), ("ArrowLeft", 8),
                  ("Tab", 40), ("ArrowRight", 8),
                  ("ArrowLeft", 8), ("shift+Tab", 160),
                  ("ArrowDown", 32), ("ArrowUp", 32))
    real_delay = 0.06 if _sender_supports_cycle(key_sender) else 0.0
    deadline = time.monotonic() + max_seconds if max_seconds > 0 else None
    for key, limit in phases:
        seen: dict[tuple, int] = {}
        left_forward = False
        reverse_visited: set[tuple] = set()
        for step in range(limit):
            if deadline is not None and time.monotonic() >= deadline:
                return False
            if target_obj is not None and "focused" in _live_obj_states(
                    target_obj):
                key_sender(press_key)
                return True
            try:
                labels = tuple(focus_probe() or ())
            except Exception:
                labels = ()
            if name in labels:
                key_sender(press_key)
                return True
            if key == "shift+Tab" and labels:
                if step == 0:
                    # Forward endpoint: part of the checked
                    # segment, not new territory.
                    visited.add(labels)
                elif labels in visited and left_forward:
                    break
                elif labels not in visited:
                    left_forward = True
                if labels in visited:
                    if (not left_forward
                            and labels in reverse_visited
                            and len(reverse_visited)
                            >= len(visited)):
                        # Retraced the whole forward segment
                        # and wrapped back into it without
                        # finding new territory: the forward
                        # phase already covered the full ring.
                        break
                    reverse_visited.add(labels)
            seen[labels] = seen.get(labels, 0) + 1
            repeat_cap = 2 if key in ("ArrowUp", "ArrowDown") else 3
            if labels and seen[labels] >= repeat_cap:
                break
            if key == "Tab":
                visited.add(labels)
            key_sender(key)
            if real_delay:
                time.sleep(real_delay)
    if target_obj is not None and "focused" in _live_obj_states(target_obj):
        key_sender(press_key)
        return True
    try:
        if name in (focus_probe() or ()):
            key_sender(press_key)
            return True
    except Exception:
        pass
    return False


_TOGGLE_ROLES = ("check box", "toggle button", "switch",
                 "radio button", "check menu item")


def _grab_focus_chain(obj) -> bool:
    """Focus a control inside a nested dialog (set AX).

    AW: the prefs dialog is a win nested in the main frame
    and grab_focus on its rows was refused while the dialog
    itself never held focus.  Try the control, then walk
    parents to the nearest dialog/alert/frame ancestor and
    grab that first (activating the nested window), then
    retry the control.  Only a proven grab returns True;
    the caller still never sends a blind key.
    """
    if _grab_focus(obj):
        return True
    seen = set()
    cur = obj
    for _ in range(12):
        get_parent = getattr(cur, "get_parent", None)
        if not callable(get_parent):
            break
        try:
            cur = get_parent()
        except Exception:
            break
        if cur is None or id(cur) in seen:
            break
        seen.add(id(cur))
        role_fn = getattr(cur, "get_role_name", None)
        try:
            role = role_fn() if callable(role_fn) else ""
        except Exception:
            role = ""
        # Set BR: do not stop at the first dialog/frame
        # ancestor whose grab is refused (Typing Booster chk
        # rows: grab_focus refused on the row and its dialog,
        # so focus+key never landed).  Activating any ancestor
        # -- row container, dialog, outer frame -- may make
        # the control itself grabbable; retry after each.
        if role in ("dialog", "alert", "frame", "window",
                    "panel", "grouping", "list item",
                    "table row", "table cell"):
            if _grab_focus(cur) and _grab_focus(obj):
                return True
    return False


def _ancestor_chain(obj, limit=16):
    """obj's ancestors, nearest first (cycle-safe)."""
    out = []
    seen = set()
    cur = obj
    for _ in range(limit):
        get_parent = getattr(cur, "get_parent", None)
        if not callable(get_parent):
            break
        try:
            cur = get_parent()
        except Exception:
            break
        if cur is None or id(cur) in seen:
            break
        seen.add(id(cur))
        out.append(cur)
    return out


def _obj_role(obj) -> str:
    role_fn = getattr(obj, "get_role_name", None)
    try:
        return str(role_fn() or "") if callable(role_fn) else ""
    except Exception:
        return ""


def _window_activation_proven(cand) -> bool:
    """True when cand's window is demonstrably the active one.

    Set BS (post-BR): the first chk press kept raising
    grab_focus refused and only the second attempt's keyboard
    walk landed -- nothing proved the candidate's window was
    the one receiving keys before the walk started.  Proof is
    the frame/dialog ancestor carrying active/focused, or any
    ancestor (the focused grouping inside an active frame, as
    in the Typing Booster probe) carrying focused.
    """
    for anc in _ancestor_chain(cand.obj):
        states = _live_obj_states(anc)
        if _obj_role(anc) in ("frame", "dialog", "alert",
                              "window"):
            if states & {"active", "focused"}:
                return True
        elif "focused" in states:
            return True
    return False


def _activate_window(cand, timeout: float = 0.5) -> bool:
    """Activate cand's window and prove it, before any key.

    Already-active windows (the common case) prove instantly
    with no grab.  Otherwise grab the dialog/frame ancestors
    (nearest first) and poll for the activation proof; a grab
    that reports success without the window becoming active
    is not proof.  Returns the proof, never raises: callers
    may still walk, but only after this attempt, so Tab keys
    are not sprayed at whichever window happened to be active
    when the press started.
    """
    if _window_activation_proven(cand):
        return True
    windows = [anc for anc in _ancestor_chain(cand.obj)
               if _obj_role(anc) in ("dialog", "alert",
                                     "frame", "window")]
    if not windows:
        return False
    import time as _time
    deadline = _time.monotonic() + timeout
    for win in windows:
        _grab_focus(win)
        while True:
            if _window_activation_proven(cand):
                return True
            if _time.monotonic() >= deadline:
                break
            _time.sleep(0.05)
    return _window_activation_proven(cand)


def _focus_proven(cand, focus_probe=None,
                  timeout: float = 0.5) -> bool:
    """True when focus demonstrably sits on cand itself.

    A grab_focus that returns True can still leave focus
    elsewhere (modal frame grab reporting success while its
    button stays unfocused).  Poll cand's live focused state
    (or a toggle child's), then the fresh-tree focus probe.
    When no state is readable at all the grab is accepted --
    fakes and some toolkits expose no state read, and refusing
    there would break presses that demonstrably work.
    """
    import time as _time
    deadline = _time.monotonic() + timeout
    while True:
        states = _live_obj_states(cand.obj)
        if "focused" in states:
            return True
        stack = list(cand.children or ())
        while stack:
            child = stack.pop(0)
            stack.extend(child.children or ())
            if "focused" in _live_obj_states(child.obj):
                return True
        if _time.monotonic() >= deadline:
            break
        _time.sleep(0.05)
    if focus_probe is not None and cand.name:
        try:
            if cand.name in (focus_probe() or ()):
                return True
        except Exception:
            pass
    # Unreadable state: accept the grab (see docstring).
    return not _live_obj_states(cand.obj)


_MNEMONIC_RE = re.compile(r"\(_?([A-Za-z0-9])\)\s*$")


def _mnemonic_key(name: str):
    """GTK mnemonic letter from a decorated label, else None.

    タイピング(T) / 保存(_S) / 見る（S） -> "t" / "s" / "s"
    (NFKC folds fullwidth parens/letters first).  Only the
    trailing parenthesised single alnum counts -- the shape
    GTK itself renders for a mnemonic; a label merely
    containing parentheses is not a mnemonic claim.
    """
    m = _MNEMONIC_RE.search(
        unicodedata.normalize("NFKC", name or "").strip())
    return m.group(1).casefold() if m else None


def _mnemonic_unique(cand, candidates) -> bool:
    """True when no other pressable name in cand's window
    carries cand's mnemonic.

    Alt+mnemonic is only a safe press when GTK cannot
    resolve it to a different control: duplicate mnemonics
    cycle focus instead of activating, and a same-letter
    neighbour would take the chord.  Wrapper twins of the
    same name (button + toggle button) are one widget, so
    uniqueness is over distinct pressable names.
    """
    key = _mnemonic_key(cand.name)
    if key is None:
        return False
    names = {core_label(c.name).casefold()
             for c in candidates or ()
             if c.window == cand.window
             and c.kind in ("btn", "lnk", "chk")
             and _mnemonic_key(c.name) == key}
    return names == {core_label(cand.name).casefold()}


def _mnemonic_press(cand, key_sender, focus_probe,
                    press_key) -> bool:
    """Alt+mnemonic press for a grab_focus-refused row (DG).

    DF slowkeys: the タイピング(T) subpage entry is
    focusable, n_actions=0, grab_focus raises atspi_error,
    and the Tab walk never proved focus on it, so the nav
    entry press failed twice into the entry cap.  Dynabook
    probe 2026-12-19: Alt+T via Mutter RemoteDesktop
    activates the row and lands in the subpage.  Caller
    guarantees the mnemonic is unique in the window and
    the window activation was attempted.  Proof, never
    blind: poll the focus probe -- candidate focused means
    the mnemonic only focused it, so send press_key;
    focus moved elsewhere means activation navigated
    (subpage/dialog opened); no focus change at all falls
    through to the keyboard walk unchanged.
    """
    key = _mnemonic_key(cand.name)
    if key is None or focus_probe is None:
        return False
    import time as _time
    # Held chord: with slowkeys already on (the DH/DF
    # slowkeys-off polarity), an instant press/release is
    # rejected before slowkeys-delay (300ms) elapses and
    # focus never moves -- the entry press failed exactly
    # there while sticky/bounce entries landed.  Holding
    # the chord 600ms lets slowkeys accept it; senders
    # without hold support (fakes) get the plain chord.
    # Set DJ: the held chord still failed twice in-set
    # (focus never moved) while two dynabook probes with
    # the same code entered the subpage, so one bounded
    # retry after a settle covers the focus race; proof
    # is unchanged (focus must demonstrably move).
    for attempt in range(2):
        if attempt:
            _time.sleep(0.5)
        try:
            before = tuple(focus_probe() or ())
        except Exception:
            return False
        try:
            key_sender(f"alt+{key}", hold_ms=600)
        except TypeError:
            key_sender(f"alt+{key}")
        deadline = _time.monotonic() + 0.6
        while True:
            try:
                now = tuple(focus_probe() or ())
            except Exception:
                now = ()
            if cand.name in now:
                key_sender(press_key)
                return True
            if now and now != before:
                return True  # activation moved focus: navigated
            if _time.monotonic() >= deadline:
                break
            _time.sleep(0.05)
    return False


def _focus_press(cand, key_sender, focus_probe=None,
                 press_key=None,
                 mnemonic_unique=False,
                 prefer_arrows=None) -> bool:
    """Actionability fallback: grab_focus + Space/Enter.

    Gemini explore review 2026-12-18: reaching a control is
    worthless if the last click does not land.  When do_action
    is absent/refused/scroll-to-only, a focusable candidate is
    pressed by focusing it and sending Space (toggle-family
    roles) or Enter (rows/buttons).  The key is sent only after
    a successful grab, or after the keyboard walk proves the
    candidate itself is focused/selected -- never blind, since
    an unfocused Space/Enter would activate whatever holds
    focus.  Returns False when no safe press was possible.

    Set BS: prove window activation before the walk, and
    prove focus actually landed on the candidate after a
    successful grab before sending the press key; a grab that
    lied falls through to the walk instead of a blind key.
    """
    if key_sender is None or not (
            cand.focusable
            or cand.role in ("page tab", "list item",
                             "tree item")):
        return False
    if press_key is None:
        press_key = "Space" if cand.role in _TOGGLE_ROLES else "Enter"
    if not _activate_window(cand):
        _activate_window_wayland(cand, key_sender)
    if _grab_focus_chain(cand.obj) and _focus_proven(
            cand, focus_probe=focus_probe):
        key_sender(press_key)
        return True
    # Set DG: grab refused -- Alt+mnemonic before the long
    # Tab walk, only when the mnemonic is unique in the
    # window (caller-computed; default off keeps every
    # existing caller on the exact old path).
    if mnemonic_unique and _mnemonic_press(
            cand, key_sender, focus_probe, press_key):
        return True
    if focus_probe is not None and cand.name:
        return _keyboard_walk(
            cand.name, key_sender, focus_probe,
            press_key=press_key,
            arrows=cand.role == "radio button",
            prefer_arrows=prefer_arrows,
            target_obj=cand.obj)
    return False


def _chk_checked(cand: Candidate):
    """Live checked state of a chk candidate, None if unreadable.

    Reads the candidate object, then any toggle-family child
    (the state may live on the inner switch while the snapshot
    chk is the labelled row).  ``checkable`` without ``checked``
    is a readable False; no state read at all is None.
    """
    stack = [cand]
    seen = set()
    while stack:
        cur = stack.pop(0)
        if id(cur) in seen:
            continue
        seen.add(id(cur))
        states = _live_obj_states(cur.obj)
        if "checked" in states:
            return True
        if states & {"checkable", "pressed"}:
            return "pressed" in states
        stack.extend(cur.children or ())
    return None


def _wait_chk_flip(cand: Candidate, before,
                   timeout: float = 0.5) -> bool:
    """Poll until the chk checked state flips from ``before``."""
    if before is None:
        return False
    import time as _time
    deadline = _time.monotonic() + timeout
    while True:
        now = _chk_checked(cand)
        if now is not None and now is not before:
            return True
        if _time.monotonic() >= deadline:
            # State became unreadable (menu closed / object
            # destroyed by the press): accept the press and
            # let the next snapshot verify, rather than
            # raising on a flip we can no longer observe.
            # A readable-but-unchanged state is the failure.
            return now is None
        _time.sleep(0.05)


def _child_toggle_press(cand: Candidate, before) -> bool:
    """Flip via an actionable toggle child (set BR).

    BQ: the identified chk row is focusable with n_actions=0
    and grab_focus is refused, but the actual toggle may be a
    descendant offering a toggle/click action (inner switch /
    table toggle cell).  Only toggle-family descendants with a
    toggle/click/press/activate action are pressed -- never a
    destructive or verb-family child -- and only a verified
    checked-state flip (or, when state is unreadable, a
    non-refused press) counts.
    """
    stack = list(cand.children or ())
    while stack:
        child = stack.pop(0)
        stack.extend(child.children or ())
        if child.kind != "chk" \
                and child.role not in _TOGGLE_ROLES:
            continue
        names = [str(n).casefold() for n in (child.actions or ())]
        if not names and child.n_actions:
            get_name = getattr(child.obj, "get_action_name", None)
            if callable(get_name):
                for i in range(child.n_actions):
                    try:
                        names.append(str(get_name(i)).casefold())
                    except Exception:
                        names.append("")
        index = next((names.index(w) for w in
                      ("toggle", "loomos.toggle", "click", "press",
                       "activate", "loomos.activate")
                      if w in names), None)
        if index is None:
            continue
        do = getattr(child.obj, "do_action", None)
        if not callable(do):
            continue
        try:
            if do(index) is False:
                continue
        except Exception:
            continue
        if before is None or _wait_chk_flip(cand, before):
            return True
    return False


def _do_action_once(cand: Candidate, key_sender=None,
               focus_probe=None,
               mnemonic_unique=False,
               prefer_arrows=None) -> None:
    obj = cand.obj
    if obj is None:
        raise ActionError(f"live: candidate {cand.name!r} has no object")
    # Set BR: chk flip execution.  BQ identified the exact
    # short ja row, but the chk was focusable/n_actions=0,
    # grab_focus was refused, and the forced focus+Enter press
    # never flipped it (Gtk check buttons toggle on Space).
    is_chk = cand.kind == "chk" or cand.role in _TOGGLE_ROLES
    chk_before = _chk_checked(cand) if is_chk else None
    if cand.role in ("radio button", "radio menu item") \
            and chk_before is True:
        # Set DW: pressing an already-checked radio is a
        # verified no-op (it cannot flip); the flip check
        # below raised and error-looped the Files
        # click-policy task when the model pressed the
        # already-selected ダブルクリック.
        return
    if not cand.actionable:
        if is_chk and _child_toggle_press(cand, chk_before):
            return
        # Set BP: noact sidebar page tabs (list/tree item,
        # BO Typing Booster) switch pages by selection --
        # select_child on the sidebar list is the press,
        # before refusing or focus-walking.  Focusable
        # role="button" sidebar rows (GNOME Settings
        # main_listbox, test_settings_panel_walk) select
        # WITHOUT switching panels on select_child, so they
        # must go through _focus_press (Tab/Enter) when a
        # key sender is available.
        if cand.role in ("page tab", "list item", "tree item") \
                and _try_select(cand):
            return
        if cand.role == "button" \
                and (not cand.focusable or key_sender is None) \
                and _try_select(cand):
            return
        if not cand.focusable and cand.role not in (
                "page tab", "list item", "tree item"):
            raise ActionError(
                f"live: candidate {cand.name!r} has no AT-SPI "
                "actions and is not focusable (n_actions=0 "
                "wrapper); refusing to press it")
        # Focusable row with no AT-SPI actions (GNOME
        # AdwActionRow 夜間モード/見る, src11 probe): the press
        # is grab_focus + Enter.  Enter is only sent after a
        # successful grab -- sending it unfocused would
        # activate whatever happens to hold focus.
        if key_sender is None:
            raise ActionError(
                f"live: candidate {cand.name!r} is focusable "
                "with n_actions=0 but no key sender is wired; "
                "cannot press it via grab_focus + Enter")
        # Keyboard walk fallback inside _focus_press
        # (unknown-app A: grab_focus refused but Tab/Arrow keys
        # reach the app via RemoteDesktop).  Pointer absolute is
        # not used: Wayland AT-SPI extents carry no global
        # origin, so a click could land on another window.
        press_key = "Space" if is_chk else "Enter"
        try:
            pressed = _focus_press(cand, key_sender, focus_probe,
                                   press_key=press_key,
                                   mnemonic_unique=mnemonic_unique,
                                   prefer_arrows=prefer_arrows)
        except ActionError:
            raise
        except Exception as exc:
            raise _live_error(
                f"{press_key} for focusable candidate "
                f"{cand.name!r}", exc) from exc
        if not pressed:
            raise ActionError(
                f"live: grab_focus refused for focusable "
                f"candidate {cand.name!r} (obj.grab_focus and "
                "Atspi.Component.grab_focus both failed); "
                f"not sending {press_key}")
        if is_chk and chk_before is not None \
                and not _wait_chk_flip(cand, chk_before):
            # Press landed somewhere but did not flip: try the
            # alternate key only with focus still proven on
            # this candidate, then the child toggle again.
            alternate = "Enter" if press_key == "Space" \
                else "Space"
            focused = "focused" in _live_obj_states(cand.obj)
            if not focused and focus_probe is not None \
                    and cand.name:
                try:
                    focused = cand.name in (focus_probe() or ())
                except Exception:
                    focused = False
            if focused:
                key_sender(alternate)
            if not _wait_chk_flip(cand, chk_before) \
                    and not _child_toggle_press(cand, chk_before):
                raise ActionError(
                    f"live: chk press for {cand.name!r} not "
                    "verified (checked state did not flip after "
                    f"focus+{press_key}"
                    + (f"/{alternate}" if focused else "")
                    + ", child toggle)")
        return
    names = list(cand.actions)
    if not names:
        get_name = getattr(obj, "get_action_name", None)
        if callable(get_name):
            for i in range(cand.n_actions):
                try:
                    names.append(str(get_name(i)))
                except Exception:
                    names.append("")
    # Set BB: a list row whose named actions are a verb
    # family (Ptyxis profile row: profile.edit/remove/
    # duplicate/make-default) -- selection alone never
    # opens the subpage, and do_action(0) by luck is the
    # edit verb.  Prefer an explicit *.edit/*.open action
    # (never remove/delete) over the select fallback.
    edit_index = next(
        (i for i, n in enumerate(names)
         if n.casefold().endswith((".edit", ".open"))), None)
    if cand.role in ("table row", "list item") \
            and edit_index is not None:
        do = getattr(obj, "do_action", None)
        if callable(do) and do(edit_index) is not False:
            return
    # Scroll-to-only rows/cells: do_action scrolls, it does
    # not select (Nautilus, src14).  Selection is the press.
    if cand.role in ("table row", "table cell", "list item") \
            and names and not any(
                n.casefold() in _CLICK_NAMES for n in names):
        if _try_select(cand):
            return
        if _focus_press(cand, key_sender, focus_probe,
                        mnemonic_unique=mnemonic_unique):
            return
    index = 0
    # Set BH: a chk candidate offering both toggle and
    # activate (Anthy/LibPinyin table toggle cells:
    # toggle/expand/edit/activate) must flip via toggle;
    # activate on the cell is a no-op for the setting
    # (dialog-row chk fired, backend never changed).
    click_names = (("toggle", "loomos.toggle") + _CLICK_NAMES
                   if cand.kind == "chk" else _CLICK_NAMES)
    for want in click_names:
        if want in [n.casefold() for n in names]:
            index = [n.casefold() for n in names].index(want)
            break
    do = getattr(obj, "do_action", None)
    if not callable(do):
        raise ActionError(
            f"live: {cand.name!r} offers no do_action "
            f"(n_actions={cand.n_actions})")
    # Tier2 probe 2026-12-17: LibreOffice Calc Text Import OK
    # do_action never returns (modal teardown blocks the
    # AT-SPI call).  Bound it: a hung press becomes an
    # ActionError the loop can recover from, not a dead run.
    import threading
    box = {}

    def _press():
        try:
            box["refused"] = do(index) is False
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc

    thread = threading.Thread(target=_press, daemon=True)
    thread.start()
    thread.join(timeout=10)
    if thread.is_alive():
        raise ActionError(
            f"live: do_action({index}) for {cand.name!r} "
            "timed out after 10s (modal teardown hang?)")
    if "error" in box:
        exc = box["error"]
        if isinstance(exc, ActionError):
            raise exc
        raise _live_error(f"do_action({index}) for {cand.name!r}",
                          exc) from exc
    refused = box.get("refused", False)
    if refused:
        # Visible but not pressable via AT-SPI action: try the
        # focus+Space/Enter press before giving up (Gemini
        # actionability fix).  Only a proven-focused candidate
        # receives the key.
        if is_chk and _child_toggle_press(cand, chk_before):
            return
        if _focus_press(cand, key_sender, focus_probe,
                        press_key="Space" if is_chk else None,
                        mnemonic_unique=mnemonic_unique):
            if is_chk and chk_before is not None \
                    and not _wait_chk_flip(cand, chk_before):
                raise ActionError(
                    f"live: chk press for {cand.name!r} not "
                    "verified (checked state did not flip after "
                    "refused do_action + focus+Space)")
            return
        raise ActionError(f"live: do_action({index}) refused "
                          f"for {cand.name!r}")
    if is_chk and chk_before is not None \
            and not _wait_chk_flip(cand, chk_before):
        # do_action reported success but the checked state did
        # not move (BH toggle-cell no-op shape): child toggle,
        # then proven-focus Space, before calling it done.
        if _child_toggle_press(cand, chk_before):
            return
        if _focus_press(cand, key_sender, focus_probe,
                        press_key="Space",
                        mnemonic_unique=mnemonic_unique) \
                and _wait_chk_flip(cand, chk_before):
            return
        raise ActionError(
            f"live: chk press for {cand.name!r} not verified "
            "(checked state did not flip after do_action, "
            "child toggle, focus+Space)")


def _live_obj_states(obj) -> set:
    """Current AT-SPI states of a live object, best-effort.

    Candidate.states is the pre-press snapshot read; tab press
    verification (set BF) must re-read the object after the
    press.  Real GI accessibles expose
    get_state_set().get_states() (StateType enums with
    value_nick) -- they have no get_state_names(), so the
    BF/BP/BQ verification read an empty set on hardware and
    every Typing Booster sidebar tab press raised
    "not verified" even when the page switched (set BR).
    Fakes may expose get_state_names() or a states attribute.
    Any failure is an empty set -- unverified, never escape.
    """
    if obj is None:
        return set()
    get_set = getattr(obj, "get_state_set", None)
    if callable(get_set):
        try:
            state_set = get_set()
            get_states = getattr(state_set, "get_states", None)
            if callable(get_states):
                out = set()
                for s in (get_states() or ()):
                    nick = getattr(s, "value_nick", None) \
                        or getattr(s, "name", None) or str(s)
                    out.add(str(nick).lower().replace("_", " "))
                if out:
                    return out
        except Exception:
            pass
    fn = getattr(obj, "get_state_names", None)
    if callable(fn):
        try:
            out = {str(s).lower().replace("_", " ")
                   for s in (fn() or ())}
            if out:
                return out
        except Exception:
            pass
    states = getattr(obj, "states", None)
    if states:
        try:
            return {str(s).lower().replace("_", " ")
                    for s in states}
        except Exception:
            pass
    return set()


def _tab_press_verified(cand: Candidate) -> bool:
    """Page tab actually became current after a press.

    GtkNotebook tabs (Anthy/Chewing setup dialogs, sets
    BC-BE) report n_actions=0 / non-focusable; prefs-explore
    pressed them via focus+Enter and the interior never
    appeared, with no signal whether the tab switched or the
    press was a no-op.  SELECTED is the notebook's own proof;
    FOCUSED/CHECKED/PRESSED are accepted for toolkits that
    report the current tab that way.
    """
    return bool(_live_obj_states(cand.obj)
                & {"selected", "focused", "checked", "pressed"})


def _wait_tab_verified(cand: Candidate,
                       timeout: float = 0.5,
                       focus_probe=None) -> bool:
    """Poll tab state briefly after a press (set BP).

    Typing Booster sidebar tabs switch the page on
    select_child, but SELECTED/FOCUSED lands async: the
    next snapshot shows the tab focused with the new
    page's rows, while immediate verification read
    unverified, raised, and four such errors aborted
    every BP pack run mid-walk.  Bounded poll, then the
    BF unverified-press error stands.

    Set BR: the pressed object may be recreated by the page
    switch, so its own states never update; the live focus
    probe (fresh tree read, focused/selected labels) is the
    fallback proof -- exactly what the next snapshot showed
    in BP/BQ while verification kept raising.
    """
    import time as _time
    deadline = _time.monotonic() + timeout
    while True:
        if _tab_press_verified(cand):
            return True
        if _time.monotonic() >= deadline:
            break
        _time.sleep(0.05)
    if focus_probe is not None and cand.name:
        try:
            return cand.name in (focus_probe() or ())
        except Exception:
            return False
    return False


def _do_action(cand: Candidate, key_sender=None,
               focus_probe=None,
               mnemonic_unique=False,
               candidates=None) -> None:
    """Press a candidate; page tabs are verified (set BF).

    Non-tab candidates keep the exact _do_action_once path.
    A page tab press that returns success but does not make
    the tab current is not success: fall back to Selection
    select_child on the page-tab list, then proven-focus
    Space, verifying after each.  Still unverified raises, so
    the agent records a failed press instead of exploring a
    page that never opened.  A tab already current is a
    verified no-op.
    """
    prefer_arrows = _sibling_arrow_hint(cand, candidates)
    if cand.role != "page tab":
        return _do_action_once(cand, key_sender=key_sender,
                               focus_probe=focus_probe,
                               mnemonic_unique=mnemonic_unique,
                               prefer_arrows=prefer_arrows)
    if _tab_press_verified(cand):
        return
    primary_error = None
    try:
        _do_action_once(cand, key_sender=key_sender,
                        focus_probe=focus_probe,
                        mnemonic_unique=mnemonic_unique,
                        prefer_arrows=prefer_arrows)
    except ActionError as exc:
        primary_error = exc
    if _wait_tab_verified(cand, focus_probe=focus_probe):
        return
    # Selection interface on the notebook/page-tab list.
    try:
        if _try_select(cand) and _wait_tab_verified(
                cand, focus_probe=focus_probe):
            return
    except Exception:
        pass
    # Proven-focus Space: GtkNotebook activates the focused
    # tab on Space where Enter may only focus it.  Never
    # blind -- _focus_press proves focus first.
    try:
        if _focus_press(cand, key_sender, focus_probe,
                        press_key="Space",
                        mnemonic_unique=mnemonic_unique) \
                and _wait_tab_verified(cand,
                                       focus_probe=focus_probe):
            return
    except Exception:
        pass
    if primary_error is not None:
        raise primary_error
    raise ActionError(
        f"live: page tab press for {cand.name!r} not verified "
        "(tab did not become selected/focused after "
        "do_action/focus+Enter, select_child, focus+Space)")


def _wl_runner(argv, input=None):
    """Default wl-copy/wl-paste runner: argv only, no shell."""
    import subprocess
    if argv and argv[0] == "wl-copy":
        # wl-copy forks a daemon that inherits our stdout/
        # stderr pipes; capture_output then waits for pipe EOF
        # until timeout even though the parent exited
        # (unknown-B terminal paste).  Discard its output.
        return subprocess.run(argv, input=input,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,
                              text=True, timeout=10)
    return subprocess.run(argv, input=input, capture_output=True,
                          text=True, timeout=10)


class WlClipboardPaste:
    """Clipboard paste fallback for set (Gemini 2026-12-17).

    set_text_contents is refused by LibreOffice/Chromium and
    plain-letter keysym insertion is unverified on Wayland,
    but ctrl+a/ctrl+c chords through Mutter RemoteDesktop are
    verified -- so: save the current clipboard, wl-copy the
    new text, ctrl+a, ctrl+v, then restore the saved clipboard
    (or clear it if there was none).  Toolkit-independent, so
    it sits between set_text_contents and per-character typing.

    Safety: a non-text clipboard (image etc.) cannot be saved
    and restored as text, so paste refuses instead of
    destroying it and the caller falls through to typing.
    ``runner(argv, input=None)`` is injectable for fake tests;
    it returns a CompletedProcess-like (returncode/stdout).
    """

    def __init__(self, runner=None, sleeper=time.sleep,
                 settle: float = 0.15):
        self._runner = runner or _wl_runner
        self._sleeper = sleeper
        self._settle = settle

    def _run(self, argv, input=None):
        try:
            return self._runner(argv, input=input)
        except FileNotFoundError as exc:
            raise ActionError(
                f"live: clipboard paste unavailable "
                f"({argv[0]} not found)") from exc
        except ActionError:
            raise
        except Exception as exc:
            raise _live_error(f"clipboard {' '.join(argv)}",
                              exc) from exc

    def _read_prior(self):
        """Prior clipboard text, or None if empty/unreadable.

        Raises ActionError when the clipboard holds non-text
        content we cannot restore.
        """
        types = self._run(["wl-paste", "--list-types"])
        offered = [t.strip() for t in
                   (getattr(types, "stdout", "") or "").splitlines()
                   if t.strip()]
        if getattr(types, "returncode", 0) or not offered:
            return None          # empty selection / no owner
        if all(t in ("application/x-zerosize", "x-zerosize")
               for t in offered):
            return None          # empty wl-copy selection
        if not any(t.startswith("text/")
                   or t in ("UTF8_STRING", "STRING", "TEXT")
                   for t in offered):
            raise ActionError(
                "live: clipboard holds non-text content "
                f"({', '.join(offered[:3])}); refusing paste "
                "fallback rather than destroying it")
        got = self._run(["wl-paste", "--no-newline"])
        if getattr(got, "returncode", 0):
            return None
        return getattr(got, "stdout", "") or ""

    def _write(self, text):
        result = self._run(
            ["wl-copy", "--type", "text/plain;charset=utf-8"],
            input=text)
        if getattr(result, "returncode", 0):
            raise ActionError(
                f"live: wl-copy exited {result.returncode}")

    def _restore(self, prior):
        if prior is None:
            self._run(["wl-copy", "--clear"])
        else:
            self._write(prior)

    def __call__(self, text: str, key_sender,
                 paste_chord: str = "ctrl+v",
                 select_all: bool = True) -> None:
        """Paste ``text`` over the focused field's selection.

        Caller has already grab_focus'ed the target.  The prior
        clipboard is restored even when a chord fails.
        Terminals paste with ctrl+shift+v and select_all would
        be ctrl+a = line-start there (unknown-D probe on
        Ptyxis: ctrl+v inserted nothing, ctrl+shift+v pasted),
        so the terminal path passes both overrides.
        """
        if text == "" and select_all:
            # Pasting an empty selection does not delete the
            # ctrl+a selection in most toolkits; Backspace does,
            # and the clipboard is never touched.
            key_sender("ctrl+a")
            key_sender("Backspace")
            return
        prior = self._read_prior()
        try:
            self._write(text)
            if select_all:
                key_sender("ctrl+a")
            key_sender(paste_chord)
            # Paste is a request the target fulfils async;
            # restoring instantly can race it and paste the
            # old clipboard instead.
            self._sleeper(self._settle)
        finally:
            try:
                self._restore(prior)
            except Exception:
                # Never mask the paste outcome with a restore
                # failure; the text is already in the field.
                pass


def _set_text(cand: Candidate, text: str, key_sender=None,
              type_text=None, clipboard_paste=None) -> None:
    """EditableText.set_text_contents, else paste, else typing.

    Tier2 probe: LibreOffice document text and Chromium entries
    refuse set_text_contents (return False).  Clipboard paste
    (wl-copy + ctrl+a/v) is the generic write path there --
    chords are verified on Wayland, plain-letter insertion is
    not -- and per-character typing is the last resort.
    Select-all first so set keeps replace semantics.  Password
    fields never go through the clipboard (it is world-readable
    to other apps and clipboard history).
    """
    obj = cand.obj
    if obj is None:
        raise ActionError(f"live: candidate {cand.name!r} has no object")
    if cand.role == "terminal":
        # Terminal surface: set = replace the input line.
        # Focus the surface/window, ctrl+u clears the line,
        # then paste (clipboard chords verified) or type.
        # The following key Enter (rule batch) executes.
        if key_sender is None:
            raise ActionError(
                "live: terminal set needs a key sender")
        _grab_focus(obj)
        try:
            key_sender("ctrl+u")
        except Exception:
            pass
        if clipboard_paste is not None:
            try:
                try:
                    clipboard_paste(text, key_sender,
                                    paste_chord="ctrl+shift+v",
                                    select_all=False)
                except TypeError:
                    clipboard_paste(text, key_sender)
                return
            except ActionError:
                if type_text is None:
                    raise
        if type_text is not None:
            type_text(text)
            return
        raise ActionError(
            "live: terminal set needs clipboard paste or typing")
    refused = False
    for name in ("set_text_contents", "set_text"):
        fn = getattr(obj, name, None)
        if callable(fn):
            try:
                if fn(text) is not False:
                    return
                refused = True
            except ActionError:
                raise
            except Exception:
                refused = True
    paste_error = None
    if key_sender is not None and (
            clipboard_paste is not None or type_text is not None):
        if not _grab_focus(obj):
            raise ActionError(
                f"live: set_text_contents refused for {cand.name!r} "
                "and grab_focus refused; cannot paste or type")
        if clipboard_paste is not None \
                and cand.role != "password text":
            try:
                clipboard_paste(text, key_sender)
                return
            except ActionError as exc:
                paste_error = exc
                if type_text is None:
                    raise
        if type_text is not None:
            key_sender("ctrl+a")
            type_text(text)
            return
    raise ActionError(
        (f"live: set_text_contents refused for {cand.name!r}"
         if refused else
         f"live: {cand.name!r} offers no set_text_contents")
        + (f"; clipboard paste failed: {paste_error}"
           if paste_error else ""))


_AFFIRMATIVE_LABELS = {
    "保存", "save", "ok", "作成", "create", "開く", "open",
    "はい", "yes", "適用", "apply", "完了", "done", "次へ",
    "next", "確認", "confirm"}
_NEGATIVE_LABELS = {
    "保存しない", "キャンセル", "cancel", "破棄", "discard",
    "削除", "delete", "閉じる", "close", "いいえ", "no"}
_NAME_FIELD_RE = re.compile(
    r"フォルダー名|ファイル名|名前|folder name|file name|"
    r"filename|^\s*name\s*$", re.I)


def _focus_candidate(cand: Candidate) -> bool:
    """grab_focus a window, falling back to its controls.

    Modal dialogs often refuse grab_focus on the frame itself
    (or expose no object for it) while their buttons accept it;
    focusing a dialog button is what brings the dialog forward
    and makes its controls actionable in the next snapshot.
    For a dialog the affirmative control (保存/OK/作成) or the
    name field is focused first -- never キャンセル/保存しない,
    which a following key Enter would then activate.  A name
    txt often has n_actions=0, so actionable is not required
    when grab_focus exists.
    """
    def try_grab(c) -> bool:
        return _grab_focus(c.obj)

    def descendants():
        queue = list(cand.children)
        seen = 0
        while queue and seen < 400:
            child = queue.pop(0)
            seen += 1
            yield child
            queue.extend(child.children)

    def rank(child) -> int:
        label = core_label(child.name)
        if child.kind == "txt" \
                and _NAME_FIELD_RE.search(child.name or ""):
            return 0
        if label in _AFFIRMATIVE_LABELS:
            return 1
        if label in _NEGATIVE_LABELS:
            return 4
        if child.kind in ("btn", "chk", "lnk", "sel"):
            return 2
        if child.kind == "txt":
            return 3
        return 5

    # Every control is a fallback candidate: GI objects expose
    # grab_focus only via Atspi.Component, so filtering on the
    # attribute (or the focusable state, which editor buffers
    # may not report) excluded exactly the txt that would have
    # taken focus (Tier1 find-replace win-focus refusal).
    controls = [c for c in descendants()
                if c.kind in ("btn", "chk", "txt", "lnk", "sel")]
    if cand.role in ("dialog", "alert"):
        controls.sort(key=lambda c: (rank(c), c.order))
    else:
        # Editor/document window: the buffer txt first -- that
        # is where typing and find/replace land -- then
        # affirmative controls, never negative ones early.
        controls.sort(key=lambda c: (
            0 if c.kind == "txt" else rank(c) + 1, c.order))
    if cand.role in ("dialog", "alert"):
        # Dialog controls first: frame grab_focus may report
        # success while the modal button stays unfocused, and
        # Enter containment then has no safe target.
        for child in controls:
            if rank(child) < 4 and try_grab(child):
                return True
        if try_grab(cand):
            return True
    elif try_grab(cand):
        return True
    for child in controls:
        if try_grab(child):
            return True
    return False


# --------------------------------------------------------- key sender
#
# X keysyms for the canonical key names (aios.actions.KEYS).
# generate_keyboard_event(keyval, keystring, synth_type) is the
# AT-SPI registry call; a chord is modifier PRESS, key
# PRESSRELEASE, modifier RELEASE in reverse order.  Round-3
# probe: the call returns True on the dynabook (delivery to a
# Wayland app is focus-dependent, which is why semantic act on
# 保存(S) stays the primary save path and ctrl+s is a fallback
# verb, not a replacement).

_KEYSYMS = {
    "Enter": 0xFF0D, "Escape": 0xFF1B, "Tab": 0xFF09,
    "Space": 0x0020, "Backspace": 0xFF08, "Delete": 0xFFFF,
    "F2": 0xFFBF,       # Files rename (rule-only key)
    "Home": 0xFF50, "End": 0xFF57, "PageUp": 0xFF55,
    "PageDown": 0xFF56, "ArrowLeft": 0xFF51, "ArrowUp": 0xFF52,
    "ArrowRight": 0xFF53, "ArrowDown": 0xFF54,
}
_MODIFIER_KEYSYMS = {
    "ctrl": 0xFFE3,     # Control_L
    "shift": 0xFFE1,    # Shift_L
    "alt": 0xFFE9,      # Alt_L
    "super": 0xFFEB,    # Super_L
}


def key_events(key: str) -> list[tuple[int, str, str]]:
    """Canonical key -> [(keysym, keystring, press|release|both)].

    Pure, so the chord sequence unit-tests against a fake
    generate_keyboard_event without a desktop.
    """
    canon = canonical_key(key)
    if canon is None:
        raise ActionError(f"live: unknown key {key!r}")
    parts = canon.split("+")
    mods, name = parts[:-1], parts[-1]
    if name in _KEYSYMS:
        keysym, keystring = _KEYSYMS[name], ""
    elif len(name) == 1:
        keysym, keystring = ord(name), name
    else:  # pragma: no cover - canonical_key already filtered
        raise ActionError(f"live: no keysym for {key!r}")
    events = [(_MODIFIER_KEYSYMS[m], "", "press") for m in mods]
    events.append((keysym, keystring, "both"))
    events.extend((_MODIFIER_KEYSYMS[m], "", "release")
                  for m in reversed(mods))
    return events


class AtspiKeySender:
    """key_sender via Atspi.generate_keyboard_event (lazy GI).

    ``generate``/``synth_types`` are injectable for fake tests;
    by default the GI bindings load on first use, so importing
    this module never requires a desktop.  A False return or a
    GI exception becomes ActionError (agent error injection /
    L4), never a silent no-op the model loops on.
    """

    def __init__(self, generate=None, synth_types=None):
        self._generate = generate
        self._synth_types = synth_types

    def _load(self):
        if self._generate is None:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi
            self._generate = Atspi.generate_keyboard_event
            self._synth_types = {
                "press": Atspi.KeySynthType.PRESS,
                "release": Atspi.KeySynthType.RELEASE,
                "both": Atspi.KeySynthType.PRESSRELEASE,
            }
        return self._generate, self._synth_types

    def __call__(self, key: str, hold_ms: int = 0) -> None:
        events = key_events(key)
        if hold_ms:
            # Split pressrelease so the key stays down for
            # hold_ms (slowkeys acceptance, set DG).
            events = [e for ev in events for e in (
                ((ev[0], ev[1], "press"),
                 (ev[0], ev[1], "release"))
                if ev[2] == "both" else (ev,))]
        try:
            generate, synth_types = self._load()
        except Exception as exc:
            raise _live_error(
                "generate_keyboard_event load", exc) from exc
        pressed = []
        try:
            for i, (keysym, keystring, kind) in enumerate(events):
                ok = generate(keysym, keystring, synth_types[kind])
                if ok is False:
                    raise ActionError(
                        f"live: generate_keyboard_event refused "
                        f"{key!r} (keysym {keysym:#x} {kind})")
                if kind == "press":
                    pressed.append(keysym)
                    if hold_ms and i + 1 < len(events) \
                            and events[i + 1][0] == keysym \
                            and events[i + 1][2] == "release":
                        time.sleep(hold_ms / 1000.0)
                elif kind == "release" and keysym in pressed:
                    pressed.remove(keysym)
        except ActionError:
            raise
        except Exception as exc:
            raise _live_error(
                f"generate_keyboard_event {key!r}", exc) from exc
        finally:
            # Never leave a modifier logically held if the chord
            # failed halfway (stuck Ctrl poisons every later key).
            if pressed:
                try:
                    generate, synth_types = self._load()
                    for keysym in reversed(pressed):
                        generate(keysym, "", synth_types["release"])
                except Exception:
                    pass


    def type_text(self, text: str) -> None:
        """Type literal text char by char (keysym=ord, keystring).

        Newline -> Return keysym.  Used by _set_text fallback for
        toolkits refusing EditableText (LibreOffice/Chromium).
        """
        generate, synth_types = self._load()
        for ch in text:
            keysym = 0xFF0D if ch == "\n" else ord(ch)
            ok = generate(keysym, "" if ch == "\n" else ch,
                          synth_types["both"])
            if ok is False:
                raise ActionError(
                    f"live: generate_keyboard_event refused "
                    f"typing {ch!r}")


class MutterRemoteDesktopKeySender:
    """key_sender via org.gnome.Mutter.RemoteDesktop (Wayland).

    Tier2 probe 2026-12-17: Atspi.generate_keyboard_event is a
    silent no-op on Wayland (returns True, nothing inserts,
    even into a focused GNOME editor), and a uinput virtual
    keyboard was not picked up by the compositor.  A Mutter
    RemoteDesktop session can be created from the user session
    without a prompt and NotifyKeyboardKeysym chords reach the
    focused app (ctrl+a/ctrl+c verified via clipboard in
    Writer).  Plain-letter insertion was not verified, so this
    sender is primary for key chords and type_text falls back
    to AT-SPI synth on error only.

    ``session_factory`` returns an object with
    ``notify_keysym(keysym, press)``; injectable for tests.
    """

    supports_window_cycle = True

    def __init__(self, session_factory=None):
        self._session_factory = session_factory
        self._session = None

    def _load(self):
        if self._session is None:
            if self._session_factory is not None:
                self._session = self._session_factory()
            else:
                self._session = _mutter_rd_session()
        return self._session

    def __call__(self, key: str, hold_ms: int = 0) -> None:
        events = key_events(key)
        try:
            session = self._load()
        except Exception as exc:
            raise _live_error("Mutter RemoteDesktop load",
                              exc) from exc
        pressed = []
        try:
            for keysym, _keystring, kind in events:
                if kind in ("press", "both"):
                    session.notify_keysym(keysym, True)
                    pressed.append(keysym)
                    if hold_ms and kind == "both":
                        # Key (and modifiers) stay down so
                        # slowkeys accepts the chord (DG).
                        time.sleep(hold_ms / 1000.0)
                if kind in ("release", "both"):
                    session.notify_keysym(keysym, False)
                    if keysym in pressed:
                        pressed.remove(keysym)
        except Exception as exc:
            raise _live_error(
                f"Mutter RemoteDesktop key {key!r}", exc) from exc
        finally:
            for keysym in reversed(pressed):
                try:
                    session.notify_keysym(keysym, False)
                except Exception:
                    pass

    def type_text(self, text: str) -> None:
        session = self._load()
        for ch in text:
            keysym = 0xFF0D if ch == "\n" else ord(ch)
            session.notify_keysym(keysym, True)
            session.notify_keysym(keysym, False)


class _MutterRdSession:
    def __init__(self, proxy, variant):
        self._proxy = proxy
        self._variant = variant

    def notify_keysym(self, keysym, press):
        from gi.repository import Gio
        self._proxy.call_sync(
            "NotifyKeyboardKeysym",
            self._variant("(ub)", (int(keysym), bool(press))),
            Gio.DBusCallFlags.NONE, -1, None)


def _mutter_rd_session():
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    rd = Gio.DBusProxy.new_sync(
        bus, Gio.DBusProxyFlags.NONE, None,
        "org.gnome.Mutter.RemoteDesktop",
        "/org/gnome/Mutter/RemoteDesktop",
        "org.gnome.Mutter.RemoteDesktop", None)
    path = rd.call_sync("CreateSession", None,
                        Gio.DBusCallFlags.NONE, -1, None
                        ).get_child_value(0).get_string()
    sess = Gio.DBusProxy.new_sync(
        bus, Gio.DBusProxyFlags.NONE, None,
        "org.gnome.Mutter.RemoteDesktop", path,
        "org.gnome.Mutter.RemoteDesktop.Session", None)
    sess.call_sync("Start", None, Gio.DBusCallFlags.NONE, -1, None)
    return _MutterRdSession(sess, GLib.Variant)


class ChainedKeySender:
    """Try senders in order; fall through only on ActionError."""

    def __init__(self, senders):
        self._senders = list(senders)
        self.supports_window_cycle = any(
            getattr(s, "supports_window_cycle", False) for s in self._senders)

    def __call__(self, key: str, hold_ms: int = 0) -> None:
        last = None
        for sender in self._senders:
            try:
                try:
                    sender(key, hold_ms=hold_ms)
                except TypeError:
                    sender(key)   # plain callable sender
                return
            except ActionError as exc:
                last = exc
        raise last

    def type_text(self, text: str) -> None:
        last = None
        for sender in self._senders:
            try:
                sender.type_text(text)
                return
            except Exception as exc:  # noqa: BLE001 - chain
                last = exc
        raise last


def default_key_sender():
    """Mutter RD first (Wayland chords), AT-SPI synth fallback."""
    return ChainedKeySender(
        [MutterRemoteDesktopKeySender(), AtspiKeySender()])


def _gsettings_runner(argv: list[str]):
    """Default native runner: gsettings set, argv only, no shell.

    Imported lazily so importing this module (and every fake
    test) never spawns a process.  The spec was allowlist-
    checked by aios.actions before argv was built.
    """
    import subprocess
    return subprocess.run(argv, capture_output=True, text=True,
                          timeout=10)


class LiveCompositor:
    """Agent-compatible compositor over a live AT-SPI provider."""

    def __init__(self, provider: Callable[[], list],
                 allow_destructive: bool = False,
                 app=None, window_title=None, max_nodes: int = 400,
                 sleeper: Callable[[float], None] = time.sleep,
                 key_sender: Optional[Callable[[str], None]] = None,
                 native_runner: Optional[Callable] = None,
                 native_file_root: Optional[str] = None,
                 native_text_runner: Optional[Callable] = None,
                 clipboard_paste=None):
        self.provider = provider
        setter = getattr(provider, "set_app_filter", None)
        if callable(setter) and (app or window_title):
            pats = []
            for src in (app, window_title):
                if isinstance(src, (list, tuple)):
                    pats.extend(src)
                elif src:
                    pats.append(src)
            setter(pats)
        self.allow_destructive = allow_destructive
        self.app = app
        self.window_title = window_title
        self.max_nodes = max_nodes
        self.sleeper = sleeper
        # Key wiring (round 6): explicit sender wins; otherwise a
        # provider that can send keys (AtspiProvider.send_key,
        # i.e. generate_keyboard_event) wires itself.  A plain
        # fake/lambda provider stays unwired and key_supported
        # False excludes key from the agent grammar.  Pass
        # key_sender=False to force-disable even a capable
        # provider.
        if key_sender is None:
            key_sender = getattr(provider, "send_key", None)
        self.key_sender = key_sender or None
        self.key_supported = self.key_sender is not None
        self.type_text = getattr(provider, "type_text", None) \
            or getattr(self.key_sender, "type_text", None)
        # Native bypass runner (injectable for fake tests):
        # callable(argv) -> None | int returncode |
        # CompletedProcess-like.  Default is real gsettings.
        self.native_runner = native_runner or _gsettings_runner
        # Native file rename/trash confinement root (setup-pack
        # / runner configured); None = file ops refuse.
        self.native_file_root = native_file_root
        # UNO/CDP text insertion (injectable for fake tests);
        # default lazily imports aios.native_text clients.
        self.native_text_runner = native_text_runner
        # Clipboard paste fallback for refused set_text_contents.
        # Default-on only for the real AtspiProvider (a fake
        # provider in tests must never touch the real clipboard);
        # inject a WlClipboardPaste/callable, or False to disable.
        if clipboard_paste is None:
            clipboard_paste = WlClipboardPaste() \
                if isinstance(provider, AtspiProvider) else None
        self.clipboard_paste = clipboard_paste or None
        self.last_native: Optional[str] = None
        self.native_log: list[str] = []
        self.on_act = None       # agent predicted_holds probes this
        self._rev = 0
        self._snapshot: Optional[Snapshot] = None
        self._candidates: list[Candidate] = []
        self._raw: list = []
        self.log: list[str] = []
        self.done_summary: Optional[str] = None
        self.fail_reason: Optional[str] = None
        self.last_key: Optional[str] = None
        self._sel_arrow_attempted = False
        self._discovered_sel_options: dict[tuple[str, str], tuple[str, ...]] = {}
        self.stats = None

    @property
    def rev(self) -> int:
        return self._rev

    def __deepcopy__(self, memo):
        # Prediction simulation must never touch real objects:
        # deepcopy (agent predicted_holds) gets a mock clone of
        # the current snapshot instead of copied GI references.
        return MockCompositor(list(self.snapshot().windows),
                              allow_destructive=self.allow_destructive)

    def snapshot(self) -> Snapshot:
        try:
            raw = self.provider() or []
            candidates = flatten_candidates(raw)
            snapshot, stats = convert(
                raw, rev=self._rev, max_nodes=self.max_nodes,
                app=self.app, window_title=self.window_title)
        except ActionError:
            raise
        except Exception as exc:
            raise _live_error("snapshot read", exc) from exc
        # Inject popover-discovered options for closed AdwComboRows so
        # subsequent snapshots & GBNF constrain selection to real choices.
        discovered = getattr(self, "_discovered_sel_options", None)
        if discovered:
            def _enrich_win(win):
                def _enrich(node):
                    children = tuple(_enrich(c) for c in node.children)
                    if node.kind == "sel" and not node.options:
                        opts = discovered.get(
                            (win.label, node.label))
                        if opts:
                            if node.value is not None \
                                    and node.value not in opts:
                                opts = opts + (node.value,)
                            return replace(node, options=opts,
                                           children=children)
                    if children is not node.children:
                        return replace(node, children=children)
                    return node
                return _enrich(win)
            snapshot = Snapshot(
                rev=snapshot.rev,
                windows=tuple(_enrich_win(w) for w in snapshot.windows),
                scope=snapshot.scope,
                readiness=snapshot.readiness,
                apps=snapshot.apps)
        # Candidates always refresh: duplicate-window counts and
        # resolution must see the newest tree even when the
        # pruned snapshot is unchanged.
        self._raw, self._candidates = raw, candidates
        self.stats = stats
        if self._snapshot is not None \
                and snapshot.windows == self._snapshot.windows \
                and snapshot.scope == self._snapshot.scope \
                and snapshot.readiness == \
                self._snapshot.readiness \
                and snapshot.apps == self._snapshot.apps:
            return self._snapshot
        if self._snapshot is not None:
            # External/async change (menu finished rendering):
            # a new rev, so stale plans rebase or reject.
            self._rev += 1
            snapshot = Snapshot(rev=self._rev,
                                windows=snapshot.windows,
                                scope=snapshot.scope,
                                readiness=snapshot.readiness,
                                apps=snapshot.apps)
        self._snapshot = snapshot
        return self._snapshot

    def observe(self) -> dict:
        """S8 observation unify: one provider call -> raw/candidates/
        Snapshot/stats together. Exploration must use this (convert
        output only), never its own AT-SPI walk."""
        snap = self.snapshot()
        return {"raw": self._raw, "candidates": self._candidates,
                "snapshot": snap, "stats": self.stats}

    def refresh(self) -> Snapshot:
        # snapshot() already re-reads; refresh is the explicit
        # spelling for callers that just launched/waited.
        return self.snapshot()

    def raw_labels(self) -> list[str]:
        self.snapshot()
        return [c.name for c in self._candidates if c.name]

    def matching_window_count(self) -> int:
        """Raw windows matching app/title, before convert dedupe.

        run_tier1 uses this to verify duplicate app windows were
        really closed; the pruned snapshot hides duplicates by
        design, so it cannot answer that question.
        """
        self.snapshot()
        # Dialogs are not duplicate app windows: main + its
        # save-confirm modal is one instance, and counting the
        # dialog made run_tier1 terminate/relaunch against it.
        wins = [c for c in self._candidates if c.kind == "win"
                and c.name != "Main stage"
                and c.role not in ("dialog", "alert")]
        if self.app or self.window_title:
            matched = [c for c in wins if window_matches(
                c.app, c.name, self.app, self.window_title)]
            if matched:
                return len(matched)
        return len(wins)

    def window_info(self) -> list[dict]:
        """Raw windows (app/title/role/focused/matched) for cleanup.

        The pruned snapshot hides non-target windows by design;
        inter-task cleanup needs the raw list to prove no
        previous app (or its save-confirm dialog) is still open
        behind the target app.
        """
        self.snapshot()
        out = []
        for cand in self._candidates:
            if cand.kind != "win" or cand.name == "Main stage":
                continue
            texts = [cand.name]
            stack = list(cand.children)
            while stack:
                child = stack.pop()
                if child.kind in ("lbl", "txt"):
                    texts.append(child.name)
                stack.extend(child.children)
            save_confirm = any(re.search(
                r"保存しますか|変更を保存|save changes|"
                r"do you want to save|unsaved changes",
                t or "", re.I) for t in texts)
            matched = bool(
                (self.app or self.window_title)
                and window_matches(cand.app, cand.name,
                                   self.app, self.window_title))
            out.append({
                "app": cand.app, "title": cand.name,
                "role": cand.role,
                "focused": cand.window_focused,
                "matched": matched,
                "dialog": cand.role in ("dialog", "alert"),
                "save_confirm": save_confirm,
            })
        return out

    def _focus_probe(self):
        """Labels currently focused/selected in the live tree.

        Set BS: unnamed focused/selected controls contribute an
        identity token (role + tree order) instead of being
        dropped.  The keyboard walk's cycle detection compares
        these tuples; dropping unnamed focusables (Typing
        Booster appearance page: unnamed toggle/spin/combo rows
        between the chk rows) made the tuple repeat unchanged
        across distinct Tab stops, so the walk broke its phase
        as "wrapped" before reaching a deep chk row and the
        first press raised grab_focus refused.  Name matching
        (walk arrival, tab verification) is unaffected.
        """
        try:
            raw = self.provider() or []
        except Exception:
            return ()
        self._raw, self._candidates = raw, flatten_candidates(raw)
        return tuple(
            c.name or f"\x00{c.role}#{c.order}"
            for c in self._candidates
            if c.states & {"focused", "selected"})

    def _window_of(self, snapshot: Snapshot,
                   node_id: str) -> Optional[Node]:
        for win in snapshot.windows:
            if win.find(node_id) is not None:
                return win
        return None

    def _resolve(self, snapshot: Snapshot, node: Node) -> Candidate:
        win = self._window_of(snapshot, node.id)
        return resolve(node, win.label if win else "",
                       self._candidates)

    def apply_batch(self, actions: list[Action]) -> Snapshot:
        # Resolve every target against the pre-batch tree first:
        # acting renumbers short ids, and a set+act batch must not
        # lose its act target between the two.
        applied = 0
        try:
            snapshot = self.snapshot()
            planned = [(a, self._plan(snapshot, a))
                       for a in actions]
            for action, plan in planned:
                self._execute(action, plan)
                applied += 1
                self.log.append(action.to_line())
        except ActionError as exc:
            exc.applied = applied  # type: ignore[attr-defined]
            raise
        except Exception as exc:
            err = _live_error(
                "apply " + ", ".join(a.to_line() for a in actions),
                exc)
            err.applied = applied  # type: ignore[attr-defined]
            raise err from exc
        finally:
            if applied:
                self._rev += applied
                self._snapshot = None
        return self.snapshot()

    def apply(self, action: Action) -> Snapshot:
        return self.apply_batch([action])

    def _plan(self, snapshot: Snapshot, action: Action):
        """Validate + resolve one action; returns an execute plan."""
        if action.verb in ("done", "fail", "wait", "key", "native"):
            # native: no AT-SPI candidate to resolve -- the
            # bypass exists because resolution/pressing is
            # impossible.  validate() allowlist-checks the spec.
            validate(action, snapshot,
                     allow_destructive=self.allow_destructive)
            return None
        node = snapshot.find(action.target or "")
        if action.rev != snapshot.rev:
            # Async UI moved since planning (e.g. System Monitor CPU/RAM ticks
            # or Settings telemetry updating while 3B decodes): rebase when the
            # target's safety/identity invariants are unchanged, including when
            # live row insertion/removal shifted the target's sequential id.
            fp = action.target_fingerprint
            rebound = None
            if fp is not None:
                if node is not None:
                    cur_fp = snapshot.fingerprint(node.id)
                    if cur_fp is not None and (
                            cur_fp == fp
                            or (node.kind != "win"
                                and cur_fp.rebase_compatible(fp))):
                        rebound = node
                if rebound is None and (
                        fp.label
                        or fp.kind == "chk"):
                    matches = []
                    for cand_n in snapshot.walk():
                        cfp = snapshot.fingerprint(cand_n.id)
                        if cfp is not None and cfp.rebase_compatible(fp):
                            if fp.label or cand_n.has_popup or cand_n.description:
                                matches.append(cand_n)
                    if len(matches) == 1:
                        rebound = matches[0]
            if rebound is None:
                if node is None:
                    raise ActionError(
                        f"stale rev: action @{action.rev}, live "
                        f"@{snapshot.rev}, target {action.target!r} missing")
                raise ActionError(
                    f"stale rev: action @{action.rev}, live "
                    f"@{snapshot.rev}, target {node.id} changed")
            node = rebound
            action = Action(action.verb, snapshot.rev,
                            target=node.id, arg=action.arg,
                            amount=action.amount,
                            absolute=action.absolute)
        if node is None:
            raise ActionError(f"unknown node id: {action.target!r}")
        win = self._window_of(snapshot, node.id)
        # Calc set-expression: readonly display is fine, buttons
        # are what actually get pressed.
        if action.verb == "set" and _is_calc_display(node, win) \
                and is_calc_expression(action.arg or ""):
            acts = calc_expression_actions(
                action.arg or "", snapshot,
                window_id=win.id if win else None)
            return [self._resolve(snapshot, snapshot.find(a.target))
                    for a in acts]
        validate(action, snapshot,
                 allow_destructive=self.allow_destructive)
        if action.verb == "chk" and node.checked is (action.arg == "on"):
            return "noop"        # idempotent chk
        if action.verb == "sel":
            cand = self._resolve(snapshot, node)
            # Option candidates are descendants, not just direct
            # children: the screen-blank combo nests its duration
            # list-items under a list.  Pressable (not just
            # actionable) so a focusable n_actions=0 option
            # presses via grab_focus + Enter; a real do_action
            # option still wins over a focusable twin.
            matches = []
            stack = list(reversed(cand.children))
            while stack:
                child = stack.pop()
                if _label_match(action.arg or "", child.name) == 0 \
                        and child.pressable \
                        and not (child.actions and all(
                            a.endswith(".scroll-to")
                            for a in child.actions)):
                    # AdwComboRow list items offer only
                    # listitem.scroll-to (dynabook probe
                    # 2026-12-19, week-start combo): pressing
                    # one scrolls, never selects.  Keep the
                    # sel itself as plan so _execute can open
                    # the popover and arrow-select.
                    matches.append(child)
                stack.extend(reversed(child.children))
            if matches:
                matches.sort(key=lambda c: (not c.actionable,
                                            c.order))
                return matches[0]
            return cand          # fall back to set_text_contents
        return self._resolve(snapshot, node)

    def _sel_arrow_select(self, plan, arg: str) -> bool:
        """AdwComboRow select: focus row, Enter, arrows, Enter.

        Dynabook probes 2026-12-19: the closed combo exposes
        only the current item (editor indent 文字=[タブ],
        week-start=[日曜日]); Enter opens the popover whose
        list holds the full order (indent [スペース, タブ],
        week [地域の標準, 月..日]) with focus on the current
        item.  Blind arrow bursts at 0.15s do NOT land: the
        production path sunday->monday committed 地域の標準
        (overshoot) and monday->sunday committed 金曜日
        (2 of 6 ArrowDowns dropped), while manual arrows
        with readback land exactly.  So: grab_focus the row
        first (Tab-walk only as fallback -- the walk failed
        in set DQ's many-tab editor and the type-ahead
        fallback typed into the buffer), then arrow one
        step at a time, re-reading the focused list item
        after each step, until focus is on the wanted item;
        Enter commits and the closed combo's current item
        must read back as wanted.  Sets
        self._sel_arrow_attempted once the popover path is
        entered so the caller never type-aheads into an
        unknown focus after a failed combo attempt.
        """
        def _groups(cand):
            out: list[list[str]] = []
            stack = list(reversed(cand.children or ()))
            while stack:
                child = stack.pop()
                if child.role == "list":
                    labels = [c.name
                              for c in child.children or ()
                              if c.role == "list item"
                              and c.name]
                    if labels:
                        out.append(labels)
                stack.extend(reversed(child.children or ()))
            return out

        self._sel_arrow_attempted = False
        import os as _os
        _dbg = _os.environ.get('AIOS_DEBUG_SEL')
        if not plan.name:
            return False
        groups = _groups(plan)
        if not groups:
            return False
        current = groups[0][0]
        if _label_match(arg, current) == 0 \
                or match_option_label(arg, (current,)) is not None:
            return True          # already the wanted value
        self._sel_arrow_attempted = True
        opened = False
        grabbed = False
        # OS-level GTK4 AT-SPI bridge (libloomos_gtk4_a11y.so): open the
        # AdwComboRow / GtkDropDown popover directly via do_action without
        # requiring Wayland focus or Tab walks.
        _direct_open = any(
            str(a).casefold() == "loomos.activate"
            for a in (plan.actions or ()))
        if _direct_open:
            try:
                _do_action(plan, key_sender=self.key_sender,
                           focus_probe=self._focus_probe)
                opened = True
            except Exception:
                opened = False
        if not opened:
            if not _activate_window(plan):
                _activate_window_wayland(plan, self.key_sender)
            if _grab_focus(plan.obj) and _focus_proven(
                    plan, self._focus_probe):
                self.key_sender("Enter")
                opened = True
                grabbed = True
            elif _keyboard_walk(plan.name, self.key_sender,
                                self._focus_probe,
                                press_key="Enter"):
                opened = True
        if not opened:
            return False

        def _all_popover_items():
            try:
                self.snapshot()
            except Exception:
                return None
            best = None
            for cand in self._candidates:
                for grp in _groups(cand):
                    if len(grp) >= 2 and any(
                            _label_match(current, n) == 0 for n in grp):
                        if best is None or len(grp) > len(best):
                            best = grp
            return best

        def _resolve_in_items(items_list):
            if not items_list:
                return None
            exact = next(
                (n for n in items_list if _label_match(arg, n) == 0),
                None)
            if exact is not None:
                return exact
            return match_option_label(arg, items_list)

        self.sleeper(0.6)
        raw_items = _all_popover_items()
        if raw_items is None and grabbed:
            # grab_focus proved focus on the row but Enter
            # did not open the popover (editor prefs dialog
            # not the active window; keys went elsewhere).
            # Retry once via the Tab-walk, which opens it.
            self.key_sender("Escape")
            self.sleeper(0.3)
            if _keyboard_walk(plan.name, self.key_sender,
                              self._focus_probe,
                              press_key="Enter"):
                self.sleeper(0.6)
                raw_items = _all_popover_items()
        if raw_items is None:
            if self._sel_unnamed_cycle(plan, arg, _groups):
                return True
            self.key_sender("Escape")
            return False
        # Cache discovered options for future snapshots/GBNF.
        cache = getattr(self, "_discovered_sel_options", None)
        if cache is None:
            cache = self._discovered_sel_options = {}
        cache[(plan.window, plan.name)] = tuple(raw_items)
        matched_opt = _resolve_in_items(raw_items)
        if matched_opt is None:
            self.key_sender("Escape")
            self.sleeper(0.3)
            glosses = []
            for opt in raw_items:
                en = translate_label(opt)
                glosses.append(f"{opt} ({en})" if en else opt)
            raise ActionError(
                f"live: option {arg!r} not in {plan.name!r} choices "
                f"{glosses}; choose one of these options")
        arg = matched_opt
        items = raw_items
        # OS-level GTK4 AT-SPI bridge: if the popover list item carries
        # loomos.activate, click it directly (zero arrow keys, verified
        # closed-combo readback).  Falls back to arrow loop if absent or
        # readback doesn't match.
        _direct_item = next(
            (c for c in self._candidates
             if c.role == "list item"
             and _label_match(arg, c.name) == 0
             and any(str(a).casefold() == "loomos.activate"
                     for a in (c.actions or ()))),
            None,
        )
        if _direct_item is not None:
            try:
                _do_action(_direct_item, key_sender=self.key_sender,
                           focus_probe=self._focus_probe)
                self.sleeper(0.4)
                self.snapshot()
                for cand in self._candidates:
                    if cand.kind == "sel" and cand.name == plan.name:
                        now = _groups(cand)
                        if now and _label_match(arg, now[0][0]) == 0:
                            return True
            except Exception:
                pass
        if _dbg:
            print(f'[sel] arg={arg!r} current={current!r} '
                  f'items={items} grabbed={grabbed}', flush=True)
        want = next(i for i, name in enumerate(items)
                    if _label_match(arg, name) == 0)

        def _item_idx():
            """(focused_idx, selected_idx) in the popover list.

            Probe 2026-12-19 (editor indent): after Enter,
            focused = first item (スペース) while selected =
            current value (タブ), and Enter commits the
            SELECTED item -- a focused==want check committed
            the unchanged value.  The first arrow syncs
            selection to the focused item; later arrows move
            both.  Week-start: focused = current (日曜日),
            selected = 地域の標準.  So loop on selected.
            """
            try:
                self.snapshot()
            except Exception:
                return None, None
            focused = selected = None
            for cand in self._candidates:
                if cand.role == "list item" \
                        and cand.name in items:
                    if "focused" in cand.states:
                        focused = items.index(cand.name)
                    if "selected" in cand.states:
                        selected = items.index(cand.name)
            return focused, selected

        # Selection-verified arrow loop: one step, read
        # back, repeat.  Bounded; a dropped step is retried
        # by the loop, never assumed.
        for _ in range(2 * len(items) + 6):
            focused, selected = _item_idx()
            if _dbg:
                print(f"[sel] focused={focused} "
                      f"selected={selected} want={want}",
                      flush=True)
            if selected == want:
                break
            if focused is None:
                focused = selected if selected is not None \
                    else next((i for i, name in enumerate(items)
                               if _label_match(current, name)
                               == 0), want)
            if focused < want or (focused == want
                                  and selected is not None
                                  and selected > want):
                # Toward want, or sync selection down to a
                # focused first item (editor indent).
                self.key_sender("ArrowDown")
            else:
                self.key_sender("ArrowUp")
            self.sleeper(0.3)
        else:
            self.key_sender("Escape")
            return False
        if _item_idx()[1] != want:
            self.key_sender("Escape")
            return False
        self.key_sender("Enter")
        self.sleeper(0.5)
        # Verify: closed combo's current item reads wanted.
        try:
            self.snapshot()
        except Exception:
            return False
        for cand in self._candidates:
            if cand.kind == "sel" and cand.name == plan.name:
                now = _groups(cand)
                if now and _label_match(arg, now[0][0]) == 0:
                    return True
        return False

    def _sel_unnamed_cycle(self, plan, arg, groups_fn) -> bool:
        """Readback-verified cycle over unnamed popover items.

        Entered with the popover open.  Returns True only
        when the closed combo's current label reads arg.
        """
        def _items():
            try:
                self.snapshot()
            except Exception:
                return []
            return [c for c in self._candidates
                    if c.role == "list item" and not c.name
                    and plan.name in (c.ancestor_names or ())]
        def _idx(items):
            focused = selected = None
            for i, cand in enumerate(items):
                if "focused" in cand.states:
                    focused = i
                if "selected" in cand.states:
                    selected = i
            return focused, selected
        def _current():
            try:
                self.snapshot()
            except Exception:
                return None
            for cand in self._candidates:
                if cand.kind == "sel" \
                        and cand.name == plan.name:
                    now = groups_fn(cand)
                    if now:
                        return now[0][0]
            return None
        def _reopen():
            if _grab_focus(plan.obj) and _focus_proven(
                    plan, self._focus_probe):
                self.key_sender("Enter")
            elif not _keyboard_walk(
                    plan.name, self.key_sender,
                    self._focus_probe, press_key="Enter"):
                return False
            self.sleeper(0.6)
            return len(_items()) >= 2
        items = _items()
        if len(items) < 2:
            return False
        _f, selected0 = _idx(items)
        targets = [i for i in range(len(items))
                   if i != selected0]
        for pos, target in enumerate(targets):
            if pos:
                if not _reopen():
                    return False
                items = _items()
                if len(items) < 2:
                    return False
            for _ in range(2 * len(items) + 6):
                focused, selected = _idx(_items())
                if selected == target:
                    break
                if focused is None:
                    focused = selected if selected is not None \
                        else target
                if focused < target or (
                        focused == target
                        and selected is not None
                        and selected > target):
                    self.key_sender("ArrowDown")
                else:
                    self.key_sender("ArrowUp")
                self.sleeper(0.3)
            else:
                return False
            if _idx(_items())[1] != target:
                return False
            self.key_sender("Enter")
            self.sleeper(0.5)
            now = _current()
            if now is not None and (
                    _label_match(arg, now) == 0
                    or match_option_label(arg, (now,)) is not None):
                return True
        return False

    def _execute(self, action: Action, plan) -> None:
        if action.verb == "done":
            self.done_summary = action.arg or ""
        elif action.verb == "fail":
            self.fail_reason = action.arg or ""
        elif action.verb == "wait":
            self.sleeper(min(action.amount or 0, 10_000) / 1000.0)
        elif action.verb == "key":
            if self.key_sender is None:
                raise ActionError(
                    "live: key injection not wired (key_sender); "
                    "use act/chk/set on the semantic tree")
            try:
                self.key_sender(action.arg or "")
            except ActionError:
                raise
            except Exception as exc:
                raise _live_error(
                    f"key {action.arg!r}", exc) from exc
            self.last_key = action.arg
        elif action.verb == "native" and \
                parse_native_text_spec(action.arg or ""):
            # UNO bridge / CDP insertText: no argv, the client
            # edits+stores (UNO) or fills+verifies (CDP).
            runner = self.native_text_runner
            if runner is None:
                from .native_text import run_native_text
                runner = run_native_text
            try:
                runner(action.arg or "")
            except ActionError:
                raise
            except Exception as exc:
                raise ActionError(
                    f"live: native text {action.arg} failed: "
                    f"{type(exc).__name__}: {exc}") from exc
            self.last_native = action.arg
            self.native_log.append(action.arg or "")
        elif action.verb == "native":
            argv = native_argv(action.arg or "",
                               root=self.native_file_root)
            if argv[0] in ("mv", "cp", "gio"):
                import os
                src = argv[-1] if argv[0] == "gio" else argv[-2]
                if not os.path.lexists(src):
                    raise ActionError(
                        f"live: native file source missing: {src}")
                if argv[0] in ("mv", "cp") \
                        and os.path.lexists(argv[-1]):
                    raise ActionError(
                        "live: native file destination exists: "
                        f"{argv[-1]}")
            try:
                if argv[0] == "gnome-control-center" and \
                        self.native_runner is _gsettings_runner:
                    # Panel deep-link: re-invoke switches the
                    # running Settings (probe-verified); do not
                    # block on the GUI process if it stays up.
                    import subprocess
                    subprocess.Popen(
                        argv, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                    self.sleeper(0.8)
                    result = 0
                else:
                    result = self.native_runner(argv)
            except ActionError:
                raise
            except Exception as exc:
                raise ActionError(
                    f"live: native {' '.join(argv)} failed: "
                    f"{type(exc).__name__}: {exc}") from exc
            returncode = result if isinstance(result, int) \
                else getattr(result, "returncode", 0)
            if returncode:
                stderr = (getattr(result, "stderr", "") or "").strip()
                raise ActionError(
                    f"live: native {' '.join(argv)} exited "
                    f"{returncode}" + (f": {stderr}" if stderr else ""))
            self.last_native = action.arg
            self.native_log.append(action.arg or "")
        elif plan == "noop":
            pass
        elif isinstance(plan, list):       # calc expansion
            for cand in plan:
                _do_action(cand, key_sender=self.key_sender,
                           focus_probe=self._focus_probe)
        elif action.verb in ("act", "chk"):
            _do_action(plan, key_sender=self.key_sender,
                           focus_probe=self._focus_probe,
                           mnemonic_unique=_mnemonic_unique(
                               plan, self._candidates),
                           candidates=self._candidates)
            if plan.has_popup or (
                    plan.kind == "chk" and plan.role == "toggle button"):
                # GTK4/libadwaita popover menus mount async after click; brief
                # settle avoids reading a stale pre-popover snapshot.
                self.sleeper(0.25)
        elif action.verb == "set":
            _set_text(plan, action.arg or "",
                      key_sender=self.key_sender,
                      type_text=self.type_text,
                      clipboard_paste=self.clipboard_paste)
        elif action.verb == "sel":
            if plan.kind in ("btn", "lnk", "chk"):
                _do_action(plan, key_sender=self.key_sender,
                           focus_probe=self._focus_probe,
                           mnemonic_unique=_mnemonic_unique(
                               plan, self._candidates))
            elif plan.kind == "sel" and self.key_sender \
                    is not None and self._sel_arrow_select(
                        plan, action.arg or ""):
                pass    # AdwComboRow popover arrow-select
            elif plan.kind == "sel" and self.type_text is not None \
                    and self.key_sender is not None \
                    and not self._sel_arrow_attempted:
                # Options not exposed (Firefox closed <select>,
                # Tier3b probe): focus + type-ahead + Enter
                # selects; set_text_contents/clipboard do not.
                # Never after a failed AdwComboRow attempt:
                # focus is unknown and type-ahead typed into
                # the editor buffer in set DQ.
                _focus_candidate(plan)
                self.type_text(action.arg or "")
                self.key_sender("Enter")
            elif plan.kind == "sel" \
                    and self._sel_arrow_attempted:
                pass    # combo attempt failed; no blind typing
            else:
                _set_text(plan, action.arg or "",
                      key_sender=self.key_sender,
                      type_text=self.type_text,
                      clipboard_paste=self.clipboard_paste)
        elif action.verb == "scr":
            fn = getattr(plan.obj, "set_current_value", None)
            if not callable(fn):
                raise ActionError(
                    f"live: {plan.name!r} offers no set_current_value")
            lo = _safe(plan.obj.get_minimum_value)
            hi = _safe(plan.obj.get_maximum_value)
            if action.absolute:
                pos = action.amount
                if lo is not None and hi is not None \
                        and not lo <= pos <= hi:
                    pos = lo + pos
            else:
                cur = _safe(plan.obj.get_current_value)
                if cur is None:
                    raise ActionError(
                        "live: relative scr needs a value readback; "
                        "use absolute =<n>")
                pos = float(cur) + float(action.amount or 0)
                if lo is not None and hi is not None:
                    pos = max(float(lo), min(float(hi), pos))
            fn(float(pos))
        elif action.verb == "win":
            if action.arg == "focus":
                if not _focus_candidate(plan) \
                        and not _activate_window_wayland(
                            plan, self.key_sender):
                    raise ActionError(
                        f"live: grab_focus refused for {plan.name!r} "
                        "and its controls")
            else:
                raise ActionError(
                    "live: win close is not wired; close via the "
                    "app's own button so unsaved-work dialogs run")
        else:  # pragma: no cover - validate() already rejected it
            raise ActionError(f"live: unsupported verb {action.verb!r}")


# --------------------------------------------------------- GI provider

_STATE_NAMES = ("SHOWING", "VISIBLE", "ENABLED", "SENSITIVE",
                "FOCUSED", "ACTIVE", "CHECKED", "READ_ONLY",
                "EDITABLE", "MULTI_LINE", "SINGLE_LINE",
                # SELECTED: current page tab / sidebar row --
                # tab-close resolution and subpage nav need it.
                "SELECTED", "EXPANDED", "PRESSED", "CHECKABLE",
                # FOCUSABLE: AdwActionRow rows / combo rows with
                # n_actions=0 press via grab_focus + Enter; the
                # non-focusable wrapper must stay excluded.
                "FOCUSABLE",
                # MODAL: GNOME 47+/51 NautilusFileChooser portal frames
                # report role="frame" + state="modal" instead of "dialog".
                "MODAL",
                # HAS_POPUP: GTK4 GtkMenuButton / popover triggers,
                # crucial for unlabeled icon menu buttons on unknown apps.
                "HAS_POPUP")


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _mark_terminal_surfaces(raw) -> None:
    """Synthesise a terminal txt where VTE exposes only a panel.

    Unknown-app A probe (Ptyxis): the terminal surface is a
    panel named exactly like its frame (the shell title), with
    no text/entry descendant anywhere in the window -- so the
    snapshot had header buttons only and no set/paste target.
    Generic shape, no app name: frame with no text-like
    descendant + a panel/grouping descendant carrying the
    frame's name -> role terminal (txt in convert).  Windows
    with a real entry/document are untouched.
    """
    def walk(node):
        yield node
        for c in node.get("children") or ():
            yield from walk(c)
    for node in walk(raw):
        if ROLE_KIND.get(str(node.get("role") or "").lower()) \
                != "win":
            continue
        title = " ".join(str(node.get("name") or "").split())
        if not title:
            continue
        desc = list(walk(node))[1:]
        if any(str(d.get("role") or "").lower() in
               ("entry", "text", "document text", "terminal",
                "password text") for d in desc):
            continue
        _CONTROL_ROLES = frozenset({
            "push button", "button", "toggle button", "check box",
            "switch", "radio button", "combo box", "list",
            "list item", "tree", "tree item", "table", "table cell",
            "page tab", "menu", "menu item", "slider", "spin button",
            "link",
        })
        for d in desc:
            if str(d.get("role") or "").lower() in \
                    ("panel", "grouping") and " ".join(
                        str(d.get("name") or "").split()) == title:
                # A real VTE terminal surface is a leaf/canvas panel
                # without interactive child controls (Settings's
                # sidebar container panel named '設定' wraps 21
                # buttons and must NEVER be retagged as a terminal).
                sub = list(walk(d))[1:]
                if any(str(s.get("role") or "").lower()
                       in _CONTROL_ROLES for s in sub):
                    continue
                d["role"] = "terminal"
                break


def _mark_disabled_live_nodes(app_raw: dict) -> None:
    """Disambiguate disabled GTK4 interactive widgets in live AT-SPI trees.

    GTK4 removes SENSITIVE/ENABLED on insensitive widgets (e.g. Loupe
    prev_button on image 1, Settings Wellbeing screen_time_limit_row while
    history is off, Papers Odd Pages Left while Dual Page is off) while
    leaving FOCUSABLE set.  When a real window actively reports SENSITIVE
    on >=2 nodes, any visible interactive control lacking both SENSITIVE
    and ENABLED is genuinely disabled; tagging it "disabled" lets atspi.py
    mark it disabled (and propagate to nested inner switches) without
    affecting synthetic unit-test fixtures that omit SENSITIVE.
    """
    _INTERACTIVE_ROLES = frozenset({
        "push button", "button", "toggle button", "check box",
        "radio button", "switch", "menu item", "check menu item",
        "radio menu item", "combo box", "entry", "text",
        "spin button", "slider", "page tab",
    })

    def _walk(node):
        yield node
        for c in node.get("children") or ():
            yield from _walk(c)

    for win in app_raw.get("children") or ():
        if not isinstance(win, dict):
            continue
        nodes = list(_walk(win))
        sens_count = sum(
            1 for n in nodes
            if "sensitive" in (n.get("states") or ())
        )
        if sens_count < 2:
            continue
        for n in nodes:
            role = str(n.get("role") or "").lower()
            if role not in _INTERACTIVE_ROLES:
                continue
            st = n.get("states") or []
            if not st:
                continue
            st_set = {str(s).lower() for s in st}
            if not (st_set & {"showing", "visible"}):
                continue
            if "sensitive" not in st_set and "enabled" not in st_set:
                if "disabled" not in st_set:
                    n["states"] = list(st) + ["disabled"]


class AtspiProvider:
    """Raw-tree provider from a live GNOME session (scaffold).

    Mirrors eval/atspi_dump.read_accessible but keeps the object
    reference and action metadata LiveCompositor needs.  Run
    inside the graphical session or with DBUS_SESSION_BUS_ADDRESS
    pointing at it.  Unverified on hardware; every accessor is
    defensive so a toolkit quirk degrades a field, not the run.
    """

    def __init__(self, max_depth: int = 40, key_sender=None,
                 max_children: int = 256,
                 max_total: int = 6000):
        self.max_depth = max_depth
        # Calc sheet tables expose a huge virtual grid; reading
        # every cell over AT-SPI spins soffice for minutes
        # (Tier2 src3 probe).  Cap fan-out and total nodes --
        # pruning would drop the excess anyway.
        self.max_children = max_children
        self.max_total = max_total
        self._budget = max_total
        self.app_filter = None
        self._key_sender = key_sender or default_key_sender()
        self.supports_window_cycle = bool(
            getattr(self._key_sender, "supports_window_cycle", False))

    def set_app_filter(self, patterns) -> None:
        # Only descend into matching apps: reading the whole
        # desktop (shell + every app) per snapshot is minutes
        # when Calc's grid is open (Tier2 src3-src5 probes).
        self.app_filter = [str(x).casefold()
                           for x in (patterns or ()) if x] or None

    def send_key(self, key: str, hold_ms: int = 0) -> None:
        """generate_keyboard_event sender (LiveCompositor wires
        this automatically via provider.send_key).

        hold_ms must pass through: set DJ slowkeys-off entry
        press failed in-set while probes entered, because
        this wrapper rejected hold_ms, _mnemonic_press fell
        back to an instant chord, and slowkeys rejected it
        inside slowkeys-delay.  Probes used
        default_key_sender() directly and never saw it."""
        try:
            self._key_sender(key, hold_ms=hold_ms)
        except TypeError:
            self._key_sender(key)

    def type_text(self, text: str) -> None:
        self._key_sender.type_text(text)

    def __call__(self) -> list:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        self._atspi = Atspi
        desktop = Atspi.get_desktop(0)
        apps = []
        skipped_apps = []
        matched_non_portal = False
        for i in range(_safe(desktop.get_child_count, 0) or 0):
            app = _safe(lambda i=i: desktop.get_child_at_index(i))
            if app is not None:
                name = (_safe(app.get_name, "") or "").casefold()
                # File-chooser registration (post-K): a native
                # file dialog registers under the portal app
                # (xdg-desktop-portal-gtk), not the requesting
                # app, so the app filter pruned the very dialog
                # blocking the task -> empty snapshot.  Modal
                # dialog provider apps always descend; convert()
                # window matching still bounds the snapshot.
                _dialog_provider = any(
                    x in name for x in
                    ("portal", "filechooser", "file-chooser"))
                # GNOME 47+/51 moved the portal FileChooser out of
                # xdg-desktop-portal-gtk into org.gnome.Nautilus as a modal
                # frame with accessible_id='NautilusFileChooser'.  Peek at
                # top-level children only (0-2 nodes) so normal Nautilus
                # windows stay filtered out while portal file dialogs surface.
                _nautilus_chooser_wins = []
                if self.app_filter and not _dialog_provider \
                        and "nautilus" in name \
                        and not any(pat in name or name in pat
                                    for pat in self.app_filter):
                    for wi in range(min(_safe(app.get_child_count, 0) or 0, 8)):
                        w = _safe(lambda wi=wi: app.get_child_at_index(wi))
                        if w is None:
                            continue
                        waid = (_safe(w.get_accessible_id, "") or "").casefold() \
                            if hasattr(w, "get_accessible_id") else ""
                        if "filechooser" in waid or "file-chooser" in waid:
                            _nautilus_chooser_wins.append(w)
                    if _nautilus_chooser_wins:
                        _dialog_provider = True
                if self.app_filter and not _dialog_provider \
                        and not any(
                        pat in name or name in pat
                        for pat in self.app_filter):
                    skipped_apps.append((len(apps), name, app))
                    apps.append({
                        "role": "application", "name": name,
                        "states": [], "value": None,
                        "children": [], "obj": app,
                        "n_actions": 0, "actions": []})
                    continue
                if not _dialog_provider:
                    matched_non_portal = True
                # Budget per app, not per desktop: a global cap
                # was exhausted by shell/other apps before
                # soffice in desktop order, yielding an empty
                # Calc snapshot (Tier2 src4).  Fan-out cap still
                # bounds the Calc grid within its own budget.
                self._budget = self.max_total
                if _nautilus_chooser_wins:
                    apps.append({
                        "role": "application",
                        "name": _safe(app.get_name, "") or name,
                        "states": [], "value": None,
                        "children": [self._read(w, 1)
                                     for w in _nautilus_chooser_wins],
                        "obj": app, "n_actions": 0, "actions": []})
                else:
                    apps.append(self._read(app, 0))
        # Unknown-app resilience: if app_filter matched ZERO non-portal apps
        # (e.g. an app whose AT-SPI name is localized or reverse-DNS like
        # "天気" / "org.gnome.Showtime"), descend non-shell user apps so
        # convert() can still match by window title or active focus instead
        # of returning !readiness: no-window.
        if self.app_filter and not matched_non_portal and skipped_apps:
            _SHELL_SKIP = ("gnome-shell", "orca", "ibus", "gsd-",
                           "at-spi", "mutter", "xdg-desktop",
                           "ptyxis", "gnome-terminal", "kgx", "konsole",
                           "alacritty", "kitty", "xterm", "wezterm")
            for idx, name, app in skipped_apps:
                if any(s in name for s in _SHELL_SKIP):
                    continue
                self._budget = self.max_total
                apps[idx] = self._read(app, 0)
        for app in apps:
            _mark_terminal_surfaces(app)
            _mark_disabled_live_nodes(app)
        return apps

    def _states(self, obj) -> list:
        state_set = _safe(obj.get_state_set)
        if state_set is None:
            return list(_safe(obj.get_state_names, []) or [])
        out = []
        for name in _STATE_NAMES:
            if _safe(lambda n=name: state_set.contains(
                    getattr(self._atspi.StateType, n)), False):
                out.append(name.lower().replace("_", " "))
        return out

    def _text_value(self, obj, role):
        if role == "password text":
            return None
        count = _safe(obj.get_character_count, 0) or 0
        end = min(count, 1000) if count else 1000
        # Atspi.Text.get_text(obj,...), not obj.get_text: the GI
        # Accessible.get_text is the deprecated interface getter
        # (round-3 dynabook finding, see eval/atspi_dump.py).
        text = _safe(lambda: self._atspi.Text.get_text(obj, 0, end))
        return str(text)[:1000] if text is not None else None

    def _read(self, obj, depth: int) -> dict:
        role = _safe(obj.get_role_name, "") or ""
        value = None
        if role in ("entry", "text", "password text",
                    "document text", "terminal"):
            value = self._text_value(obj, role)
        elif role in ("combo box", "spin button", "scroll bar",
                      "slider"):
            value = _safe(obj.get_current_value)
            if role == "combo box":
                # Provisional: descendant list-item value (below)
                # wins; name is only the GtkComboBox fallback
                # where name == current selection.
                value = _safe(obj.get_name) or value
        min_value = max_value = None
        if role in ("scroll bar", "slider"):
            min_value = _safe(obj.get_minimum_value)
            max_value = _safe(obj.get_maximum_value)
        children = []
        self._budget -= 1
        if depth < self.max_depth and self._budget > 0:
            count = min(_safe(obj.get_child_count, 0) or 0,
                        self.max_children)
            for i in range(count):
                child = _safe(lambda i=i: obj.get_child_at_index(i))
                if child is not None:
                    children.append(self._read(child, depth + 1))
        options = []
        if role == "combo box":
            # AdwComboRow: name is the field label, current value
            # is a descendant list-item ("5 分"), options are the
            # descendant list/menu items (possibly nested).
            item_value, options = combo_value_and_options(children)
            if item_value is not None:
                value = item_value
        n_actions = _safe(obj.get_n_actions, 0) or 0
        actions = []
        for i in range(n_actions):
            name = _safe(lambda i=i: obj.get_action_name(i))
            if name:
                actions.append(str(name))
        labelled_by = False
        try:
            labelled_by = any(
                r.get_relation_type()
                == self._atspi.RelationType.LABELLED_BY
                for r in (_safe(obj.get_relation_set) or ()))
        except Exception:
            labelled_by = False
        return {"role": role, "name": _safe(obj.get_name, "") or "",
                "description": (_safe(obj.get_description, "") or "")
                    if hasattr(obj, "get_description") else "",
                "accessible_id": (_safe(obj.get_accessible_id, "") or "")
                    if hasattr(obj, "get_accessible_id") else "",
                "labelled_by": labelled_by,
                "states": self._states(obj), "value": value,
                "min_value": min_value, "max_value": max_value,
                "options": options if role == "combo box" else [],
                "children": children, "obj": obj,
                "n_actions": n_actions, "actions": actions}
