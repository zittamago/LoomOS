"""Set CG: aid+label identification + GUI-less negative."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import app_setting_denied, \
    parse_native_app_setting_spec
from aios.gschema_map import build_negative_map, \
    parse_gschema_xml
from aios.model import Node, Snapshot
from aios.rules import _aid_matches_key, _aid_tokens, \
    match_rule
from aios.setup_pack import validate_pack

XML = """<?xml version="1.0"?>
<schemalist gettext-domain="x">
 <schema id="org.gnome.mutter.wayland" path="/m/">
  <key name="xwayland-allow-byte-swapped-clients" type="b">
   <default>false</default>
   <summary>Allow byte-swapped clients</summary></key>
 </schema>
 <schema id="org.gnome.shell.app-switcher" path="/s/">
  <key name="current-workspace-only" type="b">
   <default>false</default>
   <summary>Current workspace only</summary></key>
 </schema>
 <schema id="org.gnome.settings-daemon.plugins.housekeeping"
         path="/h/">
  <key name="donation-reminder-enabled" type="b">
   <default>true</default>
   <summary>Donation reminder</summary></key>
 </schema>
 <schema id="org.freedesktop.Tracker3.FTS" path="/t/">
  <key name="enable-unaccent" type="b"><default>false</default>
   <summary>Unaccent</summary></key>
 </schema>
 <schema id="org.gnome.desktop.peripherals.tablet">
  <key name="keep-aspect" type="b"><default>false</default>
   <summary>Keep aspect</summary></key>
  <key name="disable-thing" type="b"><default>false</default>
  </key>
 </schema>
 <schema id="org.gtk.gtk4.Settings.Debug" path="/d/">
  <key name="inspector-warning" type="b"><default>true</default>
   <summary>Inspector warning</summary></key>
 </schema>
 <schema id="org.gnome.desktop.interface" path="/i/">
  <key name="show-battery-percentage" type="b">
   <default>false</default>
   <summary>Show battery percentage</summary></key>
 </schema>
</schemalist>"""


def _pack():
    return validate_pack({
        "pack": "cg",
        "dialog_pages": [{
            "page_label": "General", "entries": [],
            "negatives": [], "window": "ウェブ,Web",
            "rows": [
                {"key": "enable adblock",
                 "labels": ["Enable adblock", "広告をブロックする"]},
                {"key": "show location marker",
                 "labels": ["Show location marker"]}],
            "negative_rows": []}]})


def _snap(kids):
    prefs = Node("w2", "win", "Preferences",
                 children=tuple(kids))
    main = Node("w1", "win", "ウェブ", focused=True,
                children=(prefs,))
    return Snapshot(rev=1, windows=(main,))


class AidTokens(unittest.TestCase):
    def test_semantic_ids(self):
        n = Node("c1", "chk", "x",
                 accessible_id="enable_adblock_switch")
        self.assertTrue(_aid_matches_key(n, "enable adblock"))
        n2 = Node("c1", "chk", "x",
                  accessible_id="showLocationMarkerRow")
        self.assertTrue(
            _aid_matches_key(n2, "show location marker"))

    def test_generic_ids_never_match(self):
        for aid in ("___object_4___", "AdwViewSwitcherButton",
                    "switcher", "CcSearchPanelRow", ""):
            n = Node("c1", "chk", "x", accessible_id=aid)
            self.assertFalse(
                _aid_matches_key(n, "enable adblock"), aid)
        self.assertEqual(_aid_tokens(
            Node("c1", "chk", "x",
                 accessible_id="___object_4___")), set())


class AidLabelRow(unittest.TestCase):
    def test_aid_identifies_row_label_differs(self):
        snap = _snap([
            Node("c1", "chk", "コンテンツ制限", checked=False,
                 role="check box",
                 accessible_id="enable_adblock_switch"),
            Node("c2", "chk", "位置", checked=False,
                 role="check box",
                 accessible_id="show_location_marker")])
        hit = match_rule(
            "Turn on adblock in the Web preferences.",
            snap, packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c1")

    def test_aid_disambiguates_differing_twins(self):
        snap = _snap([
            Node("c1", "chk", "広告をブロックする", checked=True,
                 role="check box"),
            Node("c2", "chk", "広告をブロックする", checked=False,
                 role="check box",
                 accessible_id="enable_adblock_switch")])
        hit = match_rule(
            "Turn on adblock in the Web preferences.",
            snap, packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].target, "c2")

    def test_sibling_label_not_flipped_by_aid(self):
        snap = _snap([
            Node("c1", "chk", "Show location marker",
                 checked=False, role="check box",
                 accessible_id="enable_adblock_switch")])
        hit = match_rule(
            "Turn on adblock in the Web preferences.",
            snap, packs=[_pack()])
        # sibling exact label owns the row; no dialog-row flip
        self.assertTrue(
            hit is None or hit.rule != "dialog-row"
            or hit.actions[0].target != "c1")


class GuiLessNegative(unittest.TestCase):
    def test_gui_less_families_negative(self):
        negs = build_negative_map(parse_gschema_xml(XML))
        self.assertIn("org.gnome.mutter.wayland", negs)
        self.assertIn("org.gnome.shell.app-switcher", negs)
        self.assertIn(
            "org.gnome.settings-daemon.plugins.housekeeping",
            negs)
        self.assertIn("org.freedesktop.Tracker3.FTS", negs)
        self.assertNotIn("org.gnome.desktop.interface", negs)
        self.assertIn("org.gtk.gtk4.Settings.Debug", negs)

    def test_relocatable_unaddressed_not_closable(self):
        negs = build_negative_map(parse_gschema_xml(XML),
                                  addressed_only=True)
        self.assertNotIn(
            "org.gnome.desktop.peripherals.tablet", negs)

    def test_deny_exceptions_narrow(self):
        self.assertFalse(app_setting_denied(
            "org.gnome.settings-daemon.plugins.housekeeping"))
        self.assertFalse(app_setting_denied(
            "org.freedesktop.Tracker3.FTS"))
        self.assertTrue(app_setting_denied(
            "org.gnome.settings-daemon.plugins.power"))
        self.assertTrue(app_setting_denied(
            "org.freedesktop.systemd1"))
        self.assertTrue(app_setting_denied(
            "org.gnome.desktop.lockdown"))
        self.assertEqual(
            parse_native_app_setting_spec(
                "app-setting:org.freedesktop.Tracker3.FTS:"
                "enable-unaccent=true"),
            ("org.freedesktop.Tracker3.FTS",
             "enable-unaccent", "true"))


if __name__ == "__main__":
    unittest.main()
