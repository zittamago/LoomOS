"""Firefox closed <select> extraction (Tier3b post-holdout).

Probe 2026-12-17 dynabook: combo name='Language' with
LABELLED_BY relation, value echoed as name by adapter fallback,
children=0, options not exposed until opened (and not in
AT-SPI even then).  Snapshot was sel "" ="Language", form rule
never fired.  Fix: labelled_by keeps name as field label with
unknown selection; sibling-lbl==value with no options adopts
as label; form rule allows unknown-options sel; live sel
executes focus + type-ahead + Enter.
"""
import unittest

from aios.actions import Action, validate
from aios.atspi import convert
from aios.live import LiveCompositor, flatten_candidates
from aios.model import Node, Snapshot
from aios.rules import match_rule


def _raw(labelled=True):
    combo = {"role": "combo box", "name": "Language",
             "states": ["showing", "visible", "enabled",
                        "focusable"],
             "value": "Language", "options": [], "n_actions": 1,
             "actions": ["open"], "children": []}
    if labelled:
        combo["labelled_by"] = True
    return [{"role": "frame", "name": "page",
             "states": ["showing", "active", "enabled", "sensitive"], "children": [
                 {"role": "label", "name": "Language",
                  "states": ["showing", "visible", "enabled"]},
                 combo,
                 {"role": "push button", "name": "Submit",
                  "states": ["showing", "visible", "enabled", "sensitive"],
                  "n_actions": 1}]}]


class FirefoxSelectTest(unittest.TestCase):
    def test_labelled_by_keeps_field_label(self):
        snap, _ = convert(_raw(True))
        sel = [n for n in snap.walk() if n.kind == "sel"][0]
        self.assertEqual(sel.label, "Language")
        self.assertIsNone(sel.value)
        self.assertEqual(sel.options, ())

    def test_sibling_label_adoption_without_relation(self):
        snap, _ = convert(_raw(False))
        sel = [n for n in snap.walk() if n.kind == "sel"][0]
        self.assertEqual(sel.label, "Language")
        self.assertIsNone(sel.value)

    def test_gtk_echo_still_cleared(self):
        raw = [{"role": "frame", "name": "w",
                "states": ["showing", "active", "enabled", "sensitive"], "children": [
                    {"role": "label", "name": "Theme",
                     "states": ["showing", "visible", "enabled"]},
                    {"role": "combo box", "name": "dark",
                     "states": ["showing", "visible", "enabled"],
                     "value": "dark",
                     "options": ["light", "dark"],
                     "n_actions": 1, "children": []}]}]
        snap, _ = convert(raw)
        sel = [n for n in snap.walk() if n.kind == "sel"][0]
        self.assertEqual(sel.label, "Theme")
        self.assertEqual(sel.value, "dark")

    def test_form_rule_unknown_options(self):
        snap, _ = convert(_raw(True))
        hit = match_rule(
            "Select French as the Language and press Submit.",
            snap)
        self.assertIsNotNone(hit)
        verbs = [(a.verb, a.arg) for a in hit.actions]
        self.assertIn(("sel", "French"), verbs)

    def test_validate_unknown_options(self):
        snap = Snapshot(rev=0, windows=(Node(
            id="w1", kind="win", label="w", children=(
                Node(id="s1", kind="sel", label="Language"),)),))
        validate(Action("sel", 0, target="s1", arg="French"), snap)

    def test_candidate_mirror(self):
        cands = flatten_candidates(_raw(True))
        sel = [c for c in cands if c.kind == "sel"][0]
        self.assertEqual(sel.name, "Language")
        self.assertIsNone(sel.value)

    def test_live_sel_type_ahead(self):
        events = []

        class Obj:
            def grab_focus(self):
                events.append("focus")
                return True

        raw = _raw(True)
        raw[0]["children"][1]["obj"] = Obj()
        raw[0]["children"][2]["obj"] = Obj()

        class Provider:
            def __call__(self):
                return raw

            def send_key(self, key):
                events.append(f"key:{key}")

            def type_text(self, text):
                events.append(f"type:{text}")

        comp = LiveCompositor(Provider())
        snap = comp.snapshot()
        sel = [n for n in snap.walk() if n.kind == "sel"][0]
        comp.apply(Action("sel", snap.rev, target=sel.id,
                          arg="French"))
        self.assertEqual(events, ["focus", "type:French",
                                  "key:Enter"])


if __name__ == "__main__":
    unittest.main()
