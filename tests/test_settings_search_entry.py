"""Settings search-entry rule + native panel spec.

Probe 2026-12-17 night: sidebar rows never switch via
AT-SPI; ctrl+f -> set search entry -> Enter switches (GUI),
CLI deep-link / launch-panel switches (native).  The rule
is a history state machine; native spec is allowlist-only.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import (ActionError, canonical_native_spec,  # noqa: E402
                          native_argv, native_panel_action,
                          parse_native_panel_spec)
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402

TASK = "Turn on sticky keys in the accessibility settings."


def snap(title="ネットワーク", entry=False, entry_value=""):
    kids = [
        Node("b1", "btn", "ネットワーク", n_actions=0,
             focusable=True, checked=True),
        Node("b2", "btn", "サウンド", n_actions=0,
             focusable=True),
        Node("b3", "btn", "アクセシビリティ", n_actions=0,
             focusable=True),
        Node("b4", "btn", "システム", n_actions=0,
             focusable=True),
    ]
    if entry:
        kids.append(Node("t1", "txt", "", value=entry_value))
    win = Node("w1", "win", title, focused=True,
               children=tuple(kids))
    return Snapshot(rev=1, windows=(win,))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class SearchEntryRule(unittest.TestCase):
    def test_step1_ctrl_f(self):
        # Target-label search jump: query is the target
        # phrase, not the panel label (set S lesson).
        hit = match_rule(TASK, snap())
        self.assertEqual(hit.rule, "settings-target-search")
        self.assertEqual(lines(hit), ["key ctrl+f"])

    def test_step2_set_entry(self):
        hit = match_rule(TASK, snap(entry=True),
                         history=["key ctrl+f"])
        self.assertEqual(hit.rule, "settings-target-search")
        self.assertEqual(lines(hit), ['set t1 "スティッキーキー"'])

    def test_step3_enter(self):
        hit = match_rule(
            TASK, snap(entry=True, entry_value="スティッキーキー"),
            history=["key ctrl+f", 'set t1 "スティッキーキー"'])
        self.assertEqual(lines(hit), ["key Enter"])

    def test_settle_wait_after_enter(self):
        hit = match_rule(
            TASK, snap(),
            history=["key ctrl+f", 'set t1 "スティッキーキー"',
                     "key Enter"])
        self.assertEqual(hit.rule, "settings-switch-settle")
        self.assertEqual(lines(hit), ["wait 1200"])

    def test_native_fallback_after_settle(self):
        hit = match_rule(
            TASK, snap(),
            history=["key ctrl+f", 'set t1 "スティッキーキー"',
                     "key Enter", "wait 1200"])
        self.assertEqual(hit.rule, "settings-panel-native")
        self.assertEqual(
            lines(hit),
            ["native settings-panel:universal-access"])

    def test_settle_wait_after_native(self):
        hit = match_rule(
            TASK, snap(),
            history=["key ctrl+f", 'set t1 "スティッキーキー"',
                     "key Enter", "wait 1200",
                     "native settings-panel:universal-access"])
        # settle marker already spent: decline, no loop
        self.assertTrue(
            hit is None
            or hit.rule not in ("settings-panel-native",
                                 "settings-switch-settle"))

    def test_panel_label_fallback_no_phrase(self):
        hit = match_rule(
            "Open the accessibility settings.",
            snap(entry=True), history=["key ctrl+f"])
        self.assertEqual(hit.rule, "settings-search-entry")
        self.assertEqual(lines(hit),
                         ['set t1 "アクセシビリティ"'])

    def test_target_visible_declines(self):
        s = snap(title="アクセシビリティ")
        kids = list(s.windows[0].children) + [
            Node("c1", "chk", "スティッキーキー", checked=False)]
        from aios.model import Snapshot as _S
        s2 = _S(rev=1, windows=(
            Node("w1", "win", "アクセシビリティ", focused=True,
                 children=tuple(kids)),))
        hit = match_rule(TASK, s2)
        self.assertTrue(
            hit is None or hit.rule not in (
                "settings-target-search",
                "settings-search-entry",
                "settings-panel-native"))

    def test_native_fallback_no_entry(self):
        hit = match_rule(TASK, snap(), history=["key ctrl+f"])
        self.assertEqual(hit.rule, "settings-panel-native")

    def test_no_loop_after_native(self):
        hit = match_rule(
            TASK, snap(),
            history=["key ctrl+f",
                     'set t1 "スティッキーキー"',
                     "key Enter", "wait 1200",
                     "native settings-panel:universal-access"])
        self.assertTrue(
            hit is None or hit.rule != "settings-panel-native")

    def test_already_on_panel_target_search(self):
        # On the panel but target row unreached: target
        # search jump still fires (subpanel reach).
        hit = match_rule(TASK, snap(title="アクセシビリティ"))
        self.assertEqual(hit.rule, "settings-target-search")

    def test_no_settings_context_declines(self):
        hit = match_rule("Turn on sticky keys.", snap())
        self.assertTrue(
            hit is None
            or hit.rule not in ("settings-search-entry",
                                 "settings-panel-native"))

    def test_negation_declines(self):
        hit = match_rule(
            "Do not open the accessibility settings.", snap())
        self.assertTrue(
            hit is None
            or hit.rule not in ("settings-search-entry",
                                 "settings-panel-native"))


class NativePanelSpec(unittest.TestCase):
    def test_allowlisted(self):
        self.assertEqual(
            parse_native_panel_spec("settings-panel:sound"),
            "sound")
        self.assertEqual(
            canonical_native_spec("settings-panel:sound"),
            "settings-panel:sound")
        self.assertEqual(
            native_argv("settings-panel:sound"),
            ["gnome-control-center", "sound"])
        self.assertEqual(
            native_panel_action(3, "calendar").to_line(),
            "native settings-panel:calendar @3")

    def test_rejected(self):
        for spec in ("settings-panel:evil",
                     "settings-panel:sound;rm",
                     "settings-panel:../sound",
                     "settings-panel:",
                     "settings-panel:sound extra"):
            with self.assertRaises(ActionError, msg=spec):
                canonical_native_spec(spec)


if __name__ == "__main__":
    unittest.main()
