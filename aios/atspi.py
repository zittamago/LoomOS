"""AT-SPI accessible tree -> Snapshot (real-desktop backend, first cut).

The pure mapper here takes plain dicts so it is testable anywhere:

    {"role": "frame", "name": "設定", "states": ["showing", "active"],
     "value": None, "children": [...]}

Optional raw keys: "options" (combo box choices), and for scroll
bar / slider either "scroll"+"scroll_max" or
"value"+"min_value"+"max_value".  `eval/atspi_dump.py` produces those
dicts from a live Fedora/GNOME session via gi.repository.Atspi.
Keeping the GI adapter separate means role mapping / pruning / masking
are unit-tested without a desktop, and only the thin adapter is
unverified until the dynabook is reachable.

Design choices (same rules as aios/web.py):
- invisible / not-showing subtrees are pruned (counted, not silent)
- empty filler/panel wrappers collapse; long prose labels are dropped
- password text is secret-masked; Delete-style labels are destructive
- ids are path-based (b-0-2-1) so they survive unrelated tree changes
  better than a global counter; fingerprint/rebase covers the rest
- node cap is explicit: stats["truncated"] instead of silent loss

Pruning rules added 2026-12-16 from the dynabook Settings dump
(64 nodes / ~448 tokens, target <=400).  All are general structural
rules, no per-application special cases:

- unnamed grp wrappers are spliced into their parent (children keep
  their order), however deep the nesting and however many children;
  a grp is only kept when it carries information the children do
  not: a label, disabled/focused/readonly state.  A grp whose label
  merely repeats its parent's label is spliced too.  Disabled grps
  are never collapsed away, not even with a single child: the
  ancestor-disabled bit is what makes the subtree unusable.
- a sel is a leaf control (the sel verb picks an option), so its
  presentation children (lbl / dropdown btn / option menu items,
  possibly nested in grps) are folded away; the choices already
  live in options.  Destructive or disabled inner buttons are kept:
  dropping them would lose safety/state information.  Same for the
  empty icon btn inside a txt (clear/search affordance; the set
  verb covers it) when it carries no label/state of its own.
- sel label == value is the current selection echoing as the name
  (GTK combo boxes report it that way), not the field name: the
  label is cleared and recovered from an adjacent lbl sibling when
  one exists (label-for adjacency), which also applies to txt/chk/
  btn/lnk with an empty label.  An lbl that merely repeats the
  adjacent control's label, the adjacent sel's value, or the
  previous sibling is dropped instead of adopted.
- scr with scroll_max == 0 cannot scroll (the affordance grammar
  already refuses it), so it is pruned and counted; a scr/slider
  with a real range keeps scroll/scroll_max.  Raw trees that carry
  no range information therefore lose their scroll bars, which were
  unactionable 0/0 noise anyway.
- table-cell / list-item rows (Nautilus list & grid views: the
  file names live there) map to btn so they survive dead-grp
  pruning and stay selectable for rename/trash; unlabelled items
  (no name and no label child) are dropped, and kept items are
  capped at MAX_ITEMS per convert() so a huge folder cannot flood
  the snapshot -- overflow is counted in stats, never silent.
  Combo-box option list-items are presentation, exempt from the
  cap and folded away with the sel's other children.
- labels are capped at MAX_SHORT_LABEL chars, cut at a sentence /
  segment boundary when one is near, else hard-cut with an ellipsis.
  Long prose button labels (title+description rows) keep their head,
  which is where the verb lives; destructive detection and the
  sel label==value check run on the full untruncated name, so a
  削除 at the tail of a long label still flags the node.  Options
  and txt values are NOT short-capped: they are data the model must
  reproduce verbatim.  A sel with a single option drops the options
  list (no choice exists; the value already says it).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from .model import Node, Snapshot

ROLE_KIND = {
    "frame": "win", "window": "win", "dialog": "win", "alert": "win",
    "push button": "btn", "button": "btn", "menu item": "btn",
    # Menu-item variants: without these a 保存(S) exposed as a
    # radio/tear-off menu item fell through to grp and the model
    # had no act target for it at all (round 6).
    "radio menu item": "btn", "tear off menu item": "btn",
    "page tab": "btn", "list item": "btn", "tree item": "btn",
    # Files rows: without this, table cells fell through to grp
    # and _drop_dead_grps deleted every file name (round 2).
    "table cell": "btn",
    "table column header": "lbl", "table row header": "lbl",
    "radio button": "btn", "toggle button": "chk",
    "check box": "chk", "check menu item": "chk",
    # GtkSwitch reports role "switch" in some toolkits; without
    # this it fell through to grp and dead-grp pruning dropped
    # the whole switch row (set U funnel: raw+SHOWING, pruned).
    "switch": "chk",
    "entry": "txt", "text": "txt", "password text": "txt",
    "document text": "txt", "terminal": "txt",
    "spin button": "txt", "combo box": "sel",
    "link": "lnk", "scroll bar": "scr", "slider": "scr",
    "label": "lbl", "static": "lbl", "heading": "lbl",
    "panel": "grp", "filler": "grp", "section": "grp", "grouping": "grp",
    "tool bar": "grp", "menu bar": "grp", "menu": "grp",
    "list": "grp", "tree": "grp", "table": "grp", "page tab list": "grp",
    "split pane": "grp", "scroll pane": "grp", "layered pane": "grp",
    "root pane": "grp", "application": "grp",
}
_PREFIX = {"win": "w", "btn": "b", "lnk": "a", "txt": "t", "sel": "s",
           "chk": "c", "scr": "v", "lbl": "l", "grp": "g"}
_DESTRUCTIVE = re.compile(
    r"delete|remove|erase|discard|move\s+to\s+trash|send\s+to\s+trash|"
    r"move\s+to\s+rubbish|\brubbish\s+bin\b|\btrash\b|削除|消去|破棄|ゴミ箱", re.IGNORECASE)
# Settings subpage navigation rows ("ファイルの履歴とゴミ箱(F)" / "File History & Trash")
# open a read-only settings panel rather than deleting anything; keep every real
# trash action ("ゴミ箱へ移動", "ゴミ箱を空にする", "Move to Trash", bare "ゴミ箱") destructive.
_DESTRUCTIVE_NAV_EXEMPT = re.compile(
    r"(?:ファイルの)?履歴とゴミ箱|file\s+history\s*&\s*trash", re.IGNORECASE)


def _is_destructive_label(text: str) -> bool:
    if not _DESTRUCTIVE.search(text):
        return False
    if _DESTRUCTIVE_NAV_EXEMPT.search(text) and not re.search(
            r"delete|remove|erase|discard|削除|消去|破棄|ゴミ箱へ|ゴミ箱に|ゴミ箱を空|"
            r"empty\s+trash|move\s+to\s+trash|send\s+to\s+trash|move\s+to\s+rubbish",
            text, re.IGNORECASE):
        return False
    return True
_SAVE_CONFIRM_RE = re.compile(
    r"保存しますか|変更を保存|save changes|do you want to save|"
    r"unsaved changes", re.IGNORECASE)
MAX_LABEL = 80          # options: data, reproduced verbatim by sel verb
MAX_SHORT_LABEL = 40    # node labels: identification, head is enough
MAX_PROSE = 120         # lbl longer than this is prose, dropped whole
MAX_TXT_VALUE = 240     # txt content shown to the model (editor buffer)
MAX_ITEMS = 60          # kept table-cell/list-item rows per snapshot
_ITEM_ROLES = ("table cell", "list item")
_SEGMENT_END = "。．.:：;；|｜/／、,，-–—"


@dataclass
class AtspiStats:
    raw_nodes: int = 0
    kept_nodes: int = 0
    pruned_invisible: int = 0
    pruned_prose: int = 0
    pruned_dead_scr: int = 0
    pruned_unlabelled_items: int = 0
    pruned_capped_items: int = 0
    truncated_labels: int = 0
    collapsed_wrappers: int = 0
    truncated: bool = False
    roles_seen: dict = field(default_factory=dict)
    # How the kept window set was chosen: "match" (app/title matcher),
    # "focus" (focus_only), or "all".  window_matched is False when a
    # matcher was given but nothing matched and we fell back.
    window_selected_by: str = "all"
    window_matched: bool = False
    duplicate_windows_dropped: int = 0
    no_action_nodes: int = 0   # kept for context, not pressable
    dialog_windows_kept: int = 0
    # Modal/dialog scoped observation + readiness (post-AK).
    scope: str = "all"
    readiness: str = "ready"
    modal_scoped_windows_dropped: int = 0
    # Scoped application identities (set BF empty-snapshot
    # identification); mirrors Snapshot.apps.
    apps: tuple = ()


def _states(raw: dict) -> set:
    return {str(s).lower() for s in raw.get("states") or ()}


def kind_for(role: str, states=(), actions=()) -> str:
    """Role -> kind, with checklist-row observation (post-K).

    Zenity --list --checklist rows are table cells, not check
    boxes: the toggle cell carries CHECKABLE (and CHECKED when
    on) while the choice text sits in a sibling cell.  Mapping
    a checkable item cell to chk lets the row merge below (and
    live candidate resolution, which shares this helper) see
    one labelled chk instead of two anonymous btn cells.

    Set BH (Anthy menu-label table): the toggle cell carries
    CHECKED only while on -- an off row has neither CHECKABLE
    nor CHECKED, so it surfaced as an anonymous btn and the
    pair never merged (btn row, flip unreachable).  The cell
    does advertise a 'toggle' action in both states, so an
    item cell with a toggle action is a chk regardless of
    state.  The label cell beside it offers only
    expand/edit/activate, and activate on it does not flip
    the setting (dynabook probe), so it stays btn.
    """
    role = str(role or "").lower()
    st = {str(x).lower() for x in states or ()}
    act = {str(x).lower() for x in actions or ()}
    if role in _ITEM_ROLES and (st & {"checkable", "checked"}
                                or "toggle" in act):
        return "chk"
    # GTK4 GtkPopoverMenu checkable items (e.g. Papers Continuous /
    # Dual Page) report role="menu item" with CHECKABLE/CHECKED states
    # instead of "check menu item"; map to chk so on/off state is visible.
    if role == "menu item" and (st & {"checkable", "checked"}):
        return "chk"
    return ROLE_KIND.get(role, "grp")


_BOOL_CELL = {"true": True, "false": False, "はい": True,
              "いいえ": False}


def _merge_checklist_rows(node):
    """Merge a checklist row into one labelled chk (post-K).

    Row shapes: [chk unnamed, btn/lbl "delta"], [btn "FALSE",
    btn "delta"], [chk "FALSE", btn "delta"], or a labelled
    cell wrapping an unnamed chk child.  The merged chk keeps
    the toggle's identity/checked state and adopts the choice
    label; other children survive.  Ambiguous rows (two choice
    labels) are left untouched.
    """
    children = tuple(_merge_checklist_rows(c) for c in node.children)
    node = replace(node, children=children)
    # Labelled cell wrapping an unnamed toggle child.
    if node.kind in ("btn", "lbl") and node.label \
            and node.label.casefold() not in _BOOL_CELL:
        toggles = [c for c in children if c.kind == "chk"
                   and not c.label]
        if len(toggles) == 1 and len(children) == 1:
            t = toggles[0]
            return replace(t, label=node.label,
                           enabled=node.enabled and t.enabled,
                           focused=node.focused or t.focused,
                           children=())
    if len(children) < 2:
        return node
    if len(children) > 2:
        # Rows spliced into the table: toggle/choice pairs in
        # sequence.  Only exact adjacent pairs merge.
        out, i, changed = [], 0, False
        while i < len(children):
            a = children[i]
            b = children[i + 1] if i + 1 < len(children) else None
            a_tog = (a.kind == "chk"
                     and (not a.label
                          or a.label.casefold() in _BOOL_CELL)
                     or a.kind == "btn"
                     and a.label.casefold() in _BOOL_CELL)
            if b is not None and a_tog and b.kind in ("btn", "lbl") \
                    and b.label and b.label.casefold() not in _BOOL_CELL:
                checked = a.checked
                if checked is None and a.label.casefold() in _BOOL_CELL:
                    checked = _BOOL_CELL[a.label.casefold()]
                out.append(replace(
                    a, kind="chk", label=b.label,
                    checked=bool(checked),
                    enabled=a.enabled and b.enabled,
                    focused=a.focused or b.focused, children=()))
                i += 2; changed = True
            else:
                out.append(a); i += 1
        if changed:
            return replace(node, children=tuple(out))
        return node
    toggles = [c for c in children
               if c.kind == "chk"
               and (not c.label
                    or c.label.casefold() in _BOOL_CELL)
               or c.kind == "btn"
               and c.label.casefold() in _BOOL_CELL]
    choices = [c for c in children
               if c.kind in ("btn", "lbl") and c.label
               and c.label.casefold() not in _BOOL_CELL]
    if len(toggles) != 1 or len(choices) != 1:
        return node
    t, choice = toggles[0], choices[0]
    checked = t.checked
    if checked is None and t.label.casefold() in _BOOL_CELL:
        checked = _BOOL_CELL[t.label.casefold()]
    merged = replace(t, kind="chk", label=choice.label,
                     checked=bool(checked),
                     enabled=t.enabled and choice.enabled,
                     focused=t.focused or choice.focused,
                     children=tuple(c for c in children
                                    if c is not t and c is not choice))
    if node.kind == "grp" and not node.label:
        return merged
    return replace(node, children=tuple(
        merged if c is t else c for c in children
        if c is not choice))


def combo_value_and_options(children):
    """(value, options) for a combo box from its raw descendants.

    GNOME AdwComboRow (screen-blank probe): the combo's name is
    the field label (画面が暗くなるまでの時間), NOT the current
    selection, and the selection lives on a descendant list-item
    (e.g. "5 分").  The old name-as-value read therefore cleared
    the label as a selection echo and left value == field label.
    Options are the descendant list-item (and menu-item, the
    GtkComboBox popover shape) labels in tree order, deduped.
    Value is the selected/checked list-item when the full option
    list is exposed, else the first list-item: a closed combo
    exposing a single list-item exposes its current value there.
    Returns (None, []) when no list/menu item descendant exists,
    so callers keep their name/current-value fallback.
    """
    list_items = []      # (label, states)
    options = []
    stack = list(reversed(list(children or ())))
    def _item_label(node):
        name = " ".join(str(node.get("name") or "").split())
        if name:
            return name
        q = list(node.get("children") or ())
        while q:
            ch = q.pop(0)
            if not isinstance(ch, dict):
                continue
            r = str(ch.get("role") or "").lower()
            if r in ("label", "static", "text"):
                n = " ".join(str(ch.get("name") or "").split())
                if n:
                    return n
            q.extend(ch.get("children") or ())
        return ""

    while stack:
        raw = stack.pop()
        if not isinstance(raw, dict):
            continue
        role = str(raw.get("role") or "").lower()
        if role in ("list item", "menu item"):
            label = _item_label(raw)
            if label:
                if label not in options:
                    options.append(label)
                if role == "list item":
                    list_items.append((label, _states(raw)))
            continue
        stack.extend(reversed(list(raw.get("children") or ())))
    if not list_items:
        return None, options
    for label, states in list_items:
        if states & {"selected", "checked"}:
            return label, options
    return list_items[0][0], options


def _short_label(full: str, stats) -> str:
    """Cap a label at MAX_SHORT_LABEL, preferring a segment boundary."""
    if len(full) <= MAX_SHORT_LABEL:
        return full
    stats.truncated_labels += 1
    head = full[:MAX_SHORT_LABEL]
    cut = max(head.rfind(c) for c in _SEGMENT_END)
    if cut >= 12:  # a real first segment, not a stray separator
        return head[:cut].rstrip()
    return head[:MAX_SHORT_LABEL - 1].rstrip() + "…"


def _discard(stats, node) -> None:
    """Account for a converted subtree that pruning removes, so the
    node cap refunds it instead of truncating later real controls."""
    stats.kept_nodes -= sum(1 for _ in node.walk())
    stats.collapsed_wrappers += 1


def _patterns(patterns):
    if patterns is None:
        return ()
    if isinstance(patterns, str):
        patterns = patterns.split(",")
    return tuple(p.strip().casefold() for p in patterns if str(p).strip())


def _match_any(patterns, *texts) -> bool:
    pats = _patterns(patterns)
    if not pats:
        return False
    hay = [str(t or "").casefold() for t in texts]
    return any(p in h for p in pats for h in hay)


def window_matches(app_name, title, app=None, window_title=None) -> bool:
    """Target-window matcher: case-insensitive substring patterns.

    `app` matches the application name or (app names are localised /
    sometimes missing) the window title; `window_title` matches the
    title only.  Both given -> both must hold.
    """
    if app and not _match_any(app, app_name, title):
        return False
    if window_title and not _match_any(window_title, title):
        return False
    return bool(app or window_title)


def _is_portal_file_chooser_win(app_name: str, win: Node) -> bool:
    """True for both legacy xdg-desktop-portal-gtk and GNOME 47+ NautilusFileChooser."""
    a = str(app_name or "").casefold()
    if any(x in a for x in ("portal", "filechooser", "file-chooser")):
        return True
    aid = str(getattr(win, "accessible_id", "") or "").casefold()
    return "filechooser" in aid or "file-chooser" in aid


def _drop_duplicate_windows(windows, stats):
    """Drop duplicate instances of the same window, keep one.

    Live calc E2E: two gnome-calculator windows both matched the
    app/title filter, so the snapshot kept both (kept=74, every
    button twice) -- the calc rule saw two calculator windows
    and declined, and candidate resolution saw every label as
    ambiguous.  Duplicates are same app + same title + identical
    (kind, label) structure; a dialog over a main window differs
    structurally and is never dropped.  Keeper: focused window,
    else most recent (last in tree order).  Counted in stats,
    never silent.
    """
    from collections import Counter
    groups: dict = {}
    for idx, (app_name, win, *_role) in enumerate(windows):
        signature = Counter((n.kind, n.label) for n in win.walk())
        key = (str(app_name).casefold(), win.label,
               tuple(sorted(signature.items())))
        groups.setdefault(key, []).append(idx)
    drop = set()
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        focused = [i for i in idxs if windows[i][1].focused]
        keep = focused[-1] if focused else idxs[-1]
        drop.update(i for i in idxs if i != keep)
    if drop:
        stats.duplicate_windows_dropped += len(drop)
        stats.collapsed_wrappers += len(drop)
        windows = [w for i, w in enumerate(windows) if i not in drop]
    return windows


def convert(raw_windows, rev: int = 0, max_nodes: int = 400,
            focus_only: bool = True, app=None, window_title=None,
            max_items: int = MAX_ITEMS):
    """(Snapshot, AtspiStats) from a list of raw accessible dicts.

    Top-level entries that are not windows (e.g. an "application" node
    wrapping frames) are unwrapped one level.

    Window selection: when `app` and/or `window_title` patterns are
    given, windows matching them are kept (main window + its dialogs)
    regardless of focus -- a freshly launched app often does not take
    focus (Settings behind a terminal, 2026-12-16), and focus_only
    then prunes exactly the window we launched.  The matcher relaxes
    from both-criteria to either-criterion before giving up; only
    when nothing matches at all does focus_only apply, with
    stats.window_matched=False so the caller can see the fallback.
    """
    stats = AtspiStats()
    budget = {"items": 0, "max_items": max_items}
    windows = []  # (app_name, node, role)
    # Empty-snapshot app identification (set BF): application
    # names are known from the raw bus tree even when every
    # window is pruned / shell-only / not yet registered as a
    # frame.  Collect them before pruning, but scope them:
    # with an app matcher only matching applications count
    # (the provider inserts childless stubs for non-matching
    # apps; naming those would let a pack seed fire for a
    # merely-running background app).  Owners of kept windows
    # are added at the end.
    _raw_apps = []
    for _raw in raw_windows or ():
        if not isinstance(_raw, dict):
            continue
        _role = str(_raw.get("role") or "").lower()
        if _role == "application":
            _name = " ".join(
                str(_raw.get("name") or "").split())
            if _name:
                _raw_apps.append(_name)
            for _child in _raw.get("children") or ():
                if isinstance(_child, dict) and _child.get("app"):
                    _raw_apps.append(" ".join(
                        str(_child["app"]).split()))
        elif ROLE_KIND.get(_role) == "win" and _raw.get("app"):
            _raw_apps.append(" ".join(str(_raw["app"]).split()))
    if app:
        _scoped_apps = [a for a in _raw_apps
                        if _match_any(app, a)]
    elif window_title:
        _scoped_apps = []
    elif len({a.casefold() for a in _raw_apps}) == 1:
        _scoped_apps = list(_raw_apps)
    else:
        _scoped_apps = []
    # Retention priority (post-AB Text Editor): the global node
    # cap is consumed in raw order, so a main window flooded
    # with tab buttons can starve the preferences dialog that
    # arrives second -- exactly the window the task needs.
    # Convert dialog/alert and 設定/Preferences-titled windows
    # first (budget priority), restore raw order afterwards.
    def _win_prio(raw):
        role = str(raw.get("role") or "").lower()
        name = " ".join(str(raw.get("name") or "").split())
        aid = str(raw.get("accessible_id") or "").casefold()
        if role in ("dialog", "alert") or "filechooser" in aid or "file-chooser" in aid:
            return 0
        if name.casefold() in ("設定", "環境設定",
                               "preferences", "settings"):
            return 1
        return 2
    _order = sorted(range(len(raw_windows or ())),
                    key=lambda i: _win_prio(
                        (raw_windows or ())[i]))
    _converted = {}
    for i in _order:
        raw = (raw_windows or ())[i]
        role = str(raw.get("role") or "").lower()
        if ROLE_KIND.get(role) == "win":
            node = _convert(raw, (i,), stats, max_nodes, budget)
            if node is not None:
                _converted.setdefault(i, []).append(
                    (str(raw.get("app") or ""), node, role))
        else:  # application/desktop wrapper: promote its window children
            app_name = str(raw.get("name") or "")
            for j, child in enumerate(raw.get("children") or ()):
                if ROLE_KIND.get(str(child.get("role") or "").lower()) == "win":
                    node = _convert(child, (i, j), stats, max_nodes,
                                    budget)
                    if node is not None:
                        _converted.setdefault(i, []).append(
                            (str(child.get("app") or app_name), node,
                             str(child.get("role") or "").lower()))
    windows = [entry for i in range(len(raw_windows or ()))
               for entry in _converted.get(i, [])]
    windows = [(a, w, r) for a, w, r in windows
               if w.label not in ("Main stage",)]
    _all_windows = list(windows)
    windows = [(a, _drop_dead_grps(w, stats), r)
               for a, w, r in windows]
    windows = [(a, w, r) for a, w, r in windows if w is not None]
    if app or window_title:
        matched = [(a, w, r) for a, w, r in windows
                   if window_matches(a, w.label, app, window_title)]
        if not matched and app and window_title:
            matched = [(a, w, r) for a, w, r in windows
                       if window_matches(a, w.label, app, None)
                       or window_matches(a, w.label, None, window_title)]
        if matched:
            # A modal dialog of the target app (保存しますか？)
            # carries neither the file title nor focus, so the
            # both-criteria matcher dropped exactly the window
            # blocking the task.  Keep dialog/alert windows whose
            # application matches, plus save-confirm dialogs by
            # their question text when the app name is missing.
            matched_ids = {id(w) for _, w, _ in matched}
            for a, w, r in windows:
                if id(w) in matched_ids:
                    continue
                question = " ".join(
                    [w.label] + [n.label for n in w.walk()
                                 if n.kind == "lbl"])
                # Set AZ: Ptyxis preferences dialog reports
                # as a frame titled 設定, not role dialog;
                # the title filter dropped exactly the
                # arrived dialog (probe dump without title
                # filter saw it, runner snapshot never did).
                # Retain prefs-titled windows of the target
                # app alongside dialog/alert windows.
                prefs_titled = w.label.strip().casefold() in (
                    "設定", "環境設定", "preferences",
                    "settings")
                if ((r in ("dialog", "alert") or prefs_titled)
                        and (window_matches(a, w.label, app, None)
                             # Portal file-chooser dialog: app is
                             # xdg-desktop-portal-*, never the
                             # requesting app (post-K).
                             or _is_portal_file_chooser_win(a, w))) \
                        or _is_portal_file_chooser_win(a, w) \
                        or _SAVE_CONFIRM_RE.search(question):
                    matched.append((a, w, r))
                    stats.dialog_windows_kept += 1
            stats.collapsed_wrappers += len(windows) - len(matched)
            windows = matched
            stats.window_selected_by = "match"
            stats.window_matched = True
    if stats.window_selected_by != "match" \
            and focus_only and len(windows) > 1:
        focused = [(a, w, r) for a, w, r in windows if w.focused]
        if focused:
            stats.collapsed_wrappers += len(windows) - len(focused)
            windows = focused
            stats.window_selected_by = "focus"
    if not windows:
        # Selection must never produce an empty snapshot while
        # real windows exist (Calc import: matcher/focus race
        # left trajectory lines = ['@rev N'] only, model blind).
        # Fall back to every non-shell window; stats say so.
        windows = [(a, _drop_dead_grps(w, stats), r)
                   for a, w, r in _all_windows]
        windows = [(a, w, r) for a, w, r in windows
                   if w is not None]
        if windows:
            stats.window_selected_by = "fallback-all"
            stats.window_matched = False
    windows = _drop_duplicate_windows(windows, stats)
    windows = [(a, _merge_checklist_rows(w), r)
               for a, w, r in windows]
    windows = [(a, _dedupe_cloned_tab_pages(w, stats), r)
               for a, w, r in windows]
    windows = [(a, _cap_duplicate_btns(w, stats), r)
               for a, w, r in windows]
    # Modal/dialog scoped observation + readiness/empty
    # separation (post-AK, Gemini evaluation).  When a usable
    # dialog/alert (or a 設定/Preferences-titled dialog window)
    # sits over background windows, the background is inert:
    # scope the snapshot to the dialog(s) only, so duplicate
    # labels / node-cap flooding / model attention on dead
    # controls disappear.  A dialog with NO usable controls is
    # not an empty UI to operate -- it is not-ready: keep the
    # background (scoping to it would blind the agent) and say
    # readiness="dialog-empty" so rules wait instead of
    # burning menu guards/decodes.  Likewise a window shell
    # with only close/minimise chrome is "shell-only" (app
    # content not loaded, e.g. Software kept=2), and no window
    # at all is "no-window"; both are distinct from a ready
    # snapshot whose target merely is absent.
    def _usable(win):
        for n in win.walk():
            if n.kind not in ("btn", "lnk", "chk", "txt",
                              "sel", "scr") or not n.enabled:
                continue
            if n.kind in ("btn", "lnk", "chk") \
                    and not n.pressable:
                continue
            if n.kind in ("btn", "lnk") and \
                    (n.label or "").strip().casefold() in (
                        "close", "閉じる", "minimize",
                        "最小化", "maximize", "最大化", ""):
                continue
            return True
        return False

    def _is_dialog(entry):
        _a, w, r = entry
        if r in ("dialog", "alert"):
            return True
        # GNOME 47+/51 portal FileChooser runs as a modal frame in
        # org.gnome.Nautilus with accessible_id='NautilusFileChooser'.
        if _is_portal_file_chooser_win(_a, w) and len(windows) > 1:
            return True
        # Preferences dialogs in some toolkits report as frame;
        # the exact 設定/Preferences title + a background window
        # is the same modal shape (retention priority above).
        return len(windows) > 1 and \
            " ".join((w.label or "").split()).casefold() in (
                "設定", "環境設定", "preferences", "settings")

    _dialogs = [e for e in windows if _is_dialog(e)]
    _usable_dialogs = [e for e in _dialogs if _usable(e[1])]
    scope = "all"
    if _usable_dialogs and len(_usable_dialogs) < len(windows):
        # Set BN/BO: a usable dialog from a *different* app
        # (leftover IBus-Anthy setup dialog over the IBus
        # Setup main window) is contamination, not a modal
        # over the target -- scoping to it blinded the run
        # to the target rows for 7 prefs-explore steps.
        # Only background windows owned by a dialog's app
        # are inert; portal file-chooser dialogs (app is
        # xdg-desktop-portal-* or NautilusFileChooser) still scope their caller.
        _dlg_apps = {str(a or "").casefold()
                     for a, _w, _r in _usable_dialogs}
        _portal = any(_is_portal_file_chooser_win(a, w)
                      for a, w, _r in _usable_dialogs)
        _dlg_ids = {id(e) for e in _usable_dialogs}
        _kept_bg = [e for e in windows
                    if id(e) not in _dlg_ids
                    and not _portal
                    and str(e[0] or "").casefold()
                    not in _dlg_apps
                    and e[0]]
        _scoped = _usable_dialogs + _kept_bg
        if len(_scoped) < len(windows):
            stats.modal_scoped_windows_dropped = \
                len(windows) - len(_scoped)
            stats.collapsed_wrappers += \
                stats.modal_scoped_windows_dropped
            windows = _scoped
            scope = "dialog"
    if not windows:
        readiness = "no-window"
    elif _dialogs and not _usable_dialogs:
        readiness = "dialog-empty"
    elif not any(_usable(w) for _a, w, _r in windows):
        readiness = "shell-only"
    else:
        readiness = "ready"
    stats.scope = scope
    stats.readiness = readiness
    _counters = {}
    kept = [_short_ids(w, _counters) for _, w, *_ in windows]
    stats.kept_nodes = sum(1 for w in kept for _ in w.walk())
    # Kept-but-not-pressable count, from the final snapshot:
    # counting during _convert also counted presentation nodes
    # later folded away (combo list-items).  Focusable
    # n_actions=0 rows are pressable, so they never count.
    stats.no_action_nodes = sum(
        1 for w in kept for n in w.walk()
        if n.kind in ("btn", "lnk", "chk") and n.n_actions == 0
        and not n.focusable)
    _apps = []
    for _a in list(_scoped_apps) + [a for a, _w, *_ in windows]:
        _a = " ".join(str(_a or "").split())
        if _a and _a.casefold() not in {
                x.casefold() for x in _apps}:
            _apps.append(_a)
    _apps = tuple(_apps[:8])
    stats.apps = _apps
    return Snapshot(rev=rev, windows=tuple(kept), scope=scope,
                    readiness=readiness, apps=_apps), stats


def _dedupe_cloned_tab_pages(node, stats):
    """Drop libadwaita AdwViewStack ghost-cloned sibling tab panes.

    GTK4/libadwaita AdwPreferencesDialog exposes every AdwPreferencesPage as
    a SHOWING panel whose AT-SPI subtree clones the currently active page's
    controls (e.g. System Monitor Preferences exposing the File Systems
    checkboxes identically under Resources, Processes, and File Systems).
    When a container holds >=2 sibling labelled grps matching sibling page-tab
    buttons and all those grps have identical non-empty descendant control
    signatures, keep only the active/focused tab's grp (else the first).
    """
    children = tuple(_dedupe_cloned_tab_pages(c, stats) for c in node.children)
    tab_btns = [c for c in children
                if c.kind == "btn" and c.role == "page tab" and c.label]
    if len(tab_btns) >= 2:
        tab_labels = {c.label for c in tab_btns}
        page_grps = [c for c in children
                     if c.kind == "grp" and c.label in tab_labels]
        if len(page_grps) >= 2:
            sigs = [
                tuple(
                    (d.kind, d.label) for d in g.walk()
                    if d is not g and d.kind in (
                        "btn", "chk", "sel", "txt", "scr", "lbl")
                )
                for g in page_grps
            ]
            if sigs[0] and all(s == sigs[0] for s in sigs[1:]):
                focused_tabs = {c.label for c in tab_btns if c.focused}
                keep_lbl = next(
                    (g.label for g in page_grps if g.label in focused_tabs),
                    page_grps[0].label,
                )
                kept_one = False
                new_children = []
                for c in children:
                    if c in page_grps:
                        if c.label == keep_lbl and not kept_one:
                            new_children.append(c)
                            kept_one = True
                        else:
                            _discard(stats, c)
                    else:
                        new_children.append(c)
                children = tuple(new_children)
    if len(children) == len(node.children) and all(
            a is b for a, b in zip(children, node.children)):
        return node
    return replace(node, children=children)


def _cap_duplicate_btns(node, stats, cap=3, _seen=None):
    """Cap repeated same-label buttons per window (post-AB).

    Text Editor tabs each carry a タブを閉じる button; a dozen
    identical close buttons flood the snapshot and crowd out
    the preferences controls.  Keep the first ``cap`` (focused
    always kept), drop the rest as collapsed wrappers.
    """
    if _seen is None:
        _seen = {}
    kept = []
    for c in node.children:
        if c.kind == "btn" and c.label and not c.focused \
                and not c.destructive:
            n = _seen.get(c.label, 0) + 1
            _seen[c.label] = n
            if n > cap:
                stats.collapsed_wrappers += 1
                continue
        kept.append(_cap_duplicate_btns(c, stats, cap, _seen))
    if len(kept) == len(node.children) and all(
            a is b for a, b in zip(kept, node.children)):
        return node
    return replace(node, children=tuple(kept))


def _short_ids(node, counters):
    """Sequential per-kind ids (b1, t2...): path ids cost many tokens."""
    n = counters.get(node.kind, 0) + 1
    counters[node.kind] = n
    children = tuple(_short_ids(c, counters) for c in node.children)
    return replace(node, id=f"{_PREFIX[node.kind]}{n}", children=children)


def _spliceable_grp(node, parent_label: str) -> bool:
    """grp carrying nothing its children don't already say."""
    return (node.kind == "grp" and node.enabled and not node.focused
            and not node.readonly and not node.focusable
            and (not node.label or node.label == parent_label))


