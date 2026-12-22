"""Set BD: pack window-hint dialog proof, sibling guard,
ja .mo summary normalization, below-fold mid-stop reveal.

BC seams: Hangul setup title carries no prefs title;
LibPinyin containment flipped sibling double-pinyin-show-raw;
Anthy pack rows en-only (ja .mo summary mismatch); Chewing
vertical row pruned past by scroll-to-max.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.gschema_map import entry_labels, parse_gschema_xml
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack


def _pack(window="IBusHangul Setup"):
    return validate_pack({
        "pack": "hangul",
        "dialog_pages": [{
            "page_label": "Hangul", "entries": [],
            "negatives": [], "window": window,
            "rows": [
                {"key": "auto reorder",
                 "labels": ["Auto reorder"]},
                {"key": "word commit",
                 "labels": ["Word commit"]},
                {"key": "double pinyin",
                 "labels": ["Double Pinyin"]},
                {"key": "double pinyin show raw",
                 "labels": ["Show raw input of "
                            "Double Pinyin"]}]}]})


def _snap(title="IBusHangul Setup", kids=None):
    kids = kids or (
        Node("c1", "chk", "Auto reorder", checked=True,
             role="check box"),
        Node("c2", "chk", "Word commit", checked=False,
             role="check box"),
        Node("b1", "btn", "OK"))
    win = Node("w1", "win", title, focused=True,
               children=tuple(kids))
    return Snapshot(rev=1, windows=(win,))


class WindowHintProof(unittest.TestCase):
    def test_hint_title_dialog_row_flips(self):
        hit = match_rule(
            "Turn off auto reorder in the IBus Hangul "
            "Preferences preferences.", _snap(),
            packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c1")
        self.assertEqual(hit.actions[0].arg, "off")

    def test_no_pack_no_dialog_proof(self):
        hit = match_rule(
            "Turn off auto reorder in the IBus Hangul "
            "Preferences preferences.", _snap())
        self.assertTrue(hit is None
                        or hit.rule != "dialog-row")

    def test_hint_main_window_shape_declines(self):
        # Hint naming the app main window: menu chk only,
        # no setup-dialog shape -> not dialog proof.
        kids = (Node("c1", "chk", "Auto reorder",
                     checked=True, role="check box"),
                Node("c9", "chk", "メインメニュー",
                     checked=False))
        hit = match_rule(
            "Turn off auto reorder in the Hangul "
            "preferences.", _snap("Hangul", kids),
            packs=[_pack(window="Hangul")])
        self.assertTrue(hit is None
                        or hit.rule != "dialog-row")


class SiblingGuard(unittest.TestCase):
    def test_containment_sibling_not_flipped(self):
        kids = (
            Node("c1", "chk",
                 "Show raw input of Double Pinyin",
                 checked=False, role="check box"),
            Node("c2", "chk", "Emoji candidate",
                 checked=True, role="check box"),
            Node("b1", "btn", "OK"))
        hit = match_rule(
            "Turn on double pinyin in the LibPinyin "
            "preferences.", _snap("設定", kids),
            packs=[_pack(window="")])
        self.assertTrue(hit is None
                        or hit.rule != "dialog-row")


class JaMoSummary(unittest.TestCase):
    def test_normalized_summary_lookup(self):
        xml = """<schemalist gettext-domain="ibus-anthy">
         <schema id="org.freedesktop.ibus.engine.anthy.common"
                 path="/x/">
          <key name="half-width-number" type="b">
           <default>false</default>
           <summary>Use half-width numbers</summary></key>
         </schema></schemalist>"""
        entry = parse_gschema_xml(xml)[0]
        # .mo msgid differs by trailing period only.
        labels = entry_labels(
            entry, [{"Use half-width numbers.":
                     "半角数字を使う"}])
        self.assertIn("半角数字を使う", labels)


class BelowFoldReveal(unittest.TestCase):
    def test_mid_stop_after_scroll_to_max(self):
        kids = (
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=100, scroll_max=100,
                 role="scroll bar"))
        snap = Snapshot(rev=1, windows=(
            Node("w1", "win", "設定", focused=True,
                 children=kids),))
        hit = match_rule(
            "Turn on vertical lookup table in the Chewing "
            "preferences.", snap,
            history=["act b9", "scr v1 =100"],
            packs=[validate_pack({
                "pack": "chewing",
                "dialog_pages": [{
                    "page_label": "Chewing", "entries": [],
                    "negatives": [], "window": "設定",
                    "rows": [{"key": "vertical lookup table",
                              "labels": ["Vertical lookup "
                                         "table"]}]}]})])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(
            [a.to_line().rsplit(" @", 1)[0]
             for a in hit.actions], ["scr v1 =50"])


if __name__ == "__main__":
    unittest.main()
