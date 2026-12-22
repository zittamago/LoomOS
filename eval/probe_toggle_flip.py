#!/usr/bin/env python3
"""Execution-layer probe: Settings toggle flip after panel arrival.

Sets S-W: panel arrival is deterministic (search-confirm guard /
native panel fallback) but GUI flip is 0 -- the toggle is
on_screen/pressable yet does not flip.  This probe isolates each
flip variant from a fresh launch at the target panel, verifying
by the backend gsettings value (not return values, which lie).

Targets (gsettings-backed, restored after):
  notifications panel: show-in-lock-screen
  accessibility panel: screen-keyboard-enabled (subpage row
  press into 入力/タイピング first if not on the main page)

Variants per target, fresh launch each, value reset before:
  do_action_switch, grab_switch_space, grab_switch_enter,
  grab_row_space, grab_row_enter, do_action_row,
  tab_walk_space, tab_walk_enter
Plus subpage row press variants on accessibility (見る row):
  row_do_action, row_grab_enter, row_tab_enter
verified by SHOWING markers appearing.

Run on dynabook in the graphical session (see
probe_settings_panel.py header).  Emits JSON lines.
Restores gsettings + toolkit-accessibility.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

TARGETS = [
    {"panel": "notifications",
     "schema": "org.gnome.desktop.notifications",
     "key": "show-in-lock-screen",
     "label_hints": ("ロック画面", "lock screen")},
    {"panel": "universal-access",
     "schema": "org.gnome.desktop.a11y.applications",
     "key": "screen-keyboard-enabled",
     "label_hints": ("スクリーンキーボード", "screen keyboard")},
]


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def walk(obj, depth=0):
    yield obj
    if depth > 40:
        return
    try:
        n = obj.get_child_count()
    except Exception:
        return
    for i in range(n):
        c = obj.get_child_at_index(i)
        if c is not None:
            yield from walk(c, depth + 1)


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
    try:
        ss = o.get_state_set()
    except Exception:
        return out
    for st in ("FOCUSABLE", "FOCUSED", "SELECTABLE", "SELECTED",
               "SHOWING", "VISIBLE", "ENABLED", "SENSITIVE",
               "CHECKED", "PRESSED", "ACTIVE"):
        try:
            if ss.contains(getattr(Atspi.StateType, st)):
                out.append(st)
        except Exception:
            pass
    return out


def node_label(o):
    name = (o.get_name() or "").strip()
    if name:
        return name
    for c in walk(o):
        if c is not o and (c.get_name() or "").strip():
            return c.get_name().strip()
    return ""


def describe(o):
    if o is None:
        return None
    actions = []
    try:
        for i in range(o.get_n_actions()):
            actions.append(o.get_action_name(i))
    except Exception:
        pass
    parent = None
    try:
        p = o.get_parent()
        if p is not None:
            parent = {"role": p.get_role_name() or "",
                      "label": node_label(p),
                      "states": states_of(p),
                      "n_actions": _n_actions(p)}
    except Exception:
        pass
    return {"role": o.get_role_name() or "",
            "label": node_label(o),
            "name": (o.get_name() or "").strip(),
            "states": states_of(o),
            "n_actions": _n_actions(o), "actions": actions,
            "parent": parent}


def _n_actions(o):
    try:
        return o.get_n_actions()
    except Exception:
        return -1


def showing_labels(app):
    out = []
    for o in walk(app):
        name = (o.get_name() or "").strip()
        if name and "SHOWING" in states_of(o) \
                and name not in out:
            out.append(name)
    return out


def focused_labels(app):
    out = []
    for o in walk(app):
        if "FOCUSED" in states_of(o):
            out.append({"label": node_label(o),
                        "role": o.get_role_name() or ""})
    return out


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
        app = app_obj()
        if app is not None and len(showing_labels(app)) > 5:
            break
    time.sleep(1.5)
    return proc, app_obj()


def gs_get(schema, key):
    return subprocess.run(["gsettings", "get", schema, key],
                          capture_output=True,
                          text=True).stdout.strip()


def gs_set(schema, key, val):
    subprocess.run(["gsettings", "set", schema, key, val])


def find_switch(app, hints):
    """SHOWING switch/check whose own or row label matches."""
    cands = []
    for o in walk(app):
        role = o.get_role_name() or ""
        if role not in ("check box", "toggle button",
                        "switch", "check menu item"):
            continue
        if "SHOWING" not in states_of(o):
            continue
        lab = node_label(o).casefold()
        plab = ""
        try:
            p = o.get_parent()
            if p is not None:
                plab = node_label(p).casefold()
        except Exception:
            pass
        if any(h.casefold() in lab or h.casefold() in plab
               for h in hints):
            cands.append(o)
    return cands


def find_row(app, hints):
    """SHOWING focusable row/button whose label matches."""
    out = []
    for o in walk(app):
        role = o.get_role_name() or ""
        if role not in ("button", "list item", "table row",
                        "panel", "filler"):
            continue
        st = states_of(o)
        if "SHOWING" not in st:
            continue
        lab = node_label(o).casefold()
        if any(h.casefold() in lab for h in hints):
            out.append((role, lab, o))
    # Prefer focusable, then shortest label (closest row).
    out.sort(key=lambda t: ("FOCUSABLE" not in states_of(t[2]),
                            len(t[1])))
    return [o for _, _, o in out]


def try_grab(o):
    from gi.repository import Atspi
    for fn in (getattr(o, "grab_focus", None),
               lambda: Atspi.Component.grab_focus(o)):
        if fn is None:
            continue
        try:
            if fn():
                return True
        except Exception:
            pass
    return False


def parent_of(o):
    try:
        return o.get_parent()
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.expanduser(
        "~/aios-x-src"))
    args = ap.parse_args()
    if os.path.isdir(args.src):
        sys.path.insert(0, args.src)

    orig_a11y = gs_get("org.gnome.desktop.interface",
                       "toolkit-accessibility")
    gs_set("org.gnome.desktop.interface",
           "toolkit-accessibility", "true")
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

    key_sender = None
    try:
        from aios.live import MutterRemoteDesktopKeySender
        key_sender = MutterRemoteDesktopKeySender()
    except Exception as exc:
        emit({"key_sender_error": str(exc)})

    saved = {(t["schema"], t["key"]):
             gs_get(t["schema"], t["key"]) for t in TARGETS}
    try:
        for t in TARGETS:
            proc, app = launch(t["panel"])
            switches = find_switch(app, t["label_hints"]) \
                if app else []
            rows = find_row(app, t["label_hints"]) if app else []
            emit({"phase": "inventory", "panel": t["panel"],
                  "labels": showing_labels(app) if app else [],
                  "switches": [describe(s) for s in switches],
                  "rows": [describe(r) for r in rows[:4]],
                  "focused": focused_labels(app) if app else []})
            proc.terminate()
            time.sleep(0.5)

            def variant(name, fn):
                gs_set(t["schema"], t["key"],
                       saved[(t["schema"], t["key"])])
                time.sleep(0.3)
                before = gs_get(t["schema"], t["key"])
                proc, app = launch(t["panel"])
                rec = {"target": t["key"], "variant": name,
                       "before": before}
                try:
                    if app is None:
                        rec["error"] = "app not found"
                    else:
                        rec["detail"] = fn(app)
                        time.sleep(1.0)
                        rec["after"] = gs_get(t["schema"],
                                              t["key"])
                        rec["flipped"] = rec["after"] != before
                        app2 = app_obj()
                        rec["focused_after"] = \
                            focused_labels(app2) if app2 else []
                except Exception as exc:
                    rec["error"] = \
                        f"{type(exc).__name__}: {exc}"
                finally:
                    proc.terminate()
                    time.sleep(0.5)
                emit(rec)
                return rec

            def need_switch(app, outer=False):
                sw = find_switch(app, t["label_hints"])
                if not sw:
                    raise RuntimeError("switch not found")
                if outer:
                    dead = [x for x in sw
                            if _n_actions(x) == 0]
                    return dead[0] if dead else sw[0]
                live = [x for x in sw if _n_actions(x) > 0]
                return live[0] if live else sw[0]

            def v_do_action(app):
                sw = need_switch(app)
                return {"node": describe(sw),
                        "ret": bool(sw.do_action(0))}

            def make_grab_key(which, key):
                def fn(app):
                    sw = need_switch(app)
                    node = sw if which == "switch" \
                        else parent_of(sw)
                    if node is None:
                        raise RuntimeError("no parent row")
                    grabbed = try_grab(node)
                    time.sleep(0.4)
                    foc = focused_labels(app_obj())
                    sent = False
                    if key_sender is not None:
                        key_sender(key)
                        sent = True
                    return {"node": describe(node),
                            "grabbed": grabbed,
                            "focused_before_key": foc,
                            "key_sent": sent}
                return fn

            def v_do_action_row(app):
                sw = need_switch(app)
                row = parent_of(sw)
                if row is None:
                    raise RuntimeError("no parent row")
                return {"node": describe(row),
                        "n_actions": _n_actions(row),
                        "ret": bool(row.do_action(0))
                        if _n_actions(row) > 0 else None}

            def make_tab_walk(key):
                def fn(app):
                    if key_sender is None:
                        raise RuntimeError("no key sender")
                    seen = []
                    for i in range(60):
                        foc = focused_labels(app_obj())
                        labs = [f["label"] for f in foc]
                        if any(h.casefold() in lab.casefold()
                               for lab in labs
                               for h in t["label_hints"]):
                            key_sender(key)
                            return {"tabs": i, "focused": foc,
                                    "key": key}
                        seen.append(labs)
                        key_sender("Tab")
                        time.sleep(0.12)
                    return {"tabs": 60, "reached": False,
                            "seen_tail": seen[-5:]}
                return fn

            variant("do_action_switch", v_do_action)
            variant("do_action_outer_switch",
                    lambda app: {"node": describe(
                        need_switch(app, outer=True)),
                        "ret": bool(need_switch(
                            app, outer=True).do_action(0))})
            variant("grab_switch_space",
                    make_grab_key("switch", "Space"))
            variant("grab_switch_enter",
                    make_grab_key("switch", "Enter"))
            variant("grab_row_space",
                    make_grab_key("row", "Space"))
            variant("grab_row_enter",
                    make_grab_key("row", "Enter"))
            variant("do_action_row", v_do_action_row)
            variant("tab_walk_space", make_tab_walk("Space"))
            variant("tab_walk_enter", make_tab_walk("Enter"))

        # Subpage row press: accessibility 見る row.
        proc, app = launch("universal-access")
        base_labels = showing_labels(app) if app else []
        rows = find_row(app, ("見る", "seeing")) if app else []
        emit({"phase": "subpage_inventory",
              "labels": base_labels,
              "rows": [describe(r) for r in rows[:4]]})
        proc.terminate()
        time.sleep(0.5)

        def sub_variant(name, fn):
            proc, app = launch("universal-access")
            rec = {"target": "subpage-seeing", "variant": name}
            try:
                rec["detail"] = fn(app)
                time.sleep(1.2)
                app2 = app_obj()
                labels = showing_labels(app2) if app2 else []
                rec["new_labels"] = [x for x in labels
                                     if x not in base_labels]
                rec["entered"] = bool(rec["new_labels"])
                rec["focused_after"] = \
                    focused_labels(app2) if app2 else []
            except Exception as exc:
                rec["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                proc.terminate()
                time.sleep(0.5)
            emit(rec)

        def need_row(app):
            rows = find_row(app, ("見る", "seeing"))
            if not rows:
                raise RuntimeError("seeing row not found")
            return rows[0]

        sub_variant("row_do_action", lambda app: {
            "node": describe(need_row(app)),
            "ret": bool(need_row(app).do_action(0))
            if _n_actions(need_row(app)) > 0 else None})
        sub_variant("row_grab_enter", lambda app: {
            "node": describe(need_row(app)),
            "grabbed": try_grab(need_row(app)),
            "key": _send(key_sender, "Enter")})
        sub_variant("row_grab_space", lambda app: {
            "node": describe(need_row(app)),
            "grabbed": try_grab(need_row(app)),
            "key": _send(key_sender, "Space")})

        def tab_to_row(app):
            if key_sender is None:
                raise RuntimeError("no key sender")
            for i in range(60):
                foc = focused_labels(app_obj())
                if any("見る" in f["label"] for f in foc):
                    key_sender("Enter")
                    return {"tabs": i, "focused": foc}
                key_sender("Tab")
                time.sleep(0.12)
            return {"tabs": 60, "reached": False}
        sub_variant("row_tab_enter", tab_to_row)
    finally:
        subprocess.run(["pkill", "-f", "gnome-control-center"],
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        for (schema, key), val in saved.items():
            if val:
                gs_set(schema, key, val)
        if orig_a11y:
            gs_set("org.gnome.desktop.interface",
                   "toolkit-accessibility", orig_a11y)
        emit({"phase": "restored",
              "values": {k[1]: gs_get(*k) for k in saved},
              "toolkit_accessibility": gs_get(
                  "org.gnome.desktop.interface",
                  "toolkit-accessibility")})
    return 0


def _send(key_sender, key):
    if key_sender is None:
        return False
    time.sleep(0.4)
    key_sender(key)
    return True


if __name__ == "__main__":
    raise SystemExit(main())
