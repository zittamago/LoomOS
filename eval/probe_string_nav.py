#!/usr/bin/env python3
"""Navigate Settings by exact candidate labels (proven press
path) and dump candidates after each step. Usage:
probe_string_nav.py 外観 / probe_string_nav.py アクセシビリティ 見る
Run in graphical session; aios from ~/aios-ec-src/aios."""
import os, subprocess, sys, time
os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
os.environ.setdefault("DISPLAY", ":0")
os.environ.setdefault("XDG_CURRENT_DESKTOP", "GNOME")
sys.path.insert(0, os.path.expanduser("~/aios-ec-src/aios"))
from aios.live import AtspiProvider, LiveCompositor, _do_action

def dump(comp, tag):
    snap = comp.snapshot()
    print(f"===== {tag} rev={snap.rev} =====", flush=True)
    for n in snap.walk():
        if n.label or n.accessible_id:
            print(f"{n.id} {n.kind} role={n.role} label={n.label!r} "
                  f"aid={n.accessible_id!r} value={n.value!r} "
                  f"options={n.options!r} checked={n.checked} "
                  f"focusable={n.focusable} nact={n.n_actions} "
                  f"readonly={n.readonly}", flush=True)
    return snap

def main():
    labels = sys.argv[1:]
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
        time.sleep(1.0)
        dump(comp, "initial")
        for label in labels:
            if label.startswith("panel:"):
                subprocess.run(["gnome-control-center",
                                label[6:]], capture_output=True)
                time.sleep(2.0)
                dump(comp, f"after {label}")
                continue
            comp.snapshot()
            hits = [c for c in comp._candidates
                    if c.pressable and c.name
                    and (c.name == label
                         or c.name.startswith(label + "("))]
            print(f"nav {label!r}: {len(hits)} hits "
                  f"{[(h.kind, h.name) for h in hits]}",
                  flush=True)
            if not hits: return 1
            _do_action(hits[0], key_sender=comp.key_sender,
                       focus_probe=comp._focus_probe)
            time.sleep(1.5)
            dump(comp, f"after {label}")
        return 0
    finally:
        proc.terminate()
        subprocess.run(["pkill", "-f", "gnome-control-center"],
                       capture_output=True)

if __name__ == "__main__":
    raise SystemExit(main())
