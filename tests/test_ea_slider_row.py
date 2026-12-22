"""Set EA/EB: slider row arrival/identification.

Probe shapes (dynabook 2026-12-19): mouse/touchpad
sliders share label ポインターの速さ, aids
mouse_speed_scale / touchpad_speed_scale, range -1..1;
night-light temperature slider unlabelled, aid
scale_color_temperature (1700-4700), behind 夜間モード
entry; cursor blink slider 点滅速度 aid
blink_time_scale holds -cursor-blink-time, behind a11y
タイピング entry; idle-delay is the
画面が暗くなるまでの時間 combo on the power 省電力
tab.  keyboard delay/repeat-interval and
sleep-inactive-ac-timeout are GUI-less in this build.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.actions import parse
from aios.model import Node, Snapshot
from aios.rules import match_rule


def snap(*nodes, win="設定"):
    return Snapshot(rev=1, windows=(Node(
        id="w1", kind="win", label=win, focused=True,
        children=tuple(nodes)),))


def slider(nid, label, aid, scroll=0, scroll_max=2):
    return Node(id=nid, kind="scr", label=label,
                role="slider", accessible_id=aid,
                focusable=True, scroll=scroll,
                scroll_max=scroll_max)


class EaSliderRowTest(unittest.TestCase):
    def test_mouse_speed_float(self):
        s = snap(slider("v1", "ポインターの速さ(I)",
                        "mouse_speed_scale", 2, 2))
        for value, amount in (("0.5", 0.5), ("-0.5", -0.5)):
            hit = match_rule(
                f"Set the mouse speed to {value} in the "
                "Settings mouse preferences.", s)
            self.assertEqual(hit.rule, "value-control")
            self.assertEqual(hit.actions[0].verb, "scr")
            self.assertEqual(hit.actions[0].amount, amount)
            self.assertTrue(hit.actions[0].absolute)
            line = hit.actions[0].to_line()
            self.assertEqual(parse(line).amount, amount)

    def test_touchpad_arrival_tab(self):
        s = snap(
            slider("v1", "ポインターの速さ(I)",
                   "mouse_speed_scale", 2, 2),
            Node(id="b1", kind="btn", label="マウス(M)",
                 accessible_id="AdwViewSwitcherButton",
                 n_actions=1),
            Node(id="b2", kind="btn",
                 label="タッチパッド(T)",
                 accessible_id="AdwViewSwitcherButton",
                 n_actions=1))
        hit = match_rule(
            "Set the touchpad speed to 0.5 in the "
            "Settings mouse preferences.", s)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].target, "b2")

    def test_night_light_entry_and_slider(self):
        s = snap(Node(id="b1", kind="btn",
                      label="夜間モード(N)",
                      accessible_id="night_light_row",
                      focusable=True, n_actions=0),
                 Node(id="c1", kind="chk",
                      label="夜間モード(N)",
                      accessible_id="suffixes",
                      n_actions=1))
        hit = match_rule(
            "Set the night light temperature to 2700 "
            "in the Settings display preferences.", s)
        self.assertEqual(hit.actions[0].target, "b1")
        s2 = snap(slider("v1", "",
                         "scale_color_temperature",
                         3000, 3000))
        hit = match_rule(
            "Set the night light temperature to 2700 "
            "in the Settings display preferences.", s2)
        self.assertEqual(hit.actions[0].amount, 2700.0)

    def test_cursor_blink_negative(self):
        s = snap(Node(id="b1", kind="btn",
                      label="タイピング(T)",
                      accessible_id="typing_row",
                      focusable=True, n_actions=0))
        hit = match_rule(
            "Set the cursor blink time to 800 in the "
            "Settings accessibility preferences.", s)
        self.assertEqual(hit.actions[0].target, "b1")
        s2 = snap(slider("v1", "点滅速度",
                         "blink_time_scale", 1300, 2400))
        hit = match_rule(
            "Set the cursor blink time to 800 in the "
            "Settings accessibility preferences.", s2)
        self.assertEqual(hit.actions[0].amount, -800.0)

    def test_idle_delay_sel_and_tab(self):
        s = snap(Node(id="b1", kind="btn",
                      label="省電力(P)",
                      accessible_id="AdwViewSwitcherButton",
                      role="page tab", n_actions=1))
        hit = match_rule(
            "Set the idle delay to 300 seconds in the "
            "Settings power preferences.", s)
        self.assertEqual(hit.actions[0].target, "b1")
        s2 = snap(Node(
            id="s1", kind="sel",
            label="画面が暗くなるまでの時間(E)",
            accessible_id="blank_screen_delay_row",
            focusable=True, n_actions=0))
        for secs, arg in (("300", "5 分"),
                          ("900", "15 分")):
            hit = match_rule(
                f"Set the idle delay to {secs} seconds "
                "in the Settings power preferences.", s2)
            self.assertEqual(hit.rule, "value-control")
            self.assertEqual(hit.actions[0].verb, "sel")
            self.assertEqual(hit.actions[0].arg, arg)

    def test_gui_less_declines(self):
        s = snap(Node(id="b1", kind="btn",
                      label="キーボード"))
        for task in (
                "Set the keyboard repeat delay to 300 "
                "in the Settings keyboard preferences.",
                "Set the keyboard repeat interval to 20 "
                "in the Settings keyboard preferences.",
                "Set the sleep inactive AC timeout to "
                "1800 seconds in the Settings power "
                "preferences."):
            hit = match_rule(task, s)
            self.assertTrue(
                hit is None
                or hit.rule != "value-control", task)


if __name__ == "__main__":
    unittest.main()