def _fold_sel_children(children, stats):
    """Drop a sel's presentation descendants (see module docstring).

    Kept, flattened to sel children: destructive nodes, disabled
    actionable nodes, and kinds that are controls in their own right
    (txt/chk/sel/scr/lnk).  Enabled lbl/btn/grp presentation is
    dropped; grp children are reconsidered recursively so a real
    control nested in a wrapper survives.
    """
    kept = []
    for c in children:
        if c.kind == "grp" and not c.destructive and c.enabled:
            kept.extend(_fold_sel_children(c.children, stats))
            stats.kept_nodes -= 1  # the grp node itself
            stats.collapsed_wrappers += 1
        elif c.kind in ("lbl", "btn") and not c.destructive and c.enabled:
            _discard(stats, c)
        else:
            kept.append(c)
    return kept


def _prune_siblings(children, stats):
    """Label-for adjacency between siblings (see module docstring)."""
    out = []
    i = 0
    while i < len(children):
        node = children[i]
        nxt = children[i + 1] if i + 1 < len(children) else None
        if node.kind == "lbl" and node.label and node.enabled and nxt:
            # lbl echoing the next control's label or a sel's current
            # value says nothing the control line doesn't.
            if nxt.kind in ("btn", "lnk", "txt", "sel", "chk", "scr") \
                    and node.label == nxt.label:
                _discard(stats, node)
                i += 1
                continue
            if nxt.kind == "sel" and node.label == nxt.value \
                    and node.label != nxt.label:
                if not nxt.label and not nxt.options:
                    # Firefox HTML <select> (Tier3b probe): combo
                    # name is the LABELLED_BY field label, options
                    # are not exposed until opened, and the
                    # adapter's name-as-value fallback made value
                    # echo the label.  A lbl equal to that value
                    # with no options is the field label, not a
                    # selection echo: adopt it, selection unknown.
                    adopted = replace(nxt, label=node.label,
                                      value=None)
                    _discard(stats, node)
                    out.append(adopted)
                    i += 2
                    continue
                _discard(stats, node)
                i += 1
                continue
            # Unlabelled control right after a short lbl: the lbl is
            # its field/row label.  Adopt it and drop the lbl node.
            if nxt.kind in ("txt", "sel", "chk", "btn", "lnk") \
                    and not nxt.label \
                    and len(node.label) <= MAX_SHORT_LABEL \
                    and node.label != nxt.value:
                adopted = replace(
                    nxt, label=node.label,
                    destructive=nxt.destructive or bool(
                        nxt.kind in ("btn", "lnk")
                        and _is_destructive_label(node.label)))
                _discard(stats, node)
                out.append(adopted)
                i += 2
                continue
        if node.kind in ("btn", "chk") and not node.label \
                and nxt is not None and nxt.kind == "lbl" \
                and nxt.label and nxt.enabled \
                and len(nxt.label) <= MAX_SHORT_LABEL:
            # Switch/toggle rows often put the text AFTER the
            # control (unknown-D Rygel: two unlabelled btns, the
            # sharing label pruned as a stray lbl).  Adopt the
            # following lbl as this control's label.
            adopted = replace(
                node, label=nxt.label,
                destructive=node.destructive or bool(
                    node.kind == "btn"
                    and _is_destructive_label(nxt.label)))
            _discard(stats, nxt)
            out.append(adopted)
            i += 2
            continue
        if node.kind == "lbl" and node.label and out \
                and out[-1].label == node.label:
            _discard(stats, node)  # repeats the previous sibling
            i += 1
            continue
        out.append(node)
        i += 1
    return out


