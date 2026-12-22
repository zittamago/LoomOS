#!/usr/bin/env python3
"""AccessibleId coverage + gettext-shim join probe (spike A/B).

Run on dynabook inside/attached to the GNOME session:

  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus \
  python3 eval/probe_accessible_id.py \
      --app settings:gnome-control-center \
      --app sysmon:gnome-system-monitor \
      --shim ~/aios-cf/gettext_shim.so \
      --gettext-log ~/aios-cf/gettext.tsv --out ~/aios-cf/probe.json

Each --app is name:command... (command may contain spaces).  The
app is launched (with LD_PRELOAD shim when given), its AT-SPI
tree walked, then it is terminated.  Reports per app: node /
labelled / actionable counts, AccessibleId coverage overall and
on actionable+labelled nodes, semantic-looking ids, duplicate
ids, examples, and -- when a shim log exists -- the (pid,msgstr)
-> msgid join rate over displayed labels (aios.gettext_log).
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.gettext_log import join_stats, parse_log  # noqa: E402

ACTIONABLE = {"push button", "button", "toggle button",
              "check box", "switch", "radio button", "menu item",
              "check menu item", "list item", "tree item",
              "page tab", "combo box", "entry", "link"}
_GENERIC = re.compile(
    r"^(gtk|adw|button|label|box|grid|entry|switch|check|radio|"
    r"image|icon|separator|frame|window|dialog|list|row|column|"
    r"widget|object)[-_ ]?\d*$", re.IGNORECASE)


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def walk(obj, rows, depth=0):
    if depth > 40 or len(rows) > 20000:
        return
    role = _safe(obj.get_role_name, "") or ""
    name = _safe(obj.get_name, "") or ""
    aid = ""
    if hasattr(obj, "get_accessible_id"):
        aid = _safe(obj.get_accessible_id, "") or ""
    states = _safe(obj.get_state_set)
    showing = False
    if states is not None:
        from gi.repository import Atspi
        showing = bool(_safe(
            lambda: states.contains(Atspi.StateType.SHOWING), False))
    rows.append({"role": role, "name": name, "accessible_id": aid,
                 "showing": showing,
                 "n_actions": _safe(obj.get_n_actions, 0) or 0})
    for i in range(_safe(obj.get_child_count, 0) or 0):
        child = _safe(lambda i=i: obj.get_child_at_index(i))
        if child is not None:
            walk(child, rows, depth + 1)


def stats(rows):
    def cov(sel):
        sel = list(sel)
        with_id = [r for r in sel if r["accessible_id"]]
        return {"n": len(sel), "with_id": len(with_id),
                "rate": round(len(with_id) / len(sel), 3)
                if sel else None}
    labelled = [r for r in rows if r["name"].strip()]
    actionable = [r for r in rows if r["role"] in ACTIONABLE]
    act_lab = [r for r in actionable if r["name"].strip()]
    act_lab_show = [r for r in act_lab if r["showing"]]
    ids = [r["accessible_id"] for r in rows if r["accessible_id"]]
    dup = {k: v for k, v in collections.Counter(ids).items()
           if v > 1}
    semantic = [r for r in act_lab if r["accessible_id"]
                and not _GENERIC.match(r["accessible_id"])
                and re.search(r"[a-z]{3}", r["accessible_id"])]
    return {
        "all": cov(rows), "labelled": cov(labelled),
        "actionable": cov(actionable),
        "actionable_labelled": cov(act_lab),
        "actionable_labelled_showing": cov(act_lab_show),
        "semantic_actionable_labelled": len(semantic),
        "duplicate_ids": len(dup),
        "examples": [[r["name"], r["accessible_id"], r["role"]]
                     for r in semantic[:15]],
        "labelled_without_id": [r["name"] for r in act_lab_show
                                if not r["accessible_id"]][:15],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", action="append", required=True,
                    help="name:command...")
    ap.add_argument("--shim", default=None)
    ap.add_argument("--gettext-log", default=None)
    ap.add_argument("--wait", type=float, default=6.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    env = dict(os.environ)
    env.setdefault("DBUS_SESSION_BUS_ADDRESS",
                   "unix:path=/run/user/1000/bus")
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    env.setdefault("DISPLAY", ":0")
    env.setdefault("XDG_CURRENT_DESKTOP", "GNOME")
    if args.shim:
        env["LD_PRELOAD"] = os.path.abspath(
            os.path.expanduser(args.shim))
    if args.gettext_log:
        env["LOOM_GETTEXT_LOG"] = os.path.abspath(
            os.path.expanduser(args.gettext_log))

    report = {}
    for spec in args.app:
        name, _, cmd = spec.partition(":")
        proc = subprocess.Popen(cmd.split(), env=env,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            time.sleep(args.wait)
            desktop = Atspi.get_desktop(0)
            best = None
            for i in range(_safe(desktop.get_child_count, 0) or 0):
                app = _safe(lambda i=i: desktop.get_child_at_index(i))
                if app is None:
                    continue
                rows = []
                walk(app, rows)
                # The launched app is the one with a window whose
                # tree is non-trivial and (when known) pid match;
                # single-instance apps may report another pid, so
                # fall back to the largest non-shell tree whose
                # app name overlaps the command.
                app_name = _safe(app.get_name, "") or ""
                if app_name == "gnome-shell":
                    continue
                pid = _safe(app.get_process_id, None) \
                    if hasattr(app, "get_process_id") else None
                score = (pid == proc.pid,
                         app_name.casefold() in cmd.casefold()
                         or cmd.split()[0].split("-")[-1]
                         in app_name.casefold(),
                         len(rows))
                if best is None or score > best[0]:
                    best = (score, app_name, pid, rows)
            _, app_name, pid, rows = best
            entry = {"command": cmd, "atspi_app": app_name,
                     "pid": pid, "launched_pid": proc.pid,
                     **stats(rows)}
            if args.gettext_log and os.path.exists(
                    os.path.expanduser(args.gettext_log)):
                log_rows = parse_log(open(
                    os.path.expanduser(args.gettext_log),
                    encoding="utf-8", errors="replace").read())
                labels = [r["name"] for r in rows
                          if r["name"].strip() and r["showing"]]
                entry["gettext_log_rows"] = len(log_rows)
                entry["gettext_join_pid"] = join_stats(
                    labels, log_rows, pid=pid)
                entry["gettext_join_any_pid"] = join_stats(
                    labels, log_rows, pid=None)
            report[name] = entry
            print(name, json.dumps(
                {k: entry[k] for k in
                 ("atspi_app", "pid", "all",
                  "actionable_labelled_showing")},
                ensure_ascii=False), flush=True)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            time.sleep(1.0)
    if args.out:
        with open(os.path.expanduser(args.out), "w",
                  encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
