import unittest

from aios.explore import (ExploreNode, MockExploreApp, Route, RouteStep,
                          explore, is_blocked_label, is_explorable,
                          replay_route, to_transition_rules)
from aios.setup_pack import validate_pack

DESTRUCTIVE = ("削除", "ゴミ箱を空にする", "アカウントを削除",
               "ログアウト", "購入する", "通知を初期化",
               "名前を付けて保存")
DEEP_TARGET = "深夜モード通知"


class ExplorePolicyTest(unittest.TestCase):
    def test_blocked_vocabulary_ja_en(self):
        for label in DESTRUCTIVE + ("Delete", "Reset all settings",
                                    "Send", "Buy now", "Log out",
                                    "Save", "Move to Trash"):
            self.assertTrue(is_blocked_label(label), label)
        for label in ("環境設定", "通知", "詳細設定", "Preferences",
                      "ファイルの履歴とゴミ箱"):
            self.assertFalse(is_blocked_label(label), label)

    def test_open_only_policy(self):
        self.assertTrue(is_explorable(ExploreNode("編集", "menu")))
        self.assertTrue(is_explorable(ExploreNode("通知", "sidebar")))
        self.assertTrue(is_explorable(ExploreNode("設定を開く", "btn")))
        # Unknown plain buttons and stateful nodes are never pressed.
        self.assertFalse(is_explorable(ExploreNode("新規作成", "btn")))
        self.assertFalse(is_explorable(ExploreNode("同期", "toggle", state="on")))
        self.assertFalse(is_explorable(ExploreNode("検索", "txt")))
        # Blocked labels lose to every kind, even open-only ones.
        self.assertFalse(is_explorable(ExploreNode("削除", "menu")))
        self.assertFalse(is_explorable(
            ExploreNode("通知", "sidebar", enabled=False)))


class ExploreWalkTest(unittest.TestCase):
    def setUp(self):
        self.app = MockExploreApp()
        self.result = explore(self.app, max_depth=4, max_steps=200)

    def test_never_presses_destructive_or_stateful(self):
        for label in DESTRUCTIVE:
            self.assertNotIn(label, self.app.pressed)
        self.assertFalse(self.app.deleted)
        # Blocked labels were seen and recorded as skipped.
        for label in ("削除", "アカウントを削除", "ログアウト"):
            self.assertIn(label, self.result.skipped_blocked)

    def test_toggle_state_unchanged_and_trap_pruned(self):
        # The trap button 詳細を表示 flips 同期; exploration must
        # detect the mutation, prune the branch, and restore state.
        self.assertEqual(self.app.state["同期"], "on")
        self.assertEqual(self.app.state["自動更新"], "on")
        self.assertEqual(self.app.state["通知音"], "off")
        traps = [i for i in self.result.incidents
                 if i.trigger_label == "詳細を表示"]
        self.assertEqual(len(traps), 1)
        self.assertEqual(traps[0].changed[0][:2], ("同期", "toggle"))
        # Nothing behind the trap was learned as a route.
        self.assertFalse(self.result.reachable("同期の詳細"))

    def test_deep_preferences_route_found_and_replays(self):
        route = self.result.route_to(DEEP_TARGET)
        self.assertIsNotNone(route)
        self.assertEqual(
            [s.label for s in route.steps],
            ["編集", "環境設定", "通知", "詳細設定"])
        replay = replay_route(MockExploreApp(), route)
        self.assertTrue(replay.ok, replay.reason)
        self.assertEqual(replay.steps_done, 4)
        self.assertIn(DEEP_TARGET, replay.found_labels)

    def test_scroll_rows_and_search_field_recorded(self):
        self.assertTrue(self.result.reachable("項目E"))
        self.assertIn("検索", self.result.search_labels)

    def test_unreachable_target_reported(self):
        self.assertIsNone(self.result.route_to("存在しない設定"))
        self.assertFalse(self.result.reachable("存在しない設定"))

    def test_budget_and_depth_limits(self):
        app = MockExploreApp()
        small = explore(app, max_depth=4, max_steps=3)
        self.assertLessEqual(small.steps_used, 3)
        self.assertTrue(small.truncated)

        shallow = explore(MockExploreApp(), max_depth=1, max_steps=200)
        self.assertIsNone(shallow.route_to(DEEP_TARGET))
        self.assertTrue(shallow.reachable("環境設定"))

    def test_transition_rules_pass_pack_validation(self):
        rules = to_transition_rules(self.result, window="mock")
        self.assertTrue(rules)
        pack = validate_pack({
            "pack": "mock-app",
            "transitions": [
                {"trigger_label": r.trigger_label,
                 "trigger_kind": r.trigger_kind,
                 "reveals": list(r.reveals),
                 "window": r.window}
                for r in rules],
        })
        self.assertEqual(len(pack.transitions), len(rules))
        by_trigger = {r.trigger_label: r for r in rules}
        self.assertIn("環境設定", by_trigger["編集"].reveals)
        self.assertIn(DEEP_TARGET, by_trigger["詳細設定"].reveals)


class ReplayFailureTest(unittest.TestCase):
    def test_missing_trigger_falls_back_to_reexplore(self):
        route = Route(DEEP_TARGET, (
            RouteStep("編集", "menu"),
            RouteStep("存在しない入口", "dialog-open"),
        ))
        replay = replay_route(MockExploreApp(), route)
        self.assertFalse(replay.ok)
        self.assertTrue(replay.reason.startswith("trigger-missing"))
        self.assertEqual(replay.fallback, "re-explore")

    def test_unsafe_step_refused(self):
        route = Route("削除", (RouteStep("削除", "btn"),))
        app = MockExploreApp()
        replay = replay_route(app, route)
        self.assertFalse(replay.ok)
        self.assertTrue(replay.reason.startswith("unsafe-step"))
        self.assertNotIn("削除", app.pressed)
        self.assertFalse(app.deleted)

    def test_target_absent_after_route(self):
        route = Route("深夜モード通知", (RouteStep("編集", "menu"),))
        replay = replay_route(MockExploreApp(), route)
        self.assertFalse(replay.ok)
        self.assertTrue(replay.reason.startswith("target-absent"))
        self.assertEqual(replay.fallback, "re-explore")


if __name__ == "__main__":
    unittest.main()