def _bind_switch_row(kind, name, children, stats, *,
                     enabled, focused, focusable, n_actions,
                     accessible_id=""):
    """Parent label + child toggle binding (set U funnel).

    AdwSwitchRow shape: a labelled row (btn/grp/list-item,
    often focusable with n_actions=0) whose only control is
    an unnamed chk/switch child, plus lbl title/subtitle
    children.  Sibling label adoption only fires on exact
    adjacency, so a subtitle lbl between title and toggle
    left the chk unnamed; dead-grp pruning then dropped
    the row entirely (raw + SHOWING, pruned out).  Bind:
    the chk adopts the row label (parent name, else first
    lbl) and inherits the row's focusable/n_actions when
    it has none of its own, so the snapshot carries one
    labelled, pressable chk.  Conservative: exactly one
    unnamed chk and every other child a lbl; anything
    else returns None and normal conversion proceeds.
    Live candidate naming mirrors this in aios.live.
    """
    if kind == "chk" and name:
        # AdwSwitchRow nested shape (status-shapes probe):
        # outer switch labelled オン・オフの形状(O) na=0 wraps
        # inner switch same label na=1 toggle + lbl subtitle.
        # Keeping both makes generic toggle ambiguous (2 cands);
        # collapse to the inner actionable toggle.
        inner = [c for c in children if c.kind == "chk"]
        others = [c for c in children if c not in inner]
        if len(inner) == 1 and all(c.kind == "lbl" for c in others) \
                and inner[0].label in ("", name):
            for c in others:
                _discard(stats, c)
            t = inner[0]
            return replace(
                t, label=name,
                enabled=enabled and t.enabled,
                focused=focused or t.focused,
                focusable=focusable or t.focusable,
                n_actions=max(t.n_actions or 0, n_actions or 0)
                or None,
                accessible_id=t.accessible_id or accessible_id,
                children=())
        return None
    if kind not in ("grp", "btn", "lnk"):
        return None
    # Labelled-switch row (subpage scroll probe): list item
    # 副クリックの代替(S) wraps lbl + switch, both carrying
    # the row label.  Collapse to the switch so one labelled
    # chk survives instead of a btn/chk duplicate pair.
    labelled = [c for c in children
                if c.kind == "chk" and c.label]
    if len(labelled) == 1:
        others = [c for c in children if c is not labelled[0]]
        t = labelled[0]
        if all(c.kind == "lbl" for c in others) and \
                name in ("", t.label):
            for c in others:
                _discard(stats, c)
            return replace(
                t, enabled=enabled and t.enabled,
                focused=focused or t.focused,
                focusable=focusable or t.focusable,
                n_actions=t.n_actions if t.n_actions is not None
                else n_actions,
                accessible_id=t.accessible_id or accessible_id,
                children=())
    toggles = [c for c in children
               if c.kind == "chk" and not c.label]
    if len(toggles) != 1:
        return None
    others = [c for c in children if c is not toggles[0]]
    if any(c.kind != "lbl" for c in others):
        return None
    label = name
    if not label:
        titles = [c for c in others
                  if c.label and len(c.label) <= MAX_SHORT_LABEL]
        if not titles:
            return None
        label = titles[0].label
    if label.casefold() in _BOOL_CELL:
        return None
    for c in others:
        _discard(stats, c)
    t = toggles[0]
    return replace(
        t, label=label,
        enabled=enabled and t.enabled,
        focused=focused or t.focused,
        focusable=focusable or t.focusable,
        n_actions=t.n_actions if t.n_actions is not None
        else n_actions,
        accessible_id=t.accessible_id or accessible_id,
        children=())


