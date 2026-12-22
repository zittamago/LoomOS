"""Focusable-row pressability (dynabook src11 trajectory + probe).

GNOME AdwActionRow buttons 夜間モード(N) / 見る(S) report
n_actions=0 but carry the FOCUSABLE state: they press via
grab_focus + Enter.  The メインメニュー wrapper also reports
n_actions=0 but is NOT focusable and must stay excluded from
grammar / rules / validation.  The screen-blank combo row is
FOCUSABLE/SHOWING/VISIBLE without SENSITIVE, its name is the
field label, and its current value ("5 分") lives on a
descendant list-item.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.actions import Action, ActionError, validate      # noqa: E402
from aios.agent import run_task                             # noqa: E402
from aios.atspi import combo_value_and_options, convert     # noqa: E402
from aios.commit import auto_gate_ids, commit_family_ids    # noqa: E402
from aios.compositor import MockCompositor                  # noqa: E402
from aios.gbnf import grammar_for                           # noqa: E402
from aios.live import (AtspiProvider, LiveCompositor,       # noqa: E402
                       _STATE_NAMES, _do_action,
                       calc_button_node, flatten_candidates,
                       resolve)
from aios.model import Node, Snapshot                       # noqa: E402
from aios.orchestra import planner_grammar                  # noqa: E402
from aios.rules import match_rule                           # noqa: E402
from aios.serialize import to_lines                         # noqa: E402
import atspi_dump                                          # noqa: E402

SHOW = ["showing", "visible", "enabled", "sensitive"]
FOCUSABLE_ROW = ["showing", "visible", "focusable"]


def raw(role, name="", obj=None, states=SHOW, value=None,
        children=(), n_actions=None, options=()):
    d = {"role": role, "name": name, "states": list(states),
         "value": value, "options": list(options),
         "children": list(children), "obj": obj}
    if n_actions is not None:
        d["n_actions"] = n_actions
        d["actions"] = ["click"] * n_actions
    return d


class FakeObj:
    def __init__(self, name, actions=(), grab=True):
        self.name = name
        self.actions = list(actions)
        self.grab = grab          # True / False / "raise"
        self.grabbed = 0
        self.pressed = []

    def get_n_actions(self):
        return len(self.actions)

    def get_action_name(self, i):
        return self.actions[i]

    def do_action(self, i):
        self.pressed.append(self.name)
        return True

    def grab_focus(self):
        self.grabbed += 1
        if self.grab == "raise":
            raise RuntimeError("grab refused")
        return self.grab


def settings_snap(extra=()):
    return Snapshot(0, (Node("w1", "win", "設定", focused=True,
                             children=tuple(extra)),))


class NodePressableTests(unittest.TestCase):
    def test_pressable_matrix(self):
        cases = [
            # (n_actions, focusable, has_actions, pressable)
            (None, False, True, True),    # unknown: assumed ok
            (1, False, True, True),
            (0, True, False, True),       # AdwActionRow
            (0, False, False, False),     # wrapper
        ]
        for n_actions, focusable, has, pressable in cases:
            node = Node("b1", "btn", "x", n_actions=n_actions,
                        focusable=focusable)
            self.assertEqual(node.has_actions, has, node)
            self.assertEqual(node.pressable, pressable, node)
        self.assertFalse(Node("b1", "btn", "x").focusable)

    def test_to_dict_and_fingerprint_carry_focusable(self):
        snap = settings_snap([
            Node("b-night", "btn", "夜間モード(N)", n_actions=0,
                 focusable=True)])
        d = snap.windows[0].children[0].to_dict()
        self.assertEqual(d["focusable"], True)
        self.assertEqual(d["n_actions"], 0)
        fp = snap.fingerprint("b-night")
        self.assertTrue(fp.focusable)
        other = settings_snap([
            Node("b-night", "btn", "夜間モード(N)", n_actions=0)])
        diff = fp.diff(other.fingerprint("b-night"))
        self.assertEqual(diff["focusable"], (True, False))


class ActionableContextTests(unittest.TestCase):
    def snap(self):
        return settings_snap([
            Node("b-night", "btn", "夜間モード(N)", n_actions=0,
                 focusable=True),
            Node("b-miru", "btn", "見る(S)", n_actions=0,
                 focusable=True),
            Node("c-row", "chk", "大きなテキスト", checked=False,
                 n_actions=0, focusable=True),
            Node("b-wrap", "btn", "メインメニュー", n_actions=0),
            Node("c-dead", "chk", "サイドバー", checked=False,
                 n_actions=0),
            Node("b-open", "btn", "開く", n_actions=1),
        ])

    def test_grammar_includes_focusable_excludes_wrapper(self):
        grammar = grammar_for(self.snap(), batch=True)
        for node_id in ("b-night", "b-miru", "c-row", "b-open"):
            self.assertIn(f'"{node_id}"', grammar)
        for node_id in ("b-wrap", "c-dead"):
            self.assertNotIn(f'"{node_id}"', grammar)

    def test_planner_gate_ids_pressable_only(self):
        grammar = planner_grammar(self.snap())
        self.assertIn("b-night", grammar)
        self.assertNotIn("b-wrap", grammar)

    def test_serialize_noact_only_when_not_pressable(self):
        lines = to_lines(self.snap()).splitlines()
        by_id = {ln.split()[1]: ln for ln in lines[1:]}
        self.assertNotIn("noact", by_id["b-night"])
        self.assertNotIn("noact", by_id["c-row"])
        self.assertIn("noact", by_id["b-wrap"])
        self.assertIn("noact", by_id["c-dead"])

    def test_validate_act_chk_focusable_ok_wrapper_refused(self):
        snap = self.snap()
        validate(Action("act", 0, target="b-night"), snap)
        validate(Action("chk", 0, target="c-row", arg="on"), snap)
        with self.assertRaises(ActionError):
            validate(Action("act", 0, target="b-wrap"), snap)
        with self.assertRaises(ActionError):
            validate(Action("chk", 0, target="c-dead", arg="on"),
                     snap)

    def test_commit_gate_includes_focusable_save_only(self):
        snap = settings_snap([
            Node("b-save-row", "btn", "保存", n_actions=0,
                 focusable=True),
            Node("b-save-wrap", "btn", "保存", n_actions=0),
        ])
        self.assertEqual(auto_gate_ids(snap),
                         frozenset({"b-save-row"}))
        self.assertEqual(commit_family_ids(snap),
                         {"b-save-row": "保存"})

    def test_agent_weak_gate_covers_focusable_next(self):
        # A focusable 次へ is a real transition button, so the
        # weak-transition gate must make bare act undecodable
        # (commit-barrier only) until the stage predicate holds.
        win = Node("w1", "win", "設定", focused=True, children=(
            Node("t1", "txt", "名前", value=""),
            Node("b-next", "btn", "次へ", n_actions=0,
                 focusable=True),
            Node("b-wrap", "btn", "メインメニュー", n_actions=0)))
        pressed = []
        comp = MockCompositor(
            [win], on_act=lambda c, n: pressed.append(n.id))
        grammars = []
        script = iter(['set t1 "x"\nact b-next', 'done "ok"'])

        def model(prompt, grammar):
            grammars.append(grammar)
            return next(script)

        result = run_task(
            comp, "Fill the name and continue.", model,
            verify=lambda snap: snap.find("t1").value == "x"
            and pressed == ["b-next"],
            predicted_verify=lambda clone:
                clone.snapshot().find("t1").value == "x",
            weak_transition_gate=True, optimistic=False)
        self.assertTrue(result.done, result.errors)
        self.assertIn('commit-id ::= "b-next"', grammars[0])
        self.assertNotIn('"b-wrap"', grammars[0])
        self.assertEqual(pressed, ["b-next"])


class RuleLayerTests(unittest.TestCase):
    # Native API bypass (2026-12-17 probes): a focusable-only
    # settings row cannot actually be pressed via AT-SPI
    # (grab_focus raises), so the rule layer emits the
    # rule-only native verb instead of act/chk/nav.  See
    # tests/test_native_bypass.py for the full matrix.
    def test_night_light_focusable_row(self):
        snap = settings_snap([
            Node("b-night", "btn", "夜間モード(N)", n_actions=0,
                 focusable=True)])
        hit = match_rule("Turn night light on.", snap)
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual([a.to_line() for a in hit.actions],
                         ["native gsettings:org.gnome.settings-"
                          "daemon.plugins.color:"
                          "night-light-enabled=true @0"])

    def test_night_light_wrapper_declines(self):
        snap = settings_snap([
            Node("b-night", "btn", "夜間モード(N)", n_actions=0)])
        self.assertIsNone(match_rule("Turn night light on.", snap))

    def test_night_light_focusable_chk_usable(self):
        snap = settings_snap([
            Node("c-night", "chk", "夜間モード", checked=False,
                 n_actions=0, focusable=True)])
        hit = match_rule("Turn night light on.", snap)
        self.assertEqual([a.verb for a in hit.actions], ["native"])

    def test_miru_focusable_subpage_nav(self):
        snap = Snapshot(0, (Node(
            "w1", "win", "アクセシビリティ", focused=True, children=(
                Node("b-miru", "btn", "見る(S)", n_actions=0,
                     focusable=True),
                Node("b-hear", "btn", "聞く"))),))
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", snap)
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual([a.arg for a in hit.actions],
                         ["gsettings:org.gnome.desktop.interface:"
                          "text-scaling-factor=1.25"])


def combo_raw(obj=None, item_objs=None):
    """Screen-blank AdwComboRow raw dict (old-provider shape:
    value echoes the field-label name, options not extracted)."""
    items = []
    for label in ("しない", "1 分", "5 分", "10 分"):
        states = SHOW + (["selected"] if label == "5 分" else [])
        items.append(raw("list item", label,
                         obj=(item_objs or {}).get(label),
                         states=states, n_actions=0))
    return raw("combo box", "画面が暗くなるまでの時間", obj=obj,
               states=FOCUSABLE_ROW,
               value="画面が暗くなるまでの時間",
               children=[raw("list", "", children=items)],
               n_actions=0)


class AtspiConvertTests(unittest.TestCase):
    def tree(self):
        return [raw("frame", "設定", states=SHOW + ["active"],
                    children=[
                        raw("push button", "夜間モード(N)",
                            states=FOCUSABLE_ROW, n_actions=0),
                        raw("push button", "見る(S)",
                            states=FOCUSABLE_ROW, n_actions=0),
                        raw("push button", "メインメニュー",
                            n_actions=0),
                        combo_raw(),
                        raw("toggle button", "デフォルト",
                            states=SHOW + ["pressed", "focusable"],
                            n_actions=0),
                    ])]

    def test_convert_focusable_rows_and_combo(self):
        snap, stats = convert(self.tree())
        by_label = {n.label: n for n in snap.walk() if n.label}
        night = by_label["夜間モード(N)"]
        self.assertTrue(night.focusable)
        self.assertTrue(night.enabled)   # no SENSITIVE, focusable
        self.assertTrue(night.pressable)
        self.assertFalse(night.has_actions)
        wrap = by_label["メインメニュー"]
        self.assertFalse(wrap.focusable)
        self.assertFalse(wrap.pressable)
        # Only the wrapper counts as a no-action node.
        self.assertEqual(stats.no_action_nodes, 1)
        combo = by_label["画面が暗くなるまでの時間"]
        self.assertEqual(combo.kind, "sel")
        self.assertTrue(combo.focusable)
        self.assertTrue(combo.enabled)
        self.assertEqual(combo.value, "5 分")
        self.assertEqual(combo.options,
                         ("しない", "1 分", "5 分", "10 分"))
        # checked = checked|pressed (already done; pin it here
        # alongside focusable so neither regresses the other).
        self.assertTrue(by_label["デフォルト"].checked)
        grammar = grammar_for(snap, batch=True)
        self.assertIn(f'"{night.id}"', grammar)
        self.assertIn(f'"{by_label["見る(S)"].id}"', grammar)
        self.assertNotIn(f'"{wrap.id}"', grammar)
        self.assertIn('\\"10 分\\"', grammar)
        lines = to_lines(snap)
        self.assertEqual(lines.count("noact"), 1)
        self.assertIn("メインメニュー", lines)

    def test_converted_snapshot_drives_rules(self):
        # Both targets are focusable-only in the converted tree,
        # so both take the native API bypass (2026-12-17).
        snap, _ = convert(self.tree())
        hit = match_rule("Turn night light on.", snap)
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual(hit.actions[0].verb, "native")
        self.assertTrue(hit.actions[0].arg.endswith(
            "night-light-enabled=true"))
        hit = match_rule("Set screen blank to 10 minutes.", snap)
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual(hit.actions[0].verb, "native")
        self.assertTrue(hit.actions[0].arg.endswith(
            "idle-delay=600"))

    def test_dead_grp_pruning_keeps_focusable_row(self):
        tree = [raw("frame", "設定", states=SHOW + ["active"],
                    children=[
                        raw("grouping", "節", children=[
                            raw("push button", "夜間モード(N)",
                                states=FOCUSABLE_ROW, n_actions=0)]),
                        raw("grouping", "死", children=[
                            raw("push button", "メインメニュー",
                                n_actions=0)]),
                    ])]
        snap, _ = convert(tree)
        labels = [n.label for n in snap.walk()]
        self.assertIn("夜間モード(N)", labels)
        self.assertNotIn("メインメニュー", labels)

    def test_combo_helper_value_selection(self):
        # Selected list-item wins over list order.
        value, options = combo_value_and_options(
            combo_raw()["children"])
        self.assertEqual(value, "5 分")
        self.assertEqual(options, ["しない", "1 分", "5 分", "10 分"])
        # Single list-item = current value display.
        value, options = combo_value_and_options(
            [raw("list", "", children=[
                raw("list item", "5 分", n_actions=0)])])
        self.assertEqual((value, options), ("5 分", ["5 分"]))
        # Menu items are options but never the value source.
        value, options = combo_value_and_options(
            [raw("menu item", "ライト"), raw("menu item", "ダーク")])
        self.assertEqual((value, options), (None, ["ライト", "ダーク"]))
        self.assertEqual(combo_value_and_options([]), (None, []))


# ------------------------------------------------------- GI fakes

_STATE_TYPE_NAMES = (
    "SHOWING", "VISIBLE", "ENABLED", "SENSITIVE", "FOCUSED",
    "ACTIVE", "CHECKED", "READ_ONLY", "EDITABLE", "MULTI_LINE",
    "SINGLE_LINE", "SELECTED", "EXPANDED", "PRESSED", "FOCUSABLE")


class FakeStateSet:
    def __init__(self, states):
        self.states = set(states)

    def contains(self, state):
        return state in self.states


class FakeAccessible:
    """GI Atspi.Accessible stand-in for dump/provider reads."""

    def __init__(self, role, name="", states=(), children=(),
                 n_actions=0, actions=(), current_value=None):
        self.role = role
        self.name = name
        self.states = states
        self.children = list(children)
        self.n_actions = n_actions
        self.actions = list(actions)
        self.current_value = current_value

    def get_role_name(self):
        return self.role

    def get_name(self):
        return self.name

    def get_state_set(self):
        return FakeStateSet(self.states)

    def get_child_count(self):
        return len(self.children)

    def get_child_at_index(self, i):
        return self.children[i]

    def get_n_actions(self):
        return self.n_actions

    def get_action_name(self, i):
        return self.actions[i]

    def get_current_value(self):
        return self.current_value


def fake_atspi():
    state_type = types.SimpleNamespace(
        **{name: name for name in _STATE_TYPE_NAMES})
    return types.SimpleNamespace(StateType=state_type)


def fake_frame():
    items = [FakeAccessible(
        "list item", label,
        states=("SHOWING", "VISIBLE", "ENABLED", "SENSITIVE")
        + (("SELECTED",) if label == "5 分" else ()))
        for label in ("しない", "1 分", "5 分", "10 分")]
    combo = FakeAccessible(
        "combo box", "画面が暗くなるまでの時間",
        states=("FOCUSABLE", "SHOWING", "VISIBLE"),
        children=[FakeAccessible(
            "list", "", states=("SHOWING", "VISIBLE"),
            children=items)])
    return FakeAccessible(
        "frame", "設定",
        states=("SHOWING", "VISIBLE", "ENABLED", "SENSITIVE",
                "ACTIVE"),
        children=[
            FakeAccessible("push button", "夜間モード(N)",
                           states=("FOCUSABLE", "SHOWING",
                                   "VISIBLE")),
            FakeAccessible("push button", "メインメニュー",
                           states=("SHOWING", "VISIBLE",
                                   "SENSITIVE")),
            combo,
        ])


def assert_raw_tree(test, frame):
    kids = {c["name"]: c for c in frame["children"]}
    night = kids["夜間モード(N)"]
    test.assertIn("focusable", night["states"])
    test.assertEqual(night["n_actions"], 0)
    test.assertNotIn("focusable", kids["メインメニュー"]["states"])
    combo = kids["画面が暗くなるまでの時間"]
    test.assertIn("focusable", combo["states"])
    test.assertNotIn("sensitive", combo["states"])
    test.assertEqual(combo["value"], "5 分")
    test.assertEqual(combo["options"],
                     ["しない", "1 分", "5 分", "10 分"])


class DumpAndProviderReadTests(unittest.TestCase):
    def test_state_names_collect_focusable(self):
        self.assertIn("FOCUSABLE", _STATE_NAMES)

    def test_atspi_dump_read_accessible(self):
        gi = types.ModuleType("gi")
        repo = types.ModuleType("gi.repository")
        repo.Atspi = fake_atspi()
        gi.repository = repo
        with mock.patch.dict(sys.modules,
                             {"gi": gi, "gi.repository": repo}):
            frame = atspi_dump.read_accessible(fake_frame())
        assert_raw_tree(self, frame)

    def test_live_provider_read(self):
        provider = AtspiProvider(key_sender=lambda key: None)
        provider._atspi = fake_atspi()
        frame = provider._read(fake_frame(), 0)
        assert_raw_tree(self, frame)


# ------------------------------------------------------- live press

class LivePressTests(unittest.TestCase):
    def tree(self, night_obj=None, wrap_obj=None):
        return [raw("frame", "設定", states=SHOW + ["active"],
                    children=[
                        raw("push button", "夜間モード(N)",
                            obj=night_obj or FakeObj("night"),
                            states=FOCUSABLE_ROW, n_actions=0),
                        raw("push button", "メインメニュー",
                            obj=wrap_obj or FakeObj("wrap"),
                            n_actions=0),
                    ])]

    def live(self, tree, keys):
        return LiveCompositor(lambda: tree,
                              key_sender=keys.append)

    def test_act_focusable_grab_focus_plus_enter(self):
        night = FakeObj("night")
        keys = []
        live = self.live(self.tree(night_obj=night), keys)
        snap = live.snapshot()
        node = next(n for n in snap.walk()
                    if n.label == "夜間モード(N)")
        live.apply(Action("act", snap.rev, target=node.id))
        self.assertEqual(night.grabbed, 1)
        self.assertEqual(night.pressed, [])   # no do_action
        self.assertEqual(keys, ["Enter"])

    def test_chk_focusable_grab_focus_plus_space(self):
        row = FakeObj("row")
        tree = [raw("frame", "設定", states=SHOW + ["active"],
                    children=[
                        raw("toggle button", "夜間モード", obj=row,
                            states=FOCUSABLE_ROW, n_actions=0)])]
        keys = []
        live = self.live(tree, keys)
        snap = live.snapshot()
        node = next(n for n in snap.walk() if n.kind == "chk")
        self.assertFalse(node.checked)
        live.apply(Action("chk", snap.rev, target=node.id,
                          arg="on"))
        # Set BR: chk toggles on Space (BQ focus+Enter never
        # flipped a Gtk check row).
        self.assertEqual((row.grabbed, keys), (1, ["Space"]))

    def test_component_grab_focus_fallback(self):
        for grab in (False, "raise"):
            night = FakeObj("night", grab=grab)
            keys, component = [], []
            live = self.live(self.tree(night_obj=night), keys)
            snap = live.snapshot()
            node = next(n for n in snap.walk()
                        if n.label == "夜間モード(N)")
            with mock.patch(
                    "aios.live._component_grab_focus",
                    side_effect=lambda obj: component.append(obj)
                    or True):
                live.apply(Action("act", snap.rev, target=node.id))
            self.assertEqual(component, [night], grab)
            self.assertEqual(keys, ["Enter"], grab)

    def test_component_fallback_without_obj_grab_focus(self):
        class NoGrab(FakeObj):
            grab_focus = None
        night = NoGrab("night")
        keys = []
        live = self.live(self.tree(night_obj=night), keys)
        snap = live.snapshot()
        node = next(n for n in snap.walk()
                    if n.label == "夜間モード(N)")
        with mock.patch("aios.live._component_grab_focus",
                        return_value=True) as component:
            live.apply(Action("act", snap.rev, target=node.id))
        component.assert_called_once_with(night)
        self.assertEqual(keys, ["Enter"])

    def test_both_grab_paths_fail_no_enter(self):
        night = FakeObj("night", grab=False)
        keys = []
        live = self.live(self.tree(night_obj=night), keys)
        snap = live.snapshot()
        node = next(n for n in snap.walk()
                    if n.label == "夜間モード(N)")
        with mock.patch("aios.live._component_grab_focus",
                        return_value=False):
            with self.assertRaises(ActionError):
                live.apply(Action("act", snap.rev, target=node.id))
        # Keyboard walk may Tab/Arrow, but Enter is never
        # sent unless the candidate is focused/selected.
        self.assertNotIn("Enter", keys)

    def test_focusable_without_key_sender_refused(self):
        night = FakeObj("night")
        live = LiveCompositor(lambda: self.tree(night_obj=night))
        self.assertFalse(live.key_supported)
        snap = live.snapshot()
        node = next(n for n in snap.walk()
                    if n.label == "夜間モード(N)")
        with self.assertRaises(ActionError):
            live.apply(Action("act", snap.rev, target=node.id))
        self.assertEqual(night.grabbed, 0)

    def test_wrapper_refused_everywhere(self):
        wrap = FakeObj("wrap")
        keys = []
        live = self.live(self.tree(wrap_obj=wrap), keys)
        snap = live.snapshot()
        node = next(n for n in snap.walk()
                    if n.label == "メインメニュー")
        with self.assertRaises(ActionError):
            live.apply(Action("act", snap.rev, target=node.id))
        cand = next(c for c in flatten_candidates(self.tree())
                    if c.name == "メインメニュー")
        self.assertFalse(cand.pressable)
        with self.assertRaises(ActionError):
            _do_action(cand, key_sender=keys.append)
        self.assertEqual(keys, [])
        self.assertEqual(wrap.grabbed, 0)

    def test_resolve_focusable_over_wrapper_twin(self):
        night, wrap = FakeObj("night"), FakeObj("wrap")
        tree = [raw("frame", "設定", states=SHOW + ["active"],
                    children=[
                        raw("push button", "夜間モード(N)", obj=wrap,
                            n_actions=0),
                        raw("push button", "夜間モード(N)", obj=night,
                            states=FOCUSABLE_ROW, n_actions=0),
                    ])]
        node = Node("b1", "btn", "夜間モード(N)", n_actions=0,
                    focusable=True)
        cand = resolve(node, "設定", flatten_candidates(tree))
        self.assertIs(cand.obj, night)
        self.assertTrue(cand.focusable)
        self.assertTrue(cand.pressable)
        self.assertFalse(cand.actionable)

    def test_resolve_actionable_over_focusable_twin(self):
        real = FakeObj("real", actions=("click",))
        night = FakeObj("night")
        tree = [raw("frame", "設定", states=SHOW + ["active"],
                    children=[
                        raw("push button", "夜間モード(N)", obj=night,
                            states=FOCUSABLE_ROW, n_actions=0),
                        raw("push button", "夜間モード(N)", obj=real,
                            n_actions=1),
                    ])]
        node = Node("b1", "btn", "夜間モード(N)", n_actions=0,
                    focusable=True)
        cand = resolve(node, "設定", flatten_candidates(tree))
        self.assertIs(cand.obj, real)

    def test_sel_descendant_focusable_option(self):
        item_objs = {label: FakeObj(label)
                     for label in ("しない", "1 分", "5 分", "10 分")}
        # Options are focusable n_actions=0 rows nested under a
        # list; sel must find and press the 10 分 descendant.
        combo = combo_raw(obj=FakeObj("combo"),
                          item_objs=item_objs)
        for item in combo["children"][0]["children"]:
            item["states"] = FOCUSABLE_ROW + (
                ["selected"] if item["name"] == "5 分" else [])
        tree = [raw("frame", "電源", states=SHOW + ["active"],
                    children=[combo])]
        keys = []
        live = self.live(tree, keys)
        snap = live.snapshot()
        sel = next(n for n in snap.walk() if n.kind == "sel")
        self.assertEqual(sel.value, "5 分")
        live.apply(Action("sel", snap.rev, target=sel.id,
                          arg="10 分"))
        self.assertEqual(item_objs["10 分"].grabbed, 1)
        self.assertEqual(item_objs["5 分"].grabbed, 0)
        self.assertEqual(keys, ["Enter"])

    def test_calc_button_focusable_candidate(self):
        snap = Snapshot(0, (Node(
            "w1", "win", "電卓", focused=True, children=(
                Node("b7", "btn", "7", n_actions=0, focusable=True),
                Node("b8", "btn", "8", n_actions=0))),))
        self.assertEqual(calc_button_node("7", snap).id, "b7")
        with self.assertRaises(ActionError):
            calc_button_node("8", snap)


if __name__ == "__main__":
    unittest.main()
