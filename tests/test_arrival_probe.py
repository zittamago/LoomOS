"""Cheap arrival probes + isolated lightweight exploration +
actionability fallback (Gemini explore review 2026-12-18)."""
import unittest

from aios.arrival_probe import (cheap_snapshot_candidates,
                                explore_lightweight,
                                isolation_command,
                                merge_candidates,
                                offscreen_candidates,
                                parse_gtk_actions, parse_gtk_menus)
from aios.explore import MockExploreApp
from aios.live import Candidate, _do_action
from aios.actions import ActionError


class GtkActionsTest(unittest.TestCase):
    def test_describe_all_enabled_only_and_kinds(self):
        payload = {
            "preferences": (True, "", []),
            "quit": (True, "", []),
            "delete-item": (True, "", []),
            "context-only": (False, "", []),
            "new-window": (True, "", []),
        }
        cands = parse_gtk_actions(payload, scope="app")
        by_label = {c.label: c for c in cands}
        self.assertNotIn("context-only", by_label)   # disabled dropped
        self.assertEqual(by_label["preferences"].kind, "preferences")
        self.assertEqual(by_label["preferences"].action_id,
                         "app.preferences")
        self.assertTrue(by_label["preferences"].safe)
        self.assertFalse(by_label["quit"].safe)
        self.assertFalse(by_label["delete-item"].safe)

    def test_bad_payload_empty(self):
        self.assertEqual(parse_gtk_actions(None), ())
        self.assertEqual(parse_gtk_actions([1, 2]), ())


class GtkMenusTest(unittest.TestCase):
    def test_flatten_mnemonics_submenu_and_dedupe(self):
        menus = {0: [[
            {"label": "_Preferences", "action": "app.preferences"},
            {"label": "設定(_P)", "action": "app.preferences"},
            {"label": "表示", "submenu": 1},
            {"label": "削除", "action": "app.delete"},
            {"label": "検索", "action": "win.search"},
        ]], 1: [[{"label": "_Preferences",
                   "action": "app.preferences"}]]}
        cands = parse_gtk_menus(menus)
        labels = [c.label for c in cands]
        self.assertEqual(labels.count("Preferences"), 1)
        prefs = next(c for c in cands if c.label == "Preferences")
        self.assertEqual(prefs.kind, "preferences")
        self.assertEqual(prefs.action_id, "app.preferences")
        view = next(c for c in cands if c.label == "表示")
        self.assertEqual(view.kind, "menu")
        delete = next(c for c in cands if c.label == "削除")
        self.assertFalse(delete.safe)


class SnapshotCandidatesTest(unittest.TestCase):
    def test_hamburger_prefs_search_and_shortcut(self):
        nodes = [
            {"label": "Web", "kind": "win"},
            {"label": "メインメニュー", "kind": "btn"},
            {"label": "環境設定", "kind": "btn"},
            {"label": "検索", "kind": "txt"},
            {"label": "削除", "kind": "btn"},
        ]
        cands = cheap_snapshot_candidates(nodes)
        kinds = {(c.label, c.kind) for c in cands}
        self.assertIn(("メインメニュー", "menu"), kinds)
        self.assertIn(("環境設定", "preferences"), kinds)
        self.assertIn(("検索", "search"), kinds)
        self.assertIn(("Preferences shortcut", "shortcut"), kinds)

    def test_no_window_no_shortcut(self):
        cands = cheap_snapshot_candidates(
            [{"label": "環境設定", "kind": "btn"}])
        self.assertNotIn("shortcut", {c.kind for c in cands})


class OffscreenTest(unittest.TestCase):
    def test_not_showing_stateful_only(self):
        raw = [
            {"name": "自動更新", "role": "switch",
             "states": ["visible", "focusable"]},
            {"name": "表示中", "role": "switch",
             "states": ["visible", "showing"]},
            {"name": "見出し", "role": "label", "states": ["visible"]},
        ]
        cands = offscreen_candidates(raw)
        self.assertEqual([c.label for c in cands], ["自動更新"])
        self.assertEqual(cands[0].kind, "offscreen")


class IsolationTest(unittest.TestCase):
    def test_wraps_session_network_and_home(self):
        cmd, env = isolation_command(["epiphany", "about:blank"],
                                     "/tmp/disposable-home")
        self.assertEqual(cmd[:2], ["dbus-run-session", "--"])
        self.assertIn("bwrap", cmd)
        self.assertIn("--unshare-net", cmd)
        self.assertEqual(cmd[-2:], ["epiphany", "about:blank"])
        self.assertEqual(env["HOME"], "/tmp/disposable-home")
        self.assertTrue(env["XDG_CONFIG_HOME"].startswith(
            "/tmp/disposable-home"))

    def test_refuses_shell_string_and_relative_home(self):
        with self.assertRaises(ValueError):
            isolation_command("epiphany about:blank", "/tmp/h")
        with self.assertRaises(ValueError):
            isolation_command(["epiphany"], "relative/home")


class LightweightExploreTest(unittest.TestCase):
    def test_depth_clamped_2_to_3_and_budget_reported(self):
        app = MockExploreApp()
        out = explore_lightweight(app, max_depth=9, max_steps=60,
                                  budget_s=60.0)
        self.assertEqual(out.depth, 3)
        self.assertFalse(out.over_budget)
        self.assertFalse(app.deleted)
        # Depth 3 still reaches the preferences dialog labels.
        self.assertTrue(out.result.reachable("環境設定"))

    def test_merge_dedupes_and_safe_first(self):
        a = parse_gtk_actions({"preferences": (True, "", []),
                               "quit": (True, "", [])})
        b = cheap_snapshot_candidates(
            [{"label": "W", "kind": "win"},
             {"label": "環境設定", "kind": "btn"}])
        merged = merge_candidates(a, b)
        self.assertTrue(merged[0].safe)
        self.assertFalse(merged[-1].safe)


class _RefusingObj:
    def __init__(self, grab=True):
        self.grab = grab
        self.grabbed = 0

    def do_action(self, index):
        return False          # AT-SPI refuses the press

    def grab_focus(self):
        self.grabbed += 1
        return self.grab


def _cand(obj, role="switch", states=("focusable", "showing")):
    return Candidate(kind="chk", name="自動更新", role=role, obj=obj,
                     states=frozenset(states), n_actions=1,
                     actions=("toggle",))


class ActionabilityFallbackTest(unittest.TestCase):
    def test_refused_toggle_falls_back_to_focus_space(self):
        keys = []
        _do_action(_cand(_RefusingObj()), key_sender=keys.append)
        self.assertEqual(keys, ["Space"])

    def test_refused_button_falls_back_to_focus_enter(self):
        keys = []
        cand = _cand(_RefusingObj(), role="push button")
        object.__setattr__(cand, "kind", "btn")
        object.__setattr__(cand, "actions", ("click",))
        _do_action(cand, key_sender=keys.append)
        self.assertEqual(keys, ["Enter"])

    def test_refused_and_unfocusable_still_raises_no_blind_key(self):
        keys = []
        cand = _cand(_RefusingObj(grab=False))
        with self.assertRaises(ActionError):
            _do_action(cand, key_sender=keys.append,
                       focus_probe=lambda: ())
        self.assertNotIn("Space", keys)  # walk Tabs only, never blind

    def test_refused_without_key_sender_raises(self):
        with self.assertRaises(ActionError):
            _do_action(_cand(_RefusingObj()))


if __name__ == "__main__":
    unittest.main()
