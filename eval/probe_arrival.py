#!/usr/bin/env python3
"""Cheap arrival probes + isolated lightweight exploration (dynabook).

Gemini explore review 2026-12-18, steps 2-3: static
org.gtk.Actions / org.gtk.Menus fetch, hamburger/preferences/
search detection, AT-SPI offscreen scan, then depth 2-3 open-only
exploration.  With --isolated the probe re-execs itself under
dbus-run-session + bwrap --unshare-net with a disposable HOME (a disposable
profile alone does not isolate single-instance apps or network
side effects); Wayland/XDG_RUNTIME_DIR are preserved so the app
still displays and registers on the private AT-SPI bus.

Usage (graphical session env):
  probe_arrival.py --app epiphany --match Web \
      --argv "epiphany about:blank" --isolated \
      --bus-name org.gnome.Epiphany \
      --object-path /org/gnome/Epiphany \
      --out ~/aios-ar-packs --app-version "rpm -q epiphany output"
Emits one JSON line: candidates, coverage, transitions, routes,
incidents, steps, elapsed, isolation.  --out also writes a
KnowledgePack whose transitions are the probe-verified hops.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.arrival_probe import (cheap_snapshot_candidates,  # noqa: E402
                                explore_lightweight,
                                gtk_action_rules,
                                isolation_command,
                                merge_candidates,
                                offscreen_candidates,
                                parse_gtk_actions, parse_gtk_menus,
                                seed_steps)
from aios.explore import (ExploreNode, to_transition_rules,  # noqa: E402
                          verify_dialog_arrival,
                          write_exploration_trajectory)
from aios.setup_pack import KnowledgePack, save_pack  # noqa: E402
from setup_probe import drivers_for  # noqa: E402

_ROLE_KIND = {
    "menu": "menu", "menu item": "dialog-open",
    "check menu item": "chk", "page tab": "tab",
    "list item": "sidebar", "tree item": "sidebar",
    "push button": "btn", "toggle button": "chk",
    "check box": "chk", "switch": "chk", "radio button": "chk",
    "entry": "txt", "search entry": "txt", "combo box": "sel",
    "link": "lnk", "scroll bar": "scr",
}


def _walk(obj):
    yield obj
    try:
        n = obj.get_child_count()
    except Exception:
        return
    for i in range(min(n, 400)):
        c = obj.get_child_at_index(i)
        if c is not None:
            yield from _walk(c)


def _find_app(match):
    from gi.repository import Atspi
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is not None and match.casefold() in \
                (app.get_name() or "").casefold():
            return app
    return None


def _raw_nodes(app):
    """Nodes with owning top-level window (popover/dialog = own
    screen, set AS).  Children of the app object are its
    windows/frames/dialogs; a hamburger popover or preferences
    dialog appearing there is a separate screen, not merged
    into the main window."""
    out = []

    def walk(obj, window):
        try:
            states = [s.value_nick for s in
                      obj.get_state_set().get_states()]
        except Exception:
            states = []
        role = (obj.get_role_name() or "").lower()
        name = (obj.get_name() or "").strip()
        if role in ("frame", "window", "dialog", "alert",
                    "popover", "menu"):
            window = (name or role, role)
        out.append({"name": name, "role": role, "states": states,
                    "obj": obj,
                    "window": window[0] if isinstance(window, tuple)
                    else window,
                    "window_role": window[1]
                    if isinstance(window, tuple) else ""})
        try:
            n = obj.get_child_count()
        except Exception:
            return
        for i in range(min(n, 400)):
            c = obj.get_child_at_index(i)
            if c is not None:
                walk(c, window)

    walk(app, ("", ""))
    return out


class AtspiExploreDriver:
    """ExploreDriver over the live AT-SPI tree (open-only).

    act() is do_action only: inside the isolated session there is
    no Mutter RemoteDesktop key sender (that lives on the main
    session bus), and AT-SPI generate_keyboard_event is a Wayland
    no-op, so focusable n_actions=0 rows are honestly reported
    pressable=False instead of pretending a press happened.
    """

    def __init__(self, argv, match, settle=1.2,
                 bus_name="", object_path=""):
        self.argv = argv
        self.match = match
        self.settle = settle
        self.proc = None
        self.bus_name = bus_name
        self.object_path = object_path
        self.seed_log = []
        self.arrivals = []   # ArrivalVerification dicts (set AT)
        self.target_labels = ()

    def restart(self):
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
            self.proc = None
            time.sleep(0.5)
        self.proc = subprocess.Popen(
            self.argv, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)
        deadline = time.time() + 20
        while time.time() < deadline:
            if _find_app(self.match) is not None:
                break
            time.sleep(0.5)
        time.sleep(self.settle)

    def _all_raw(self):
        """Matched app nodes + dialog/popover windows of other
        AT-SPI apps (set AS: preferences dialog / hamburger
        popover may register as a separate screen outside the
        matched app object; AR snapshot missed it entirely)."""
        app = _find_app(self.match)
        if app is None:
            return []
        out = _raw_nodes(app)
        try:
            from gi.repository import Atspi
            desk = Atspi.get_desktop(0)
            for i in range(desk.get_child_count()):
                other = desk.get_child_at_index(i)
                if other is None or other == app:
                    continue
                for raw in _raw_nodes(other):
                    if raw.get("window_role") in (
                            "dialog", "alert", "popover"):
                        out.append(raw)
        except Exception:
            pass
        return out

    def snapshot(self):
        nodes = []
        for raw in self._all_raw():
            if "showing" not in raw["states"] or not raw["name"]:
                continue
            kind = _ROLE_KIND.get(raw["role"])
            if kind is None:
                continue
            try:
                n_actions = raw["obj"].get_n_actions()
            except Exception:
                n_actions = 0
            state = ""
            if kind == "chk":
                state = "on" if "checked" in raw["states"] else "off"
            # Hamburger focus press (set AS): a focusable
            # n_actions=0 toggle/button is pressable via
            # grab_focus + Space/Enter (proven-focus path);
            # AR skipped it as pressable=False and learned
            # nothing.  Stateful kinds stay unpressed by
            # explore policy regardless.
            focusable = "focusable" in raw["states"]
            nodes.append(ExploreNode(
                raw["name"], kind,
                pressable=n_actions > 0 or focusable,
                enabled="enabled" in raw["states"] or
                "sensitive" in raw["states"], state=state,
                window=raw.get("window", "")))
        return tuple(nodes)

    def act(self, node):
        for raw in self._all_raw():
            if raw["name"] == node.label and \
                    _ROLE_KIND.get(raw["role"]) == node.kind and \
                    "showing" in raw["states"]:
                obj = raw["obj"]
                try:
                    if obj.get_n_actions() > 0:
                        obj.do_action(0)
                    elif "focusable" in raw["states"]:
                        # Focus press: grab focus, verify it
                        # landed, then Space.  Never blind:
                        # if focus did not land, no key.
                        from gi.repository import Atspi
                        if obj.grab_focus():
                            time.sleep(0.3)
                            states = [x.value_nick for x in
                                      obj.get_state_set()
                                      .get_states()]
                            if "focused" in states:
                                Atspi.generate_keyboard_event(
                                    65, None,
                                    Atspi.KeySynthType.PRESSRELEASE)
                except Exception:
                    pass
                break
        time.sleep(self.settle)

    def seed_act(self, step):
        """Activate a cheap-probe gtk-action seed (app.preferences).

        org.gtk.Actions.Activate on the app object -- the same
        call runtime pack-gtk-action makes via gdbus.  Only
        preferences-family names reach here (seed_steps +
        explore guard).  Returns True if the call was made.
        """
        if not self.bus_name or not self.object_path:
            return False
        # Set AT: capture BEFORE activation.  AS captured the
        # label set after the gdbus call, so the arrival diff
        # was empty by construction and dialog arrival could
        # never be verified.
        before = self.snapshot()
        name = step.label.split(".", 1)[1]
        try:
            from gi.repository import Gio, GLib
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call_sync(
                self.bus_name, self.object_path,
                "org.gtk.Actions", "Activate",
                GLib.Variant("(sava{sv})", (name, [], {})),
                None, Gio.DBusCallFlags.NONE, 3000, None)
        except Exception as exc:  # noqa: BLE001
            print(f"seed_act {step.label} failed: {exc}",
                  file=sys.stderr)
            return False
        self.seed_log.append(step.label)
        deadline = time.time() + 6
        verdict = verify_dialog_arrival(
            before, self.snapshot(), self.target_labels)
        while not verdict.arrived and time.time() < deadline:
            time.sleep(0.5)
            verdict = verify_dialog_arrival(
                before, self.snapshot(), self.target_labels)
        time.sleep(self.settle)
        verdict = verify_dialog_arrival(
            before, self.snapshot(), self.target_labels)
        self.arrivals.append({"seed": step.label,
                              **verdict.to_dict()})
        return True

    def back(self):
        return False     # restart-replay BFS does not need back

    def close(self):
        if self.proc is not None:
            self.proc.terminate()
            self.proc = None


def fetch_gtk_static(bus_name, object_path):
    """org.gtk.Actions.DescribeAll + org.gtk.Menus.Start, or {}.

    Failure (non-GTK app, no exported menus) is data, not an
    error: cheap probes degrade to snapshot/offscreen only.
    """
    if not bus_name or not object_path:
        return {}, {}
    # Each interface separately: GTK4 apps often export Actions
    # but not Menus at the app object (Calendar probe 2026-12-18),
    # and one failure must not discard the other.
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    actions_payload, menus_payload = {}, {}
    try:
        r = bus.call_sync(
            bus_name, object_path, "org.gtk.Actions", "DescribeAll",
            None, None, Gio.DBusCallFlags.NONE, 3000, None)
        actions_payload = r.unpack()[0] if r else {}
    except Exception as exc:  # noqa: BLE001 - probe degradation
        print(f"gtk-actions unavailable: {exc}", file=sys.stderr)
    try:
        r = bus.call_sync(
            bus_name, object_path, "org.gtk.Menus", "Start",
            GLib.Variant("(au)", ([0, 1, 2, 3],)),
            None, Gio.DBusCallFlags.NONE, 3000, None)
        menus_payload = r.unpack()[0] if r else {}
    except Exception as exc:  # noqa: BLE001 - probe degradation
        print(f"gtk-menus unavailable: {exc}", file=sys.stderr)
    return actions_payload, menus_payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--match", required=True)
    ap.add_argument("--window-hint", default="",
                    help="runtime window title hint for pack "
                         "gtk_actions (default: --match)")
    ap.add_argument("--argv", required=True)
    ap.add_argument("--bus-name", default="")
    ap.add_argument("--object-path", default="")
    ap.add_argument("--app-version", default="")
    ap.add_argument("--out", default=None)
    ap.add_argument("--depth", type=int, default=3)
    ap.add_argument("--max-steps", type=int, default=60)
    ap.add_argument("--target-label", action="append", default=[],
                    help="target-row label fragment to verify "
                         "reachable after gtk-action arrival")
    ap.add_argument("--trajectory-out", default=None,
                    help="append exploration trajectory JSONL "
                         "(format v1) to this path")
    ap.add_argument("--isolated", action="store_true")
    ap.add_argument("--inner", action="store_true",
                    help="already inside isolation (re-exec guard)")
    args = ap.parse_args()

    isolation = "none"
    if args.isolated and not args.inner:
        home = tempfile.mkdtemp(prefix="aios-explore-home-")
        inner = [sys.executable, os.path.abspath(__file__)] + \
            [a for a in sys.argv[1:] if a != "--isolated"] + ["--inner"]
        cmd, env = isolation_command(inner, home)
        full_env = dict(os.environ)
        full_env.update(env)
        # Preserve compositor access; cut only bus + network.
        for k in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_RUNTIME_DIR"):
            if k in os.environ:
                full_env[k] = os.environ[k]
        proc = subprocess.run(cmd, env=full_env, timeout=300)
        return proc.returncode
    if args.inner:
        isolation = "dbus-run-session+bwrap-unshare-net+disposable-home"
        # D-Bus activation of org.a11y.Bus is permission-denied
        # inside bwrap (dynabook probe 2026-12-18); start the
        # launcher directly so the private AT-SPI registry exists
        # before any Atspi import aborts the process.
        subprocess.Popen(
            ["/usr/libexec/at-spi-bus-launcher",
             "--launch-immediately"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)

    argv = shlex.split(args.argv)
    driver = AtspiExploreDriver(argv, args.match,
                                bus_name=args.bus_name,
                                object_path=args.object_path)
    driver.target_labels = tuple(args.target_label)
    try:
        driver.restart()
        app = _find_app(args.match)
        raw = _raw_nodes(app) if app is not None else []
        snap_nodes = [{"label": r["name"], "kind": _ROLE_KIND.get(
            r["role"], r["role"])} for r in raw
            if "showing" in r["states"]]
        snap_nodes.append({"label": args.match, "kind": "win"})
        actions_payload, menus_payload = fetch_gtk_static(
            args.bus_name, args.object_path)
        candidates = merge_candidates(
            parse_gtk_actions(actions_payload),
            parse_gtk_menus(menus_payload),
            cheap_snapshot_candidates(snap_nodes),
            offscreen_candidates(raw))
        seeds = seed_steps(candidates)
        light = explore_lightweight(
            driver, max_depth=args.depth,
            max_steps=args.max_steps, budget_s=60.0,
            seeds=seeds)
        result = light.result
        transitions = to_transition_rules(result, window=args.match)
        report = {
            "app": args.app, "isolation": isolation,
            "candidates": [vars(c) for c in candidates],
            "coverage_labels": len(result.routes),
            "screens": len(result.screens),
            "transitions": len(result.transitions),
            "pack_transitions": len(transitions),
            "incidents": [vars(i) for i in result.incidents],
            "skipped_blocked": list(result.skipped_blocked),
            "steps_used": result.steps_used,
            "truncated": result.truncated,
            "depth": light.depth,
            "elapsed_s": round(light.elapsed_s, 2),
            "over_budget": light.over_budget,
            "gtk_static": bool(actions_payload or menus_payload),
            "seeds": [s.label for s in seeds],
            "seed_log": driver.seed_log,
            "arrivals": driver.arrivals,
            "dialog_arrived": any(a["arrived"]
                                  for a in driver.arrivals),
            "target_row_reachable": any(
                a["target_reachable"] for a in driver.arrivals),
            "window_screens": [[w, list(labels)] for w, labels
                               in result.window_screens],
        }
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            slug = "".join(c if c.isalnum() else "-"
                           for c in args.app.lower()).strip("-")
            pack = KnowledgePack(
                pack=slug, app_name=args.app,
                app_versions=args.app_version,
                drivers=drivers_for(args.app),
                transitions=transitions,
                gtk_actions=gtk_action_rules(
                    candidates, result, args.bus_name,
                    args.object_path,
                    window=args.window_hint or args.match))
            save_pack(pack, os.path.join(args.out, f"{slug}.json"))
            report["pack"] = os.path.join(args.out, f"{slug}.json")
            report["pack_gtk_actions"] = [
                vars(g) for g in pack.gtk_actions]
        if args.trajectory_out:
            report["trajectory_lines"] = \
                write_exploration_trajectory(
                    args.trajectory_out, result, args.app,
                    isolation=isolation, seeds=seeds)
            report["trajectory_out"] = args.trajectory_out
        print(json.dumps(report, ensure_ascii=False))
        return 0
    finally:
        driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
