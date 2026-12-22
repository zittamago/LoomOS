"""Set BP: sidebar page tab walk in prefs-explore.

BO Typing Booster: the setup window arrives on a page
with no chk rows, only noact sidebar page tabs + close,
so arrival shape (>=2 chk/sel) never held, prefs-explore
never fired, and the model closed the window x4.  A pack
window hint + >=2 sidebar tabs + dialog furniture is
arrival; explore walks unvisited tabs forward from the
current page, page_label/page_rank still outranking.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.live import Candidate, _do_action_once  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402
from aios.setup_pack import validate_pack  # noqa: E402

TASK = ("Turn on addspaceoncommit in the Typing Booster "
        "preferences.")


def _pack(page_label="TypingBooster", entries=()):
    return validate_pack({
        "pack": "typingbooster",
        "dialog_pages": [{
            "page_label": page_label,
            "entries": list(entries),
            "negatives": [],
            "window": "Typing Booster,Preferences",
            "rows": [{"key": "addspaceoncommit",
                      "labels": ["コミット時にスペースを追加"]}],
        }]})


def _snap(current=0, rows=(), role="list item",
          close=True, title="Typing Booster", focusable=False):
    tabs = []
    for i, label in enumerate(
            ("辞書と入力メソッド", "オプション", "外見")):
        tabs.append(Node(f"b{i+2}", "btn", label, role=role,
                         focused=(i == current),
                         n_actions=0, focusable=focusable))
    kids = list(tabs) + list(rows)
    if close:
        kids.append(Node("b9", "btn", "閉じる", n_actions=1))
    win = Node("w1", "win", title, focused=True,
               children=tuple(kids))
    return Snapshot(rev=1, windows=(win,))


def _lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class SidebarWalk(unittest.TestCase):
    def test_walk_starts_without_chk_rows(self):
        hit = match_rule(TASK, _snap(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(_lines(hit), ["act b3"])

    def test_walk_continues_forward(self):
        rows = (Node("c1", "chk", "別の設定", checked=False,
                     role="check box"),)
        hit = match_rule(TASK, _snap(current=1, rows=rows),
                         history=["act b3"], packs=[_pack()])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(_lines(hit), ["act b4"])

    def test_no_pack_no_walk(self):
        hit = match_rule(TASK, _snap())
        self.assertNotEqual(getattr(hit, "rule", None),
                            "prefs-explore")

    def test_hinted_main_sidebar_not_dialog(self):
        # list-item sidebar, no close/OK, no rows, no page
        # tab role: a main window, not an arrived dialog
        hit = match_rule(TASK, _snap(close=False),
                         packs=[_pack()])
        self.assertNotEqual(getattr(hit, "rule", None),
                            "prefs-explore")

    def test_page_label_rank_outranks_walk_order(self):
        hit = match_rule(
            TASK, _snap(),
            packs=[_pack(page_label="外見",
                         entries=("addspaceoncommit",))])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(_lines(hit), ["act b4"])

    def test_plain_focusable_btn_sidebar_walk(self):
        # Settings-style sidebar: plain btn, n_actions=0
        # but focusable; no rows observed yet, page press
        # must beat the Tab walk
        hit = match_rule(
            TASK, _snap(role="button", focusable=True),
            packs=[_pack()])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(_lines(hit), ["act b3"])


class _FakeObj:
    def __init__(self, name, role, parent=None, children=()):
        self._name, self._role = name, role
        self._parent, self._children = parent, list(children)
        self.selected = []

    def get_name(self):
        return self._name

    def get_role_name(self):
        return self._role

    def get_parent(self):
        return self._parent

    def get_child_count(self):
        return len(self._children)

    def get_child_at_index(self, i):
        return self._children[i]

    def select_child(self, i):
        self.selected.append(i)
        return True


class LiveSidebarPress(unittest.TestCase):
    def test_noact_list_item_selects(self):
        sidebar = _FakeObj("sidebar", "list")
        tab = _FakeObj("オプション", "list item", parent=sidebar)
        other = _FakeObj("外見", "list item", parent=sidebar)
        sidebar._children = [other, tab]
        cand = Candidate(obj=tab, role="list item",
                         kind="btn", name="オプション",
                         n_actions=0)
        _do_action_once(cand)   # must not raise
        self.assertEqual(sidebar.selected, [1])


if __name__ == "__main__":
    unittest.main()
