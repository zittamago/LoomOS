"""Set CY: absence-confirmed negative rows."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import probe_dconf_diff as P
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import PackError, validate_pack

_RDP = "org.gnome.desktop.remote-desktop.rdp"
_VNC = "org.gnome.desktop.remote-desktop.vnc"
ABSENT = [(_VNC, "enable"), (_RDP, "negotiate-port"),
          (_RDP, "view-only")]
STATE = {k: "false" for k in ABSENT}
WRITABLE = {k: True for k in ABSENT}
INFO = {"complete": True, "visited_tabs": ["a", "b"],
        "all_tabs": ["a", "b"], "views": []}
# CW live incidents: refused flips on dependent/locked rows
# whose labels match no absent key's material labels.
INCIDENTS = [
    {"row": "リモートコントロール", "tab": "デスクトップ共有",
     "error": "ActionError: refused"},
    {"row": "リモートログイン", "tab": "リモートログイン",
     "error": "ActionError: refused"}]
LABELS = {k: ["有効にする"] for k in ABSENT}


def pack():
    return [validate_pack({"pack": "cy", "dialog_pages": [{
        "page_label": "リモートデスクトップ",
        "entries": [], "negatives": [],
        "window": "設定,Settings",
        "rows": [{"key": "enable", "labels": ["有効にする"]}],
        "negative_rows": [
            {"key": "vnc enable", "schema": _VNC,
             "key_name": "enable"},
            {"key": "rdp negotiate port", "schema": _RDP,
             "key_name": "negotiate-port"},
            {"key": "rdp view only", "schema": _RDP,
             "key_name": "view-only"}],
        "explored_rows": [
            {"key": "rdp enable",
             "labels": ["デスクトップ共有"],
             "schema": _RDP, "key_name": "enable"}]}]})]


def snap():
    kids = [Node("g4", "grp", "リモートデスクトップ", children=(
        Node("c3", "chk", "デスクトップ共有(D)", checked=False,
             role="check box", accessible_id="suffixes"),
        Node("b14", "btn", "戻る", n_actions=0, focusable=True)))]
    return Snapshot(rev=1, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))


class AbsenceDecisions(unittest.TestCase):
    def decide(self, **kw):
        args = dict(absent=ABSENT, found={},
                    incidents=INCIDENTS, info=INFO,
                    row_labels=LABELS, state=STATE,
                    writable=WRITABLE)
        args.update(kw)
        return P.absence_decisions(**args)

    def test_cw_shape_confirms_all_three(self):
        confirmed, unconfirmed = self.decide()
        self.assertEqual([c["key"] for c in confirmed],
                         ["vnc enable", "rdp negotiate port",
                          "rdp view only"])
        self.assertEqual(unconfirmed, [])

    def test_incomplete_scan_blocks(self):
        confirmed, unconfirmed = self.decide(
            info={**INFO, "complete": False})
        self.assertEqual(confirmed, [])
        self.assertEqual(len(unconfirmed), 3)

    def test_found_row_blocks_only_that_key(self):
        confirmed, unconfirmed = self.decide(
            found={(_VNC, "enable"): {}})
        self.assertEqual(len(confirmed), 2)
        self.assertEqual(unconfirmed[0]["key"], "vnc enable")

    def test_multi_key_incident_blocks_all(self):
        confirmed, _ = self.decide(incidents=[
            {"row": "x", "changed": ["a b", "c d"]}])
        self.assertEqual(confirmed, [])

    def test_refused_candidate_row_blocks(self):
        labels = {k: ["リモートコントロール"] for k in ABSENT}
        confirmed, _ = self.decide(row_labels=labels)
        self.assertEqual(confirmed, [])

    def test_unwritable_and_denied_block(self):
        confirmed, _ = self.decide(
            writable={k: False for k in ABSENT})
        self.assertEqual(confirmed, [])
        confirmed, unconfirmed = self.decide(absent=[
            ("org.gnome.desktop.lockdown", "disable-printing")],
            state={("org.gnome.desktop.lockdown",
                    "disable-printing"): "false"},
            writable={("org.gnome.desktop.lockdown",
                       "disable-printing"): True},
            row_labels={})
        self.assertEqual(confirmed, [])
        self.assertIn("denied schema family",
                      unconfirmed[0]["reasons"])


class AbsenceRuntime(unittest.TestCase):
    def test_qualified_negative_roundtrip(self):
        p = pack()[0]
        again = validate_pack(p.to_dict())
        self.assertEqual(again.dialog_pages[0].negative_rows,
                         p.dialog_pages[0].negative_rows)

    def test_bad_qualifier_rejected(self):
        bad = pack()[0].to_dict()
        page = dict(bad["dialog_pages"][0])
        page["negative_rows"] = [
            {"key": "evil enable", "schema": _VNC,
             "key_name": "enable"}]
        bad["dialog_pages"] = [page]
        with self.assertRaises(PackError):
            validate_pack(bad)

    def test_vnc_enable_native(self):
        hit = match_rule(
            "Turn on vnc enable in the Settings preferences.",
            snap(), packs=pack())
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-negative")
        self.assertIn(f"{_VNC}:enable=true",
                      hit.actions[0].arg)

    def test_rdp_negotiate_port_native(self):
        hit = match_rule(
            "Turn off rdp negotiate port in the Settings "
            "preferences.", snap(), packs=pack())
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-negative")
        self.assertIn("negotiate-port=false", hit.actions[0].arg)

    def test_generic_enable_no_native(self):
        hit = match_rule(
            "Turn on enable in the Settings preferences.",
            snap(), packs=pack())
        if hit is not None:
            self.assertNotEqual(hit.rule, "dialog-negative")


if __name__ == "__main__":
    unittest.main()
