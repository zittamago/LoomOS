"""Set AX: dialog target-row identification/flip + nested focus."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.gschema_map import build_row_map, parse_gschema_xml
from aios.live import _grab_focus_chain
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

XML = """<?xml version="1.0"?>
<schemalist gettext-domain="gnome-system-monitor">
 <schema id="org.gnome.gnome-system-monitor.proctree" path="/x/">
  <key name="col-16-visible" type="b"><default>false</default>
   <summary>Show process “Waiting Channel” column on startup</summary></key>
  <key name="col-17-visible" type="b"><default>false</default>
   <summary>Show process “Control Group” column on startup</summary></key>
 </schema>
</schemalist>"""


def _pack():
    rows = build_row_map(
        parse_gschema_xml(XML),
        [{"Waiting Channel": "待機チャネル",
          "Control Group": "コントロールグループ"}])
    page_rows = [{"key": k, "labels": list(v)}
                 for k, v in rows[
                     "org.gnome.gnome-system-monitor.proctree"
                 ].items()]
    return validate_pack({
        "pack": "sysmon",
        "dialog_pages": [{"page_label": "プロセス",
                          "entries": [], "negatives": [],
                          "rows": page_rows}]})


def _snap(checked=False, twin_checked=None):
    kids = [Node("c1", "chk", "待機チャネル", checked=checked,
                 role="check box"),
            Node("c2", "chk", "コントロールグループ",
                 checked=False, role="check box")]
    if twin_checked is not None:
        kids.append(Node("c3", "chk", "待機チャネル",
                         checked=twin_checked, role="check box"))
    prefs = Node("w2", "win", "設定", children=tuple(kids))
    main = Node("w1", "win", "システムモニター", focused=True,
                children=(prefs,))
    return Snapshot(rev=1, windows=(main,))


class DialogRow(unittest.TestCase):
    def test_row_map_quoted_and_localized(self):
        rows = build_row_map(
            parse_gschema_xml(XML),
            [{"Waiting Channel": "待機チャネル"}])
        labels = rows["org.gnome.gnome-system-monitor.proctree"][
            "col 16 visible"]
        self.assertIn("Waiting Channel", labels)
        self.assertIn("待機チャネル", labels)

    def test_pack_rows_roundtrip(self):
        pack = _pack()
        self.assertTrue(pack.dialog_pages[0].rows)
        again = validate_pack(pack.to_dict())
        self.assertEqual(again.dialog_pages[0].rows,
                         pack.dialog_pages[0].rows)

    def test_flip_identified_row_in_nested_dialog(self):
        hit = match_rule(
            "Turn on col 16 visible in the System Monitor "
            "preferences.", _snap(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].target, "c1")
        self.assertEqual(hit.actions[0].arg, "on")

    def test_no_pack_declines(self):
        hit = match_rule(
            "Turn on col 16 visible in the System Monitor "
            "preferences.", _snap())
        self.assertTrue(hit is None or hit.rule != "dialog-row")

    def test_same_state_twins_flip_first(self):
        hit = match_rule(
            "Turn on col 16 visible in the System Monitor "
            "preferences.", _snap(twin_checked=False),
            packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c1")

    def test_differing_state_twins_decline(self):
        hit = match_rule(
            "Turn on col 16 visible in the System Monitor "
            "preferences.", _snap(twin_checked=True),
            packs=[_pack()])
        self.assertTrue(hit is None or hit.rule != "dialog-row")

    def test_already_wanted_done(self):
        hit = match_rule(
            "Turn on col 16 visible in the System Monitor "
            "preferences.", _snap(checked=True), packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "done")


class _Obj:
    def __init__(self, role, parent=None, grab=False):
        self._role, self._parent = role, parent
        self.grab_ok = grab
        self.grabbed = False

    def get_role_name(self):
        return self._role

    def get_parent(self):
        return self._parent

    def grab_focus(self):
        self.grabbed = True
        return self.grab_ok


class NestedFocus(unittest.TestCase):
    def test_dialog_grab_then_row_retry(self):
        dialog = _Obj("dialog", grab=True)
        row = _Obj("check box", parent=dialog, grab=False)
        # Row refuses until its dialog holds focus.
        orig = row.grab_focus

        def grab():
            return dialog.grabbed
        row.grab_focus = grab
        self.assertTrue(_grab_focus_chain(row))
        self.assertTrue(dialog.grabbed)

    def test_no_grab_no_press(self):
        dialog = _Obj("dialog", grab=False)
        row = _Obj("check box", parent=dialog, grab=False)
        self.assertFalse(_grab_focus_chain(row))


if __name__ == "__main__":
    unittest.main()
