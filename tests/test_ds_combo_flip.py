"""Combo flip (sets DS/DT): focus-verified arrow loop.

Dynabook probe 2026-12-19: blind 0.15s arrow bursts dropped
steps (monday->sunday committed friday) and overshot
(sunday->monday committed region-default).  The loop must
re-read the focused item after each arrow and keep stepping
until focus is on the wanted item, then verify readback.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aios.live as live
from aios.live import Candidate, LiveCompositor


def _cand(role, kind, name, children=(), states=()):
    return Candidate(obj=object(), role=role, kind=kind,
                     name=name, children=tuple(children),
                     states=frozenset(states))


class FakeCombo:
    """AdwComboRow stand-in dropping every second arrow."""

    def __init__(self, items, current):
        self.items = items
        self.current = current
        self.focused = 0
        self.selected = items.index(current)
        self.open = False
        self.arrows = 0
        self.keys = []

    def sel_cand(self):
        groups = [_cand("list", "grp", "", [
            _cand("list item", "btn", self.current)])]
        if self.open:
            groups.append(_cand("list", "grp", "", [
                _cand("list item", "btn", n) for n in self.items]))
        return _cand("combo box", "sel", "週の始まりの曜日(I)",
                     groups, ("focusable",))

    def candidates(self):
        out = [self.sel_cand()]
        if self.open:
            for i, n in enumerate(self.items):
                states = tuple(
                    st for st, on in (("focused", i == self.focused),
                                      ("selected", i == self.selected))
                    if on)
                out.append(_cand("list item", "btn", n,
                                 states=states))
        return out

    def key(self, k):
        self.keys.append(k)
        if k == "Enter":
            if self.open:
                self.current = self.items[self.selected]
                self.open = False
            else:
                self.open = True
                self.focused = 0
                self.selected = self.items.index(self.current)
        elif k in ("ArrowDown", "ArrowUp") and self.open:
            self.arrows += 1
            if self.arrows % 2 == 0:
                return          # dropped step
            step = 1 if k == "ArrowDown" else -1
            if self.selected != self.focused and (
                    (step > 0 and self.focused == 0)
                    or (step < 0 and self.focused == len(self.items) - 1)):
                self.selected = self.focused   # sync, no move
            else:
                self.focused = (self.focused + step) % len(self.items)
                self.selected = self.focused
        elif k == "Escape":
            self.open = False


class ComboFlipTest(unittest.TestCase):
    def _comp(self, fake):
        comp = LiveCompositor.__new__(LiveCompositor)
        comp.key_sender = fake.key
        comp.sleeper = lambda s: None
        comp._sel_arrow_attempted = False
        comp._candidates = fake.candidates()
        comp.snapshot = lambda: setattr(
            comp, "_candidates", fake.candidates())
        comp._focus_probe = lambda: ()
        return comp

    def _run(self, items, current, want):
        fake = FakeCombo(items, current)
        comp = self._comp(fake)
        plan = fake.sel_cand()
        old = (live._grab_focus, live._focus_proven,
               live._activate_window)
        live._grab_focus = lambda obj: True
        live._focus_proven = lambda cand, probe=None: True
        live._activate_window = lambda cand: True
        try:
            ok = comp._sel_arrow_select(plan, want)
        finally:
            (live._grab_focus, live._focus_proven,
             live._activate_window) = old
        self.assertTrue(ok)
        self.assertEqual(fake.current, want)
        self.assertTrue(comp._sel_arrow_attempted)

    def test_week_sunday_to_monday(self):
        self._run(["地域の標準", "月曜日", "火曜日", "水曜日",
                   "木曜日", "金曜日", "土曜日", "日曜日"],
                  "日曜日", "月曜日")

    def test_week_monday_to_sunday(self):
        self._run(["地域の標準", "月曜日", "火曜日", "水曜日",
                   "木曜日", "金曜日", "土曜日", "日曜日"],
                  "月曜日", "日曜日")

    def test_indent_tab_to_space(self):
        self._run(["スペース", "タブ"], "タブ", "スペース")

    def test_indent_space_to_tab(self):
        self._run(["スペース", "タブ"], "スペース", "タブ")


if __name__ == "__main__":
    unittest.main()
