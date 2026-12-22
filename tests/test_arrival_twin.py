"""Post-AF: arrival/menu reopen loop + same-name chk twin.

AD-AF measured arrival reopening the menu after the prefs
item press (Sysmon/Papers/Maps/Files/Simple Scan) and the
Text Editor ambiguous same-label chk twin refusing live.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.live import flatten_candidates, resolve  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402

TASK = ("Turn on logarithmic scale in the System Monitor "
        "preferences.")


def snap(*nodes, title="システムモニター"):
    return Snapshot(rev=1, windows=(
        Node("w1", "win", title, focused=True,
             children=nodes),))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class ArrivalLoop(unittest.TestCase):
    def test_no_reopen_after_item_press_waits_once(self):
        s = snap(Node("c1", "chk", "メインメニュー",
                      checked=False),
                 Node("b1", "btn", "プロセス"))
        hit = match_rule(TASK, s,
                         history=["chk c1 on", "act b9"],
                         rule_history=["generic-menu-open",
                                       "menu-item"])
        self.assertEqual(lines(hit), ["wait 1500"])
        hit = match_rule(TASK, s,
                         history=["chk c1 on", "act b9",
                                  "wait 1500"],
                         rule_history=["generic-menu-open",
                                       "menu-item",
                                       "preferences-arrival"])
        self.assertTrue(hit is None or all(
            "ctrl+," not in x and "chk c1" not in x
            for x in lines(hit)), lines(hit))

    def test_reopened_menu_closed_not_repressed(self):
        s = snap(Node("c1", "chk", "メインメニュー",
                      checked=True),
                 Node("b2", "btn", "設定(R)"),
                 Node("b3", "btn", "終了(Q)"))
        hit = match_rule(TASK, s,
                         history=["chk c1 on", "act b2"],
                         rule_history=["menu-item"])
        self.assertEqual(lines(hit), ["key Escape"])

    def test_arrival_total_cap(self):
        s = snap(Node("c1", "chk", "メインメニュー",
                      checked=False),
                 Node("b1", "btn", "プロセス"))
        hit = match_rule(
            TASK, s, history=[],
            rule_history=["preferences-arrival"] * 4)
        self.assertTrue(hit is None or hit.rule
                        != "preferences-arrival", lines(hit))

    def test_first_arrival_still_opens(self):
        s = snap(Node("c1", "chk", "メインメニュー",
                      checked=False),
                 Node("b1", "btn", "プロセス"))
        hit = match_rule(TASK, s)
        self.assertEqual(hit.rule, "preferences-arrival")
        self.assertEqual(lines(hit), ["chk c1 on"])


def raw(role, name, children=(), states=None):
    return {"role": role, "name": name,
            "states": states or ["visible", "showing",
                                 "enabled", "sensitive"],
            "children": list(children), "n_actions": 1,
            "obj": object()}


class ChkTwin(unittest.TestCase):
    def test_live_twin_pair_resolves_tree_order(self):
        win = raw("frame", "note.txt", [
            raw("check menu item", "スペルチェック"),
            raw("check box", "スペルチェック")])
        cands = flatten_candidates([win])
        node = Node("c1", "chk", "スペルチェック",
                    checked=False)
        got = resolve(node, "note.txt", cands)
        self.assertEqual(got.role, "check menu item")

    def test_live_checked_state_separates_twin(self):
        win = raw("frame", "note.txt", [
            raw("check menu item", "スペルチェック",
                states=["visible", "showing", "enabled",
                        "checked"]),
            raw("check box", "スペルチェック")])
        cands = flatten_candidates([win])
        node = Node("c1", "chk", "スペルチェック",
                    checked=False)
        got = resolve(node, "note.txt", cands)
        self.assertEqual(got.role, "check box")

    def test_toggle_noun_twin_picks_one(self):
        s = Snapshot(rev=1, windows=(
            Node("w1", "win", "note.txt", focused=True,
                 children=(Node("c1", "chk", "スペルチェック",
                                checked=False),)),
            Node("w2", "win", "設定", children=(
                Node("c2", "chk", "スペルチェック",
                     checked=False),))))
        hit = match_rule(
            "Turn on spellcheck in the Text Editor "
            "preferences.", s)
        self.assertEqual(lines(hit), ["chk c2 on"])


if __name__ == "__main__":
    unittest.main()
