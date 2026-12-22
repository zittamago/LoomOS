"""Set BV: relocatable schema path + negative coverage.

BU seams: Epiphany.state is relocatable, so the pack
negative row carried the plain id and the native
app-setting gsettings set failed (reset/scoring too);
Clocks state.window maximized was not classified
negative at all (negative_rows 0).
"""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import (ActionError, canonical_native_spec,
                          native_argv,
                          parse_native_app_setting_spec)
from aios.gschema_map import (build_negative_map,
                              parse_gschema_xml,
                              relocatable_candidate_path)
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import PackError, validate_pack

XML = """<?xml version="1.0"?>
<schemalist gettext-domain="epiphany">
 <schema id="org.gnome.Epiphany.state">
  <key name="is-maximized" type="b"><default>false</default>
   <summary>Whether the window is maximized</summary></key>
 </schema>
 <schema id="org.gnome.clocks.state.window">
  <key name="maximized" type="b"><default>false</default>
   <summary>Whether the window is maximized</summary></key>
  <key name="fullscreen" type="b"><default>false</default>
   <summary>Whether the window is fullscreen</summary></key>
 </schema>
 <schema id="org.gnome.Epiphany.web"
         path="/org/gnome/epiphany/web/">
  <key name="enable-adblock" type="b"><default>true</default>
   <summary>Enable adblock</summary></key>
 </schema>
</schemalist>"""

ADDRESSED = ("org.gnome.Epiphany.state"
             ":/org/gnome/epiphany/state/")


def _entries():
    out = []
    for e in parse_gschema_xml(XML):
        if e.schema == "org.gnome.Epiphany.state":
            e = replace(
                e, instance_path="/org/gnome/epiphany/state/")
        out.append(e)
    return out


class RelocatableParse(unittest.TestCase):
    def test_path_attr_and_relocatable(self):
        by_id = {e.schema: e for e in parse_gschema_xml(XML)}
        self.assertTrue(
            by_id["org.gnome.Epiphany.state"].relocatable)
        web = by_id["org.gnome.Epiphany.web"]
        self.assertFalse(web.relocatable)
        self.assertEqual(web.path, "/org/gnome/epiphany/web/")
        self.assertEqual(web.addressed_schema,
                         "org.gnome.Epiphany.web")

    def test_candidate_path(self):
        self.assertEqual(
            relocatable_candidate_path(
                "org.gnome.Epiphany.state"),
            "/org/gnome/epiphany/state/")
        self.assertEqual(relocatable_candidate_path("x"), "")

    def test_addressed_negative_map(self):
        negs = build_negative_map(_entries())
        self.assertEqual(negs[ADDRESSED]["is maximized"],
                         "is-maximized")
        self.assertNotIn("org.gnome.Epiphany.state", negs)


class NegativeCoverage(unittest.TestCase):
    def test_clocks_maximized_negative(self):
        negs = build_negative_map(parse_gschema_xml(XML))
        slot = negs["org.gnome.clocks.state.window"]
        self.assertEqual(slot["maximized"], "maximized")
        self.assertEqual(slot["fullscreen"], "fullscreen")

    def test_adblock_not_negative(self):
        negs = build_negative_map(parse_gschema_xml(XML))
        self.assertNotIn("org.gnome.Epiphany.web", negs)


class AddressedSpec(unittest.TestCase):
    SPEC = f"app-setting:{ADDRESSED}:is-maximized=true"

    def test_parse_canonical_argv(self):
        self.assertEqual(
            parse_native_app_setting_spec(self.SPEC),
            (ADDRESSED, "is-maximized", "true"))
        self.assertEqual(canonical_native_spec(self.SPEC),
                         self.SPEC)
        self.assertEqual(
            native_argv(self.SPEC),
            ["gsettings", "set", ADDRESSED,
             "is-maximized", "true"])

    def test_denied_base_with_path_rejected(self):
        with self.assertRaises(ActionError):
            parse_native_app_setting_spec(
                "app-setting:org.gnome.desktop.lockdown"
                ":/org/gnome/desktop/lockdown/"
                ":disable-lock-screen=true")

    def test_bad_paths_rejected(self):
        for spec in (
                "app-setting:org.gnome.Epiphany.state"
                ":org/gnome/epiphany/state:is-maximized=true",
                "app-setting:org.gnome.Epiphany.state"
                ":/org/../state/:is-maximized=true",
                "app-setting:org.gnome.Epiphany.state"
                ":/org/gnome/epiphany/state:is-maximized=true"):
            with self.assertRaises(ActionError, msg=spec):
                parse_native_app_setting_spec(spec)


