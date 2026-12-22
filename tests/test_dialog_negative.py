"""Set AY: row-map generalization + negative-map native route."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import (ActionError, canonical_native_spec,
                          native_argv,
                          parse_native_app_setting_spec)
from aios.gschema_map import (build_negative_map, build_row_map,
                              entry_labels, parse_gschema_xml)
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import PackError, validate_pack

XML = """<?xml version="1.0"?>
<schemalist gettext-domain="epiphany">
 <schema id="org.gnome.Epiphany.web" path="/x/">
  <key name="enable-adblock" type="b"><default>true</default>
   <summary>Enable adblock</summary></key>
  <key name="show-location-marker" type="b">
   <default>true</default>
   <summary>Show location marker</summary></key>
 </schema>
 <schema id="org.gnome.Epiphany.lockdown" path="/y/">
  <key name="disable-printing" type="b"><default>false</default>
  </key>
  <key name="disable-history" type="b"><default>false</default>
   <summary>Disable forward and back buttons</summary></key>
 </schema>
</schemalist>"""


def _pack(window="ウェブ,Web"):
    entries = parse_gschema_xml(XML)
    rows = build_row_map(entries, [{
        "Enable adblock": "広告をブロックする",
        "Show location marker": "位置マーカーを表示する"}])
    negs = build_negative_map(entries)
    page_rows = [{"key": k, "labels": list(v)}
                 for sch in rows.values()
                 for k, v in sch.items()]
    neg_rows = [{"key": kw, "schema": sch, "key_name": kn}
                for sch, slot in negs.items()
                for kw, kn in slot.items()]
    return validate_pack({
        "pack": "epiphany",
        "dialog_pages": [{"page_label": "General",
                          "entries": [], "negatives": [],
                          "window": window,
                          "rows": page_rows,
                          "negative_rows": neg_rows}]})


def _snap(row_label="広告をブロックする", checked=False, title="ウェブ"):
    kids = [Node("c1", "chk", row_label, checked=checked,
                 role="check box")]
    prefs = Node("w2", "win", "Preferences",
                 children=tuple(kids))
    main = Node("w1", "win", title, focused=True,
                children=(prefs,))
    return Snapshot(rev=1, windows=(main,))


class RowGeneralization(unittest.TestCase):
    def test_entry_labels_drop_leading_verb(self):
        e = parse_gschema_xml(XML)[0]
        self.assertIn("Adblock", entry_labels(e))

    def test_negative_map_only_negative_keys(self):
        negs = build_negative_map(parse_gschema_xml(XML))
        self.assertEqual(
            negs["org.gnome.Epiphany.lockdown"]
            ["disable printing"], "disable-printing")
        self.assertNotIn("org.gnome.Epiphany.web", negs)

    def test_task_drops_generic_verb(self):
        hit = match_rule(
            "Turn on adblock in the Web preferences.",
            _snap(), packs=[_pack()])
        self.assertIsNotNone(hit)
        # toggle-noun may own a visible named row first;
        # either way the identified row flips.
        self.assertIn(hit.rule, ("dialog-row", "toggle-noun"))
        self.assertEqual(hit.actions[0].target, "c1")
        self.assertEqual(hit.actions[0].arg, "on")

    def test_label_containment_unique(self):
        hit = match_rule(
            "Turn on location marker in the Web preferences.",
            _snap(row_label="位置マーカーを表示する設定"),
            packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertIn(hit.rule, ("dialog-row", "toggle-noun"))
        self.assertEqual(hit.actions[0].target, "c1")


class NegativeRoute(unittest.TestCase):
    def test_turn_on_disable_key_sets_true(self):
        hit = match_rule(
            "Turn on disable printing in the Web preferences.",
            _snap(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-negative")
        self.assertEqual(
            hit.actions[0].arg,
            "app-setting:org.gnome.Epiphany.lockdown:"
            "disable-printing=true")

    def test_window_hint_mismatch_declines(self):
        hit = match_rule(
            "Turn on disable printing in the Web preferences.",
            _snap(title="Other"), packs=[_pack()])
        self.assertTrue(hit is None
                        or hit.rule != "dialog-negative")

    def test_no_pack_declines(self):
        hit = match_rule(
            "Turn on disable printing in the Web preferences.",
            _snap())
        self.assertTrue(hit is None
                        or hit.rule != "dialog-negative")

    def test_pack_negative_roundtrip(self):
        pack = _pack()
        again = validate_pack(pack.to_dict())
        self.assertEqual(again.dialog_pages[0].negative_rows,
                         pack.dialog_pages[0].negative_rows)

    def test_pack_negative_bad_key_rejected(self):
        with self.assertRaises(PackError):
            validate_pack({
                "pack": "x",
                "dialog_pages": [{
                    "page_label": "General",
                    "negative_rows": [{
                        "key": "disable printing",
                        "schema": "org.gnome.Epiphany.lockdown",
                        "key_name": "other-key"}]}]})


class AppSettingSpec(unittest.TestCase):
    def test_parse_and_argv(self):
        spec = ("app-setting:org.gnome.software:"
                "show-nonfree-ui=false")
        self.assertEqual(
            parse_native_app_setting_spec(spec),
            ("org.gnome.software", "show-nonfree-ui", "false"))
        self.assertEqual(canonical_native_spec(spec), spec)
        self.assertEqual(
            native_argv(spec),
            ["gsettings", "set", "org.gnome.software",
             "show-nonfree-ui", "false"])

    def test_denied_schema_rejected(self):
        with self.assertRaises(ActionError):
            parse_native_app_setting_spec(
                "app-setting:org.gnome.desktop.lockdown:"
                "disable-lock-screen=true")
        with self.assertRaises(ActionError):
            canonical_native_spec(
                "app-setting:org.gnome.system.location:"
                "enabled=true")

    def test_non_bool_rejected(self):
        with self.assertRaises(ActionError):
            parse_native_app_setting_spec(
                "app-setting:org.gnome.software:"
                "show-nonfree-ui=maybe")


if __name__ == "__main__":
    unittest.main()
