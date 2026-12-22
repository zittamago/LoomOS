"""Set BF: empty-snapshot app identification + tab press
verification.

BE: Web/Maps snapshots stayed empty/not-ready, no window
title ever matched the gtk-action seed hint, seed fired 0;
Anthy/Chewing notebook tabs were pressed with no signal
whether the tab actually switched.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.atspi import convert
from aios.live import Candidate, _do_action
from aios.actions import ActionError
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.serialize import to_lines
from aios.setup_pack import validate_pack


def _raw_app(name, children=()):
    return {"role": "application", "name": name, "states": [],
            "children": list(children)}


class EmptyIdentityConvert(unittest.TestCase):
    def test_matching_app_named_when_no_window(self):
        snap, stats = convert(
            [_raw_app("epiphany"), _raw_app("gnome-contacts")],
            app=("epiphany", "Web", "ウェブ"),
            window_title=("Web", "ウェブ", "Preferences", "設定"))
        self.assertEqual(snap.readiness, "no-window")
        self.assertEqual(snap.apps, ("epiphany",))
        self.assertEqual(stats.apps, ("epiphany",))
        self.assertIn("!apps: epiphany", to_lines(snap))

    def test_background_apps_not_named(self):
        # Provider stubs for non-matching apps must not leak:
        # a seed for a merely-running app would be wrong-app.
        snap, _ = convert(
            [_raw_app("gnome-contacts"), _raw_app("gnome-maps")],
            app=("epiphany", "Web"),
            window_title=("Web", "Preferences"))
        self.assertEqual(snap.apps, ())

    def test_shell_only_window_keeps_app(self):
        win = {"role": "frame", "name": "", "app": "gnome-maps",
               "states": ["showing", "visible", "enabled"],
               "children": [{
                   "role": "push button", "name": "閉じる",
                   "states": ["showing", "visible", "enabled"],
                   "n_actions": 1, "actions": ["click"],
                   "children": []}]}
        snap, _ = convert([_raw_app("gnome-maps", [win])],
                          app=("gnome-maps", "Maps", "マップ"),
                          window_title=("Maps", "マップ"))
        self.assertEqual(snap.readiness, "shell-only")
        self.assertIn("gnome-maps", snap.apps)


def _seed_pack():
    return validate_pack({"pack": "web", "gtk_actions": [{
        "action_id": "app.preferences",
        "bus_name": "org.gnome.Epiphany",
        "object_path": "/org/gnome/Epiphany",
        "window": "ウェブ"}]})


class EmptyIdentityRules(unittest.TestCase):
    def test_seed_fires_on_app_identity_no_title(self):
        snap = Snapshot(rev=1, windows=(), readiness="no-window",
                        apps=("epiphany",))
        hit = match_rule(
            "Turn on bottom url bar in the Web preferences.",
            snap, packs=[_seed_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "pack-gtk-action")

    def test_seed_blocked_for_other_app_identity(self):
        snap = Snapshot(rev=1, windows=(), readiness="no-window",
                        apps=("gnome-contacts",))
        hit = match_rule(
            "Turn on bottom url bar in the Web preferences.",
            snap, packs=[_seed_pack()])
        self.assertTrue(hit is None
                        or hit.rule != "pack-gtk-action")

    def test_negative_proof_by_app_vs_schema(self):
        pack = validate_pack({"pack": "web", "dialog_pages": [{
            "page_label": "Web", "entries": [], "negatives": [],
            "window": "ウェブ",
            "negative_rows": [{"key": "sync history initial",
              "schema": "org.gnome.Epiphany.sync",
              "key_name": "sync-history-initial"}]}]})
        snap = Snapshot(rev=1, windows=(), readiness="no-window",
                        apps=("epiphany",))
        hit = match_rule(
            "Turn off sync history initial in the Web "
            "preferences.", snap, packs=[pack])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-negative")
        other = Snapshot(rev=1, windows=(),
                         readiness="no-window",
                         apps=("gnome-contacts",))
        hit = match_rule(
            "Turn off sync history initial in the Web "
            "preferences.", other, packs=[pack])
        self.assertTrue(hit is None
                        or hit.rule != "dialog-negative")


class _TabObj:
    def __init__(self, select_on=(), grab=True):
        self.states = {"showing", "visible", "enabled"}
        self.select_on = set(select_on)
        self.grab = grab
        self.actions_done = []

    def get_state_names(self):
        return sorted(self.states)

    def do_action(self, index):
        self.actions_done.append(index)
        if "do_action" in self.select_on:
            self.states.add("selected")
        return True

    def grab_focus(self):
        if self.grab:
            self.states.add("focused")
        return self.grab

    def get_parent(self):
        return None


def _tab(obj):
    return Candidate(kind="btn", name="詳細", role="page tab",
                     obj=obj, n_actions=1, actions=("click",),
                     states=frozenset(
                         {"showing", "visible", "enabled"}))


class TabPressVerification(unittest.TestCase):
    def test_verified_primary_press(self):
        obj = _TabObj(select_on=("do_action",))
        _do_action(_tab(obj), key_sender=lambda k: None)
        self.assertEqual(obj.actions_done, [0])

    def test_unverified_press_falls_back_to_focus_space(self):
        obj = _TabObj()
        keys = []

        def sender(key):
            keys.append(key)
            if key == "Space":
                obj.states.add("selected")
        # Primary do_action succeeds but does not select.
        # Set BS: the fallback grab must prove focus landed
        # before Space is sent (a lying grab no longer gets
        # a blind key); grab adds focused, Space selects.
        obj.grab = True
        _do_action(_tab(obj), key_sender=sender)
        self.assertEqual(keys, ["Space"])
        self.assertIn("selected", obj.states)

    def test_unverified_press_raises_not_silent(self):
        obj = _TabObj()
        obj.grab_focus = lambda: True   # focus never lands
        with self.assertRaises(ActionError):
            _do_action(_tab(obj), key_sender=lambda k: None,
                       focus_probe=lambda: ())

    def test_already_selected_tab_is_noop(self):
        obj = _TabObj()
        obj.states.add("selected")
        _do_action(_tab(obj), key_sender=lambda k: None)
        self.assertEqual(obj.actions_done, [])


if __name__ == "__main__":
    unittest.main()
