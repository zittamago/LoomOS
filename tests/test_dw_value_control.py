"""Set DW: fresh value-row arrival/identification.

Probe shapes (dynabook 2026-12-19): clock-format radio
pair, Files click-policy radio pair, thumbnails/angle
sels, editor menu style segment, Weather unnamed-menu
temperature radio items, color-scheme prefer-light has
no GUI row (デフォルト='default') and must decline.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.model import Node, Snapshot
from aios.rules import match_rule


def snap(*nodes, win="設定"):
    return Snapshot(rev=1, windows=(Node(
        id="w1", kind="win", label=win, focused=True,
        children=tuple(nodes)),))


class DwValueControlTest(unittest.TestCase):
    def test_clock_radio_pair(self):
        s = snap(Node(id="b1", kind="btn", label="時刻形式(F)"),
                 Node(id="b2", kind="btn", label="24時制(2)"),
                 Node(id="b3", kind="btn",
                      label="午前 / 午後(P)"))
        hit = match_rule(
            "Set the clock format to 12h in the Settings "
            "preferences.", s)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].target, "b3")
        hit = match_rule(
            "Set the clock format to 24h in the Settings "
            "preferences.", s)
        self.assertIn(hit.actions[0].target, ("b2",))
        # Lone option without its pair declines.
        s2 = snap(Node(id="b2", kind="btn", label="24時制(2)"))
        hit = match_rule(
            "Set the clock format to 12h in the Settings "
            "preferences.", s2)
        self.assertTrue(hit is None
                        or hit.rule != "value-control")

    def test_clock_panel_route(self):
        s = snap(Node(id="b1", kind="btn", label="Wi-Fi"),
                 Node(id="b3", kind="btn", label="システム"))
        hit = match_rule(
            "Set the clock format to 12h in the Settings "
            "preferences.", s)
        self.assertIsNotNone(hit)
        self.assertNotEqual(hit.rule, "settings-subpage")

    def test_click_policy_pair(self):
        s = snap(Node(id="b1", kind="btn",
                      label="シングルクリック"),
                 Node(id="b2", kind="btn",
                      label="ダブルクリック"), win="設定")
        hit = match_rule(
            "Set the click policy to single in the Files "
            "preferences.", s)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].target, "b1")

    def test_thumbnails_sel(self):
        s = snap(Node(id="s1", kind="sel",
                      label="サムネイルを表示(T)",
                      accessible_id="thumbnails_row"))
        for value, arg in (("never", "しない"),
                           ("always", "すべてのファイル")):
            hit = match_rule(
                f"Set the show image thumbnails to {value} "
                "in the Files preferences.", s)
            self.assertEqual(hit.rule, "value-control")
            self.assertEqual(hit.actions[0].arg, arg)

    def test_angle_sel(self):
        s = snap(Node(id="s1", kind="sel",
                      label="角度の単位(A)",
                      accessible_id="row_angle_units"))
        for value, arg in (("radians", "ラジアン"),
                           ("degrees", "度")):
            hit = match_rule(
                f"Set the angle units to {value} in the "
                "Calculator preferences.", s)
            self.assertEqual(hit.rule, "value-control")
            self.assertEqual(hit.actions[0].arg, arg)

    def test_style_menu_arrival_and_press(self):
        s = snap(Node(id="c1", kind="chk",
                      label="メインメニュー", checked=False),
                 win="note.txt")
        hit = match_rule(
            "Set the style variant to dark in the Text "
            "Editor preferences.", s)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].target, "c1")
        s2 = snap(
            Node(id="b1", kind="btn",
                 label="システムのスタイルに従う"),
            Node(id="b2", kind="btn", label="明るいスタイル"),
            Node(id="b3", kind="btn", label="暗いスタイル"),
            win="note.txt")
        hit = match_rule(
            "Set the style variant to light in the Text "
            "Editor preferences.", s2)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].target, "b2")

    def test_temperature_unnamed_menu(self):
        s = snap(Node(id="c1", kind="chk",
                      label="都市や国を検索", checked=False),
                 Node(id="c2", kind="chk", label="",
                      checked=False),
                 Node(id="b1", kind="btn", label="閉じる"),
                 win="")
        hit = match_rule(
            "Set the temperature unit to fahrenheit in "
            "the Weather preferences.", s)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].target, "c2")
        s2 = snap(Node(id="l1", kind="lbl", label="温度の単位"),
                  Node(id="b1", kind="btn",
                       label="摂氏 (℃)(C)"),
                  Node(id="b2", kind="btn",
                       label="華氏 (℉)(F)"), win="")
        hit = match_rule(
            "Set the temperature unit to centigrade in "
            "the Weather preferences.", s2)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].target, "b1")

    def test_prefer_light_declines_default(self):
        # デフォルト sets 'default', not 'prefer-light':
        # exact prefer-light must not press it.
        s = snap(Node(id="c1", kind="chk",
                      label="デフォルト(D)", checked=False),
                 Node(id="c2", kind="chk", label="ダーク(R)",
                      checked=True))
        hit = match_rule(
            "Set the color scheme to prefer-light in the "
            "Settings appearance preferences.", s)
        self.assertTrue(
            hit is None
            or all(a.target != "c1" for a in hit.actions))


class DwLiveTest(unittest.TestCase):
    def test_checked_radio_press_is_noop(self):
        from aios.live import Candidate, _do_action
        class Obj:
            states = ("checkable", "checked", "pressed")
            def do_action(self, i):
                raise AssertionError("must not press")
        cand = Candidate(obj=Obj(), role="radio button",
                         kind="btn", name="ダブルクリック",
                         n_actions=1, actions=("click",),
                         states=frozenset(Obj.states))
        _do_action(cand)    # verified no-op, no raise

    def test_keyboard_walk_arrows(self):
        from aios.live import _keyboard_walk
        order = ["システムのスタイルに従う", "明るいスタイル",
                 "暗いスタイル"]
        state = {"i": 0, "keys": []}
        def send(key):
            state["keys"].append(key)
            if key == "ArrowRight":
                state["i"] = min(2, state["i"] + 1)
            elif key == "ArrowLeft":
                state["i"] = max(0, state["i"] - 1)
        ok = _keyboard_walk(
            "暗いスタイル", send,
            lambda: (order[state["i"]],),
            press_key="Space", arrows=True)
        self.assertTrue(ok)
        self.assertEqual(state["keys"][-1], "Space")
        self.assertNotIn("Tab", state["keys"])


if __name__ == "__main__":
    unittest.main()
