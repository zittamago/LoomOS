"""Set AT: gtk-action dialog arrival + target-row reach,
exploration trajectory log format v1."""
import json
import os
import tempfile
import unittest

from aios.explore import (ExploreNode, explore,
                          exploration_trajectory_records,
                          verify_dialog_arrival,
                          write_exploration_trajectory)
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import GtkActionRule, KnowledgePack

SPEC = ("gtk-action:app.preferences"
        "@org.gnome.Epiphany/org/gnome/Epiphany")
BEFORE = (ExploreNode("メインメニュー", "btn", window="Web"),
          ExploreNode("同期", "chk", state="on", window="Web"))
AFTER = BEFORE + (
    ExploreNode("プライバシー", "sidebar", window="設定"),
    ExploreNode("履歴を保存", "chk", state="on", window="設定"),
    ExploreNode("クッキー", "chk", state="off", window="設定"))


class ArrivalVerifyTest(unittest.TestCase):
    def test_dialog_arrival_and_target_row(self):
        v = verify_dialog_arrival(BEFORE, AFTER, ("履歴",))
        self.assertTrue(v.arrived)
        self.assertEqual(v.new_windows, ("設定",))
        self.assertIn("履歴を保存", v.new_rows)
        self.assertTrue(v.target_reachable)
        self.assertEqual(v.target_rows, ("履歴を保存",))

    def test_no_change_and_label_only_not_arrival(self):
        self.assertFalse(verify_dialog_arrival(BEFORE, BEFORE).arrived)
        changed = BEFORE + (ExploreNode("新しいタブ", "btn",
                                        window="Web"),)
        v = verify_dialog_arrival(BEFORE, changed)
        self.assertFalse(v.arrived)
        self.assertEqual(v.reason, "labels-changed-no-dialog")

    def test_unpressable_target_not_reachable(self):
        after = BEFORE + (ExploreNode(
            "履歴を保存", "chk", pressable=False, window="設定"),)
        v = verify_dialog_arrival(BEFORE, after, ("履歴",))
        self.assertTrue(v.arrived)
        self.assertFalse(v.target_reachable)


class _SeedDriver:
    def __init__(self):
        self.screen = "main"

    def restart(self):
        self.screen = "main"

    def snapshot(self):
        return BEFORE if self.screen == "main" else AFTER

    def act(self, node):
        pass

    def seed_act(self, step):
        self.screen = "prefs"
        return True

    def back(self):
        return False


class TrajectoryFormatTest(unittest.TestCase):
    def test_records_shape_and_no_state_values(self):
        from aios.explore import RouteStep
        result = explore(_SeedDriver(), max_depth=3,
                         seeds=(RouteStep("app.preferences",
                                          "gtk-action"),))
        recs = exploration_trajectory_records(
            result, "web", isolation="none",
            seeds=(RouteStep("app.preferences", "gtk-action"),))
        self.assertEqual([r["type"] for r in recs],
                         ["explore_start"]
                         + ["explore_step"] * len(result.transitions)
                         + ["explore_verdict"])
        self.assertTrue(all(r["v"] == 1 for r in recs))
        verdict = recs[-1]
        self.assertGreaterEqual(verdict["coverage"], 3)
        self.assertIn("履歴を保存", verdict["routes"])
        blob = json.dumps(recs, ensure_ascii=False)
        self.assertNotIn('"on"', blob)
        self.assertNotIn('"off"', blob)

    def test_write_jsonl_roundtrip(self):
        result = explore(_SeedDriver(), max_depth=2)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "explore.jsonl")
            n = write_exploration_trajectory(path, result, "web")
            lines = open(path, encoding="utf-8").read().splitlines()
            self.assertEqual(n, len(lines))
            for line in lines:
                json.loads(line)


def _snap(title="Web", children=()):
    win = Node("w1", "win", title, children=children or (
        Node("b1", "btn", "メインメニュー"),))
    return Snapshot(rev=1, windows=(win,))


class SettleRuleTest(unittest.TestCase):
    PACK = KnowledgePack(pack="web", gtk_actions=(GtkActionRule(
        "app.preferences", "org.gnome.Epiphany",
        "/org/gnome/Epiphany", "preferences", (), "Web"),))
    TASK = "Turn off history in the Web preferences."

    def test_settle_waits_bounded_after_gtk_action(self):
        hit = match_rule(self.TASK, _snap(), packs=(self.PACK,),
                         history=(f"native {SPEC}",),
                         rule_history=("pack-gtk-action",))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "gtk-action-settle")
        self.assertEqual(hit.actions[0].verb, "wait")
        spent = match_rule(
            self.TASK, _snap(), packs=(self.PACK,),
            history=(f"native {SPEC}", "wait 1200", "wait 1200"),
            rule_history=("pack-gtk-action", "gtk-action-settle",
                          "gtk-action-settle"))
        self.assertTrue(spent is None
                        or spent.rule != "gtk-action-settle")

    def test_no_settle_once_dialog_arrived(self):
        snap = _snap("Web の設定", children=(
            Node("c1", "chk", "履歴を保存", checked=True),))
        hit = match_rule(self.TASK, snap, packs=(self.PACK,),
                         history=(f"native {SPEC}",),
                         rule_history=("pack-gtk-action",))
        self.assertTrue(hit is None
                        or hit.rule != "gtk-action-settle")


if __name__ == "__main__":
    unittest.main()
