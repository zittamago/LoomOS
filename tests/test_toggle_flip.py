"""Toggle flip execution layer (probe 2026-12-18).

Dynabook probe: inner switch do_action("toggle") flips,
Tab walk + Enter flips, grab_focus refused everywhere,
Space does not flip.  Sets S-W flip was 0 because the
subpage route sent every accessibility task into 見る
(screen keyboard lives under タイピング) and no rule
emitted chk on the visible target switch.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402

HIST = ["key ctrl+f", 'set t1 "スクリーンキーボード"',
        "native settings-panel:universal-access", "wait 1200"]


def a11y_snap(extra=()):
    kids = [
        Node("b19", "btn", "アクセシビリティ", n_actions=0,
             focusable=True),
        Node("b20", "btn", "ネットワーク", n_actions=0,
             focusable=True),
        Node("c3", "chk", "常にアクセシビリティメニューを表示する(A)",
             n_actions=1, focusable=True, checked=False),
        Node("b23", "btn", "見る(S)", n_actions=0,
             focusable=True),
        Node("b24", "btn", "聞く(H)", n_actions=0,
             focusable=True),
        Node("b25", "btn", "タイピング(T)", n_actions=0,
             focusable=True),
        Node("b26", "btn", "ポインターとクリック(P)",
             n_actions=0, focusable=True),
    ] + list(extra)
    win = Node("w1", "win", "アクセシビリティ", focused=True,
               children=tuple(kids))
    return Snapshot(rev=1, windows=(win,))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class SubpageRoute(unittest.TestCase):
    def test_screen_keyboard_goes_to_typing_not_seeing(self):
        hit = match_rule(
            "Turn on screen keyboard in the accessibility "
            "settings.", a11y_snap(), history=HIST)
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b25"])

    def test_dwell_click_goes_to_pointer(self):
        hit = match_rule(
            "Turn on dwell click in the accessibility "
            "settings.", a11y_snap(),
            history=["key ctrl+f", 'set t1 "ドウェルクリック"',
                     "native settings-panel:universal-access",
                     "wait 1200"])
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b26"])


class VisibleFlip(unittest.TestCase):
    def test_visible_switch_flips(self):
        snap = a11y_snap(extra=[
            Node("c9", "chk", "スクリーンキーボード(K)",
                 n_actions=1, focusable=True, checked=False)])
        hit = match_rule(
            "Turn on screen keyboard in the accessibility "
            "settings.", snap, history=HIST + ["act b25"])
        self.assertEqual(hit.rule, "settings-toggle-flip")
        self.assertEqual(lines(hit), ["chk c9 on"])

    def test_already_on_is_done(self):
        snap = a11y_snap(extra=[
            Node("c9", "chk", "スクリーンキーボード(K)",
                 n_actions=1, focusable=True, checked=True)])
        hit = match_rule(
            "Turn on screen keyboard in the accessibility "
            "settings.", snap, history=HIST + ["act b25"])
        self.assertEqual(hit.rule, "settings-toggle-flip")
        self.assertTrue(lines(hit)[0].startswith("done"))

    def test_ambiguous_switches_decline(self):
        snap = a11y_snap(extra=[
            Node("c9", "chk", "スクリーンキーボード(K)",
                 n_actions=1, focusable=True, checked=False),
            Node("c10", "chk", "スクリーンキーボードを表示",
                 n_actions=1, focusable=True, checked=False)])
        hit = match_rule(
            "Turn on screen keyboard in the accessibility "
            "settings.", snap, history=HIST + ["act b25"])
        self.assertNotEqual(
            getattr(hit, "rule", None), "settings-toggle-flip")


if __name__ == "__main__":
    unittest.main()
