#!/usr/bin/env python3
"""Probe background grid press -> gsettings picture-uri mapping.
Presses named wallpaper toggles on the background panel and
reads picture-uri / picture-uri-dark after each. Caller
restores. Run in graphical session."""
import os, subprocess, sys, time
os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
os.environ.setdefault("DISPLAY", ":0")
os.environ.setdefault("XDG_CURRENT_DESKTOP", "GNOME")
sys.path.insert(0, os.path.expanduser("~/aios-ec-src/aios"))
from aios.live import (AtspiProvider, LiveCompositor, _do_action,
                       _activate_window, _try_select)

def gs(key):
    return subprocess.run(
        ["gsettings", "get", "org.gnome.desktop.background", key],
        capture_output=True, text=True).stdout.strip()

def main():
    names = sys.argv[1:] or ["Fedora 45 Time of Day",
                             "Fedora 45 Default"]
    subprocess.run(["pkill", "-f", "gnome-control-center"],
                   capture_output=True)
    time.sleep(1.0)
    proc = subprocess.Popen(["gnome-control-center"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    comp = LiveCompositor(AtspiProvider(),
                          app=("gnome-control-center", "設定"),
                          window_title="設定")
    try:
        for _ in range(20):
            time.sleep(0.5)
            comp.snapshot()
            if comp._candidates: break
        subprocess.run(["gnome-control-center", "background"],
                       capture_output=True)
        time.sleep(2.0)
        print("before", gs("picture-uri"), gs("picture-uri-dark"),
              flush=True)
        for name in names:
            comp.snapshot()
            hits = [c for c in comp._candidates
                    if c.pressable and c.name == name]
            print(f"press {name!r}: {len(hits)} hits", flush=True)
            for h in hits:
                print("cand", h.kind, h.role, h.n_actions,
                      sorted(h.states), h.ancestor_names,
                      flush=True)
            if len(hits) != 1: continue
            print("activate", _activate_window(hits[0]), flush=True)
            print("try_select", _try_select(hits[0]), flush=True)
            time.sleep(0.8)
            print("after-select", gs("picture-uri"),
                  gs("picture-uri-dark"), flush=True)
            _do_action(hits[0], key_sender=comp.key_sender,
                       focus_probe=comp._focus_probe)
            time.sleep(1.0)
            print("focus", comp._focus_probe(), flush=True)
            for key in ("space", "enter"):
                comp.key_sender(key)
                time.sleep(0.8)
                print("after-key", key, gs("picture-uri"),
                      gs("picture-uri-dark"), flush=True)
            print("after", name, gs("picture-uri"),
                  gs("picture-uri-dark"), flush=True)
        return 0
    finally:
        proc.terminate()
        subprocess.run(["pkill", "-f", "gnome-control-center"],
                       capture_output=True)

if __name__ == "__main__":
    raise SystemExit(main())
