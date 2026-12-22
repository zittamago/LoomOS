"""Set AU: gschema/po entry+negative map, dialog page rank."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.gschema_map import (build_entry_map, page_rank,
                              parse_gschema_xml, parse_po)
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

XML = """<?xml version="1.0"?>
<schemalist gettext-domain="epiphany">
 <schema id="org.gnome.Epiphany.sync" path="/x/">
  <key name="sync-with-firefox" type="b">
   <default>false</default><summary>Sync data with Firefox</summary>
  </key>
 </schema>
 <schema id="org.gnome.Epiphany.lockdown" path="/y/">
  <key name="disable-quit" type="b"><default>false</default></key>
 </schema>
 <schema id="org.gnome.Epiphany.web" path="/z/">
  <key name="enable-adblock" type="b">
   <default>true</default><summary>Enable adblock</summary>
  </key>
  <key name="zoom" type="d"><default>1.0</default>
   <summary>Zoom</summary></key>
 </schema>
</schemalist>"""

PO = '''msgid ""
msgstr "Content-Type: text/plain; charset=UTF-8\\n"

msgid "Sync data with Firefox"
msgstr "Firefoxと同期する"

#, fuzzy
msgid "Enable "
"adblock"
msgstr "広告を"
"ブロック"

msgid "Untranslated"
msgstr ""
'''


class GschemaMap(unittest.TestCase):
    def test_parse_and_negative_map(self):
        entries = parse_gschema_xml(XML)
        self.assertEqual(len(entries), 4)
        emap = build_entry_map(entries, [parse_po(PO)])
        sync = emap["org.gnome.Epiphany.sync"]["entries"]
        self.assertIn("Firefoxと同期する",
                      sync["sync-with-firefox"])
        self.assertEqual(
            emap["org.gnome.Epiphany.lockdown"]["negative"],
            ("disable-quit",))
        # non-bool excluded
        self.assertNotIn("zoom",
                         emap["org.gnome.Epiphany.web"]["entries"])

    def test_po_multiline_and_untranslated(self):
        table = parse_po(PO)
        self.assertEqual(table["Enable adblock"],
                         "広告をブロック")
        self.assertNotIn("Untranslated", table)

    def test_page_rank_negative(self):
        task = "Turn on sync with firefox in the Web preferences."
        self.assertGreater(
            page_rank(task, "Sync",
                      ("Sync data with Firefox",), ()), 0)
        self.assertLess(
            page_rank(task, "Privacy", (),
                      ("sync with firefox",)), 0)

    def test_pack_dialog_pages_validation(self):
        pack = validate_pack({
            "pack": "web",
            "dialog_pages": [{
                "page_label": "Sync",
                "entries": ["Sync data with Firefox"],
                "negatives": ["disable quit"],
                "window": "Web"}]})
        self.assertEqual(pack.dialog_pages[0].page_label, "Sync")
        with self.assertRaises(Exception):
            validate_pack({"pack": "web", "dialog_pages": [
                {"page_label": "", "entries": []}]})

    def test_explore_ranks_entry_page_first(self):
        # General current, Privacy before Sync in tree order;
        # entry map must jump straight to Sync, negative
        # Privacy skipped.
        kids = (
            Node("c2", "chk", "General", checked=True,
                 role="toggle button"),
            Node("c3", "chk", "Privacy", checked=False,
                 role="toggle button"),
            Node("c4", "chk", "Sync", checked=False,
                 role="toggle button"),
            Node("c5", "chk", "Block Advertisements",
                 checked=True, role="switch"),
            Node("v1", "scr", "", scroll=100, scroll_max=100,
                 role="scroll bar"))
        main = Node("w1", "win", "Web", focused=True, children=(
            Node("c1", "chk", "menu", checked=False),))
        prefs = Node("w2", "win", "Preferences", children=kids)
        snap = Snapshot(rev=1, windows=(main, prefs))
        pack = validate_pack({
            "pack": "web",
            "dialog_pages": [
                {"page_label": "Privacy", "entries": [],
                 "negatives": ["sync with firefox"]},
                {"page_label": "Sync",
                 "entries": ["Sync data with Firefox"],
                 "negatives": []}]})
        hit = match_rule(
            "Turn on sync with firefox in the Web preferences.",
            snap, history=["act b9", "scr v1 =100"],
            packs=(pack,))
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(
            [a.to_line().rsplit(" @", 1)[0] for a in hit.actions],
            ["chk c4 on"])


if __name__ == "__main__":
    unittest.main()