def _bind_entry_row(kind, role, name, children, stats, *,
                    enabled, focused, focusable, accessible_id=""):
    """Collapse AdwEntryRow/AdwPasswordEntryRow wrapper rows to their inner txt.

    Libadwaita AdwEntryRow inherits GtkListBoxRow (AT-SPI role ``list item``),
    which converts to a focusable ``btn`` wrapper (often with doubled name like
    ``"Description Description"``) around a single editable ``txt`` child
    ``"Description"``.  Leaving the outer ``btn`` in the snapshot creates a
    noisy non-actionable click target that distracts 3B operators.
    Conservative: only collapses a ``list item`` wrapper whose sole control
    child is one editable ``txt`` (plus optional ``lbl`` children) and whose
    own label is empty, equals the txt label, or repeats it.
    """
    if role != "list item" or kind not in ("grp", "btn", "lnk"):
        return None
    entries = [c for c in children if c.kind == "txt" and not c.readonly]
    if len(entries) != 1:
        return None
    others = [c for c in children if c is not entries[0]]
    if any(c.kind != "lbl" for c in others):
        return None
    t = entries[0]
    t_lbl = (t.label or "").strip()
    p_lbl = (name or "").strip()
    if t_lbl and p_lbl:
        norm_t = t_lbl.casefold()
        norm_p = " ".join(p_lbl.split()).casefold()
        if norm_p not in (norm_t, f"{norm_t} {norm_t}"):
            return None
    label = t_lbl or p_lbl
    if not label:
        titles = [c for c in others if c.label and len(c.label) <= MAX_SHORT_LABEL]
        if titles:
            label = titles[0].label
    for c in others:
        _discard(stats, c)
    stats.collapsed_wrappers += 1
    return replace(
        t,
        label=label,
        enabled=enabled and t.enabled,
        focused=focused or t.focused,
        focusable=focusable or t.focusable,
        accessible_id=t.accessible_id or accessible_id,
        children=(),
    )


