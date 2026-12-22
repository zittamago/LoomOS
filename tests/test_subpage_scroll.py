"""Subpage scroll-into-view observation (set X wall, probe
2026-12-18): unnamed outer list item wrapping a labelled
switch row was discarded whole; below-fold target needs
scr/Tab reveal before the flip rule can fire."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.atspi import convert
from aios.model import Node, Snapshot
from aios.rules import match_rule

S = ["showing", "visible", "sensitive", "focusable"]
P = S[:3]

def raw(role, name="", children=(), states=S, na=0, **kw):
    d = {"role": role, "name": name, "states": states,
         "children": list(children), "n_actions": na,
         "value": None}
    d.update(kw)
    return d

class ObservationTest(unittest.TestCase):
    def test_unnamed_list_item_switch_row_survives(self):
        row = raw("list item", "副クリックの代替(S)", [
            raw("panel", "", [raw("panel", "", [
                raw("label", "副クリックの代替(S)",
                    states=P, na=8)], states=P)], states=P),
            raw("panel", "", [raw("panel", "", [
                raw("switch", "副クリックの代替(S)",
                    states=S + ["checkable"], na=1)],
                states=P)], states=P)])
        tree = [raw("application", "gnome-control-center", [
            raw("frame", "設定", [
                raw("grouping", "ポインターとクリック", [
                    raw("scroll pane", "", [
                        raw("grouping", "クリック支援", [
                            raw("panel", "", [raw("panel", "", [
                                raw("list", "", [
                                    raw("list item", "", [
                                        raw("panel", "", [
                                            raw("panel", "",
                                                [row],
                                                states=S)],
                                            states=P)],
                                        states=P)], states=S)],
                                states=P)], states=P)])],
                        states=P)], states=P)],
                states=S + ["active"], na=4)], states=[])]
        snap, stats = convert(tree, app=("設定",))
        chks = [n for w in snap.windows for n in w.walk()
                if n.kind == "chk"]
        self.assertEqual([c.label for c in chks],
                         ["副クリックの代替(S)"])
        self.assertTrue(chks[0].pressable)
        self.assertEqual(stats.pruned_unlabelled_items, 0)

    def test_unlabelled_item_still_pruned(self):
        tree = [raw("application", "x", [
            raw("frame", "設定", [
                raw("list", "", [raw("list item", "", [
                    raw("panel", "", [], states=P)])])],
                states=S + ["active"], na=1)], states=[])]
        snap, stats = convert(tree, app=("設定",))
        self.assertEqual(stats.pruned_unlabelled_items, 1)

def snap_with(scr=None, target=False):
    kids = [Node("b1", "btn", "アクセシビリティ"),
            Node("b2", "btn", "サウンド"),
            Node("c1", "chk", "マウスキー(M)", checked=False,
                 n_actions=1, focusable=True)]
    if target:
        kids.append(Node("c2", "chk", "副クリックの代替(S)",
                         checked=False, n_actions=1,
                         focusable=True))
    if scr is not None:
        kids.append(scr)
    return Snapshot(rev=3, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))

TASK = ("Turn on secondary click in the accessibility "
        "settings.")
HIST = ["key ctrl+f", 'set t1 "副クリック"', "key Enter",
        "wait 1200", "native settings-panel:universal-access",
        "act b9"]

class RevealRuleTest(unittest.TestCase):
    def test_scr_bar_first(self):
        bar = Node("v1", "scr", "", scroll=0, scroll_max=654,
                   role="scroll bar")
        hit = match_rule(TASK, snap_with(bar), history=HIST)
        self.assertEqual(hit.rule, "settings-scroll-reveal")
        self.assertEqual(hit.actions[0].to_line(),
                         "scr v1 =654 @3")

    def test_slider_never_scrolled_tab_instead(self):
        slider = Node("v1", "scr", "", scroll=0,
                      scroll_max=900, role="slider")
        hit = match_rule(TASK, snap_with(slider), history=HIST)
        self.assertEqual(hit.actions[0].to_line(), "key Tab @3")

    def test_tab_walk_bounded(self):
        hit = match_rule(TASK, snap_with(),
                         history=HIST + ["key Tab"] * 12)
        self.assertTrue(hit is None or
                        hit.rule != "settings-scroll-reveal")

    def test_visible_target_flip_owns(self):
        hit = match_rule(TASK, snap_with(target=True),
                         history=HIST)
        self.assertEqual(hit.rule, "settings-toggle-flip")
        self.assertEqual(hit.actions[0].verb, "chk")

    def test_no_arrival_no_reveal(self):
        hit = match_rule(TASK, snap_with(), history=[])
        self.assertTrue(hit is None or
                        hit.rule != "settings-scroll-reveal")

    def test_tab_walk_not_loop_breaker(self):
        # Set Y: reveal fired scr,scr,Tab,Tab,Tab then the
        # generic repeat breaker killed the run at 3 Tabs.
        from aios.agent import run_task
        from aios.compositor import MockCompositor
        comp = MockCompositor(list(snap_with().windows))
        r = run_task(comp, TASK,
                     lambda p, g=None: 'fail "no"',
                     max_steps=20, rule_layer=True,
                     initial_history=tuple(HIST))
        tabs = [h for h in r.history
                if h.startswith("key Tab")]
        self.assertEqual(len(tabs), 12)
        self.assertNotIn("loop breaker", r.summary)

if __name__ == "__main__":
    unittest.main()
