#!/usr/bin/env python3
"""Probe: edge-tiling row, privacy subpages, mouse/touchpad rows.

Set Z walls: (1) mutter edge-tiling row never entered snapshot
after full reveal walk on multitasking panel; (2) privacy
disable-microphone/sound-output never reached reveal (subpage
structure unknown); (3) natural-scroll native intent ambiguous
across mouse/touchpad schemas (both rows live on mouse panel).
For each panel (deep-link launch, probe only): dump raw
chk/btn labels+states, pruned snapshot chk/btn labels, then
Tab walk recording focused labels.  Emits JSON lines.
Restores toolkit-accessibility.
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time

PANELS = ("multitasking", "privacy", "mouse")

def emit(o): print(json.dumps(o, ensure_ascii=False), flush=True)

def walk(o, d=0):
    yield o
    if d > 40: return
    try: n = o.get_child_count()
    except Exception: return
    for i in range(n):
        c = o.get_child_at_index(i)
        if c is not None: yield from walk(c, d + 1)

def app_obj():
    from gi.repository import Atspi
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is not None and (app.get_name() or "") in (
                "設定", "gnome-control-center", "Settings"):
            return app
    return None

def states_of(o):
    from gi.repository import Atspi
    out = []
    try: ss = o.get_state_set()
    except Exception: return out
    for st in ("FOCUSABLE", "FOCUSED", "SELECTABLE", "SELECTED",
               "SHOWING", "VISIBLE", "ENABLED", "CHECKED",
               "PRESSED", "ACTIVE"):
        try:
            if ss.contains(getattr(Atspi.StateType, st)):
                out.append(st)
        except Exception: pass
    return out

def label_of(o):
    name = (o.get_name() or "").strip()
    if name: return name
    for c in walk(o):
        if c is not o and (c.get_name() or "").strip():
            return c.get_name().strip()
    return ""

def inventory(app):
    rows = []
    for o in walk(app):
        role = o.get_role_name() or ""
        if role in ("check box", "toggle button", "switch",
                    "push button", "list item", "scroll bar"):
            try: na = o.get_n_actions()
            except Exception: na = -1
            rows.append({"label": label_of(o), "role": role,
                         "n_actions": na,
                         "states": states_of(o)})
    return rows

def snapshot_nodes():
    from aios.live import AtspiProvider
    from aios.atspi import convert
    raw = AtspiProvider()()
    snap, stats = convert(raw, app=("設定", "gnome-control-center"))
    nodes = [n for w in snap.windows for n in w.walk()]
    return {"kept": stats.kept_nodes, "raw": stats.raw_nodes,
            "nodes": [{"kind": n.kind, "label": n.label,
                       "checked": n.checked,
                       "focused": getattr(n, "focused", None)}
                      for n in nodes
                      if n.kind in ("chk", "btn", "scr", "grp")]}

def focused(app):
    return [label_of(o) for o in walk(app)
            if "FOCUSED" in states_of(o)]

def gs(args):
    return subprocess.run(["gsettings"] + args,
                          capture_output=True,
                          text=True).stdout.strip()

def launch(panel):
    subprocess.run(["pkill", "-f", "gnome-control-center"],
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    proc = subprocess.Popen(
        ["gnome-control-center", panel],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        time.sleep(0.5)
        if app_obj() is not None:
            break
    time.sleep(2.0)
    return proc

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.expanduser(
        "~/aios-z-src"))
    ap.add_argument("--tabs", type=int, default=40)
    args = ap.parse_args()
    for cand in (args.src, os.path.join(args.src, "aios")):
        if os.path.isfile(os.path.join(cand, "aios", "live.py")):
            sys.path.insert(0, cand)
            break
    orig = gs(["get", "org.gnome.desktop.interface",
               "toolkit-accessibility"])
    gs(["set", "org.gnome.desktop.interface",
        "toolkit-accessibility", "true"])
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        ss = Gio.DBusProxy.new_sync(
            bus, Gio.DBusProxyFlags.NONE, None,
            "org.gnome.ScreenSaver", "/org/gnome/ScreenSaver",
            "org.gnome.ScreenSaver", None)
        ss.call_sync("SetActive", GLib.Variant("(b)", (False,)),
                     Gio.DBusCallFlags.NONE, -1, None)
    except Exception as exc:
        emit({"wake_error": str(exc)})
    from aios.live import MutterRemoteDesktopKeySender
    key_sender = MutterRemoteDesktopKeySender()
    try:
        for panel in PANELS:
            proc = launch(panel)
            app = app_obj()
            emit({"panel": panel, "phase": "initial",
                  "focused": focused(app),
                  "raw_rows": inventory(app),
                  "snap": snapshot_nodes()})
            seen = []
            for i in range(1, args.tabs + 1):
                key_sender("Tab"); time.sleep(0.25)
                app = app_obj()
                f = focused(app)
                seen.append(f)
                emit({"panel": panel, "phase": "tab", "n": i,
                      "focused": f,
                      "snap_chk": [n["label"] for n in
                                   snapshot_nodes()["nodes"]
                                   if n["kind"] == "chk"]})
            emit({"panel": panel, "phase": "tab_summary",
                  "focused_sequence": seen})
            proc.terminate(); time.sleep(0.5)
    finally:
        subprocess.run(["pkill", "-f", "gnome-control-center"],
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        if orig:
            gs(["set", "org.gnome.desktop.interface",
                "toolkit-accessibility", orig])
        emit({"phase": "restored", "toolkit_accessibility":
              gs(["get", "org.gnome.desktop.interface",
                  "toolkit-accessibility"])})
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
