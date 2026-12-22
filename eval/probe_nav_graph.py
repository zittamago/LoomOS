#!/usr/bin/env python3
"""L0 setup exploration: materialize panels, record nav graph.

OS-exposure arrival without forking (OS-EXPOSURE-ARRIVAL
L0): setup exploration deep-links every Settings panel
once (single instance, panels stay materialized in the
GtkStack -- probe_os_exposure measured +146MB RSS for
all 23, a setup-time-only cost), then per route presses
the subpage entry and flip-diffs chk rows against
explicit candidate schemas (probe_dconf_diff.explore:
chk only, destructive labels never pressed, backend
values restored unconditionally, multi-key diffs are
incidents recording nothing).  Each single-bool-key diff
becomes a pack nav_graph entry: panel id / subpage entry
label+aid / row label+aid / dconf-diff-confirmed
schema+key.  Runtime follows the graph deterministically
(rules._nav_graph_rule); the model still sees only the
~150-token diff.

Routes are explicit JSON (the probe never guesses which
backend a row belongs to):
  [{"panel": "system", "subpage_label": "リモートデスクトップ",
    "schemas": ["org.gnome.desktop.remote-desktop.rdp"],
    "app": ["gnome-control-center"], "title": ["設定"],
    "window": "設定,Settings"},
   {"panel": "", "subpage_label": "", "page": "設定",
    "schemas": ["org.gnome.TextEditor"],
    "app": ["gnome-text-editor"], "title": ["テキストエディター"],
    "launch": "gnome-text-editor /tmp/note.txt",
    "gtk_action": ["app.preferences", "org.gnome.TextEditor",
                   "/org/gnome/TextEditor"],
    "window": "gnome-text-editor,テキストエディター,Text Editor"}]
``page`` is the grp/win label proving arrival before any
flip (defaults to subpage_label); flipping off-page is
refused, exactly as in probe_dconf_diff.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.actions import Action, native_gtk_action_action
from aios.commit import core_label
from aios.setup_pack import load_pack, save_pack, validate_pack
from probe_dconf_diff import _qualified_key, explore

_GENERIC_KEYS = {"enable", "enabled"}


def _key_words(schema, key_name):
    """Backend-qualify only generic keys ('rdp enable');
    a specific key ('bouncekeys enable') names itself."""
    if set(key_name.split("-")) <= _GENERIC_KEYS:
        return _qualified_key(schema, key_name)
    return key_name.replace("-", " ")


def _wait_label(live, label, timeout=30):
    deadline = time.time() + timeout
    snap = live.refresh()
    while time.time() < deadline:
        if any(core_label(n.label) == label
               for n in snap.walk()):
            return snap
        time.sleep(1.0)
        snap = live.refresh()
    return snap


def _on_page(snap, page):
    return any(n.kind in ("grp", "win")
               and core_label(n.label) == page
               for n in snap.walk())


def materialize_all_panels():
    """Deep-link every Settings panel once (read-only).

    Returns the panel id list; a bogus localized header
    line in --list output is filtered by shape (panel ids
    are lowercase kebab), the DA probe's header-line
    incident does not repeat."""
    out = subprocess.run(["gnome-control-center", "--list"],
                         capture_output=True, text=True,
                         timeout=20).stdout
    panels = []
    for line in out.splitlines():
        tok = line.strip().split()
        if tok and all(c.islower() or c.isdigit() or c == "-"
                       for c in tok[0]) and tok[0][0].isalpha():
            panels.append(tok[0])
    subprocess.run(["killall", "gnome-control-center"],
                   capture_output=True, timeout=10)
    time.sleep(1.5)
    for i, panel in enumerate(panels):
        if i == 0:
            # First launch stays foreground (single
            # instance); later deep-links exit at once.
            subprocess.Popen(["gnome-control-center", panel],
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            time.sleep(2.0)
        else:
            try:
                subprocess.run(["gnome-control-center", panel],
                               capture_output=True, timeout=20)
            except subprocess.TimeoutExpired:
                pass     # instance restarted; panel queued
            time.sleep(0.7)
    return panels


def run_route(live, route, provider=None):
    """Navigate one route and flip-diff its page.

    Returns (entries, report).  entries are nav_graph
    dicts; report carries flips/incidents/scan info and
    the arrival proof, for honest setup reporting."""
    panel = route.get("panel", "")
    subpage = route.get("subpage_label", "")
    page = route.get("page") or subpage
    if panel:
        # Fresh instance per route: a resident Settings
        # with all panels materialized ignored both argv
        # deep-link and the native panel action on the
        # dynabook (stuck on the a11y panel), while a fresh
        # launch at the panel lands deterministically --
        # the same shape runtime tasks get after cleanup.
        subprocess.run(["killall", "gnome-control-center"],
                       capture_output=True, timeout=10)
        time.sleep(1.5)
        # Popen, not run: this launch is the instance and
        # never exits.  Re-issue once if the subpage entry
        # (or page) has not appeared.
        for _attempt in range(2):
            subprocess.Popen(["gnome-control-center", panel],
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            time.sleep(2.0)
            snap = live.refresh()
            want = subpage or page
            if not want or any(
                    core_label(n.label) == want
                    for n in snap.walk()):
                break
    if route.get("launch"):
        snap = live.refresh()
        if not _on_page(snap, page):
            subprocess.Popen(route["launch"].split(),
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            time.sleep(2.0)
    if route.get("gtk_action"):
        snap = live.refresh()
        if not _on_page(snap, page):
            action_id, bus, path = route["gtk_action"]
            live.apply(native_gtk_action_action(
                snap.rev, action_id, bus, path))
            time.sleep(1.5)
    # Menu-entry arrival (apps with no app.preferences
    # action, e.g. Text Editor: メインメニュー -> 設定).
    # Press each label in turn, then optionally narrow the
    # snapshot to the dialog window so flip-diff never
    # touches main-window controls.
    for label in route.get("menu_entry") or []:
        snap = _wait_label(live, label)
        node = next(
            (n for n in snap.walk()
             if n.kind in ("btn", "lnk", "chk")
             and core_label(n.label) == label
             and n.pressable and not n.destructive), None)
        if node is None:
            return [], {"route": route, "on_page": False,
                        "error": f"menu entry {label} absent"}
        live.apply(Action(
            "chk" if node.kind == "chk" else "act",
            snap.rev, target=node.id,
            arg="on" if node.kind == "chk" else None))
        time.sleep(1.5)
    if route.get("dialog_title") and provider is not None:
        from aios.live import LiveCompositor
        live = LiveCompositor(
            provider,
            app=tuple(route.get("app") or ()) or None,
            window_title=(route["dialog_title"],))
        _wait_label(live, route["dialog_title"])
    subpage_aid = ""
    if subpage:
        snap = _wait_label(live, subpage)
        for _attempt in range(3):
            entry = next(
                (n for n in snap.walk()
                 if n.kind in ("btn", "lnk")
                 and core_label(n.label) == subpage
                 and n.pressable), None)
            if entry is None or _on_page(snap, page):
                break
            subpage_aid = getattr(entry, "accessible_id", "") or ""
            # grab_focus is refused while the screensaver
            # holds the seat (dynabook lesson); wake first.
            subprocess.run(
                ["gdbus", "call", "--session", "--dest",
                 "org.gnome.ScreenSaver", "--object-path",
                 "/org/gnome/ScreenSaver", "--method",
                 "org.gnome.ScreenSaver.SetActive", "false"],
                capture_output=True, timeout=10)
            try:
                live.apply(Action("act", snap.rev,
                                  target=entry.id))
            except Exception:
                time.sleep(1.5)
                snap = live.refresh()
                continue
            time.sleep(1.5)
            break
    snap = live.refresh()
    if page and not _on_page(snap, page):
        return [], {"route": route, "on_page": False,
                    "labels": sorted({core_label(n.label)
                                      for n in snap.walk()
                                      if core_label(n.label)})}
    found, incidents, flips, info = explore(
        live, route["schemas"], subpage or page, page=page)
    entries = []
    for (schema, key_name), slot in sorted(found.items()):
        row_label = slot["labels"][0] if slot["labels"] else ""
        if not row_label:
            continue
        row_aid = slot.get("aids", {}).get(row_label, "")
        if row_aid.casefold() in ("suffixes", "enable_switch",
                                  "switch", "toggle", "check",
                                  "checkbox", "row", "button"):
            # Template aid: names the widget shape, not
            # the row (DD rdp wrong-row flip).  Record no
            # aid; exact label identification only.
            row_aid = ""
        entries.append({
            "key_words": _key_words(schema, key_name),
            "schema": schema, "key_name": key_name,
            "row_label": row_label,
            "row_aid": row_aid,
            "panel": panel, "subpage_label": subpage,
            "subpage_aid": subpage_aid,
            "window": route.get("window", "")})
    return entries, {"route": route, "on_page": True,
                     "flips": flips, "incidents": incidents,
                     "scan": info, "found": [
                         f"{s} {k}" for s, k in sorted(found)]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True,
                    help="base pack JSON (may be minimal)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--routes", required=True,
                    help="routes JSON file (see module doc)")
    ap.add_argument("--materialize-all", action="store_true",
                    help="deep-link every Settings panel first")
    args = ap.parse_args()

    from aios.live import AtspiProvider, LiveCompositor
    routes = json.load(open(args.routes, encoding="utf-8"))
    report = {"materialized_panels": [], "routes": []}
    if args.materialize_all:
        report["materialized_panels"] = materialize_all_panels()
    entries = []
    for route in routes:
        provider = AtspiProvider()
        live = LiveCompositor(
            provider,
            app=tuple(route.get("app") or ()) or None,
            window_title=tuple(route.get("title") or ()) or None)
        try:
            got, rep = run_route(live, route, provider)
        except Exception as exc:
            # One route's failure is an incident in the
            # report, not a probe crash: other routes
            # still record, and the failure stays visible.
            got, rep = [], {"route": route, "on_page": False,
                            "error": f"{type(exc).__name__}: {exc}"}
        entries.extend(got)
        report["routes"].append(rep)
        print(json.dumps(rep, ensure_ascii=False), flush=True)
    # Incremental setup: merge into the existing out pack
    # when present, so a route subset rerun never drops
    # entries an earlier route recorded.
    pack = load_pack(args.out if os.path.exists(args.out)
                     else args.pack)
    data = pack.to_dict()
    existing = {(e["schema"], e["key_name"], e["panel"],
                 e["subpage_label"])
                for e in data.get("nav_graph", [])}
    merged = list(data.get("nav_graph", []))
    for e in entries:
        key = (e["schema"], e["key_name"], e["panel"],
               e["subpage_label"])
        if key not in existing:
            merged.append(e)
            existing.add(key)
    data["nav_graph"] = merged
    out_pack = validate_pack(data)
    save_pack(out_pack, args.out)
    report["nav_graph_entries"] = merged
    report["out"] = args.out
    print(json.dumps({"nav_graph": merged, "out": args.out,
                      "materialized": len(
                          report["materialized_panels"])},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
