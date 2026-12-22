#!/usr/bin/env python3
"""Probe zenity checklist row-toggle semantics (dynabook).

Sets K-N: dialog-checklist fired act item (+Space) + act OK
but backend never contained the item.  This probe dumps the
raw AT-SPI rows (role/name/states/actions) and tries, each on
a fresh zenity --list --checklist launch, toggle variants:
act, act+Space, select+Space, focus+Space, type-ahead+Space,
double-act, act+Return.  OK is pressed last; stdout file is
the verdict.  Run in graphical session / ssh -n with bus env.
"""
from __future__ import annotations
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

OUT = "/tmp/aios-checklist-probe.txt"
WANT = "eta"

def walk(obj, depth=0):
    yield obj, depth
    try:
        n = obj.get_child_count()
    except Exception:
        return
    for i in range(n):
        c = obj.get_child_at_index(i)
        if c is not None:
            yield from walk(c, depth + 1)

def zenity_app():
    from gi.repository import Atspi
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is not None and "zenity" in (app.get_name() or ""):
            return app
    return None

def find(app, name):
    hits = []
    for obj, _d in walk(app):
        if (obj.get_name() or "") == name:
            hits.append(obj)
    return hits

def describe(obj):
    from gi.repository import Atspi
    states = []
    try:
        ss = obj.get_state_set()
        for nm in ("SHOWING", "VISIBLE", "ENABLED", "FOCUSED",
                   "SELECTED", "CHECKED", "CHECKABLE", "PRESSED",
                   "FOCUSABLE", "EXPANDED"):
            if ss.contains(getattr(Atspi.StateType, nm)):
                states.append(nm.lower())
    except Exception:
        pass
    actions = []
    try:
        for i in range(obj.get_n_actions()):
            actions.append(obj.get_action_name(i))
    except Exception:
        pass
    parent = None
    try:
        p = obj.get_parent()
        parent = {"role": p.get_role_name(), "name": p.get_name(),
                  "children": p.get_child_count()} if p else None
    except Exception:
        pass
    ext = None
    try:
        from gi.repository import Atspi
        r = Atspi.Component.get_extents(obj, Atspi.CoordType.SCREEN)
        ext = [r.x, r.y, r.width, r.height]
    except Exception as e:
        ext = f"err:{e}"
    return {"role": obj.get_role_name(), "name": obj.get_name(),
            "states": states, "actions": actions, "extents": ext,
            "children": obj.get_child_count(), "parent": parent}

def press(obj):
    try:
        if obj.get_n_actions() > 0:
            return bool(obj.do_action(0))
    except Exception as e:
        return f"err:{e}"
    return False

def key(k):
    from aios.live import MutterRemoteDesktopKeySender
    try:
        MutterRemoteDesktopKeySender()(k)
        return True
    except Exception as e:
        return f"err:{e}"

def select_row(obj):
    from gi.repository import Atspi
    try:
        parent = obj.get_parent()
        for i in range(parent.get_child_count()):
            if parent.get_child_at_index(i) == obj:
                return bool(Atspi.Selection.select_child(parent, i))
    except Exception as e:
        return f"err:{e}"
    return False

def focus(obj):
    from aios.live import _grab_focus
    return _grab_focus(obj)

def cell0(o):
    return o.get_child_at_index(0)
def cell0_child(o):
    c=cell0(o)
    return c.get_child_at_index(0) if c.get_child_count() else c
def keys(*ks):
    return [key(k) for k in ks]
def frame_focus(o):
    app = zenity_app()
    for obj, _ in walk(app):
        if obj.get_role_name() in ("dialog", "frame"):
            return focus(obj)
    return False
VARIANTS = {
    "Down+Left+Space": lambda o: keys("ArrowDown","ArrowLeft","Space"),
    "Down+Right+Space": lambda o: keys("ArrowDown","ArrowRight","Space"),
    "Down+Tab+Space": lambda o: keys("ArrowDown","Tab","Space"),
    "Down+shiftTab+Space": lambda o: keys("ArrowDown","shift+Tab","Space"),
    "Down+Space+Space": lambda o: keys("ArrowDown","Space","Space"),
    "frame+ArrowDown+Space": lambda o: [frame_focus(o)]+keys("ArrowDown","Space"),
    "frame+Space": lambda o: [frame_focus(o), key("Space")],
    "select+frame+Space": lambda o: [select_row(o), frame_focus(o), key("Space")],
    "frame+Tab+Space": lambda o: [frame_focus(o)]+keys("Tab","Space"),
    "cell0-act": lambda o: [press(cell0(o))],
    "cell0child-act": lambda o: [press(cell0_child(o))],
    "cell0-focus+Space": lambda o: [focus(cell0(o)), key("Space")],
    "select+Tab+Space": lambda o: [select_row(o)]+keys("Tab","Space"),
    "ArrowDown+Space": lambda o: keys("ArrowDown","Space"),
    "Tab+ArrowDown+Space": lambda o: keys("Tab","ArrowDown","Space"),
    "type-e+Space": lambda o: keys("e","Space"),
    "select+Enter": lambda o: [select_row(o), key("Enter")],
    "act": lambda o: [press(o)],
    "act+Space": lambda o: [press(o), key("Space")],
    "select+Space": lambda o: [select_row(o), key("Space")],
    "focus+Space": lambda o: [focus(o), key("Space")],
    "focus+act": lambda o: [focus(o), press(o)],
    "double-act": lambda o: [press(o), press(o)],
    "act+Return": lambda o: [press(o), key("Return")],
    "Space-only": lambda o: [key("Space")],
    "select+act": lambda o: [select_row(o), press(o)],
}

def run_variant(name, fn, dump=False):
    if os.path.exists(OUT):
        os.remove(OUT)
    with open(OUT, "w") as fh:
        proc = subprocess.Popen(
            ["zenity", "--list", "--checklist", "--column=Pick",
             "--column=Choice", "FALSE", "alpha", "FALSE", WANT,
             "FALSE", "omega"], stdout=fh,
            stderr=subprocess.DEVNULL)
    try:
        app = None
        for _ in range(20):
            time.sleep(0.5)
            app = zenity_app()
            if app is not None and find(app, WANT):
                break
        if app is None:
            return {"variant": name, "error": "no zenity app"}
        rows = find(app, WANT)
        info = {"variant": name,
                "rows": [describe(r) for r in rows]}
        if dump:
            info["tree"] = [dict(describe(o), depth=d)
                            for o, d in walk(app)]
        # Prefer a row whose parent has >1 child (the list row)
        row = max(rows, key=lambda r: r.get_child_count())
        info["steps"] = [str(x) for x in fn(row)]
        time.sleep(0.7)
        info["row_after"] = describe(row)
        oks = find(app, "OK")
        info["ok"] = [press(o) for o in oks[:1]]
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.terminate()
        time.sleep(0.3)
        info["stdout"] = open(OUT).read().strip() \
            if os.path.exists(OUT) else None
        info["toggled"] = WANT in (info["stdout"] or "")
        return info
    finally:
        if proc.poll() is None:
            proc.terminate()
            time.sleep(0.5)

def main():
    names = sys.argv[1:] or list(VARIANTS)
    for i, name in enumerate(names):
        print(json.dumps(run_variant(name, VARIANTS[name],
                                     dump=(i == 0)),
                         ensure_ascii=False), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
