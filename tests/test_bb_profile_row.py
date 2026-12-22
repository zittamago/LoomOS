"""Set BB: AdwSwitchRow btn flip, below-fold/subpage reveal.

BA probe (dynabook): profile switch rows live on the
profile.edit subpage (nested switch, labelled chk), but
prefs-explore never reached it -- page_rank any-token
negatives sank the profile page (-94..-388) so the search
toggle was pressed, and the profile list rows that open
the subpage ranked below other pages.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.gschema_map import page_rank
from aios.live import Candidate, _do_action
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack


def _pack():
    return validate_pack({
        "pack": "ptyxis",
        "dialog_pages": [{
            "page_label": "プロファイル",
            "entries": ["Bold is Bright", "太字テキストを明るく",
                        "bold is bright", "Login Shell",
                        "ログインシェルを使用", "login shell"],
            "negatives": ["Enable zoom on scroll",
                          "Use System Font"],
            "rows": [
                {"key": "bold is bright",
                 "labels": ["Bold is Bright",
                            "太字テキストを明るく",
                            "bold is bright"]},
                {"key": "login shell",
                 "labels": ["Login Shell",
                            "ログインシェルを使用",
                            "login shell"]}],
            "window": "Terminal"}]})


class PageRankBB(unittest.TestCase):
    def test_generic_token_negative_does_not_sink_page(self):
        # BA: 'scroll'/'use' shared with other-schema
        # negatives gave -100 each.
        rank = page_rank(
            "Turn off scroll on output in the Terminal "
            "preferences.", "プロファイル",
            ("Scroll on Output", "scroll on output"),
            ("Enable zoom on scroll", "Use System Font",
             "use custom command"))
        self.assertGreater(rank, 0)

    def test_full_negative_still_sinks(self):
        rank = page_rank(
            "Turn on disable padding in the Terminal "
            "preferences.", "プロファイル",
            (), ("disable padding",))
        self.assertLess(rank, 0)


def _dialog(kids, tabs=()):
    prefs = Node("w1", "win", "設定", focused=True,
                 children=tuple(kids) + tuple(tabs))
    return Snapshot(rev=1, windows=(prefs,))


class DialogRowBB(unittest.TestCase):
    def test_bigram_label_flip(self):
        snap = _dialog([
            Node("c1", "chk", "太字に明るい色を使用",
                 checked=False, role="switch"),
            Node("c2", "chk", "ログインシェルを使用",
                 checked=False, role="switch"),
            Node("c3", "chk", "プロキシ", checked=True,
                 role="switch")])
        hit = match_rule(
            "Turn on bold is bright in the Terminal "
            "preferences.", snap, packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c1")

    def test_btn_list_item_row_flip_once(self):
        snap = _dialog([
            Node("b1", "btn", "ログインシェルを使用",
                 role="list item", focusable=True)])
        hit = match_rule(
            "Turn off login shell in the Terminal "
            "preferences.", snap, packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "act")
        hit2 = match_rule(
            "Turn off login shell in the Terminal "
            "preferences.", snap, packs=[_pack()],
            history=["act b1"])
        self.assertTrue(hit2 is None
                        or hit2.rule != "dialog-row")


class PrefsExploreBB(unittest.TestCase):
    def test_search_toggle_not_a_page_and_profile_first(self):
        tabs = [
            Node("b15", "btn", "外観", role="page tab",
                 focused=True),
            Node("b16", "btn", "振る舞い", role="page tab"),
            Node("b17", "btn", "ショートカット",
                 role="page tab"),
            Node("b18", "btn", "プロファイル",
                 role="page tab"),
            Node("c13", "chk", "検索", checked=False,
                 role="toggle button")]
        snap = _dialog(
            [Node("v1", "scr", "", scroll=10, scroll_max=10,
                  role="scroll bar"),
             Node("c1", "chk", "システムフォントを使用",
                  checked=False, role="switch")], tabs)
        hit = match_rule(
            "Turn on bold is bright in the Terminal "
            "preferences.", snap, packs=[_pack()],
            history=["native gtk-action:app.preferences@x/y"],
            rule_history=["pack-gtk-action"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(hit.actions[0].target, "b18")

    def test_profile_list_entry_before_other_pages(self):
        kids = [
            Node("v1", "scr", "", scroll=10, scroll_max=10,
                 role="scroll bar"),
            Node("b1", "btn", "パレット", role="list item",
                 focusable=True),
            Node("b2", "btn", "無題のプロファイル",
                 role="list item", focusable=True),
            Node("b3", "btn", "プロファイルを追加",
                 role="list item", focusable=True),
            Node("c1", "chk", "さらに表示", checked=False,
                 role="toggle button")]
        tabs = [
            Node("b10", "btn", "外観", role="page tab"),
            Node("b13", "btn", "プロファイル",
                 role="page tab", focused=True),
            Node("c7", "chk", "検索", checked=False,
                 role="toggle button")]
        snap = _dialog(kids, tabs)
        hit = match_rule(
            "Turn off login shell in the Terminal "
            "preferences.", snap, packs=[_pack()],
            history=["native gtk-action:app.preferences@x/y",
                     "act b13"],
            rule_history=["pack-gtk-action",
                          "prefs-explore"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(hit.actions[0].target, "b1")


class _Obj:
    def __init__(self):
        self.done = []

    def do_action(self, i):
        self.done.append(i)
        return True


class LiveEditAction(unittest.TestCase):
    def test_profile_edit_preferred_over_select(self):
        obj = _Obj()
        cand = Candidate(
            obj=obj, role="list item", kind="btn",
            name="パレット", n_actions=4,
            actions=("profile.edit", "profile.remove",
                     "profile.duplicate",
                     "profile.make-default"),
            states=frozenset({"focusable"}))
        _do_action(cand)
        self.assertEqual(obj.done, [0])


if __name__ == "__main__":
    unittest.main()
