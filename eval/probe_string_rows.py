#!/usr/bin/env python3
"""String-row probe (sets EC/ED seam): dump Settings panels that
might carry font/theme/picture string rows (appearance,
accessibility, background, privacy screen lock), raw AT-SPI,
labelled/actionable nodes with aid/value/states. Read-only."""
import os, subprocess, sys, time
os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
os.environ.setdefault("DISPLAY", ":0")
os.environ.setdefault("XDG_CURRENT_DESKTOP", "GNOME")
import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi

def safe(fn, d=None):
    try: return fn()
    except Exception: return d

def find_app():
    desktop = Atspi.get_desktop(0)
    for i in range(safe(desktop.get_child_count, 0) or 0):
        app = safe(lambda i=i: desktop.get_child_at_index(i))
        if app is None: continue
        name = safe(app.get_name, "") or ""
        if "control" in name.casefold() or "設定" in name:
            return app
    return None

def walk(obj, depth=0):
    if depth > 40: return
    role = safe(obj.get_role_name, "") or ""
    name = safe(obj.get_name, "") or ""
    aid = safe(obj.get_accessible_id, "") or ""
    ss = safe(obj.get_state_set)
    showing = bool(ss and safe(lambda: ss.contains(Atspi.StateType.SHOWING), False))
    checked = bool(ss and safe(lambda: ss.contains(Atspi.StateType.CHECKED), False))
    na = safe(obj.get_n_actions, 0) or 0
    val = ""
    try:
        v = obj.get_value_iface()
        if v: val = str(v.get_current_value())
    except Exception: pass
    try:
        t = obj.get_text_iface()
        if t: val = (val + " text=" + (t.get_text(0, -1) or "")).strip()
    except Exception: pass
    if name or aid or na:
        print(f"{'  '*depth}{role} name={name!r} aid={aid!r} "
              f"showing={int(showing)} checked={int(checked)} "
              f"nact={na} val={val!r}", flush=True)
    for i in range(safe(obj.get_child_count, 0) or 0):
        c = safe(lambda i=i: obj.get_child_at_index(i))
        if c is not None: walk(c, depth + 1)

def find_aid(obj, aid, depth=0):
    if depth > 40: return None
    if (safe(obj.get_accessible_id, "") or "") == aid:
        return obj
    for i in range(safe(obj.get_child_count, 0) or 0):
        c = safe(lambda i=i: obj.get_child_at_index(i))
        if c is not None:
            r = find_aid(c, aid, depth + 1)
            if r is not None: return r
    return None

def main():
    panels = sys.argv[1:] or ["appearance", "accessibility",
                              "background", "privacy"]
    for spec in panels:
        panel, _, entry = spec.partition(":")
        subprocess.run(["pkill", "-f", "gnome-control-center"],
                       capture_output=True)
        time.sleep(1.0)
        subprocess.Popen(["gnome-control-center", panel],
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        app = None
        for _ in range(30):
            time.sleep(0.5)
            app = find_app()
            if app is not None: break
        time.sleep(3.0)
        print(f"===== PANEL {panel} app={bool(app)} =====", flush=True)
        if app: walk(app)
        if app and entry:
            node = find_aid(app, entry)
            print(f"--- entry {entry} found={bool(node)} ---", flush=True)
            if node is not None:
                sys.path.insert(0, os.path.expanduser("~/aios-ec-src/aios"))
                from aios.live import default_key_sender
                comp = safe(node.get_component_iface)
                print("grab_focus", safe(lambda: comp.grab_focus()), flush=True)
                time.sleep(0.5)
                default_key_sender()("enter")
                time.sleep(2.0)
                app = find_app()
                print(f"===== AFTER ENTRY {entry} =====", flush=True)
                if app: walk(app)
    subprocess.run(["pkill", "-f", "gnome-control-center"],
                   capture_output=True)

if __name__ == "__main__":
    main()
