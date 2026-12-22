#!/usr/bin/env python3
"""Probe: subpage below-fold observation (set X wall).

Set X: correct a11y subpage entered (ポインターとクリック)
but target row セカンダリクリック absent from snapshot --
only 3 chk visible.  Questions:
  1. Is the target in the raw tree at all (states? SHOWING?)
  2. Is there a scroll bar node, and does set_current_value
     reveal it (scr verb path)?
  3. Does Tab walk reveal it (focus scrolls into view), and
     after how many Tabs does it enter the pruned snapshot?
Emits JSON lines.  Restores toolkit-accessibility.
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time

TARGET = "セカンダリクリック"
SUBPAGE = "ポインターとクリック"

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
               "SHOWING", "VISIBLE", "ENABLED", "SENSITIVE",
               "CHECKED", "PRESSED", "ACTIVE"):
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
    chk, scr, target = [], [], []
    for o in walk(app):
        role = o.get_role_name() or ""
        lab = label_of(o)
        if role in ("check box", "toggle button", "switch"):
            chk.append({"label": lab, "role": role,
                        "states": states_of(o)})
        if role in ("scroll bar", "slider"):
            def g(fn):
                try: return fn()
                except Exception: return None
            scr.append({"label": lab, "role": role,
                        "states": states_of(o),
                        "value": g(o.get_current_value),
                        "min": g(o.get_minimum_value),
                        "max": g(o.get_maximum_value)})
        if TARGET in lab:
            target.append({"label": lab, "role": role,
                           "states": states_of(o)})
    return {"chk": chk, "scr": scr, "target": target}

def snapshot_chk():
    from aios.live import AtspiProvider
    from aios.atspi import convert
    raw = AtspiProvider()()
    snap, stats = convert(raw, app=("設定", "gnome-control-center"))
    nodes = [n for w in snap.windows for n in w.walk()]
    return {"chk_labels": [n.label for n in nodes
                           if n.kind == "chk"],
            "scr": [{"label": n.label, "scroll": n.scroll,
                     "max": n.scroll_max}
                    for n in nodes if n.kind == "scr"],
            "kept": stats.kept_nodes, "raw": stats.raw_nodes,
            "pruned_invisible": stats.pruned_invisible,
            "target_in_snap": any(TARGET in n.label
                                  for n in nodes)}

def focused(app):
    return [label_of(o) for o in walk(app)
            if "FOCUSED" in states_of(o)]

def launch():
    subprocess.run(["pkill", "-f", "gnome-control-center"],
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    proc = subprocess.Popen(
        ["gnome-control-center", "universal-access"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        time.sleep(0.5)
        app = app_obj()
        if app is not None and len(inventory(app)["chk"]) >= 0 \
                and focused(app) is not None and \
                any(SUBPAGE in label_of(o) for o in walk(app)):
            break
    time.sleep(1.5)
    return proc

def enter_subpage(key_sender):
    for i in range(60):
        app = app_obj()
        if any(SUBPAGE in x for x in focused(app)):
            key_sender("Enter"); time.sleep(1.2)
            return {"tabs": i}
        key_sender("Tab"); time.sleep(0.12)
    return {"tabs": 60, "reached": False}

def gs(args):
    return subprocess.run(["gsettings"] + args,
                          capture_output=True,
                          text=True).stdout.strip()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.expanduser(
        "~/aios-x-src"))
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
        # Variant 1: Tab walk reveal.
        proc = launch()
        emit({"phase": "enter", **enter_subpage(key_sender)})
        app = app_obj()
        emit({"phase": "subpage_initial",
              "focused": focused(app), **inventory(app)})
        emit({"phase": "snap_initial", **snapshot_chk()})
        for i in range(1, 41):
            key_sender("Tab"); time.sleep(0.25)
            app = app_obj()
            inv = inventory(app)
            snap = snapshot_chk()
            emit({"phase": "tab", "n": i,
                  "focused": focused(app),
                  "target_raw": inv["target"],
                  "scr": inv["scr"],
                  "snap_target": snap["target_in_snap"],
                  "snap_chk": snap["chk_labels"]})
            if snap["target_in_snap"]:
                break
        proc.terminate(); time.sleep(0.5)
        # Variant 2: scr set_current_value to max.
        proc = launch()
        emit({"phase": "enter2", **enter_subpage(key_sender)})
        app = app_obj()
        bars = [o for o in walk(app)
                if (o.get_role_name() or "") == "scroll bar"]
        rec = {"phase": "scr_variant", "bars": len(bars)}
        for b in bars:
            try:
                mx = b.get_maximum_value()
                rec["set_ret"] = b.set_current_value(mx)
                rec["max"] = mx
            except Exception as exc:
                rec["error"] = f"{type(exc).__name__}: {exc}"
        time.sleep(1.0)
        app = app_obj()
        rec.update(inventory(app))
        rec["snap"] = snapshot_chk()
        rec["focused"] = focused(app)
        emit(rec)
        proc.terminate()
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
