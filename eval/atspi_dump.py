#!/usr/bin/env python3
"""Dump the live AT-SPI tree (Fedora/GNOME) as raw JSON + line format.

Run inside the graphical session, or over SSH attached to it:

    DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus \
        python3 eval/atspi_dump.py --out /tmp/atspi

Writes <out>.raw.json and <out>.lines.txt and prints stats: raw vs kept
nodes, pruning, roles seen, estimated line-format tokens.  That ratio is
the first real-desktop number we need: mock trees are ~30-60 nodes, real
GNOME trees are not.

UNVERIFIED on real hardware until the dynabook is reachable; the mapper
(aios/atspi.py) is unit-tested, this GI adapter is defensive best-effort
(every accessor wrapped, failures become empty fields, never a crash).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.atspi import (combo_value_and_options, convert,  # noqa: E402
                        window_matches)
from aios.serialize import estimate_tokens, to_lines  # noqa: E402


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


# Cap on text content read per node; aios.atspi caps again for the
# prompt (MAX_TXT_VALUE) and marks truncation.
MAX_TEXT_READ = 1000


def read_text_value(obj, role):
    """Text content of an entry/text node, or None.

    Round 2: the editor buffer did not show in dumps.  The old
    path required get_character_count() > 0 before even trying
    get_text(), so a toolkit that reports the count through a
    different interface (or 0 for a not-yet-realised buffer)
    silently produced value=None.

    Round 3 (dynabook probe 2026-12-16): obj.get_text(0, end)
    always raised TypeError -- in the GI bindings
    Accessible.get_text() is the deprecated Text-interface
    getter (0 args, returns the Accessible), shadowing
    Atspi.Text.get_text.  The working call is the unbound
    interface method Atspi.Text.get_text(obj, 0, end)
    (verified: editor buffer 'hello aios', count 10).  That is
    why every txt value read "" in rounds 1-3.  Password text
    is never read.
    """
    if role == "password text":
        return None
    count = _safe(obj.get_character_count, 0) or 0
    end = min(count, MAX_TEXT_READ) if count else MAX_TEXT_READ
    text = None
    try:
        from gi.repository import Atspi
        text = _safe(lambda: Atspi.Text.get_text(obj, 0, end))
    except Exception:
        text = None
    if text is None:
        text = _safe(lambda: obj.get_text(0, end))
    if text is None:
        iface = _safe(obj.get_text_iface) \
            if hasattr(obj, "get_text_iface") else None
        if iface is not None and iface is not obj:
            text = _safe(lambda: iface.get_text(0, end))
    if text is None:
        return None
    return str(text)[:MAX_TEXT_READ]


def read_accessible(obj, depth=0, max_depth=40):
    """GI Atspi.Accessible -> plain dict for aios.atspi.convert."""
    states = []
    state_set = _safe(obj.get_state_set)
    if state_set is not None:
        from gi.repository import Atspi
        # EDITABLE / MULTI_LINE are load-bearing: without them an
        # empty unnamed Text Editor buffer (role "text") looks like
        # static prose and pruning drops the very node to type into.
        # FOCUSABLE: AdwActionRow rows / combo rows with
        # n_actions=0 press via grab_focus + Enter; without it
        # they read as dead wrappers and leave the grammar.
        for name in ("SHOWING", "VISIBLE", "ENABLED", "SENSITIVE",
                     "FOCUSED", "ACTIVE", "CHECKED", "READ_ONLY",
                     "EDITABLE", "MULTI_LINE", "SINGLE_LINE",
                     "SELECTED", "EXPANDED", "PRESSED", "CHECKABLE",
                     "FOCUSABLE"):
            if _safe(lambda n=name: state_set.contains(
                    getattr(Atspi.StateType, n)), False):
                states.append(name.lower().replace("_", " "))
    role = _safe(obj.get_role_name, "") or ""
    value = None
    if role in ("entry", "text", "password text",
                "document text", "terminal"):
        value = read_text_value(obj, role)
    elif role in ("combo box", "spin button", "scroll bar", "slider"):
        value = _safe(obj.get_current_value)
        if role == "combo box":
            # Provisional GtkComboBox fallback: name == current
            # selection, and aios.atspi treats label==value as an
            # echo recovering the field name from the adjacent
            # label sibling.  AdwComboRow instead carries the
            # field label as name and the selection on a
            # descendant list-item; that value (below) wins.
            value = _safe(obj.get_name) or value
    # Scroll range, so aios.atspi can keep scr nodes that can
    # actually scroll (scroll_max > 0) and prune dead 0/0 ones.
    min_value = max_value = None
    if role in ("scroll bar", "slider"):
        min_value = _safe(obj.get_minimum_value)
        max_value = _safe(obj.get_maximum_value)
    children = []
    if depth < max_depth:
        for i in range(_safe(obj.get_child_count, 0) or 0):
            child = _safe(lambda i=i: obj.get_child_at_index(i))
            if child is not None:
                children.append(read_accessible(child, depth + 1, max_depth))
    options = []
    if role == "combo box":
        item_value, options = combo_value_and_options(children)
        if item_value is not None:
            value = item_value
    # Action metadata: candidate matching must prefer n_actions>0
    # (wrapper button 0 vs main-menu toggle 1, round-3 probe).
    # aios.atspi.convert ignores these keys; aios.live uses them.
    n_actions = _safe(obj.get_n_actions, 0) or 0
    actions = []
    for i in range(n_actions):
        name = _safe(lambda i=i: obj.get_action_name(i))
        if name:
            actions.append(str(name))
    labelled_by = False
    try:
        from gi.repository import Atspi as _A
        labelled_by = any(
            r.get_relation_type() == _A.RelationType.LABELLED_BY
            for r in (_safe(obj.get_relation_set) or ()))
    except Exception:
        labelled_by = False
    return {"role": role, "name": _safe(obj.get_name, "") or "",
            "accessible_id": (_safe(obj.get_accessible_id, "") or "")
                if hasattr(obj, "get_accessible_id") else "",
            "labelled_by": labelled_by,
            "states": states, "value": value,
            "min_value": min_value, "max_value": max_value,
            "options": options if role == "combo box" else [],
            "children": children,
            "n_actions": n_actions, "actions": actions}


def try_focus(desktop, app=None, window_title=None) -> str:
    """Best-effort AT-SPI focus activation of the target window.

    A launched app may not take focus (Settings behind a terminal);
    grab_focus on its frame usually raises it.  Returns a short
    status string; never raises.  Window selection in convert()
    does not depend on this succeeding.
    """
    for i in range(_safe(desktop.get_child_count, 0) or 0):
        app_obj = _safe(lambda i=i: desktop.get_child_at_index(i))
        if app_obj is None:
            continue
        app_name = _safe(app_obj.get_name, "") or ""
        for j in range(_safe(app_obj.get_child_count, 0) or 0):
            win = _safe(lambda j=j: app_obj.get_child_at_index(j))
            if win is None:
                continue
            title = _safe(win.get_name, "") or ""
            if not window_matches(app_name, title, app, window_title):
                continue
            ok = _safe(win.grab_focus, False)
            return f"grab_focus({title!r})={bool(ok)}"
    return "grab_focus: no matching window"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/atspi")
    ap.add_argument("--max-nodes", type=int, default=400)
    ap.add_argument("--app", default=None,
                    help="comma-separated app-name patterns; keep only "
                         "matching windows instead of focus_only")
    ap.add_argument("--window-title", default=None,
                    help="comma-separated window-title patterns")
    ap.add_argument("--focus", action="store_true",
                    help="attempt AT-SPI grab_focus on the matched "
                         "window before dumping (default when a "
                         "matcher is given)")
    ap.add_argument("--no-focus", action="store_true")
    args = ap.parse_args()
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
    except Exception as exc:  # noqa: BLE001
        print(f"AT-SPI GI bindings unavailable: {exc}\n"
              "Fedora: sudo dnf install python3-gobject at-spi2-core",
              file=sys.stderr)
        return 2
    desktop = Atspi.get_desktop(0)
    if (args.app or args.window_title) and not args.no_focus:
        print(try_focus(desktop, args.app, args.window_title))
        import time
        time.sleep(0.3)  # let focus/active states settle
    apps = []
    for i in range(_safe(desktop.get_child_count, 0) or 0):
        app = _safe(lambda i=i: desktop.get_child_at_index(i))
        if app is not None:
            apps.append(read_accessible(app))
    if not apps:
        print("no applications on the a11y bus. Check: graphical session "
              "running, toolkit-accessibility enabled "
              "(gsettings set org.gnome.desktop.interface "
              "toolkit-accessibility true), and DBUS_SESSION_BUS_ADDRESS "
              "points at the desktop session, not the SSH session.",
              file=sys.stderr)
        return 1
    snapshot, stats = convert(apps, max_nodes=args.max_nodes,
                              app=args.app,
                              window_title=args.window_title)
    lines = to_lines(snapshot)
    with open(args.out + ".raw.json", "w", encoding="utf-8") as f:
        json.dump(apps, f, ensure_ascii=False)
    with open(args.out + ".lines.txt", "w", encoding="utf-8") as f:
        f.write(lines + "\n")
    print(f"apps={len(apps)} windows={len(snapshot.windows)} "
          f"raw={stats.raw_nodes} kept={stats.kept_nodes} "
          f"pruned_invisible={stats.pruned_invisible} "
          f"pruned_prose={stats.pruned_prose} "
          f"pruned_dead_scr={stats.pruned_dead_scr} "
          f"pruned_items={stats.pruned_unlabelled_items}"
          f"+{stats.pruned_capped_items}capped "
          f"truncated_labels={stats.truncated_labels} "
          f"collapsed={stats.collapsed_wrappers} "
          f"truncated={stats.truncated} "
          f"window_selected_by={stats.window_selected_by} "
          f"window_matched={stats.window_matched}")
    print(f"line-format ~{estimate_tokens(lines)} tokens (estimate)")
    print("roles:", json.dumps(stats.roles_seen, ensure_ascii=False))
    print(lines[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
