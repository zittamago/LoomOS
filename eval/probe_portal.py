#!/usr/bin/env python3
"""Probe portal file-chooser AT-SPI registration (dynabook).

Set K/L: zenity --file-selection snapshot empty; live probe
showed xdg-desktop-portal-gtk registered with 0 AT-SPI
children while the dialog is open.  This probe launches the
chooser under env variants and reports, per variant, the
AT-SPI desktop apps with child counts and window names:

  default        as-is
  gtk-a11y       GTK_A11Y=1 on the zenity process
  no-portal      GTK_USE_PORTAL=0 (direct GtkFileChooser)
  portal-restart toolkit-accessibility=true, restart
                 xdg-desktop-portal-gtk, then default launch
                 (restores the setting afterwards)

Run inside the graphical session (or ssh -n with
DBUS_SESSION_BUS_ADDRESS set).  Prints JSON lines.
"""
from __future__ import annotations
import json, os, subprocess, sys, time

def desktop_apps():
    from gi.repository import Atspi
    desk = Atspi.get_desktop(0)
    out = []
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is None:
            continue
        wins = []
        for j in range(app.get_child_count()):
            w = app.get_child_at_index(j)
            if w is not None:
                wins.append({"role": w.get_role_name(),
                             "name": w.get_name(),
                             "children": w.get_child_count()})
        out.append({"app": app.get_name(),
                    "children": app.get_child_count(),
                    "windows": wins})
    return out

def probe(label, env_extra):
    env = dict(os.environ, **env_extra)
    proc = subprocess.Popen(
        ["zenity", "--file-selection",
         "--filename=/tmp/aios-portal-probe.txt"],
        env=env, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    try:
        time.sleep(4)
        apps = [a for a in desktop_apps()
                if "portal" in (a["app"] or "")
                or "zenity" in (a["app"] or "")]
        print(json.dumps({"variant": label, "apps": apps},
                         ensure_ascii=False), flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        time.sleep(1)

def main():
    open("/tmp/aios-portal-probe.txt", "w").close()
    probe("default", {})
    probe("gtk-a11y", {"GTK_A11Y": "1"})
    probe("no-portal", {"GTK_USE_PORTAL": "0"})
    if "--restart-portal" in sys.argv:
        prior = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface",
             "toolkit-accessibility"],
            capture_output=True, text=True).stdout.strip()
        subprocess.run(["gsettings", "set",
                        "org.gnome.desktop.interface",
                        "toolkit-accessibility", "true"])
        subprocess.run(["pkill", "-f", "xdg-desktop-portal-gtk"])
        time.sleep(2)
        try:
            probe("portal-restart", {})
        finally:
            if prior:
                subprocess.run(
                    ["gsettings", "set",
                     "org.gnome.desktop.interface",
                     "toolkit-accessibility", prior])
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
