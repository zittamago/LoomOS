"""L0 nav graph: pack validation + deterministic route walk."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import PackError, validate_pack

_RDP = {
    "key_words": "rdp enable",
    "schema": "org.gnome.desktop.remote-desktop.rdp",
    "key_name": "enable",
    "row_label": "デスクトップ共有",
    "row_aid": "desktop_sharing_switch",
    "panel": "system",
    "subpage_label": "リモートデスクトップ",
    "subpage_aid": "remote_desktop_row",
    "window": "設定,Settings",
}
_EDITOR = {
    "key_words": "show grid",
    "schema": "org.gnome.TextEditor",
    "key_name": "show-grid",
    "row_label": "グリッドを表示",
    "row_aid": "",
    "panel": "",
    "subpage_label": "",
    "subpage_aid": "",
    "window": "gnome-text-editor,テキストエディター,Text Editor",
}


def _pack(entries=(_RDP, _EDITOR)):
    return validate_pack({"pack": "navtest", "schema": 2,
                          "nav_graph": list(entries)})


def _settings_snap(kids, title="システム"):
    sidebar = [Node("s1", "btn", "システム", role="list item"),
               Node("s2", "btn", "サウンド", role="list item")]
    win = Node("w1", "win", title, focused=True,
               children=tuple(sidebar + list(kids)))
    return Snapshot(rev=1, windows=(win,))


class NavGraphPack(unittest.TestCase):
    def test_roundtrip_and_old_pack_compat(self):
        pack = _pack()
        again = validate_pack(pack.to_dict())
        self.assertEqual(again.nav_graph, pack.nav_graph)
        old = validate_pack({"pack": "old", "schema": 1})
        self.assertEqual(old.nav_graph, ())

    def test_validation_rejects_bad_entries(self):
        for bad in (
                {**_RDP, "panel": "System; rm"},
                {**_RDP, "key_words": "enable"},  # ok actually
                {**_RDP, "row_label": ""},
                {**_RDP, "schema": "not a schema"},
                {**_RDP, "key_name": "Enable"},
                {**_RDP, "verb": "chk"},
                {**_EDITOR, "key_words": "grid"}):
            if bad["key_words"] == "enable" and \
                    bad.get("panel") == "system":
                continue  # generic key_words is valid shape
            with self.assertRaises(PackError, msg=str(bad)):
                _pack([bad])


class NavGraphRule(unittest.TestCase):
    TASK = ("Turn on rdp enable in the Settings "
            "preferences.")

    def test_panel_deep_link_first(self):
        # On the sound panel: graph deep-links system, no search.
        snap = _settings_snap([], title="サウンド")
        hit = match_rule(self.TASK, snap, packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "nav-graph")
        self.assertEqual(hit.actions[0].verb, "native")
        self.assertIn("settings-panel:system",
                      hit.actions[0].arg)

    def test_settle_then_decline(self):
        snap = _settings_snap([], title="サウンド")
        hist = ["native settings-panel:system"]
        hit = match_rule(self.TASK, snap, history=hist,
                         packs=[_pack()])
        self.assertEqual(hit.rule, "nav-graph")
        self.assertEqual(hit.actions[0].verb, "wait")
        hit = match_rule(self.TASK, snap,
                         history=hist + ["wait 1200"],
                         packs=[_pack()])
        self.assertTrue(hit is None or hit.rule != "nav-graph")

    def test_subpage_entry_press(self):
        entry = Node("e1", "btn", "リモートデスクトップ(E)",
                     role="list item", n_actions=0,
                     focusable=True,
                     accessible_id="remote_desktop_row")
        hit = match_rule(self.TASK, _settings_snap([entry]),
                         packs=[_pack()])
        self.assertEqual(hit.rule, "nav-graph")
        self.assertEqual(hit.actions[0].verb, "act")
        self.assertEqual(hit.actions[0].target, "e1")
        self.assertIn("subpage=リモートデスクトップ", hit.reason)

    def test_row_flip_and_done(self):
        row = Node("c1", "chk", "デスクトップ共有(D)",
                   checked=False, role="check box",
                   accessible_id="desktop_sharing_switch")
        snap = _settings_snap([row], title="リモートデスクトップ")
        hit = match_rule(self.TASK, snap, packs=[_pack()])
        self.assertEqual(hit.rule, "nav-graph")
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].arg, "on")
        self.assertIn("via aid", hit.reason)
        row_on = Node("c1", "chk", "デスクトップ共有(D)",
                      checked=True, role="check box",
                      accessible_id="desktop_sharing_switch")
        hit = match_rule(
            self.TASK,
            _settings_snap([row_on], title="リモートデスクトップ"),
            packs=[_pack()])
        self.assertEqual(hit.actions[0].verb, "done")

    def test_same_label_collision_needs_aid(self):
        vnc = {**_RDP, "key_words": "vnc enable",
               "schema": "org.gnome.desktop.remote-desktop.vnc",
               "row_aid": ""}
        row = Node("c1", "chk", "デスクトップ共有",
                   checked=False, role="check box")
        snap = _settings_snap([row], title="リモートデスクトップ")
        hit = match_rule(self.TASK, snap,
                         packs=[_pack([_RDP, vnc])])
        # Row carries no aid and the label collides across
        # backends: nav-graph must not flip it.
        self.assertTrue(hit is None or hit.rule != "nav-graph"
                        or hit.actions[0].verb != "chk")

    def test_generic_aid_does_not_outrank_label(self):
        # DC probe live: enable_switch aid repeats on the
        # bounce/sticky/slowkeys rows; aid alone would flip
        # the first twin.  Exact label must win.
        entry = {**_RDP, "key_words": "stickykeys enable",
                 "schema": "org.gnome.desktop.a11y.keyboard",
                 "key_name": "stickykeys-enable",
                 "row_label": "固定キー",
                 "row_aid": "enable_switch",
                 "panel": "universal-access",
                 "subpage_label": "タイピング"}
        rows = [Node("c1", "chk", "バウンスキー", checked=False,
                     role="check box",
                     accessible_id="enable_switch"),
                Node("c2", "chk", "固定キー", checked=False,
                     role="check box",
                     accessible_id="enable_switch")]
        hit = match_rule(
            "Turn on stickykeys enable in the Settings "
            "preferences.",
            _settings_snap(rows, title="タイピング"),
            packs=[_pack([entry])])
        self.assertEqual(hit.rule, "nav-graph")
        self.assertEqual(hit.actions[0].target, "c2")

    def test_generic_aid_alone_never_flips(self):
        # DD live: row_aid=suffixes unique in the initial
        # snapshot flipped a header chk, not the rdp row.
        entry = {**_RDP, "row_aid": "suffixes"}
        header = Node("c3", "chk", "検索", checked=True,
                      role="check box",
                      accessible_id="suffixes")
        hit = match_rule(
            "Turn off rdp enable in the Settings "
            "preferences.",
            _settings_snap([header], title="システム"),
            packs=[_pack([entry])])
        self.assertTrue(hit is None or hit.rule != "nav-graph"
                        or hit.actions[0].verb != "chk")

    def test_on_panel_entry_absent_deep_links_once(self):
        # DC live: host panel top, entry below fold/pruned.
        hit = match_rule(self.TASK, _settings_snap([]),
                         packs=[_pack()])
        self.assertEqual(hit.rule, "nav-graph")
        self.assertEqual(hit.actions[0].verb, "native")
        hit = match_rule(
            self.TASK, _settings_snap([]),
            history=["native settings-panel:system",
                     "wait 1200"],
            packs=[_pack()])
        self.assertTrue(hit is None or hit.rule != "nav-graph")

    def test_editor_row_and_wrong_app_decline(self):
        row = Node("c1", "chk", "グリッドを表示", checked=False,
                   role="check box")
        win = Node("w1", "win", "設定", focused=True,
                   children=(row,))
        snap = Snapshot(rev=1, windows=(win,))
        # Title 設定 alone does not prove Text Editor.
        hit = match_rule(
            "Turn on show grid in the Text Editor preferences.",
            snap, packs=[_pack()])
        self.assertTrue(hit is None or hit.rule != "nav-graph")
        win2 = Node("w1", "win", "テキストエディター",
                    focused=True, children=(row,))
        hit = match_rule(
            "Turn on show grid in the Text Editor preferences.",
            Snapshot(rev=1, windows=(win2,)), packs=[_pack()])
        self.assertEqual(hit.rule, "nav-graph")
        self.assertEqual(hit.actions[0].verb, "chk")

    def test_no_pack_no_nav_graph(self):
        row = Node("c1", "chk", "デスクトップ共有", checked=False,
                   role="check box")
        hit = match_rule(
            self.TASK,
            _settings_snap([row], title="リモートデスクトップ"))
        self.assertTrue(hit is None or hit.rule != "nav-graph")


if __name__ == "__main__":
    unittest.main()
