"""Set EE/EF: string row probe classification.

Probe (dynabook 2026-12-19): Settings background panel
(外観, CcBackgroundPanel) has style/accent/wallpaper
grid only; a11y seeing page has text-size/cursor-size
rows only; privacy screen-lock page has no picture
row.  Font-name/gtk-theme/icon-theme/cursor-theme/
screensaver picture-uri are GUI-less in this build.
Desktop background picture-uri: wallpaper grid chk
toggles (n_actions=0), f45 entries set picture-uri=day
(night is picture-uri-dark), so day is grid-pressable
and night declines.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.model import Node, Snapshot
from aios.rules import match_rule

DAY = ("file:///usr/share/backgrounds/f45/default/"
       "f45-01-day.jxl")
NIGHT = ("file:///usr/share/backgrounds/f45/default/"
         "f45-01-night.jxl")


def snap(*nodes, win="設定"):
    return Snapshot(rev=1, windows=(Node(
        id="w1", kind="win", label=win, focused=True,
        children=tuple(nodes)),))


def grid_chk(checked=False):
    return Node(id="c1", kind="chk", role="toggle button",
                label="Fedora 45 Default", checked=checked,
                focusable=True, n_actions=0)


class EeStringRowTest(unittest.TestCase):
    def test_background_day_grid_press(self):
        hit = match_rule(
            f"Set the desktop background picture URI to "
            f"{DAY} in the Settings appearance "
            "preferences.", snap(grid_chk()))
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].target, "c1")

    def test_background_day_arrival_native(self):
        hit = match_rule(
            f"Set the desktop background picture URI to "
            f"{DAY} in the Settings appearance "
            "preferences.", snap())
        self.assertEqual(hit.actions[0].verb, "native")
        self.assertIn("settings-panel:background",
                      hit.actions[0].arg)

    def test_background_night_declines(self):
        hit = match_rule(
            f"Set the desktop background picture URI to "
            f"{NIGHT} in the Settings appearance "
            "preferences.", snap(grid_chk()))
        self.assertTrue(
            hit is None or hit.rule != "value-control")

    def test_gui_less_string_fields_decline(self):
        for task in (
                "Set the interface font name to Adwaita "
                "Sans 12 in the Settings accessibility "
                "preferences.",
                "Set the GTK theme to Default in the "
                "Settings appearance preferences.",
                "Set the cursor theme to default in the "
                "Settings accessibility preferences.",
                f"Set the screensaver picture URI to "
                f"{NIGHT} in the Settings appearance "
                "preferences."):
            hit = match_rule(task, snap(grid_chk()))
            self.assertTrue(
                hit is None or hit.rule != "value-control",
                task)


if __name__ == "__main__":
    unittest.main()
