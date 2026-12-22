"""Set AU precedence: prefs-explore inside arrived dialog.

AU measured prefs-explore 0 firings in both conditions:
generic-menu-open fired on the pre-dialog snapshot, the
model acted inside the dialog, and explore declined on a
loose visible-target match / arrival state.  Fixes pinned
here: broader arrived-dialog detection (chk/sel rows count
even when not pressable), menu rules suppressed while the
dialog is up, explore before menu/search/copy rules, and
the visible-target decline narrowed to a target
toggle-noun can actually own (unique pressable chk / twins
/ unique sel).  Model menu nodes behind the dialog leave
the grammar (exclude_node_ids).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.agent import _prefs_dialog_menu_ids  # noqa: E402
from aios.gbnf import grammar_for  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402

TASK = "Turn on sync with firefox in the Web preferences."


def snap(prefs_children, title="Preferences"):
    main = Node("w1", "win", "Blank page", focused=True,
                children=(Node("c1", "chk", "メインメニュー",
                               checked=False),))
    prefs = Node("w2", "win", title, children=prefs_children)
    return Snapshot(rev=1, windows=(main, prefs))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


PAGES = (
    Node("b2", "btn", "General", focused=True,
         role="page tab"),
    Node("b3", "btn", "Sync", role="page tab"),
    Node("b4", "btn", "Privacy", role="page tab"),
    Node("v1", "scr", "", scroll=50, scroll_max=50,
         role="scroll bar"),
)


class PrefsPrecedence(unittest.TestCase):
    def test_explore_fires_despite_loose_visible_match(self):
        # Two distinct pressable chk rows loosely matching
        # "sync": toggle-noun declines as ambiguous, so
        # explore must not decline as "target visible".
        s = snap(PAGES + (
            Node("c5", "chk", "Sync history", checked=False,
                 role="switch"),
            Node("c6", "chk", "Sync passwords", checked=True,
                 role="switch")))
        hit = match_rule(TASK, s, history=["act b9",
                                           "scr v1 =50"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")

    def test_unique_visible_target_still_toggle_noun(self):
        s = snap(PAGES + (
            Node("c5", "chk", "視覚ベル",
                 checked=False, role="switch"),),
            title="設定")
        hit = match_rule(
            "Turn on the visual bell in the Terminal "
            "preferences.", s, history=["act b9"])
        self.assertEqual(hit.rule, "toggle-noun")
        self.assertEqual(lines(hit), ["chk c5 on"])

    def test_generic_menu_suppressed_dialog_rows_unpressable(self):
        # Arrived dialog whose chk rows are not pressable:
        # old arrived test missed it and generic-menu-open
        # fired behind the dialog.
        s = snap((
            Node("c5", "chk", "History", checked=False,
                 n_actions=0),
            Node("c6", "chk", "Passwords", checked=True,
                 n_actions=0)))
        hit = match_rule(TASK, s, history=[])
        self.assertTrue(hit is None
                        or hit.rule != "generic-menu-open")

    def test_menu_item_suppressed_inside_dialog(self):
        main = Node("w1", "win", "Blank page", focused=True,
                    children=(
                        Node("c1", "chk", "メインメニュー",
                             checked=True),
                        Node("b1", "btn", "Sync")))
        prefs = Node("w2", "win", "Preferences", children=(
            Node("c5", "chk", "History", checked=False,
                 role="switch"),))
        s = Snapshot(rev=1, windows=(main, prefs))
        hit = match_rule(TASK, s, history=["chk c1 on"])
        self.assertTrue(hit is None
                        or hit.rule != "menu-item")

    def test_model_menu_ids_excluded_from_grammar(self):
        s = snap(PAGES + (
            Node("c5", "chk", "History", checked=False,
                 role="switch"),))
        ids = _prefs_dialog_menu_ids(TASK, s)
        self.assertEqual(ids, frozenset({"c1"}))
        g = grammar_for(s, batch=True, include_rev=False,
                        exclude_node_ids=ids)
        self.assertNotIn('"c1"', g)
        # Non-preferences task: no suppression.
        self.assertEqual(
            _prefs_dialog_menu_ids("Copy the heading", s),
            frozenset())


if __name__ == "__main__":
    unittest.main()


class NestedDialog(unittest.TestCase):
    def test_nested_prefs_window_explore_fires(self):
        # Set AV live shape: win w2 "Preferences" nested
        # inside win w1, page tabs + scroll bar inside.
        prefs = Node("w2", "win", "Preferences", children=(
            Node("b2", "btn", "General", focused=True,
                 role="page tab"),
            Node("b3", "btn", "Sync", role="page tab"),
            Node("c5", "chk", "History", checked=False,
                 role="switch"),
            Node("v1", "scr", "", scroll=0, scroll_max=100,
                 role="scroll bar")))
        main = Node("w1", "win", "Blank page", focused=True,
                    children=(
                        Node("c1", "chk", "Main Menu",
                             checked=False), prefs))
        s = Snapshot(rev=1, windows=(main,))
        hit = match_rule(TASK, s, history=["act b9"],
                         rule_history=["pack-gtk-action",
                                       "gtk-action-settle"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(
            _prefs_dialog_menu_ids(TASK, s),
            frozenset({"c1"}))
