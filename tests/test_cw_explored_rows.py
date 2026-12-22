"""Set CW: dconf-diff explored rows disambiguate duplicates."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import PackError, validate_pack

_RDP = "org.gnome.desktop.remote-desktop.rdp"
_VNC = "org.gnome.desktop.remote-desktop.vnc"


def pack():
    return [validate_pack({"pack": "cw", "dialog_pages": [{
        "page_label": "リモートデスクトップ",
        "entries": [], "negatives": [],
        "window": "設定,Settings",
        "rows": [
            {"key": "enable", "labels": ["RDP 有効"]},
            {"key": "enable", "labels": ["VNC 有効"]}],
        "negative_rows": [],
        "explored_rows": [
            {"key": "vnc enable",
             "labels": ["デスクトップ共有"],
             "schema": _VNC, "key_name": "enable"},
            {"key": "rdp enable",
             "labels": ["リモートログイン"],
             "schema": _RDP, "key_name": "enable"}]}]})]


def snap():
    # CU live shape: inside subpage, VNC tab active, its
    # enable chk tab-named, RDP tab btn beside it.
    kids = [
        Node("b1", "btn", "システム", n_actions=0,
             focusable=True, role="list item"),
        Node("g4", "grp", "リモートデスクトップ", children=(
            Node("g5", "grp", "デスクトップ共有(S)", children=(
                Node("c3", "chk", "デスクトップ共有(D)",
                     checked=False, role="check box",
                     accessible_id="suffixes"),
                Node("c4", "chk", "リモートコントロール(C)",
                     checked=False, role="check box",
                     accessible_id="suffixes"))),
            Node("b14", "btn", "戻る", n_actions=0,
                 focusable=True),
            Node("b15", "btn", "デスクトップ共有(S)",
                 n_actions=0, focusable=True, focused=True),
            Node("b16", "btn", "リモートログイン(L)",
                 n_actions=0, focusable=True)))]
    return Snapshot(rev=1, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))


class ExploredRows(unittest.TestCase):
    def test_vnc_enable_flips_explored_row(self):
        hit = match_rule(
            "Turn on vnc enable in the Settings preferences.",
            snap(), packs=pack())
        self.assertIsNotNone(hit)
        self.assertEqual(
            (hit.actions[0].verb, hit.actions[0].target),
            ("chk", "c3"))
        self.assertIn("explored-label", hit.reason)

    def test_rdp_enable_presses_explored_tab(self):
        hit = match_rule(
            "Turn on rdp enable in the Settings preferences.",
            snap(), packs=pack())
        self.assertIsNotNone(hit)
        self.assertEqual(
            (hit.actions[0].verb, hit.actions[0].target),
            ("act", "b16"))
        self.assertIn("explored-tab", hit.reason)

    def test_generic_enable_still_declines_flip(self):
        hit = match_rule(
            "Turn on enable in the Settings preferences.",
            snap(), packs=pack())
        if hit is not None:
            self.assertNotEqual(hit.actions[0].verb, "chk")

    def test_pack_roundtrip_and_validation(self):
        p = pack()[0]
        again = validate_pack(p.to_dict())
        self.assertEqual(
            again.dialog_pages[0].explored_rows,
            p.dialog_pages[0].explored_rows)
        bad = p.to_dict()
        page = dict(bad["dialog_pages"][0])
        page["explored_rows"] = [
            {"key": "vnc frobnicate", "labels": ["x"],
             "schema": _VNC, "key_name": "enable"}]
        bad["dialog_pages"] = [page]
        with self.assertRaises(PackError):
            validate_pack(bad)


if __name__ == "__main__":
    unittest.main()
