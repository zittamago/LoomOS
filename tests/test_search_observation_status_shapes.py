"""Search-results observation + status-shapes row (set V->W).

Probe: GNOME Settings search only filters sidebar by panel
keywords; subpanel row labels are not indexed, no result
rows exist, Enter on keyword match mis-navigates
(状態 -> 電源).  Confirm only if target panel row survived
filtering, else native fallback.  Status-shapes row is a
nested switch (outer labelled na=0, inner same-label na=1)
in 見る subpage, real label オン・オフの形状(O).
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.atspi import convert
from aios.model import Node, Snapshot
from aios.rules import match_rule, _ja_target_query

SHOW = ["showing", "visible", "enabled", "sensitive"]

def raw(role, name="", states=SHOW, children=(), **kw):
    d = {"role": role, "name": name, "states": list(states),
         "children": list(children)}
    d.update(kw)
    return d

class NestedSwitchRow(unittest.TestCase):
    def test_status_shapes_collapses_to_inner_toggle(self):
        row = raw("switch", "オン・オフの形状(O)",
                  states=SHOW + ["checkable", "focusable"],
                  n_actions=0, children=[
                      raw("panel", "", children=[
                          raw("label", "オン・オフの形状(O)"),
                          raw("label", "色に加えて形状を使用して"
                                       "状態を示します")]),
                      raw("switch", "オン・オフの形状(O)",
                          states=SHOW + ["checkable", "focusable"],
                          n_actions=1),
                  ])
        win = [raw("frame", "アクセシビリティ",
                   states=SHOW + ["active", "focused"],
                   children=[raw("list", "", children=[row])])]
        snap, _ = convert(win, app="gnome-control-center")
        chks = [n for n in snap.walk() if n.kind == "chk"]
        self.assertEqual(len(chks), 1, [c.label for c in chks])
        self.assertIn("オン・オフの形状", chks[0].label)
        self.assertEqual(chks[0].n_actions, 1)
        self.assertTrue(chks[0].pressable)

    def test_vocab_status_shapes(self):
        self.assertEqual(_ja_target_query("status shapes"),
                         "オン・オフの形状")

def snap(sidebar, entry_value="入力フィードバック"):
    kids = [Node(f"b{i}", "btn", lab, n_actions=0, focusable=True)
            for i, lab in enumerate(sidebar, 1)]
    kids.append(Node("t1", "txt", "", value=entry_value))
    return Snapshot(rev=1, windows=(Node(
        "w1", "win", "ネットワーク", focused=True,
        children=tuple(kids)),))

TASK = "Turn on input feedback sounds in the sound settings."
HIST = ["key ctrl+f", 'set t1 "入力フィードバック"']

class SearchConfirmGuard(unittest.TestCase):
    def test_no_match_sidebar_empty_native_not_enter(self):
        hit = match_rule(TASK, snap([]), history=HIST)
        self.assertEqual(hit.rule, "settings-panel-native")
        self.assertIn("settings-panel:sound",
                      hit.actions[0].arg)

    def test_wrong_panel_only_native_not_enter(self):
        hit = match_rule(TASK, snap(["電源"]), history=HIST)
        self.assertEqual(hit.rule, "settings-panel-native")

    def test_target_panel_survives_enter(self):
        hit = match_rule(TASK, snap(["サウンド"]), history=HIST)
        self.assertEqual(hit.actions[0].verb, "key")
        self.assertEqual(hit.actions[0].arg, "Enter")

if __name__ == "__main__":
    unittest.main()
