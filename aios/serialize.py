"""Line-format serialization of a Snapshot, plus a JSON baseline.

    @rev 3
    win w1 "Settings" focus
      btn b1 "Save"
      btn b2 "Delete" disabled !
      txt t1 "Name" ="zitta"
      txt t2 "Password" ="***"
      sel s1 "Theme" ="dark" ["light","dark"]
      chk c1 "Wi-Fi" on
      scr v1 "List" 0/100

v2: sel options are a JSON-quoted list (spaces/symbols safe), secret
values are masked, destructive nodes carry ``!``, empty single-child
grp wrappers are collapsed, and unfocused windows can be folded.

Hierarchy anchor (2026-12-17, oracle-ceiling design): an actionable
line may end with ``@pane>group`` -- the nearest labelled win/grp
ancestors (at most 2, each truncated to 12 chars, whitespace folded
to ``_``).  It is omitted when the only labelled ancestor is the focused
window and the label is unique in the snapshot (the header
already says it; the common case stays at the old cost), and
the window title is not repeated when a labelled group already
identifies the pane; it is always present for unlabelled actionable nodes and
for duplicate labels, which is exactly where a bare line was
indistinguishable (duplicate 京都 candidates, unlabelled switch
rows, a 設定 button belonging to an unknown pane).  Anchor labels
already appear as win/grp lines in the same snapshot, so no new
information (and no secret value) is exposed.

Diff-first (same design): ``to_diff_lines`` puts a ``!changed:``
header first, added (``+``) lines before changed (``~``) lines, the
removed ids compactly on one ``-`` line, and a ``!focus:`` line
always.  ``to_diff_first_lines`` is the stateless presentation:
that diff header, then ``!full:`` and the whole tree, so the
decision-relevant lines sit where a 3B actually attends (the top)
without losing the full context.  Same nodes, same ids, same
grammar -- presentation only.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Callable, Optional

from .model import Node, Snapshot

ACTIONABLE_KINDS = ("btn", "lnk", "txt", "sel", "chk", "scr")
ANCHOR_MAX_LEVELS = 2
ANCHOR_MAX_CHARS = 12
_GENERIC_DISPLAY_AIDS = frozenset({
    "suffixes", "prefixes", "enable_switch", "switch", "toggle",
    "row", "button", "check", "label", "listbox", "main_listbox",
    "header", "box", "content", "split_view", "banner", "description",
})


def _fmt_num(v: float) -> str:
    return f"{v:g}"


def _useful_aid(aid: str) -> str:
    """Return a compact, non-generic AccessibleId for model disambiguation."""
    if not aid:
        return ""
    if aid.startswith("___object_") or aid.startswith("Adw") \
            or aid.startswith("Gtk") or aid.startswith("Cc"):
        return ""
    if aid.casefold() in _GENERIC_DISPLAY_AIDS:
        return ""
    clean = re.sub(r"\s+", "_", aid.strip())
    return clean[:32]


def _quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _anchor_label(label: str) -> str:
    text = re.sub(r"\s+", "_", label.strip())
    text = re.sub(r"[@>\"']", "", text)
    return text[:ANCHOR_MAX_CHARS]


def _label_counts(snapshot: Snapshot) -> Counter:
    return Counter(n.label for n in snapshot.walk() if n.label)


def _anchor(node: Node, ancestors: tuple[Node, ...],
            counts: Counter, n_windows: int = 1) -> str:
    """`` @pane>group`` suffix for an actionable line, or ``""``."""
    if node.kind not in ACTIONABLE_KINDS or not ancestors:
        return ""
    labelled = [a for a in ancestors
                if a.kind in ("win", "grp") and a.label.strip()]
    if not labelled:
        return ""
    unique = bool(node.label) and counts.get(node.label, 0) <= 1
    grps = [a for a in labelled if a.kind == "grp"]
    win = next((a for a in labelled if a.kind == "win"), None)
    if grps:
        # The grp chain is the context; the focused window title
        # is already the header line, so repeating it on every
        # nested line is pure cost (measured +18% on the AT-SPI
        # fixture).  Keep the window only when a duplicate label
        # spans multiple windows and the grp alone cannot split it.
        if not unique and n_windows > 1 and win is not None:
            chosen = [win, grps[-1]]
        else:
            chosen = grps[-ANCHOR_MAX_LEVELS:]
    else:
        # No labelled group: the window is the only context.
        # Omit it when it is the focused window and the label is
        # unique -- the header already says it (common case).
        if win is not None and win.focused and unique:
            return ""
        chosen = labelled[-ANCHOR_MAX_LEVELS:]
    parts = [_anchor_label(a.label) for a in chosen]
    parts = [p for p in parts if p]
    return " @" + ">".join(parts) if parts else ""


def _node_line(node: Node, depth: int, anchor: str = "",
               show_aid: bool = False) -> str:
    parts = ["  " * depth + node.kind, node.id, _quote(node.label)]
    if node.kind in ("txt", "sel"):
        parts.append("=" + _quote("***" if node.secret else (node.value or "")))
    if node.kind == "sel" and node.options:
        parts.append("[" + ",".join(_quote(o) for o in node.options) + "]")
    if node.kind == "chk":
        parts.append("on" if node.checked else "off")
    if node.kind == "scr":
        if node.val_min is not None and node.val_max is not None:
            cur = node.val_min if node.val_cur is None else node.val_cur
            parts.append(
                f"={_fmt_num(cur)} "
                f"[{_fmt_num(node.val_min)}..{_fmt_num(node.val_max)}]"
            )
        else:
            parts.append(f"{node.scroll}/{node.scroll_max}")
    if node.focused:
        parts.append("focus")
    if node.readonly:
        parts.append("readonly")
    if node.kind in ("btn", "lnk", "chk") and not node.pressable:
        parts.append("noact")
    if not node.enabled:
        parts.append("disabled")
    if node.destructive:
        parts.append("!")
    if show_aid and node.kind in ACTIONABLE_KINDS:
        aid = _useful_aid(node.accessible_id)
        if aid:
            parts.append(f"#{aid}")
    return " ".join(parts) + anchor


def _is_collapsible_grp(node: Node) -> bool:
    return (node.kind == "grp" and not node.label and node.enabled
            and len(node.children) == 1)


def _collect_where_parts(snapshot: Snapshot) -> tuple[str, list[str], str, str]:
    """Extract deterministic, app-agnostic orientation cues from ``snapshot``.

    Returns ``(location_path, tab_items, active_tab, scroll_str)``:
      - ``location_path``: e.g. ``Settings > Mouse & Touchpad > Mouse`` or
        ``System Monitor > [dialog: Preferences] > File Systems``
      - ``tab_items``: page-tab labels with ``*`` prefix on the active tab
      - ``active_tab``: active tab label if any
      - ``scroll_str``: e.g. ``0/562`` when a scrollable container exists
    """
    if not snapshot.windows:
        app_s = ", ".join(snapshot.apps) if snapshot.apps else "none"
        return (f"{app_s} ({snapshot.readiness})", [], "", "")

    win = next((w for w in snapshot.windows if w.focused), snapshot.windows[0])
    win_lbl = (win.label or "").strip()
    if not win_lbl and snapshot.apps:
        win_lbl = snapshot.apps[0]
    if not win_lbl:
        win_lbl = "Window"

    # Collect page-tab buttons anywhere in the active window (bottom/top tabs).
    tab_nodes = [n for n in win.walk()
                 if n.kind == "btn" and n.role == "page tab" and n.label]
    tab_items: list[str] = []
    active_tab = ""
    seen_tabs: set[str] = set()
    for tn in tab_nodes:
        if tn.label in seen_tabs:
            continue
        seen_tabs.add(tn.label)
        if tn.focused:
            active_tab = tn.label
            tab_items.append(f"*{tn.label}")
        else:
            tab_items.append(tn.label)

    # Detect active sidebar category (grp with >=4 btn children, one focused)
    # and active top-level content group(s).
    sidebar_cat = ""
    content_panes: list[str] = []
    sidebar_grps: set[int] = set()
    for n in win.walk():
        if n.kind == "grp":
            direct_btns = [c for c in n.children if c.kind == "btn" and c.label]
            if len(direct_btns) >= 5:
                foc = next((b for b in direct_btns if b.focused), None)
                if foc is not None:
                    sidebar_cat = foc.label
                    sidebar_grps.add(id(n))
                    break

    # Walk top-level labelled grp children (skipping sidebar grp) to identify
    # current panel / subpage / view (e.g. Calendar > "Week", Settings > "Power"
    # > "General", Preferences > "Resources").
    def _first_content_grps(node: Node, depth: int = 0) -> None:
        if depth > 3 or len(content_panes) >= 2:
            return
        for c in node.children:
            if c.kind != "grp" or id(c) in sidebar_grps:
                continue
            lbl = (c.label or "").strip()
            if lbl and lbl != win_lbl and lbl != sidebar_cat \
                    and lbl not in content_panes:
                # Skip pure container labels that merely wrap the sidebar
                if not any(id(d) in sidebar_grps for d in c.walk()):
                    content_panes.append(lbl)
                    _first_content_grps(c, depth + 1)
                    if len(content_panes) >= 2:
                        return
            elif not lbl or lbl == win_lbl or lbl == sidebar_cat:
                _first_content_grps(c, depth + 1)

    _first_content_grps(win)

    # Detect scroll position on the main content scrollbar (not float sliders!).
    scroll_str = ""
    for n in win.walk():
        if n.kind == "scr" and n.val_min is None and n.scroll_max > 0:
            # Prefer a content scrollbar over a sidebar scrollbar when multiple exist
            scroll_str = f"{n.scroll}/{n.scroll_max}"

    parts: list[str] = [win_lbl]
    if snapshot.scope == "dialog":
        if win_lbl.casefold() not in ("preferences", "settings", "設定", "環境設定"):
            parts.append("[dialog]")
        else:
            parts[-1] = f"[dialog: {win_lbl}]"
    if sidebar_cat and sidebar_cat not in parts:
        parts.append(sidebar_cat)
    for cp in content_panes:
        if cp not in parts:
            parts.append(cp)
    if active_tab and active_tab not in parts:
        parts.append(active_tab)

    return (" > ".join(parts), tab_items, active_tab, scroll_str)


def format_where_line(
    snapshot: Snapshot,
    *,
    trail: Optional[tuple[str, ...]] = None,
    flipped: Optional[str] = None,
    in_menu: bool = False,
) -> str:
    """Build a compact ``!where: ...`` orientation line for unknown-app grounding."""
    loc, tabs, _active_tab, scroll_str = _collect_where_parts(snapshot)
    if in_menu and "[menu]" not in loc:
        loc = f"{loc} > [menu]"
    segs = [f"!where: {loc}"]
    if len(tabs) >= 2:
        segs.append("tabs: [" + ", ".join(tabs[:6]) + "]")
    if scroll_str:
        segs.append(f"scroll: {scroll_str}")
    if flipped:
        segs.append(f"flipped: {flipped}")
    if trail and len(trail) >= 2:
        segs.append("trail: " + " -> ".join(trail[-4:]))
    return " | ".join(segs)


def to_lines(snapshot: Snapshot, collapse_unfocused: bool = False,
             anchors: bool = True, show_aid: bool = False,
             where_line: str = "") -> str:
    lines = [f"@rev {snapshot.rev}"]
    if where_line:
        lines.append(where_line)
    if snapshot.scope != "all":
        lines.append(f"!scope: {snapshot.scope}")
    if snapshot.readiness != "ready":
        lines.append(f"!readiness: {snapshot.readiness}")
        # Empty/not-ready only: which application this empty
        # snapshot belongs to (set BF).  Ready snapshots pay
        # no token cost -- window titles already identify it.
        if snapshot.apps:
            lines.append("!apps: " + ", ".join(snapshot.apps))
    counts = _label_counts(snapshot) if anchors else Counter()
    # Only collapse unfocused background windows when at least one window in
    # the snapshot actually holds focus.  On Wayland (Mutter focus-stealing
    # prevention), a freshly launched target app is often the sole window in
    # the snapshot with focused=False; collapsing it blinded the model completely.
    has_focused_win = any(w.focused for w in snapshot.windows)

    def emit(node: Node, depth: int,
             ancestors: tuple[Node, ...]) -> None:
        if _is_collapsible_grp(node):
            emit(node.children[0], depth, ancestors + (node,))
            return
        if collapse_unfocused and has_focused_win and node.kind == "win" and not node.focused:
            lines.append(_node_line(node, depth) + " (collapsed)")
            return
        anchor = (_anchor(node, ancestors, counts,
                              len(snapshot.windows))
                      if anchors else "")
        lines.append(_node_line(node, depth, anchor, show_aid=show_aid))
        for child in node.children:
            emit(child, depth + 1, ancestors + (node,))

    for win in snapshot.windows:
        emit(win, 0, ())
    return "\n".join(lines)


def to_json(snapshot: Snapshot) -> str:
    return json.dumps(snapshot.to_dict(), ensure_ascii=False)


_TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def estimate_tokens(text: str) -> int:
    """Rough tokenizer stand-in; use the target model's tokenizer for
    absolute budgets (the eval records real Qwen token counts)."""
    return len(_TOKEN_RE.findall(text))


def token_ratio(snapshot: Snapshot) -> float:
    return estimate_tokens(to_lines(snapshot)) / estimate_tokens(to_json(snapshot))


def _flat(snapshot: Snapshot, anchors: bool = True,
          show_aid: bool = False) -> dict[str, str]:
    """id -> rendered line (depth 0, with anchor), for diffing."""
    out: dict[str, str] = {}
    counts = _label_counts(snapshot) if anchors else Counter()

    def emit(node: Node, ancestors: tuple[Node, ...]) -> None:
        if not _is_collapsible_grp(node):
            anchor = (_anchor(node, ancestors, counts,
                              len(snapshot.windows))
                      if anchors else "")
            out[node.id] = _node_line(node, 0, anchor, show_aid=show_aid)
        for child in node.children:
            emit(child, ancestors + (node,))

    for win in snapshot.windows:
        emit(win, ())
    return out


def _focus_line(snapshot: Snapshot, flat: dict[str, str]) -> str:
    focused = [n for n in snapshot.walk() if n.focused]
    # Prefer a focused actionable node over its focused window.
    pick = next((n for n in focused
                 if n.kind in ACTIONABLE_KINDS), None)
    if pick is None and focused:
        pick = focused[0]
    if pick is None or pick.id not in flat:
        return "!focus: none"
    return "!focus: " + flat[pick.id]


def to_diff_lines(prev: Snapshot, curr: Snapshot,
                  anchors: bool = True, show_aid: bool = False,
                  where_line: str = "") -> str:
    """Diff-first snapshot: what changed since ``prev``, first.

    Prefill cost is the dominant per-step cost on CPU, so after the
    first full snapshot the agent prompt carries a diff instead of
    the whole tree; and a 3B re-scanning the whole tree to find what
    changed (menu opened, candidates appeared) is where search-and-
    select shapes die, so the changed lines lead, added before
    changed, each with its hierarchy anchor.  Format::

        @rev 4 (diff from @3; unchanged nodes omitted)
        !changed:
        + btn b9 "京都" @検索候補
        ~ chk c1 "Wi-Fi" on @ネットワーク
        - b-old b-older
        !focus: txt t2 "検索" ="京都" @検索候補

    ``+`` added, ``~`` changed, ``-`` removed ids (one line).
    Callers should fall back to a full snapshot periodically / on
    error to resync the model (see ``to_diff_first_lines``).
    """
    old, new = _flat(prev, anchors, show_aid=show_aid), _flat(curr, anchors, show_aid=show_aid)
    lines = [f"@rev {curr.rev} (diff from @{prev.rev}; "
             "unchanged nodes omitted)"]
    if where_line:
        lines.append(where_line)
    if curr.scope != "all":
        lines.append(f"!scope: {curr.scope}")
    if curr.readiness != "ready":
        lines.append(f"!readiness: {curr.readiness}")
        if curr.apps:
            lines.append("!apps: " + ", ".join(curr.apps))
    lines.append("!changed:")
    added = [f"+ {line}" for node_id, line in new.items()
             if node_id not in old]
    changed = [f"~ {line}" for node_id, line in new.items()
               if node_id in old and old[node_id] != line]
    removed = [node_id for node_id in old if node_id not in new]
    lines += added + changed
    if removed:
        lines.append("- " + " ".join(removed))
    if not (added or changed or removed):
        lines.append("(no changes)")
    lines.append(_focus_line(curr, new))
    return "\n".join(lines)


def to_diff_first_lines(prev: Snapshot | None, curr: Snapshot,
                        collapse_unfocused: bool = False,
                        anchors: bool = True,
                        show_aid: bool = False,
                        where_line: str = "") -> str:
    """Stateless presentation: diff header, then the full tree.

    With no ``prev`` (first step) this is just ``to_lines``.  The
    full tree's own ``@rev`` line is dropped -- the diff header
    already carries the rev -- and replaced by ``!full:``.
    """
    full = to_lines(curr, collapse_unfocused=collapse_unfocused,
                    anchors=anchors, show_aid=show_aid,
                    where_line="")
    if prev is None:
        return to_lines(curr, collapse_unfocused=collapse_unfocused,
                        anchors=anchors, show_aid=show_aid,
                        where_line=where_line)
    body = full.split("\n", 1)[1] if "\n" in full else ""
    diff = to_diff_lines(prev, curr, anchors=anchors, show_aid=show_aid,
                         where_line=where_line)
    return diff + "\n!full:\n" + body if body else diff
