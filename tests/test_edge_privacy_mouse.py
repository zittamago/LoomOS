"""Edge-tiling / privacy / mouse-touchpad probe (2026-12-18).

Dynabook probe (eval/probe_edge_privacy_mouse.py):
- multitasking: edge-tiling row is ウィンドウの大きさを変更(W)
  chk under スクリーンエッジ, visible from entry; the old
  タイル表示 vocab matched nothing (set Z reveal wall).
- privacy: subpages only 画面ロック/位置情報/ファイル履歴/
  カメラ/Thunderbolt/デバイスセキュリティ; disable-microphone
  and disable-sound-output have no UI row (hidden keys).
- mouse: natural scroll is スクロールの向き radio
  (従来/ナチュラル) with マウス/タッチパッド tabs; bare
  "natural scroll" is ambiguous across the two schemas and
  must not native-fire (set Z misfire).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import parse_native_spec  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402

HIST = ["key ctrl+f", 'set t1 "マルチタスク"',
        "native settings-panel:multitasking", "wait 1200"]


def snap(title, kids):
    win = Node("w1", "win", title, focused=True,
               children=tuple(kids))
    return Snapshot(rev=1, windows=(win,))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class EdgeTiling(unittest.TestCase):
    def test_visible_row_flips(self):
        s = snap("マルチタスク", [
            Node("b1", "btn", "マルチタスク", n_actions=0,
                 focusable=True),
            Node("c1", "chk", "ホットコーナー(H)",
                 n_actions=1, focusable=True, checked=False),
            Node("c2", "chk", "ウィンドウの大きさを変更(W)",
                 n_actions=1, focusable=True, checked=False),
        ])
        hit = match_rule(
            "Turn on edge tiling in the multitasking "
            "settings.", s, history=HIST)
        self.assertEqual(hit.rule, "settings-toggle-flip")
        self.assertEqual(lines(hit), ["chk c2 on"])


class PrivacyHiddenKeys(unittest.TestCase):
    def test_allowlisted(self):
        for key in ("disable-microphone",
                    "disable-sound-output", "disable-camera"):
            schema, k, v = parse_native_spec(
                f"gsettings:org.gnome.desktop.privacy:"
                f"{key}=true")
            self.assertEqual((k, v), (key, "true"))

    def test_microphone_native(self):
        s = snap("プライバシーとセキュリティ", [
            Node("b1", "btn", "プライバシーとセキュリティ",
                 n_actions=0, focusable=True),
            Node("b2", "btn", "カメラ(C)", n_actions=0,
                 focusable=True),
        ])
        hit = match_rule(
            "Turn on microphone disable in the privacy "
            "settings.", s, history=HIST)
        self.assertEqual(hit.rule, "settings-native")
        self.assertIn("disable-microphone=true",
                      lines(hit)[0])


class MouseTouchpadSeparation(unittest.TestCase):
    def _mouse_snap(self):
        return snap("マウスとタッチパッド", [
            Node("b1", "btn", "マウスとタッチパッド",
                 n_actions=0, focusable=True),
            Node("b2", "btn", "スクロールの向き",
                 n_actions=0, focusable=True),
        ])

    def test_bare_natural_scroll_no_native(self):
        hit = match_rule(
            "Turn off natural scroll in the mouse settings.",
            self._mouse_snap(), history=HIST)
        self.assertNotEqual(getattr(hit, "rule", None),
                            "settings-native")

    def test_touchpad_qualified_fires_touchpad(self):
        hit = match_rule(
            "Turn off touchpad natural scroll in the mouse "
            "settings.", self._mouse_snap(), history=HIST)
        self.assertEqual(hit.rule, "settings-native")
        self.assertIn("peripherals.touchpad:natural-scroll=false",
                      lines(hit)[0])

    def test_mouse_qualified_fires_mouse(self):
        hit = match_rule(
            "Turn off mouse natural scroll in the mouse "
            "settings.", self._mouse_snap(), history=HIST)
        self.assertEqual(hit.rule, "settings-native")
        self.assertIn("peripherals.mouse:natural-scroll=false",
                      lines(hit)[0])


if __name__ == "__main__":
    unittest.main()
