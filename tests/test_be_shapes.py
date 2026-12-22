"""Set BE: readiness vs dialog-negative ownership,
gtk-action seed precedence, GtkNotebook interior."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

def _neg_pack():
    return validate_pack({"pack": "web", "dialog_pages": [{
        "page_label": "Web", "entries": [], "negatives": [],
        "window": "ウェブ",
        "negative_rows": [{"key": "sync history initial",
          "schema": "org.gnome.Epiphany.sync",
          "key_name": "sync-history-initial"}]}]})

class NegativeOwnership(unittest.TestCase):
    def test_empty_snapshot_negative_fires_not_wait(self):
        snap = Snapshot(rev=1, windows=(), readiness="no-window")
        hit = match_rule(
            "Turn off sync history initial in the Web "
            "preferences.", snap, packs=[_neg_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-negative")

    def test_observed_other_title_blocks(self):
        win = Node("w1", "win", "Contacts", focused=True,
                   children=(Node("b1", "btn", "OK"),))
        hit = match_rule(
            "Turn off sync history initial in the "
            "preferences.", Snapshot(rev=1, windows=(win,)),
            packs=[_neg_pack()])
        self.assertTrue(hit is None
                        or hit.rule != "dialog-negative")

class GtkSeed(unittest.TestCase):
    def test_seed_before_menu_hunting(self):
        pack = validate_pack({"pack": "contacts",
            "gtk_actions": [{
              "action_id": "app.preferences",
              "bus_name": "org.gnome.Contacts",
              "object_path": "/org/gnome/Contacts",
              "window": "Contacts"}]})
        kids = (Node("c9", "chk", "メインメニュー",
                     checked=False),
                Node("b1", "btn", "新規", n_actions=1))
        win = Node("w1", "win", "Contacts", focused=True,
                   children=kids)
        hit = match_rule(
            "Turn on window fullscreen in the Contacts "
            "preferences.", Snapshot(rev=1, windows=(win,)),
            packs=[pack])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "pack-gtk-action")

class NotebookInterior(unittest.TestCase):
    def test_unpressable_page_tab_explored(self):
        kids = (
            Node("b1", "btn", "一般", role="page tab",
                 n_actions=0, focused=True),
            Node("b2", "btn", "詳細", role="page tab",
                 n_actions=0),
            Node("c1", "chk", "無関係", checked=False,
                 role="check box", n_actions=1))
        win = Node("w1", "win", "設定", focused=True,
                   children=kids)
        hit = match_rule(
            "Turn on half width space in the Anthy "
            "preferences.", Snapshot(rev=1, windows=(win,)))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(hit.actions[0].target, "b2")

if __name__ == "__main__":
    unittest.main()
