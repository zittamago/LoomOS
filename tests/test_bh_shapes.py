"""Set BH: btn row flip, multilingual .mo, Shell app-id."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.atspi import convert, kind_for
from aios.gschema_map import (build_row_map, entry_labels,
                              infer_domains, parse_gschema_xml,
                              parse_source_labels)
from aios.live import flatten_candidates
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack
from aios.shell_appid import probe_shell_appid

ANTHY_XML = """<?xml version="1.0"?>
<schemalist>
 <schema id="org.freedesktop.ibus.engine.anthy.common" path="/x/">
  <key name="show-dict-config" type="b"><default>false</default>
   <summary>Show Dictionary Configuration</summary></key>
  <key name="show-input-mode" type="b"><default>true</default>
   <summary>Show Input Mode</summary></key>
 </schema>
</schemalist>"""


def _cell(name, checked=None, toggle=True):
    states = ["showing", "visible", "enabled", "sensitive",
              "focusable"]
    if checked:
        states.append("checked")
    actions = (["toggle", "expand or contract", "edit",
                "activate"] if toggle else
               ["expand or contract", "edit", "activate"])
    return {"name": name, "role": "table cell",
            "states": states, "n_actions": len(actions),
            "actions": actions, "children": []}


def _anthy_raw():
    table = {"name": "", "role": "table",
             "states": ["showing", "visible", "enabled"],
             "n_actions": 0, "actions": [],
             "children": [
                 _cell("", checked=False),
                 _cell("入力モード", toggle=False),
                 _cell("", checked=True),
                 _cell("辞書 - Anthy", toggle=False)]}
    win = {"name": "IBus-Anthy の設定", "role": "frame",
           "states": ["showing", "visible", "enabled", "active"],
           "n_actions": 0, "actions": [], "children": [table]}
    return [{"name": "ibus-setup-anthy", "role": "application",
             "states": [], "n_actions": 0, "actions": [],
             "children": [win]}]


class BtnRowObservation(unittest.TestCase):
    def test_toggle_action_cell_is_chk_even_when_off(self):
        self.assertEqual(
            kind_for("table cell", ["visible"], ["toggle"]),
            "chk")
        self.assertEqual(
            kind_for("table cell", ["visible"],
                     ["expand or contract", "activate"]),
            "btn")

    def test_off_row_merges_to_labelled_chk(self):
        snap, _stats = convert(_anthy_raw())
        chks = {n.label: n.checked for n in snap.walk()
                if n.kind == "chk"}
        self.assertEqual(chks.get("入力モード"), False)
        self.assertEqual(chks.get("辞書 - Anthy"), True)

    def test_live_candidates_adopt_pair_labels(self):
        cands = flatten_candidates(_anthy_raw())
        named = {(c.kind, c.name) for c in cands}
        self.assertIn(("chk", "入力モード"), named)
        self.assertIn(("chk", "辞書 - Anthy"), named)


class MoMultilingual(unittest.TestCase):
    def test_domain_inference_without_gettext_domain(self):
        entries = parse_gschema_xml(ANTHY_XML)
        domains = infer_domains(
            entries,
            ["/usr/share/glib-2.0/schemas/"
             "org.freedesktop.ibus.engine.anthy.gschema.xml"])
        self.assertIn("ibus-anthy", domains)

    def test_localized_labels_first_and_casefold_match(self):
        entries = parse_gschema_xml(ANTHY_XML)
        rows = build_row_map(entries, [
            {"Input mode": "入力モード",
             "Dictionary - Anthy": "辞書 - Anthy"},
            {"Dictionary - Anthy": "词典 - Anthy"}])
        labels = rows[
            "org.freedesktop.ibus.engine.anthy.common"][
            "show dict config"]
        # verb-stripped summary "Dictionary Configuration"
        # does not match; key-word/en forms remain, and no
        # crash.  Input-mode row gets the ja label first.
        self.assertTrue(labels)
        labels2 = rows[
            "org.freedesktop.ibus.engine.anthy.common"][
            "show input mode"]
        self.assertEqual(labels2[0], "入力モード")

    def test_source_labels_bind_key_to_ui_label(self):
        src = ("l.append(['show-dict-config',\n"
               "  prefs.get_value('common', "
               "'show-dict-config'),\n"
               "  _(\"Dictionary - Anthy\")])\n"
               "l.append(['show-input-mode', x, "
               "_(\"Input mode\")])\n")
        out = parse_source_labels(
            src, ["show-dict-config", "show-input-mode"])
        self.assertEqual(out["show-dict-config"],
                         ("Dictionary - Anthy",))
        self.assertEqual(out["show-input-mode"],
                         ("Input mode",))

    def test_pack_accepts_multilingual_labels(self):
        pack = validate_pack({
            "pack": "x",
            "dialog_pages": [{
                "page_label": "一般", "entries": [],
                "negatives": [], "window": "Anthy",
                "rows": [{"key": "show input mode",
                          "labels": [f"label{i}"
                                     for i in range(12)]}]}]})
        self.assertEqual(
            len(pack.dialog_pages[0].rows[0][1]), 12)


class BtnRowFlip(unittest.TestCase):
    def _pack(self):
        return validate_pack({
            "pack": "anthy",
            "dialog_pages": [{
                "page_label": "一般", "entries": [],
                "negatives": [], "window": "Anthy",
                "rows": [{"key": "show dict config",
                          "labels": ["辞書 - Anthy",
                                     "Dictionary - Anthy"]}]}]})

    def _snap(self, role):
        btn = Node("b1", "btn", "辞書 - Anthy", role=role)
        prefs = Node("w2", "win", "IBus-Anthy の設定",
                     children=(btn,))
        main = Node("w1", "win", "Anthy", focused=True,
                    children=(prefs,))
        return Snapshot(rev=1, windows=(main,))

    def test_plain_button_row_flips_once(self):
        hit = match_rule(
            "Turn on show dict config in the IBus Anthy "
            "Setup preferences.", self._snap("button"),
            packs=[self._pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "act")

    def test_table_cell_btn_never_act_flips(self):
        hit = match_rule(
            "Turn on show dict config in the IBus Anthy "
            "Setup preferences.", self._snap("table cell"),
            packs=[self._pack()])
        self.assertTrue(hit is None or hit.rule != "dialog-row")


class ShellAppId(unittest.TestCase):
    def test_access_denied_is_infeasible(self):
        def runner(method):
            return SimpleNamespace(
                returncode=1, stdout="",
                stderr="GDBus.Error:org.freedesktop.DBus."
                       "Error.AccessDenied: not allowed")
        verdict = probe_shell_appid(runner)
        self.assertFalse(verdict["feasible"])
        self.assertEqual(
            verdict["methods"]["GetWindows"],
            "access-denied")

    def test_ok_is_feasible(self):
        def runner(method):
            return SimpleNamespace(returncode=0,
                                   stdout="({'a': {}},)",
                                   stderr="")
        self.assertTrue(probe_shell_appid(runner)["feasible"])


if __name__ == "__main__":
    unittest.main()
