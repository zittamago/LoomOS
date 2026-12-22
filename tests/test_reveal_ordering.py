"""Reveal/menu-open ordering + post-walk target ID (set Y)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.model import Node, Snapshot
from aios.rules import match_rule

TASK = "Turn on secondary click in the accessibility settings."
HIST = ["key ctrl+f", 'set t1 "副クリック"', "key Enter",
        "wait 1200", "native settings-panel:universal-access",
        "act b9"]

def snap(kids):
    base = [Node("b1", "btn", "アクセシビリティ"),
            Node("b2", "btn", "サウンド"),
            Node("c1", "chk", "マウスキー(M)", checked=False,
                 n_actions=1, focusable=True)]
    return Snapshot(rev=3, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(base + kids)),))

class RevealOrderingTest(unittest.TestCase):
    def test_reveal_before_menu_after_arrival(self):
        menu = Node("c9", "chk", "メインメニュー", checked=False,
                    n_actions=1, focusable=True)
        hit = match_rule(TASK, snap([menu]), history=HIST)
        self.assertEqual(hit.rule, "settings-scroll-reveal")
        self.assertEqual(hit.actions[0].arg, "Tab")

    def test_menu_stands_down_after_walk(self):
        # Walk exhausted, target absent, menu toggle present:
        # generic-menu must not open/flip a wrong chk.
        menu = Node("c9", "chk", "メインメニュー", checked=True,
                    n_actions=1, focusable=True)
        wrong = Node("c8", "chk", "クリック支援", checked=False,
                     n_actions=1, focusable=True)
        hit = match_rule(TASK, snap([menu, wrong]),
                         history=HIST + ["key Tab"] * 12)
        self.assertTrue(hit is None or hit.rule not in (
            "generic-menu-open", "menu-item", "toggle-noun",
            "preferences-shortcut"))

    def test_post_walk_focused_partial_target_flips(self):
        target = Node("c2", "chk", "クリック代替(S)",
                      checked=False, n_actions=1,
                      focusable=True, focused=True)
        hit = match_rule(TASK, snap([target]),
                         history=HIST + ["key Tab"] * 5)
        self.assertEqual(hit.rule, "settings-toggle-flip")
        self.assertEqual(hit.actions[0].target, "c2")

    def test_unfocused_partial_never_flips(self):
        target = Node("c2", "chk", "クリック代替(S)",
                      checked=False, n_actions=1,
                      focusable=True, focused=False)
        hit = match_rule(TASK, snap([target]),
                         history=HIST + ["key Tab"] * 5)
        self.assertTrue(hit is None or
                        hit.rule != "settings-toggle-flip")

    def test_focused_disambiguates_duplicates(self):
        a = Node("c2", "chk", "副クリックの代替(S)",
                 checked=False, n_actions=1, focusable=True)
        b = Node("c3", "chk", "副クリックの代替(S)",
                 checked=False, n_actions=1, focusable=True,
                 focused=True)
        hit = match_rule(TASK, snap([a, b]), history=HIST)
        self.assertEqual(hit.rule, "settings-toggle-flip")
        self.assertEqual(hit.actions[0].target, "c3")

if __name__ == "__main__":
    unittest.main()