def _scroll_range(raw):
    """(scroll, scroll_max) from raw scroll keys or a value range."""
    try:
        if raw.get("scroll_max") is not None:
            scroll_max = int(round(float(raw["scroll_max"])))
            scroll = int(round(float(raw.get("scroll") or 0)))
        elif raw.get("max_value") is not None:
            lo = float(raw.get("min_value") or 0)
            hi = float(raw["max_value"])
            cur = float(raw.get("value") or lo)
            scroll_max = int(round(hi - lo))
            scroll = int(round(cur - lo))
        else:
            return 0, 0
    except (TypeError, ValueError):
        return 0, 0
    return max(0, min(scroll, max(scroll_max, 0))), scroll_max


def _convert(raw, path, stats, max_nodes, budget=None,
             parent_role="", parent_disabled=False):
    if budget is None:
        budget = {"items": 0, "max_items": MAX_ITEMS}
    stats.raw_nodes += 1
    role = str(raw.get("role") or "").lower()
    stats.roles_seen[role] = stats.roles_seen.get(role, 0) + 1
    states = _states(raw)
    if states and "showing" not in states and "visible" not in states:
        stats.pruned_invisible += 1
        return None
    # Tier2 LibreOffice: closed-menu items report VISIBLE but not
    # SHOWING (hundreds of them, ~2.3k tokens).  A menu item is
    # only operable while its menu is open (SHOWING); GNOME open
    # menus report SHOWING, so require it for menu-item roles.
    if role in ("menu item", "check menu item", "radio menu item",
                "tear off menu item") and states \
            and "showing" not in states:
        stats.pruned_invisible += 1
        return None
    if stats.kept_nodes >= max_nodes:
        stats.truncated = True
        return None

    kind = kind_for(role, _states(raw), raw.get("actions") or ())
    full_name = " ".join(str(raw.get("name") or "").split())
    name = _short_label(full_name, stats)
    secret = role == "password text"
    focusable = "focusable" in states
    # Explicit "disabled" state (injected by AtspiProvider when a live
    # GTK4 toolkit reports sensitive widgets elsewhere in the window
    # while this interactive widget lacks sensitive/enabled) propagates
    # down to descendants (e.g. AdwSwitchRow -> inner GtkSwitch).
    explicit_disabled = parent_disabled or ("disabled" in states)
    # Focusable implies operable even without SENSITIVE: the
    # screen-blank combo row reports FOCUSABLE/SHOWING/VISIBLE
    # only, and treating it as disabled excluded the very sel
    # the task must change.  Same for AdwActionRow buttons.
    enabled = (not explicit_disabled
               and ("enabled" in states or "sensitive" in states
                    or focusable or not states))
    # Selected page tab / sidebar row reads as focus in the line
    # format: it is the current tab/panel, which is exactly what
    # distinguishes one タブを閉じる / sidebar entry from its
    # identical siblings (round 6).
    focused = ("focused" in states
               or "active" in states and kind == "win"
               or "selected" in states
               and kind in ("btn", "lnk", "chk"))
    # A role="text" area (GtkTextView) is editable only when the
    # editable state says so; entry/password/spin roles are inputs by
    # construction even when the adapter did not report the state.
    editable = ("editable" in states or "multi line" in states
                or role in ("entry", "password text", "spin button",
                        "document text", "terminal"))
    readonly = ("read only" in states or "readonly" in states
                or (kind == "txt" and role == "text" and bool(states)
                    and not editable))

    children = []
    for j, child in enumerate(raw.get("children") or ()):
        node = _convert(child, path + (j,), stats, max_nodes, budget,
                        parent_role=role,
                        parent_disabled=explicit_disabled)
        if node is not None:
            children.append(node)

    # Files rows (table cell / list item): keep only labelled
    # ones -- the label may sit on a child lbl (Nautilus grid) --
    # and cap the total so a big folder cannot flood the prompt.
    # Combo-box options are presentation, exempt (folded below).
    if role in _ITEM_ROLES and parent_role != "combo box":
        # GTK4 Zenity GtkColumnView checklist/radiolist puts an unnamed
        # check box / radio button inside an unnamed table cell; keep and
        # unwrap it so _merge_checklist_rows merges [toggle, label].
        if role == "table cell" and not name and len(children) == 1:
            _sole = children[0]
            if _sole.kind == "chk" and not _sole.label:
                return _sole
            if _sole.role == "radio button" and not _sole.label:
                _raw_ch = (raw.get("children") or ())[0] if raw.get("children") else {}
                _rst = _states(_raw_ch) if isinstance(_raw_ch, dict) else set()
                return replace(_sole, kind="chk",
                               checked=("checked" in _rst or "pressed" in _rst))
        # Subpage scroll probe 2026-12-18: the クリック支援
        # group wraps each switch row in an UNNAMED outer
        # list item; the label/switch sit two panels deep.
        # Direct-child-only labelling discarded the whole
        # subtree (副クリックの代替 raw+SHOWING, pruned), so
        # any labelled descendant counts.
        labelled = bool(name) or kind == "chk" or any(
            (d.label and d.kind in ("lbl", "chk", "btn"))
            or d.kind == "chk"
            for c in children for d in c.walk())
        if not labelled:
            for c in children:
                _discard(stats, c)
            stats.pruned_unlabelled_items += 1
            return None
        if budget["items"] >= budget["max_items"]:
            for c in children:
                _discard(stats, c)
            stats.pruned_capped_items += 1
            stats.truncated = True
            return None
        budget["items"] += 1

    if kind == "lbl" and len(full_name) > MAX_PROSE:
        for c in children:
            _discard(stats, c)
        stats.pruned_prose += 1
        return None

    # Splice information-free grp wrappers into this node, however
    # deep: their children become siblings here, which is also what
    # makes label-for adjacency visible to _prune_siblings below.
    spliced = []
    for c in children:
        if _spliceable_grp(c, name):
            spliced.extend(c.children)
            stats.kept_nodes -= 1  # the grp node itself
            stats.collapsed_wrappers += 1
        else:
            spliced.append(c)
    children = spliced

    # Value/options first: folding decisions below need to know what
    # is merely the current value echoing as a label.
    value = raw.get("value")
    options = []
    for o in raw.get("options") or ():
        o = str(o)[:MAX_LABEL]
        if o and o not in options:
            options.append(o)
    options = tuple(options)
    scroll = scroll_max = 0
    val_min = val_max = val_cur = None
    if kind == "sel":
        # AdwComboRow shape: name is the field label and the
        # current selection is a descendant list-item ("5 分").
        # Providers (dump/live) already extract it; deriving it
        # here too keeps raw trees from older/other providers
        # from clearing the field label as a selection echo.
        # An explicit provider value that differs from the name
        # still wins.
        item_value, item_options = combo_value_and_options(
            raw.get("children"))
        if item_value is not None and (
                value is None or str(value) == full_name):
            value = item_value
        if raw.get("labelled_by") and not item_options \
                and value is not None and str(value) == full_name:
            # LABELLED_BY relation: name is the field label
            # (Firefox <select>), not the current selection.
            # Selection is unknown until the popup opens.
            value = None
        for o in item_options:
            o = o[:MAX_LABEL]
            if o and o not in options:
                options = options + (o,)
        if value is not None and str(value) == full_name:
            name = ""  # selection echo, not the field name
        if value is not None and options and str(value) not in options:
            options = options + (str(value),)
        value = str(value) if value is not None else (
            options[0] if options else None)
        if len(options) == 1 and options[0] == value:
            options = ()  # no choice exists; value already says it
    elif kind == "txt":
        # Editor buffer / entry content is data the model must see
        # (append/replace tasks verify against it), so it gets a
        # larger cap than prose labels; overflow is marked, and
        # serialize quotes it so newlines cannot break line format.
        if secret or value is None:
            value = ""
        else:
            value = str(value)
            if len(value) > MAX_TXT_VALUE:
                value = value[:MAX_TXT_VALUE - 1] + "…"
    elif kind == "scr":
        scroll, scroll_max = _scroll_range(raw)
        if role == "slider" and raw.get("max_value") is not None:
            try:
                lo = float(raw.get("min_value") or 0.0)
                hi = float(raw["max_value"])
                if hi > lo:
                    val_min, val_max = lo, hi
                    if raw.get("value") is not None:
                        val_cur = float(raw["value"])
                    else:
                        val_cur = lo
            except (TypeError, ValueError):
                val_min = val_max = val_cur = None
        value = None
        if scroll_max <= 0 and (val_min is None or val_max is None):
            for c in children:
                _discard(stats, c)
            stats.pruned_dead_scr += 1
            return None
    else:
        value = None

    if kind == "sel":
        children = _fold_sel_children(children, stats)
    # Fold label children: GNOME puts a lbl inside most buttons; the
    # parent name already carries it, or the label IS the name --
    # unless it only echoes the current value/options (sel/txt).
    folded = []
    for c in children:
        if c.kind == "lbl" and kind in ("btn", "chk", "lnk", "sel", "txt"):
            if not name and c.label and c.label != value \
                    and c.label not in options:
                name = c.label
            _discard(stats, c)
            continue
        if c.kind == "lbl" and c.label and c.label == name:
            _discard(stats, c)
            continue
        if kind == "txt" and c.kind == "btn" and not c.label \
                and not c.destructive and c.enabled:
            _discard(stats, c)  # clear/search icon; set verb covers it
            continue
        if kind == "btn" and c.kind == "txt" and c.readonly \
                and not c.label and not c.children:
            # Decorative readonly preview inside a button (e.g.
            # Text Editor theme swatch "XXXX..." cards).
            _discard(stats, c)
            continue
        folded.append(c)
    n_actions = None
    if raw.get("n_actions") is not None:
        try:
            n_actions = int(raw["n_actions"])
        except (TypeError, ValueError):
            n_actions = None
    elif raw.get("actions") is not None:
        n_actions = len(raw.get("actions") or ())
    # Bind before sibling pruning: subtitle lbl adjacent to
    # the toggle would otherwise be adopted as its label,
    # ahead of the row title.
    bound = _bind_switch_row(
        kind, name, folded, stats, enabled=enabled,
        focused=focused, focusable=focusable,
        n_actions=n_actions,
        accessible_id=str(raw.get("accessible_id") or ""))
    if bound is not None:
        return bound
    bound_entry = _bind_entry_row(
        kind, role, name, folded, stats, enabled=enabled,
        focused=focused, focusable=focusable,
        accessible_id=str(raw.get("accessible_id") or ""))
    if bound_entry is not None:
        return bound_entry
    children = _prune_siblings(folded, stats)

    # Drop only static text: an empty, unnamed, non-editable txt is
    # prose the lbl path already covers.  An editable area must
    # survive even when empty and unnamed -- that is exactly a fresh
    # Text Editor buffer (role "text", no name, no value), and an
    # empty entry must survive so sibling label-for adoption in the
    # parent can still name it.
    if role == "terminal" and not name:
        name = "terminal"
    if kind == "txt" and not name and not raw.get("value") \
            and not editable \
            and not any(_is_actionable(c) for c in children):
        for c in children:
            _discard(stats, c)
        stats.collapsed_wrappers += 1
        return None
    if role in ("table row", "list item") and len(children) >= 2:
        _row = _merge_checklist_rows(Node(
            id="g-row", kind="grp", label="", children=tuple(children)))
        if _row.kind == "chk":
            return _row
    if kind == "grp" and not name and enabled and not focused \
            and not readonly and not focusable:
        if not children:
            stats.collapsed_wrappers += 1
            return None
        if len(children) == 1:
            stats.collapsed_wrappers += 1
            return children[0]
        # Multi-child unnamed grp: kept as a node for now; the parent
        # splices it (see above).  Only a window-level return path
        # could leave one behind, and windows are win-kind.
    if kind == "lbl" and not name:
        for c in children:
            _discard(stats, c)
        return None

    stats.kept_nodes += 1
    return Node(
        id=_PREFIX[kind] + "-" + "-".join(str(p) for p in path),
        kind=kind, label=name, value=value, options=options,
        # Toggle buttons report PRESSED, not CHECKED (src11
        # probe: デフォルト toggle states include PRESSED=20
        # while ダーク does not; snapshot showed both off).
        checked=(("checked" in states or "pressed" in states)
                 if kind == "chk" else None),
        enabled=enabled,
        focused=focused,
        scroll=scroll, scroll_max=scroll_max,
        secret=secret,
        # Full name, not the truncated label: a 削除 at the tail of a
        # long prose label must still flag.  `name` covers a label
        # adopted from a child lbl when the node itself was unnamed.
        destructive=bool(kind in ("btn", "lnk")
                         and _is_destructive_label(f"{full_name} {name}")),
        readonly=readonly,
        children=tuple(children),
        n_actions=n_actions,
        focusable=focusable,
        role=role,
        accessible_id=str(raw.get("accessible_id") or ""),
        val_min=val_min,
        val_max=val_max,
        val_cur=val_cur,
        has_popup=bool(states & {"has popup", "has-popup"}),
        description=" ".join(str(raw.get("description") or "").split()),
    )


_ACTIONABLE = ("btn", "lnk", "txt", "sel", "chk", "scr")


def _is_actionable(node) -> bool:
    # pressable, not has_actions: a focusable n_actions=0 row
    # (AdwActionRow) is actionable via grab_focus + Enter; only
    # the non-focusable wrapper is dead.
    return node.kind in _ACTIONABLE and (
        node.kind not in ("btn", "lnk", "chk") or node.pressable)

def _drop_dead_grps(node, stats=None):
    """Drop grp subtrees with no actionable descendant (shell chrome).

    Switch-row retention: a labelled chk descendant is kept
    even when it is not pressable (n_actions=0, not
    focusable) -- dropping it erased exactly the toggle
    the task named (set U high-contrast/ambient funnel:
    raw + SHOWING, pruned out).  The retained chk stays
    out of the grammar (pressable gate) but rules/native
    routing and the funnel can see it.
    """
    children = tuple(c for c in (_drop_dead_grps(c, stats)
                                 for c in node.children)
                     if c is not None)
    node = replace(node, children=children)
    if node.kind == "grp" and not any(
            _is_actionable(n)
            or (n.kind == "chk" and n.label)
            for n in node.walk()):
        if stats is not None:
            stats.collapsed_wrappers += 1
        return None
    return node
