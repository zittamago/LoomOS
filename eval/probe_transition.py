#!/usr/bin/env python3
"""1-hop GUI transition probe for setup-pack (dynabook).

Launches an app (default gnome-control-center), snapshots
visible labels, presses each candidate trigger once
(menu/tab/sidebar btn-lnk-chk), records labels that appear
(reveals), then goes back (Escape / re-press / relaunch
state is not restored beyond that).  Emits a declarative
pack with TransitionRule entries -- the GUI transition map
Gemini follow-up 5 ranked first: pack gain so far is
gsettings-native only because the pack had no navigation
knowledge.  Pure diff logic is unit-tested; live GI part
runs in the graphical session / ssh -n with bus env.

Usage: probe_transition.py --out ~/aios-o-packs
       [--app gnome-control-center] [--match 設定]
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.setup_pack import (KnowledgePack, TransitionRule,
                             save_pack)
from setup_probe import drivers_for

def diff_reveals(before, after, trigger, cap=64):
    """Labels in after not in before, minus the trigger."""
    seen = {x.casefold() for x in before}
    out = []
    for label in after:
        if label and label.casefold() not in seen \
                and label.casefold() != trigger.casefold() \
                and label not in out:
            out.append(label)
    return tuple(out[:cap])

def transitions_from(observations):
    """[(trigger_label, kind, before, after)] -> TransitionRules."""
    out = []
    for trigger, kind, before, after in observations:
        reveals = diff_reveals(before, after, trigger)
        if trigger and reveals:
            out.append(TransitionRule(trigger, kind, reveals))
    return tuple(out)

# ---- live part -------------------------------------------------
def _walk(obj):
    yield obj
    try:
        n = obj.get_child_count()
    except Exception:
        return
    for i in range(n):
        c = obj.get_child_at_index(i)
        if c is not None:
            yield from _walk(c)

def _app(match):
    from gi.repository import Atspi
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is not None and match in (app.get_name() or ""):
            return app
    return None

def _labels(app):
    # SHOWING only: hidden Settings panels are present in the
    # AT-SPI tree, so an all-labels diff is always empty.
    from gi.repository import Atspi
    out = []
    for o in _walk(app):
        name = (o.get_name() or "").strip()
        try:
            showing = o.get_state_set().contains(
                Atspi.StateType.SHOWING)
        except Exception:
            showing = False
        if name and showing and name not in out:
            out.append(name)
    return out

_KIND = {"button": "btn", "push button": "btn", "toggle button": "chk",
         "check box": "chk", "menu item": "btn",
         "check menu item": "chk", "link": "lnk",
         "list item": "btn", "page tab": "btn"}

def _triggers(app):
    out, seen = [], set()
    for o in _walk(app):
        role = o.get_role_name() or ""
        name = (o.get_name() or "").strip()
        if not name:
            # Sidebar rows: unnamed list item, label child
            # carries the panel name (Settings probe).
            for c in _walk(o):
                if c is not o and (c.get_name() or "").strip():
                    name = c.get_name().strip()
                    break
        focusable = False
        try:
            from gi.repository import Atspi
            focusable = obj.get_state_set().contains(
                Atspi.StateType.FOCUSABLE)
        except Exception:
            pass
        if (role not in _KIND and not focusable) \
                or not name or name in seen:
            continue
        if any(x in name for x in ("削除", "Delete", "保存",
                                   "Save", "適用", "Apply")):
            continue
        seen.add(name)
        out.append((name, _KIND.get(role, "btn"), o))
    return out

def _press(obj):
    from aios.live import _grab_focus, MutterRemoteDesktopKeySender
    # Sidebar rows: select_child activates the panel;
    # grab_focus+Return reported success without switching
    # (Settings probe, set O).  Try selection first.
    try:
        from gi.repository import Atspi
        parent = obj.get_parent()
        for i in range(parent.get_child_count()):
            if parent.get_child_at_index(i) == obj:
                if Atspi.Selection.select_child(parent, i):
                    return True
    except Exception:
        pass
    try:
        if obj.get_n_actions() > 0:
            return bool(obj.do_action(0))
    except Exception:
        pass
    if _grab_focus(obj):
        try:
            MutterRemoteDesktopKeySender()("Return")
            return True
        except Exception:
            return False
    return False

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--app", default="gnome-control-center")
    ap.add_argument("--match", default="設定")
    ap.add_argument("--max-triggers", type=int, default=24)
    ap.add_argument("--panels", default="",
                    help="id:label,... deep-link each panel and "
                         "record its showing labels as reveals "
                         "for the sidebar trigger label")
    args = ap.parse_args()
    env = dict(os.environ)
    if args.panels:
        observations = []
        base = []
        for spec in args.panels.split(","):
            pid, _, label = spec.partition(":")
            subprocess.run(["pkill", "-f", args.app])
            time.sleep(1)
            proc = subprocess.Popen([args.app, pid], env=env,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            try:
                app = None
                for _ in range(30):
                    time.sleep(0.5)
                    app = _app(args.match) or _app(args.app)
                    if app is not None and _labels(app):
                        break
                time.sleep(1.5)
                after = _labels(app) if app else []
                if not base:
                    base = [x for x in after if x in (
                        "設定", "設定カテゴリ", "メインメニュー")]
                observations.append((label, "btn", base, after))
                print(json.dumps(
                    {"panel": pid, "trigger": label,
                     "reveals": list(diff_reveals(base, after,
                                                  label))},
                    ensure_ascii=False), flush=True)
            finally:
                proc.terminate()
        transitions = transitions_from(observations)
        os.makedirs(args.out, exist_ok=True)
        pack = KnowledgePack(
            pack="gui-transition-probed", app_name=args.match,
            drivers=drivers_for(args.app),
            transitions=transitions)
        save_pack(pack, os.path.join(
            args.out, pack.pack + ".json"))
        print(json.dumps({"pack": pack.pack,
                          "transitions": len(transitions)},
                         ensure_ascii=False))
        return 0
    proc = subprocess.Popen([args.app], env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    observations = []
    try:
        app = None
        for _ in range(30):
            time.sleep(0.5)
            app = _app(args.match) or _app(args.app)
            if app is not None and _labels(app):
                break
        if app is None:
            print(json.dumps({"error": "app not found"}))
            return 1
        time.sleep(1.5)
        base = _labels(app)
        triggers = _triggers(app)[:args.max_triggers]
        print(json.dumps({"base_labels": base,
                          "triggers": [t[0] for t in triggers]},
                         ensure_ascii=False), flush=True)
        for name, kind, _obj in triggers:
            app = _app(args.match) or _app(args.app)
            if app is None:
                break
            before = _labels(app)
            cands = [(n, k, o) for n, k, o in _triggers(app)
                     if n == name]
            if not cands:
                continue
            # Activate window first: ssh-launched Settings is
            # not ACTIVE, Enter goes nowhere (set O probe).
            from aios.live import _grab_focus
            for o in _walk(app):
                if o.get_role_name() in ("frame", "dialog"):
                    _grab_focus(o)
                    break
            time.sleep(0.5)
            ok = _press(cands[0][2])
            time.sleep(1.2)
            app2 = _app(args.match) or _app(args.app)
            after = _labels(app2) if app2 else []
            observations.append((name, kind, before, after))
            print(json.dumps(
                {"trigger": name, "pressed": ok,
                 "reveals": list(diff_reveals(before, after, name))},
                ensure_ascii=False), flush=True)
            # Back out: Escape closes menus/popovers; sidebar
            # panels stay -- next trigger is still reachable.
            try:
                from aios.live import MutterRemoteDesktopKeySender
                MutterRemoteDesktopKeySender()("Escape")
            except Exception:
                pass
            time.sleep(0.5)
    finally:
        proc.terminate()
    transitions = transitions_from(observations)
    os.makedirs(args.out, exist_ok=True)
    pack = KnowledgePack(
        pack="gui-transition-probed", app_name=args.match,
        drivers=drivers_for(args.app), transitions=transitions)
    save_pack(pack, os.path.join(args.out, pack.pack + ".json"))
    print(json.dumps({"pack": pack.pack,
                      "transitions": len(transitions)},
                     ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
