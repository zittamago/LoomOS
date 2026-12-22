"""Set BL: page-internal arrival (GtkNotebook dialog).

BK measured 0/8 both conditions, prefs-explore x3 then
abort.  Trajectory reading: the LibPinyin Preferences
snapshot already nested every notebook page's rows under
its page tab (121 lines; target chk "gn => ng" /
"g <=> k" observed pressable), but dialog-row declined
because the pack label is the gschema summary ("Enable
correct pinyin for gn and ng") and neither exact nor
containment matches the symbol-pair .ui label.
prefs-explore then pressed noact page tabs, live act
errored (grab_focus refused) three times, and the run
aborted before the model decoded.

Fixes: token-subset dialog-row identification (unique,
sibling-excluded) and prefs-explore skipping page tabs
whose descendant controls are already observed pressable.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

ROWS = [
    {"key": "correct pinyin gn ng",
     "labels": ["Enable correct pinyin for gn and ng",
                "correct pinyin gn ng"]},
    {"key": "correct pinyin mg ng",
     "labels": ["Enable correct pinyin for mg and ng",
                "correct pinyin mg ng"]},
    {"key": "fuzzy pinyin g k",
     "labels": ["Fuzzy Pinyin for g and k",
                "fuzzy pinyin g k"]},
    {"key": "fuzzy pinyin l r",
     "labels": ["Fuzzy Pinyin for l and r",
                "fuzzy pinyin l r"]},
    {"key": "table input mode",
     "labels": ["Enable Table Input", "Table Input",
                "table input mode"]},
    {"key": "double pinyin show raw",
     "labels": ["Show raw input in the double pinyin "
                "auxiliary text",
                "double pinyin show raw"]},
    {"key": "fuzzy pinyin an ang",
     "labels": ["Fuzzy Pinyin for an and ang",
                "fuzzy pinyin an ang"]},
    {"key": "use custom table",
     "labels": ["Use Custom Table", "Custom Table",
                "use custom table"]},
]


def _pack():
    return validate_pack({
        "pack": "libpinyin",
        "dialog_pages": [{"page_label": "LibPinyin",
                          "entries": [], "negatives": [],
                          "rows": ROWS}]})


def _chk(cid, label, checked):
    return Node(cid, "chk", label, checked=checked,
                role="check box")


def _snap(observed=True):
    general = Node(
        "b2", "btn", "General", focused=True, n_actions=0,
        role="page tab",
        children=(_chk("c1", "Incomplete pinyin", True),))
    if observed:
        pinyin_kids = (
            Node("g8", "grp", "Correct pinyin", children=(
                _chk("c17", "mg => ng", True),
                _chk("c18", "gn => ng", True),
                _chk("c4", "Show raw input of Double Pinyin",
                     False))),
            Node("g9", "grp", "User data", children=(
                _chk("c46", "Table Mode", True),)))
    else:
        pinyin_kids = ()
    pinyin = Node("b11", "btn", "Pinyin mode", n_actions=0,
                  role="page tab", children=pinyin_kids)
    fuzzy = Node(
        "b14", "btn", "Fuzzy syllable", n_actions=0,
        role="page tab",
        children=(_chk("c22", "g <=> k", False),
                  _chk("c24", "l <=> r", True),
                  _chk("c21", "an <=> ang", True))
        if observed else ())
    shortcuts = Node(
        "b26", "btn", "Shortcuts", n_actions=0,
        role="page tab",
        children=(Node("b27", "btn",
                       "Switch Chinese/English"),)
        if observed else ())
    win = Node("w1", "win", "Preferences", focused=True,
               children=(general, pinyin, fuzzy, shortcuts))
    return Snapshot(rev=1, windows=(win,))


class PageInternal(unittest.TestCase):
    def test_symbol_pair_row_identified(self):
        hit = match_rule(
            "Turn off correct pinyin gn ng in the IBus "
            "LibPinyin Setup preferences.",
            _snap(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c18")
        self.assertEqual(hit.actions[0].arg, "off")

    def test_sibling_symbol_pair_not_stolen(self):
        hit = match_rule(
            "Turn off correct pinyin mg ng in the IBus "
            "LibPinyin Setup preferences.",
            _snap(), packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c17")

    def test_fuzzy_pair_row_identified(self):
        hit = match_rule(
            "Turn on fuzzy pinyin g k in the IBus "
            "LibPinyin Setup preferences.",
            _snap(), packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c22")
        self.assertEqual(hit.actions[0].arg, "on")

    def test_shortened_row_label_identified(self):
        hit = match_rule(
            "Turn off table input mode in the IBus "
            "LibPinyin Setup preferences.",
            _snap(), packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c46")

    def test_stopword_row_label_identified(self):
        hit = match_rule(
            "Turn on double pinyin show raw in the IBus "
            "LibPinyin Setup preferences.",
            _snap(), packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c4")

    def test_an_is_content_token(self):
        # BL pack sole failure: "an" stopword left
        # "an <=> ang" with a single token.
        hit = match_rule(
            "Turn off fuzzy pinyin an ang in the IBus "
            "LibPinyin Setup preferences.",
            _snap(), packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].target, "c21")

    def test_no_pack_no_dialog_row(self):
        hit = match_rule(
            "Turn off correct pinyin gn ng in the IBus "
            "LibPinyin Setup preferences.", _snap())
        self.assertTrue(hit is None
                        or hit.rule != "dialog-row")

    def test_observed_page_tabs_not_explored(self):
        # Row absent (use custom table has no chk row):
        # explore must not press already-observed page
        # tabs b11/b14 (BK grab_focus error burn).
        hit = match_rule(
            "Turn on use custom table in the IBus "
            "LibPinyin Setup preferences.",
            _snap(), packs=[_pack()])
        if hit is not None and hit.rule == "prefs-explore":
            targets = [a.target for a in hit.actions]
            self.assertNotIn("b11", targets)
            self.assertNotIn("b14", targets)
            self.assertNotIn("b26", targets)

    def test_unobserved_page_tab_still_explored(self):
        hit = match_rule(
            "Turn on use custom table in the IBus "
            "LibPinyin Setup preferences.",
            _snap(observed=False), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertIn(hit.actions[0].target,
                      ("b11", "b14", "b26"))


if __name__ == "__main__":
    unittest.main()
