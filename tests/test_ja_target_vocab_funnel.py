"""Japanese target-label search vocab + toggle funnel.

Set T: English target query did not jump on the ja UI and
the toggle was not pressed after arrival, with no
measurement separating the two.  Vocab maps the phrase to
a ja search query; the funnel records raw -> pruned ->
on_screen -> flip over the whole run.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "eval"))

from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import _ja_target_query, match_rule  # noqa: E402
from toggle_funnel import ToggleFunnel, funnel_route  # noqa: E402


class JaVocab(unittest.TestCase):
    def test_phrase_table(self):
        self.assertEqual(_ja_target_query("sticky keys"),
                         "スティッキーキー")
        self.assertEqual(_ja_target_query("bounce keys"),
                         "バウンスキー")
        self.assertEqual(_ja_target_query("high contrast"),
                         "ハイコントラスト")
        self.assertEqual(
            _ja_target_query("automatic screen brightness"),
            "画面の明るさ")
        self.assertEqual(
            _ja_target_query("remember app usage"),
            "アプリの使用状況")
        self.assertEqual(
            _ja_target_query("two-finger scrolling"),
            "2本指スクロール")
        self.assertEqual(_ja_target_query("edge scrolling"),
                         "エッジスクロール")

    def test_compositional(self):
        self.assertEqual(_ja_target_query("mouse scrolling"),
                         "マウススクロール")
        self.assertEqual(_ja_target_query("show battery"),
                         "バッテリー")

    def test_unknown_word_declines(self):
        self.assertIsNone(_ja_target_query("quantum flux"))
        self.assertIsNone(
            _ja_target_query(
                "workspaces only on primary display"))
        self.assertIsNone(_ja_target_query(""))
        self.assertIsNone(_ja_target_query(None))

    def test_rule_searches_ja_query(self):
        kids = [Node("b1", "btn", "ネットワーク",
                     n_actions=0, focusable=True, checked=True),
                Node("t1", "txt", "")]
        snap = Snapshot(rev=1, windows=(
            Node("w1", "win", "ネットワーク", focused=True,
                 children=tuple(kids)),))
        hit = match_rule(
            "Turn on bounce keys in the accessibility "
            "settings.", snap, history=["key ctrl+f"])
        self.assertEqual(hit.rule, "settings-target-search")
        self.assertEqual(
            [a.to_line().rsplit(" @", 1)[0]
             for a in hit.actions],
            ['set t1 "バウンスキー"'])


class Funnel(unittest.TestCase):
    def snap(self, label=None, pressable=True):
        kids = []
        if label:
            kids.append(Node(
                "c1", "chk", label, checked=False,
                n_actions=1 if pressable else 0,
                focusable=pressable))
        return Snapshot(rev=1, windows=(
            Node("w1", "win", "設定", focused=True,
                 children=tuple(kids)),))

    def test_stages(self):
        f = ToggleFunnel(("バウンスキー",))
        self.assertEqual(f.result(False)["stage"], "none")
        f.observe_candidates(
            [{"name": "バウンスキー(B)",
              "states": ["visible"]}])
        r = f.result(False)
        self.assertTrue(r["raw"])
        self.assertFalse(r["on_screen"])
        self.assertEqual(r["stage"], "raw")
        f.observe_snapshot(self.snap("バウンスキー"))
        r = f.result(False)
        self.assertTrue(r["pruned"])
        self.assertTrue(r["on_screen_pressable"])
        f.observe_candidates(
            [{"name": "バウンスキー(B)",
              "states": ["showing", "visible"]}])
        self.assertEqual(f.result(False)["stage"],
                         "on_screen")
        r = f.result(True, "gui")
        self.assertEqual(r["stage"], "flip")
        self.assertEqual(r["route"], "gui")

    def test_native_flip_bypasses_on_screen(self):
        f = ToggleFunnel(("画面の明るさ",))
        f.observe_raw_labels(["画面の明るさ"])
        r = f.result(True, "native")
        self.assertTrue(r["flip"])
        self.assertFalse(r["on_screen"])
        self.assertEqual(r["route"], "native")

    def test_route(self):
        self.assertEqual(
            funnel_route(["settings-native"],
                         ["native gsettings:x:y=true"]),
            "native")
        # Panel deep-link is navigation, not a toggle flip.
        self.assertEqual(
            funnel_route(["settings-panel-native"],
                         ["native settings-panel:power"]),
            "gui")
        self.assertEqual(funnel_route([], []), "gui")


if __name__ == "__main__":
    unittest.main()
