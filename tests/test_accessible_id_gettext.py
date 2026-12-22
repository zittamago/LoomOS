"""AccessibleId plumbing + gettext-shim join (spike A/B)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.atspi import convert
from aios.gettext_log import join_stats, parse_log


def _raw(children):
    return [{"role": "application", "name": "app", "states": [],
             "value": None, "children": [
                 {"role": "frame", "name": "設定",
                  "states": ["showing", "active"], "value": None,
                  "children": children}]}]


class AccessibleIdTest(unittest.TestCase):
    def test_convert_preserves_id(self):
        snap, _ = convert(_raw([
            {"role": "switch", "name": "夜間モード",
             "accessible_id": "night_light_switch",
             "states": ["showing", "enabled", "focusable"],
             "value": None, "children": [], "n_actions": 1}]),
            app="app")
        nodes = list(snap.walk())
        chk = [n for n in nodes if n.kind == "chk"]
        assert chk and chk[0].accessible_id == "night_light_switch"

    def test_switch_row_falls_back_to_row_id(self):
        snap, _ = convert(_raw([
            {"role": "list item", "name": "夜間モード",
             "accessible_id": "night_light_row",
             "states": ["showing", "enabled", "focusable"],
             "value": None, "n_actions": 0, "children": [
                 {"role": "label", "name": "夜間モード",
                  "states": ["showing"], "value": None,
                  "children": []},
                 {"role": "switch", "name": "",
                  "states": ["showing", "enabled"],
                  "value": None, "children": [],
                  "n_actions": 1}]}]), app="app")
        chk = [n for n in snap.walk() if n.kind == "chk"]
        assert chk and chk[0].accessible_id == "night_light_row"


LOG = (
    "100\tgnome-control-center\tNight Light\t夜間モード\n"
    "100\tgnome-control-center\tNight Light\t夜間モード\n"
    "100\tgtk40\tCancel\tキャンセル\n"
    "100\tgtk40\tAbort\tキャンセル\n"
    "200\tother\tSettings\t設定\n"
    "100\tgnome-control-center\tTyping\\tTab\tタイピング(T)\n"
    "bad line\n"
)


class GettextJoinTest(unittest.TestCase):
    def test_parse_dedupes_and_unescapes(self):
        rows = parse_log(LOG)
        assert len(rows) == 5
        assert any(r["msgid"] == "Typing\tTab" for r in rows)

    def test_join_pid_scoped(self):
        rows = parse_log(LOG)
        out = join_stats(["夜間モード", "キャンセル", "設定",
                          "タイピング", "不在"],
                         rows, pid=100)
        # 夜間モード unique, キャンセル ambiguous (2 msgids),
        # 設定 only in pid 200 -> miss, タイピング via mnemonic
        # variant unique, 不在 miss.
        assert (out["unique"], out["ambiguous"], out["miss"]) \
            == (2, 1, 2)

    def test_join_any_pid_contrast(self):
        rows = parse_log(LOG)
        out = join_stats(["設定"], rows, pid=None)
        assert out["unique"] == 1


if __name__ == "__main__":
    unittest.main()