class AddressedPackAndRule(unittest.TestCase):
    def _pack(self):
        return validate_pack({
            "pack": "epiphany",
            "dialog_pages": [{
                "page_label": "General", "entries": [],
                "negatives": [], "window": "ウェブ,Web",
                "rows": [],
                "negative_rows": [{
                    "key": "is maximized",
                    "schema": ADDRESSED,
                    "key_name": "is-maximized"}]}]})

    def test_pack_roundtrip(self):
        pack = self._pack()
        again = validate_pack(pack.to_dict())
        self.assertEqual(again.dialog_pages[0].negative_rows,
                         pack.dialog_pages[0].negative_rows)

    def test_pack_bad_path_rejected(self):
        with self.assertRaises(PackError):
            validate_pack({
                "pack": "x",
                "dialog_pages": [{
                    "page_label": "General",
                    "negative_rows": [{
                        "key": "is maximized",
                        "schema": "org.gnome.Epiphany.state"
                                  ":/org/../state/",
                        "key_name": "is-maximized"}]}]})

    def test_dialog_negative_fires_addressed(self):
        main = Node("w1", "win", "ウェブ", focused=True,
                    children=(Node("c1", "chk", "広告",
                                   role="check box"),))
        snap = Snapshot(rev=1, windows=(main,))
        hit = match_rule(
            "Turn on is maximized in the Web preferences.",
            snap, packs=[self._pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-negative")
        self.assertEqual(hit.actions[0].arg,
                         f"app-setting:{ADDRESSED}"
                         ":is-maximized=true")


if __name__ == "__main__":
    unittest.main()


class DuplicateNegative(unittest.TestCase):
    def _pack(self, pages):
        return validate_pack({"pack": "papers",
                              "dialog_pages": pages})

    def _page(self, window, rows):
        return {"page_label": "General", "entries": [],
                "negatives": [], "window": window, "rows": [],
                "negative_rows": rows}

    def _snap(self):
        main = Node("w1", "win", "Papers", focused=True,
                    children=(Node("c1", "chk", "x",
                                   role="check box"),))
        return Snapshot(rev=1, windows=(main,))

    def test_same_page_duplicates_set_all(self):
        rows = [{"key": "window maximized",
                 "schema": "org.gnome.Papers.Previewer",
                 "key_name": "window-maximized"},
                {"key": "window maximized",
                 "schema": "org.gnome.Papers.Default",
                 "key_name": "window-maximized"}]
        hit = match_rule(
            "Turn on window maximized in the Papers "
            "preferences.", self._snap(),
            packs=[self._pack([self._page("Papers", rows)])])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-negative")
        self.assertEqual(len(hit.actions), 1)
        # second duplicate fires next step (history guard
        # is per-spec, native is one-per-batch)
        hist = [f"native {hit.actions[0].arg} @1"]
        hit2 = match_rule(
            "Turn on window maximized in the Papers "
            "preferences.", self._snap(),
            packs=[self._pack([self._page("Papers", rows)])],
            history=hist)
        self.assertIsNotNone(hit2)
        self.assertEqual(hit2.rule, "dialog-negative")
        self.assertNotEqual(hit2.actions[0].arg,
                            hit.actions[0].arg)

    def test_cross_page_duplicates_decline(self):
        row = lambda sch: [{"key": "maximized",
                            "schema": sch,
                            "key_name": "maximized"}]
        pages = [self._page("Papers",
                            row("org.gnome.Papers.Previewer")),
                 self._page("Papers",
                            row("org.gnome.nautilus.window-state"))]
        hit = match_rule(
            "Turn on maximized in the Papers preferences.",
            self._snap(), packs=[self._pack(pages)])
        self.assertTrue(hit is None
                        or hit.rule != "dialog-negative")
