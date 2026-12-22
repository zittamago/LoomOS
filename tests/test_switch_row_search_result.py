"""Switch-row pruning retention + search-result selection.

Set U funnel: high-contrast/ambient toggle label was raw +
SHOWING but pruned out / not pressable (AdwSwitchRow: labelled
row, unnamed switch child, subtitle lbl breaking adjacency);
bouncekeys/privacy/edge label never arrived (search Enter did
not jump to the subpanel row).  Retention binds parent label
+ child toggle in convert() and live candidate naming;
search-result selection acts the unique result row instead
of relying on Enter alone.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.atspi import convert, kind_for  # noqa: E402
from aios.live import flatten_candidates, resolve  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402

SHOW = ["showing", "visible", "enabled", "sensitive"]


def raw(role, name="", states=SHOW, children=(), **kw):
    d = {"role": role, "name": name, "states": list(states),
         "children": list(children)}
    d.update(kw)
    return d


def win(children, title="アクセシビリティ"):
    return [raw("frame", title,
                states=SHOW + ["active", "focused"],
                children=children)]


def switch_row(title="ハイコントラスト", subtitle="説明文",
               row_role="list item", row_states=None,
               toggle_role="toggle button", toggle_kw=None):
    return raw(
        row_role, title,
        states=row_states or (SHOW + ["focusable", "selectable"]),
        n_actions=0,
        children=[
            raw("label", title),
            raw("label", subtitle),
            raw(toggle_role, "", n_actions=0,
                **(toggle_kw or {})),
        ])


class SwitchRowRetention(unittest.TestCase):
    def test_labelled_row_binds_unnamed_toggle(self):
        snap, _ = convert(win([switch_row()]),
                          app="gnome-control-center")
        chks = [n for n in snap.walk() if n.kind == "chk"]
        self.assertEqual(len(chks), 1)
        self.assertEqual(chks[0].label, "ハイコントラスト")
        self.assertTrue(chks[0].pressable)  # row focusable
        self.assertFalse(chks[0].checked)

    def test_unnamed_grp_title_subtitle_toggle(self):
        row = raw("panel", "", children=[
            raw("label", "画面の明るさ"),
            raw("label", "周囲光に応じて調整"),
            raw("switch", "", n_actions=1,
                states=SHOW + ["checked"]),
        ])
        snap, _ = convert(win([row], title="電源"),
                          app="gnome-control-center")
        chks = [n for n in snap.walk() if n.kind == "chk"]
        self.assertEqual(len(chks), 1)
        self.assertEqual(chks[0].label, "画面の明るさ")
        self.assertTrue(chks[0].checked)
        self.assertTrue(chks[0].pressable)

    def test_switch_role_is_chk(self):
        self.assertEqual(kind_for("switch", []), "chk")

    def test_nonpressable_labelled_chk_retained_in_grp(self):
        # Row not focusable, toggle no actions: chk stays in
        # snapshot (grammar-excluded) instead of dead-grp drop.
        row = switch_row(
            row_states=SHOW, toggle_kw={})
        snap, _ = convert(win([raw("panel", "グループ",
                                   children=[row])]),
                          app="gnome-control-center")
        chks = [n for n in snap.walk() if n.kind == "chk"]
        self.assertEqual(len(chks), 1)
        self.assertEqual(chks[0].label, "ハイコントラスト")
        self.assertFalse(chks[0].pressable)

    def test_ambiguous_row_not_bound(self):
        row = raw("list item", "行", n_actions=0,
                  states=SHOW + ["focusable"],
                  children=[
                      raw("label", "行"),
                      raw("toggle button", "", n_actions=0),
                      raw("entry", "詳細", n_actions=0),
                  ])
        snap, _ = convert(win([row]),
                          app="gnome-control-center")
        labels = [n.label for n in snap.walk()]
        self.assertIn("詳細", labels)
        chks = [n for n in snap.walk() if n.kind == "chk"]
        self.assertTrue(all(not c.label for c in chks))

    def test_live_candidate_toggle_adopts_row_label(self):
        tree = win([switch_row()])
        snap, _ = convert(tree, app="gnome-control-center")
        chk = [n for n in snap.walk() if n.kind == "chk"][0]
        cands = flatten_candidates(tree)
        cand = resolve(chk, snap.windows[0].label, cands)
        self.assertEqual(cand.kind, "chk")
        self.assertEqual(cand.name, "ハイコントラスト")
        self.assertTrue(cand.pressable)  # inherited focusable


TASK = "Turn on bounce keys in the accessibility settings."
HIST = ["key ctrl+f", 'set t1 "バウンスキー"']


def search_snap(result_labels=(), title="ネットワーク"):
    kids = [
        Node("b1", "btn", "ネットワーク", n_actions=0,
             focusable=True, checked=True),
        Node("b2", "btn", "アクセシビリティ", n_actions=0,
             focusable=True),
        Node("t1", "txt", "", value="バウンスキー"),
    ]
    for i, lab in enumerate(result_labels):
        kids.append(Node(f"b{10 + i}", "btn", lab,
                         n_actions=0, focusable=True))
    return Snapshot(rev=1, windows=(
        Node("w1", "win", title, focused=True,
             children=tuple(kids)),))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class SearchResultSelection(unittest.TestCase):
    def test_unique_result_row_selected_not_enter(self):
        hit = match_rule(TASK, search_snap(["バウンスキー"]),
                         history=HIST)
        self.assertEqual(hit.rule, "settings-search-result")
        self.assertEqual(lines(hit), ["act b10"])

    def test_exact_match_outranks_substring(self):
        hit = match_rule(
            TASK,
            search_snap(["バウンスキーについて", "バウンスキー"]),
            history=HIST)
        self.assertEqual(hit.rule, "settings-search-result")
        self.assertEqual(lines(hit), ["act b11"])

    def test_ambiguous_results_fall_back_to_enter(self):
        hit = match_rule(
            TASK,
            search_snap(["バウンスキー A", "バウンスキー B"]),
            history=HIST)
        self.assertEqual(lines(hit), ["key Enter"])

    def test_no_result_row_enter(self):
        hit = match_rule(TASK, search_snap(), history=HIST)
        self.assertEqual(lines(hit), ["key Enter"])

    def test_sidebar_panel_row_not_a_result(self):
        # Query == panel label shape: sidebar row excluded.
        hit = match_rule(
            "Open the accessibility settings.",
            search_snap(),
            history=["key ctrl+f", 'set t1 "アクセシビリティ"'])
        self.assertEqual(lines(hit), ["key Enter"])

    def test_result_act_then_settle_then_native(self):
        hit = match_rule(TASK, search_snap(["バウンスキー"]),
                         history=HIST + ["act b10"])
        self.assertEqual(hit.rule, "settings-switch-settle")
        self.assertEqual(lines(hit), ["wait 1200"])
        hit = match_rule(TASK, search_snap(["バウンスキー"]),
                         history=HIST + ["act b10", "wait 1200"])
        self.assertEqual(hit.rule, "settings-panel-native")

    def test_arrived_on_panel_declines(self):
        snap = search_snap(["バウンスキー"],
                           title="アクセシビリティ")
        hit = match_rule(TASK, snap,
                         history=HIST + ["act b10", "wait 1200"])
        self.assertTrue(
            hit is None or hit.rule not in (
                "settings-search-result",
                "settings-panel-native",
                "settings-target-search"))


if __name__ == "__main__":
    unittest.main()
