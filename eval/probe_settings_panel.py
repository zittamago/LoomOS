#!/usr/bin/env python3
"""Execution-layer probe: GNOME Settings sidebar/panel activation.

Set O/P/Q: pack-transition fires but sidebar press does not
switch panels; AdwActionRow grab_focus is refused.  This probe
isolates each activation variant from a fresh launch at a known
panel (network) targeting another panel (sound / サウンド),
and verifies switching by SHOWING-label markers taken from a
deep-linked target panel -- not by return values, which have
repeatedly lied (do_action/grab_focus True, no switch).

Variants: do_action, Selection.select_child, grab_focus+Return/
Space (Mutter RD keys), frame-focus-first, Tab/Arrow keyboard
walk with focused-label monitoring, search-entry + result
selection, org.gtk.Actions GAction activation, CLI deep-link
re-invoke (native, labelled as such), AT-SPI extents + Mutter
RD pointer, Atspi.generate_keyboard_event (Wayland control).

Run on dynabook in the graphical session:
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus \
  XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0 \
  DISPLAY=:0 XDG_CURRENT_DESKTOP=GNOME \
  python3 eval/probe_settings_panel.py [--src ~/aios-r-src]
Emits one JSON object per line.  Restores toolkit-accessibility.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

TARGET_LABEL = "サウンド"
TARGET_PANEL = "sound"
START_PANEL = "network"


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


def showing_labels(app):
    from gi.repository import Atspi
    out = []
    for o in walk(app):
        name = (o.get_name() or "").strip()
        try:
            showing = o.get_state_set().contains(
                Atspi.StateType.SHOWING)
        except Exception:
            showing = False
        if name and showing and name not in out:
            out.append(name)
    return out


def frame_title(app):
    for o in walk(app):
        if (o.get_role_name() or "") in ("frame", "dialog"):
            return (o.get_name() or "").strip()
    return ""


def node_label(o):
    name = (o.get_name() or "").strip()
    if name:
        return name
    for c in walk(o):
        if c is not o and (c.get_name() or "").strip():
            return c.get_name().strip()
    return ""


def states_of(o):
    from gi.repository import Atspi
    out = []
    try:
        ss = o.get_state_set()
    except Exception:
        return out
    for st in ("FOCUSABLE", "FOCUSED", "SELECTABLE", "SELECTED",
               "SHOWING", "VISIBLE", "ENABLED", "SENSITIVE",
               "ACTIVE", "EDITABLE"):
        try:
            if ss.contains(getattr(Atspi.StateType, st)):
                out.append(st)
        except Exception:
            pass
    return out


def extents_of(o):
    from gi.repository import Atspi
    out = {}
    for coord in ("SCREEN", "WINDOW"):
        try:
            r = Atspi.Component.get_extents(
                o, getattr(Atspi.CoordType, coord))
            out[coord] = {"x": r.x, "y": r.y,
                          "w": r.width, "h": r.height}
        except Exception as exc:
            out[coord] = {"error": str(exc)}
    return out


def try_grab(o):
    from gi.repository import Atspi
    try:
        return {"ret": bool(Atspi.Component.grab_focus(o))}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def describe(o):
    actions = []
    try:
        for i in range(o.get_n_actions()):
            try:
                actions.append(o.get_action_name(i))
            except Exception:
                actions.append("?")
    except Exception:
        pass
    parent = None
    index = -1
    try:
        parent = o.get_parent()
        for i in range(parent.get_child_count()):
            if parent.get_child_at_index(i) == o:
                index = i
                break
    except Exception:
        pass
    return {
        "label": node_label(o),
        "name": (o.get_name() or "").strip(),
        "role": o.get_role_name() or "",
        "actions": actions,
        "states": states_of(o),
        "extents": extents_of(o),
        "parent_role": (parent.get_role_name() or "")
                       if parent is not None else "",
        "parent_name": (parent.get_name() or "").strip()
                       if parent is not None else "",
        "index_in_parent": index,
    }


def sidebar_candidates(app):
    """List-item-ish nodes whose label is a panel name."""
    out = []
    for o in walk(app):
        role = o.get_role_name() or ""
        if role in ("list item", "list-item", "row",
                    "table cell"):
            label = node_label(o)
            if label:
                out.append((label, o))
    return out


def find_target(app, label=TARGET_LABEL):
    for lab, o in sidebar_candidates(app):
        if lab == label:
            return o
    # fallback: any showing node with exact label
    from gi.repository import Atspi
    for o in walk(app):
        if (o.get_name() or "").strip() == label:
            try:
                if o.get_state_set().contains(
                        Atspi.StateType.SHOWING):
                    return o
            except Exception:
                pass
    return None


def focused_labels(app):
    from gi.repository import Atspi
    out = []
    for o in walk(app):
        try:
            if o.get_state_set().contains(
                    Atspi.StateType.FOCUSED):
                out.append({"label": node_label(o),
                            "role": o.get_role_name() or ""})
        except Exception:
            pass
    return out


def launch(panel):
    subprocess.run(["pkill", "-f", "gnome-control-center"],
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    proc = subprocess.Popen(
        ["gnome-control-center", panel],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    app = None
    for _ in range(40):
        time.sleep(0.5)
        app = app_obj()
        if app is not None and len(showing_labels(app)) > 5:
            break
    time.sleep(1.5)
    return proc, app_obj()


def switched(app, markers):
    labels = showing_labels(app) if app else []
    hit = [m for m in markers if m in labels]
    return hit, labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.expanduser(
        "~/aios-r-src"))
    args = ap.parse_args()
    if os.path.isdir(args.src):
        sys.path.insert(0, args.src)

    # Wake session + accessibility (restored in finally).
    orig_a11y = subprocess.run(
        ["gsettings", "get", "org.gnome.desktop.interface",
         "toolkit-accessibility"],
        capture_output=True, text=True).stdout.strip()
    subprocess.run(["gsettings", "set",
                    "org.gnome.desktop.interface",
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

    key_sender = None
    try:
        from aios.live import MutterRemoteDesktopKeySender
        key_sender = MutterRemoteDesktopKeySender()
    except Exception as exc:
        emit({"key_sender_error": str(exc)})

    results = []
    try:
        # --- markers from deep-linked target panel ---
        proc, app = launch(TARGET_PANEL)
        target_labels = showing_labels(app) if app else []
        emit({"phase": "target_deeplink",
              "frame": frame_title(app) if app else "",
              "labels": target_labels})
        proc.terminate()

        proc, app = launch(START_PANEL)
        start_labels = showing_labels(app) if app else []
        sidebar = [lab for lab, _ in sidebar_candidates(app)] \
            if app else []
        markers = [x for x in target_labels
                   if x not in start_labels
                   and x not in sidebar
                   and x not in ("設定", TARGET_LABEL)]
        # Prefer distinctive sound-panel markers.
        pref = [m for m in markers if any(
            k in m for k in ("出力", "入力", "音量", "警告音",
                             "デバイス"))]
        markers = (pref or markers)[:6]
        emit({"phase": "start_panel",
              "frame": frame_title(app) if app else "",
              "sidebar": sidebar, "markers": markers,
              "labels": start_labels})
        if app is not None:
            tgt = find_target(app)
            emit({"phase": "target_node",
                  "node": describe(tgt) if tgt else None,
                  "focused": focused_labels(app)})
        proc.terminate()
        if not markers:
            emit({"error": "no markers; cannot verify switch"})
            return 1

        def variant(name, fn):
            proc, app = launch(START_PANEL)
            rec = {"variant": name}
            try:
                if app is None:
                    rec["error"] = "app not found"
                else:
                    rec["detail"] = fn(app)
                    time.sleep(1.2)
                    app2 = app_obj()
                    hit, labels = switched(app2, markers)
                    rec["switched"] = bool(hit)
                    rec["marker_hit"] = hit
                    rec["frame_after"] = frame_title(app2) \
                        if app2 else ""
                    rec["focused_after"] = focused_labels(app2) \
                        if app2 else []
            except Exception as exc:
                rec["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                proc.terminate()
            results.append(rec)
            emit(rec)
            return rec

        def v_do_action(app):
            tgt = find_target(app)
            if tgt is None:
                return "target absent"
            out = []
            for i in range(max(tgt.get_n_actions(), 0)):
                out.append({"i": i,
                            "name": tgt.get_action_name(i),
                            "ret": bool(tgt.do_action(i))})
                time.sleep(0.4)
            return {"node": describe(tgt), "actions": out}

        def v_select_child(app):
            from gi.repository import Atspi
            tgt = find_target(app)
            if tgt is None:
                return "target absent"
            parent = tgt.get_parent()
            idx = describe(tgt)["index_in_parent"]
            ret = Atspi.Selection.select_child(parent, idx)
            time.sleep(0.4)
            return {"index": idx, "ret": bool(ret),
                    "is_selected": bool(
                        Atspi.Selection.is_child_selected(
                            parent, idx)),
                    "node_after": describe(find_target(app_obj()))
                    if find_target(app_obj()) else None}

        def make_grab_key(key, frame_first=False):
            def fn(app):
                from gi.repository import Atspi
                detail = {}
                if frame_first:
                    for o in walk(app):
                        if (o.get_role_name() or "") == "frame":
                            detail["frame_grab"] = try_grab(o)
                            detail["frame_node"] = describe(o)
                            break
                    time.sleep(0.5)
                    app = app_obj()
                tgt = find_target(app)
                if tgt is None:
                    return "target absent"
                detail["grab"] = try_grab(tgt)
                time.sleep(0.5)
                app2 = app_obj()
                detail["focused_before_key"] = \
                    focused_labels(app2)
                tgt2 = find_target(app2)
                detail["target_states_before_key"] = \
                    states_of(tgt2) if tgt2 else []
                if key_sender is not None and any(
                        f["label"] == TARGET_LABEL
                        for f in detail["focused_before_key"]):
                    key_sender(key)
                    detail["key_sent"] = key
                else:
                    detail["key_sent"] = None
                return detail
            return fn

        def v_keyboard_walk(app):
            detail = {"tab_focus": [], "down_focus": []}
            if key_sender is None:
                return "no key sender"
            detail["focused_initial"] = focused_labels(app)
            time.sleep(0.3)
            for _ in range(24):
                fl = focused_labels(app_obj())
                detail["tab_focus"].append(fl)
                if any(f["label"] == TARGET_LABEL for f in fl):
                    break
                key_sender("Tab")
                time.sleep(0.35)
            else:
                # Arrow walk from wherever focus landed.
                for _ in range(30):
                    fl = focused_labels(app_obj())
                    detail["down_focus"].append(fl)
                    if any(f["label"] == TARGET_LABEL
                           for f in fl):
                        break
                    key_sender("ArrowDown")
                    time.sleep(0.35)
            fl = focused_labels(app_obj())
            detail["focused_final"] = fl
            if any(f["label"] == TARGET_LABEL for f in fl):
                key_sender("Enter")
                detail["key_sent"] = "Enter"
            return detail

        def v_search(app):
            from gi.repository import Atspi
            detail = {}
            detail["entryish_before"] = [
                describe(o) for o in walk(app)
                if (o.get_role_name() or "") in
                ("entry", "text", "search box", "toggle button")
                or "検索" in (o.get_name() or "")]
            if key_sender is not None:
                try:
                    key_sender("ctrl+f")
                    detail["ctrl_f_sent"] = True
                except Exception as exc:
                    detail["ctrl_f_error"] = str(exc)
                time.sleep(0.8)
            app = app_obj()
            detail["focused_after_ctrl_f"] = focused_labels(app)
            detail["entryish_after"] = [
                describe(o) for o in walk(app)
                if (o.get_role_name() or "") in
                ("entry", "text", "search box", "toggle button")
                or "検索" in (o.get_name() or "")]
            entry = None
            for o in walk(app):
                if (o.get_role_name() or "") in (
                        "entry", "search box"):
                    entry = o
                    break
            if entry is None:
                detail["error"] = "no search entry"
                detail["labels"] = showing_labels(app_obj())
                return detail
            detail["entry"] = describe(entry)
            detail["entry_grab"] = try_grab(entry)
            time.sleep(0.4)
            # Set text directly, else clipboard paste.
            try:
                detail["set_text_ret"] = bool(
                    Atspi.EditableText.set_text_contents(
                        entry, TARGET_LABEL))
            except Exception as exc:
                detail["set_text_error"] = str(exc)
            time.sleep(1.0)
            app2 = app_obj()
            detail["labels_after_type"] = showing_labels(app2)
            detail["focused_after_type"] = focused_labels(app2)
            tgt = find_target(app2)
            if tgt is not None:
                detail["result_node"] = describe(tgt)
                parent = tgt.get_parent()
                idx = describe(tgt)["index_in_parent"]
                try:
                    detail["select_ret"] = bool(
                        Atspi.Selection.select_child(parent, idx))
                except Exception as exc:
                    detail["select_error"] = str(exc)
                time.sleep(0.6)
                hit, _ = switched(app_obj(), markers)
                if not hit and tgt.get_n_actions() > 0:
                    detail["do_action_ret"] = bool(
                        tgt.do_action(0))
                    time.sleep(0.6)
                hit, _ = switched(app_obj(), markers)
                if not hit and key_sender is not None:
                    key_sender("Enter")
                    detail["key_sent"] = "Enter"
            return detail

        def v_gaction(app):
            from gi.repository import Gio, GLib
            detail = {"names": [], "actions": []}
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            dbus = Gio.DBusProxy.new_sync(
                bus, Gio.DBusProxyFlags.NONE, None,
                "org.freedesktop.DBus", "/org/freedesktop/DBus",
                "org.freedesktop.DBus", None)
            names = dbus.call_sync(
                "ListNames", None, Gio.DBusCallFlags.NONE,
                -1, None).get_child_value(0).unpack()
            detail["names"] = [n for n in names
                               if "gnome" in n.lower()]
            for dest, path in (
                    ("org.gnome.Settings", "/org/gnome/Settings"),
                    ("org.gnome.ControlCenter",
                     "/org/gnome/ControlCenter")):
                    try:
                        proxy = Gio.DBusProxy.new_sync(
                            bus, Gio.DBusProxyFlags.NONE, None,
                            dest, path, "org.gtk.Actions", None)
                        acts = proxy.call_sync(
                            "List", None,
                            Gio.DBusCallFlags.NONE, -1,
                            None).get_child_value(0).unpack()
                        detail["actions"].append(
                            {"dest": dest, "path": path,
                             "list": list(acts)})
                        for act in acts:
                            if any(k in act.lower() for k in
                                   ("panel", "launch", "show")):
                                try:
                                    desc = proxy.call_sync(
                                        "Describe",
                                        GLib.Variant("(s)",
                                                     (act,)),
                                        Gio.DBusCallFlags.NONE,
                                        -1, None).unpack()
                                    detail["actions"].append(
                                        {"describe": act,
                                         "desc": str(desc)[:300]})
                                except Exception as exc:
                                    detail["actions"].append(
                                        {"describe": act,
                                         "error": str(exc)})
                                # Try activating with panel id.
                                for param in (
                                        GLib.Variant(
                                            "(s)", (TARGET_PANEL,)),
                                        GLib.Variant(
                                            "(ss)", (TARGET_PANEL,
                                                     ""))):
                                    try:
                                        proxy.call_sync(
                                            "Activate",
                                            GLib.Variant(
                                                "(sava{sv})",
                                                (act, [param],
                                                 {})),
                                            Gio.DBusCallFlags.NONE,
                                            -1, None)
                                        detail["actions"].append(
                                            {"activated": act,
                                             "param": str(param)})
                                        time.sleep(0.8)
                                        hit, _ = switched(
                                            app_obj(), markers)
                                        if hit:
                                            return detail
                                    except Exception as exc:
                                        detail["actions"].append(
                                            {"activate": act,
                                             "error": str(exc)[:200]})
                    except Exception as exc:
                        detail["actions"].append(
                            {"dest": dest, "path": path,
                             "error": str(exc)[:200]})
            return detail

        def v_cli_deeplink(app):
            # Native bypass candidate, NOT GUI operation.
            r = subprocess.run(
                ["gnome-control-center", TARGET_PANEL],
                capture_output=True, text=True, timeout=15)
            return {"native": True, "rc": r.returncode,
                    "stderr": r.stderr[:200]}

        def v_pointer(app):
            tgt = find_target(app)
            if tgt is None:
                return "target absent"
            ext = extents_of(tgt)
            detail = {"extents": ext,
                      "frame": [describe(o) for o in walk(app)
                                if (o.get_role_name() or "")
                                == "frame"],
                      "sidebar_extents": [
                          {"label": lab,
                           "extents": extents_of(o)}
                          for lab, o in
                          sidebar_candidates(app)][:8]}
            scr = ext.get("SCREEN", {})
            if scr.get("x", 0) == 0 and scr.get("y", 0) == 0:
                detail["pointer_skipped"] = (
                    "SCREEN extents origin (0,0): global "
                    "click coords unknowable, not clicking")
                return detail
            cx = scr["x"] + scr["w"] / 2
            cy = scr["y"] + scr["h"] / 2
            detail["click_at"] = [cx, cy]
            try:
                from gi.repository import Gio, GLib
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                rd = Gio.DBusProxy.new_sync(
                    bus, Gio.DBusProxyFlags.NONE, None,
                    "org.gnome.Mutter.RemoteDesktop",
                    "/org/gnome/Mutter/RemoteDesktop",
                    "org.gnome.Mutter.RemoteDesktop", None)
                path = rd.call_sync(
                    "CreateSession", None,
                    Gio.DBusCallFlags.NONE, -1,
                    None).get_child_value(0).get_string()
                sess = Gio.DBusProxy.new_sync(
                    bus, Gio.DBusProxyFlags.NONE, None,
                    "org.gnome.Mutter.RemoteDesktop", path,
                    "org.gnome.Mutter.RemoteDesktop.Session",
                    None)
                sess.call_sync("Start", None,
                               Gio.DBusCallFlags.NONE, -1, None)
                for stream in (0,):
                    sess.call_sync(
                        "NotifyPointerMotionAbsolute",
                        GLib.Variant("(sdd)",
                                     ("", float(cx),
                                      float(cy))),
                        Gio.DBusCallFlags.NONE, -1, None)
                    time.sleep(0.4)
                    detail["focused_after_motion"] = \
                        focused_labels(app_obj())
                    # BTN_LEFT = 0x110
                    sess.call_sync(
                        "NotifyPointerButton",
                        GLib.Variant("(ib)", (0x110, True)),
                        Gio.DBusCallFlags.NONE, -1, None)
                    time.sleep(0.15)
                    sess.call_sync(
                        "NotifyPointerButton",
                        GLib.Variant("(ib)", (0x110, False)),
                        Gio.DBusCallFlags.NONE, -1, None)
            except Exception as exc:
                detail["pointer_error"] = str(exc)
            return detail

        def v_atspi_key(app):
            from gi.repository import Atspi
            tgt = find_target(app)
            if tgt is None:
                return "target absent"
            grab = try_grab(tgt)
            time.sleep(0.4)
            # keysym Return = 0xff0d, press+release
            r1 = Atspi.generate_keyboard_event(
                0xff0d, "", Atspi.KeySynthType.PRESSRELEASE)
            return {"grab_ret": grab,
                    "generate_keyboard_event_ret": bool(r1)}

        variant("do_action", v_do_action)
        variant("select_child", v_select_child)
        variant("grab_focus+Return", make_grab_key("Enter"))
        variant("grab_focus+Space", make_grab_key("Space"))
        variant("frame+grab_focus+Return",
                make_grab_key("Enter", frame_first=True))
        variant("keyboard_walk_tab_down_return",
                v_keyboard_walk)
        variant("search_entry_select", v_search)
        variant("gaction_activate", v_gaction)
        variant("pointer_extents_click", v_pointer)
        variant("atspi_generate_keyboard_event", v_atspi_key)
        def v_select_then_enter(app):
            from gi.repository import Atspi
            tgt = find_target(app)
            if tgt is None:
                return "target absent"
            parent = tgt.get_parent()
            idx = describe(tgt)["index_in_parent"]
            detail = {"parent": describe(parent),
                      "select_ret": bool(
                          Atspi.Selection.select_child(
                              parent, idx))}
            time.sleep(0.5)
            detail["focused"] = focused_labels(app_obj())
            if key_sender is not None:
                key_sender("Enter")
                detail["key_sent"] = "Enter"
            return detail

        def v_label_child(app):
            tgt = find_target(app)
            if tgt is None:
                return "target absent"
            detail = {"children": [describe(c)
                                   for c in walk(tgt)
                                   if c is not tgt]}
            for c in walk(tgt):
                if c is not tgt and \
                        (c.get_name() or "").strip() == \
                        TARGET_LABEL:
                    detail["child_grab"] = try_grab(c)
                    time.sleep(0.4)
                    detail["focused"] = focused_labels(
                        app_obj())
                    if key_sender is not None and any(
                            f["label"] == TARGET_LABEL
                            for f in detail["focused"]):
                        key_sender("Enter")
                        detail["key_sent"] = "Enter"
                    break
            return detail

        variant("select_child_then_enter", v_select_then_enter)
        variant("label_child_grab_enter", v_label_child)
        variant("cli_deeplink_reinvoke_native", v_cli_deeplink)

        emit({"summary": [
            {"variant": r["variant"],
             "switched": r.get("switched"),
             "error": r.get("error")}
            for r in results]})
        return 0
    finally:
        subprocess.run(["pkill", "-f", "gnome-control-center"],
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        if orig_a11y in ("true", "false"):
            subprocess.run(
                ["gsettings", "set",
                 "org.gnome.desktop.interface",
                 "toolkit-accessibility", orig_a11y])


if __name__ == "__main__":
    raise SystemExit(main())
