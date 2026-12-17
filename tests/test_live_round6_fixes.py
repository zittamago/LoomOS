"""Round-6 Tier1 fixes (2026-12-16 night).

1. Key injection via AT-SPI generate_keyboard_event (Enter /
   Escape / Tab / ctrl+s chords), fake-tested; unwired live
   compositor excludes key from the grammar.
2. Editor 保存(S) candidate matching: mnemonic suffix, shortcut
   tail, menu-item role variants, child-label adoption;
   保存しない / 保存のコピー never match a 保存 node.
3. Ambiguous タブを閉じる resolves to the focused/active/
   selected tab's button instead of refusing.
4. Settings subpage navigation (外観 / 省電力 / 見る) + visible
   target rules, and the Files new-folder menu sequence
   (menu -> item -> name dialog -> create).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.actions import Action, ActionError, parse, validate  # noqa: E402
from aios.agent import run_task                       # noqa: E402
from aios.atspi import convert                        # noqa: E402
from aios.commit import core_label                    # noqa: E402
from aios.compositor import MockCompositor            # noqa: E402
from aios.gbnf import grammar_for                     # noqa: E402
from aios.live import (AtspiKeySender, LiveCompositor,  # noqa: E402
                       flatten_candidates, key_events, resolve)
from aios.model import Node, Snapshot                 # noqa: E402
from aios.rules import match_rule                     # noqa: E402

SHOW = ["showing", "visible", "enabled", "sensitive"]


class FakeObj:
    def __init__(self, name, actions=("click",)):
        self.name = name
        self.actions = list(actions)
        self.pressed = []

    def get_n_actions(self):
        return len(self.actions)

    def get_action_name(self, i):
        return self.actions[i]

    def do_action(self, i):
        self.pressed.append(self.name)
        return True

    def set_text_contents(self, text):
        return True

    def grab_focus(self):
        return True


def raw(role, name="", obj=None, states=SHOW, value=None,
        children=(), n_actions=None):
    d = {"role": role, "name": name, "states": list(states),
         "value": value, "options": [], "children": list(children),
         "obj": obj}
    if n_actions is not None:
        d["n_actions"] = n_actions
        d["actions"] = ["click"] * n_actions
    return d


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0] for a in hit.actions]


# ------------------------------------------------------------------ key

class KeySenderTests(unittest.TestCase):
    def test_key_events_chords(self):
        self.assertEqual(key_events("Enter"),
                         [(0xFF0D, "", "both")])
        self.assertEqual(key_events("Escape"),
                         [(0xFF1B, "", "both")])
        self.assertEqual(key_events("ctrl+s"), [
            (0xFFE3, "", "press"), (ord("s"), "s", "both"),
            (0xFFE3, "", "release")])
        self.assertEqual(key_events("shift+Tab"), [
            (0xFFE1, "", "press"), (0xFF09, "", "both"),
            (0xFFE1, "", "release")])
        self.assertEqual([k for _, _, k in
                          key_events("ctrl+shift+z")],
                         ["press", "press", "both",
                          "release", "release"])
        with self.assertRaises(ActionError):
            key_events("F13")

    def test_sender_with_fake_generate(self):
        calls = []
        sender = AtspiKeySender(
            generate=lambda ks, s, t: calls.append((ks, s, t)) or True,
            synth_types={"press": "P", "release": "R", "both": "PR"})
        sender("ctrl+s")
        self.assertEqual(calls, [(0xFFE3, "", "P"),
                                 (ord("s"), "s", "PR"),
                                 (0xFFE3, "", "R")])

    def test_sender_refusal_releases_modifier(self):
        calls = []

        def generate(ks, s, t):
            calls.append((ks, t))
            return ks != ord("s")      # chord key refused

        sender = AtspiKeySender(
            generate=generate,
            synth_types={"press": "P", "release": "R", "both": "PR"})
        with self.assertRaises(ActionError):
            sender("ctrl+s")
        # Ctrl released in cleanup, never left held.
        self.assertEqual(calls[-1], (0xFFE3, "R"))

    def test_parse_canonicalises_chords(self):
        self.assertEqual(parse("key Control+S @0").arg, "ctrl+s")
        snap = Snapshot(0, (Node("w1", "win", "W", focused=True),))
        validate(Action("key", 0, arg="ctrl+s"), snap)
        with self.assertRaises(ActionError):
            validate(Action("key", 0, arg="ctrl+alt+delete"), snap)

    def test_grammar_offers_safe_keys_only(self):
        snap = Snapshot(0, (Node("w1", "win", "W", focused=True,
                                 children=(
                                     Node("b1", "btn", "OK"),)),))
        grammar = grammar_for(snap, batch=True)
        self.assertIn('"ctrl+s"', grammar)
        self.assertNotIn('"ctrl+w"', grammar)
        self.assertNotIn('"ctrl+q"', grammar)
        no_key = grammar_for(snap, batch=True, exclude_key=True)
        self.assertNotIn('"key "', no_key)

    def editor_tree(self):
        return [raw("frame", "hello.txt", FakeObj("frame"),
                    states=SHOW + ["active"], children=[
                        raw("text", "", FakeObj("text"),
                            states=SHOW + ["editable", "multi line"],
                            value="hello")])]

    def test_provider_send_key_wires_live(self):
        sent = []

        class Provider:
            def __call__(self):
                return self.tree

            def send_key(self, key):
                sent.append(key)

        provider = Provider()
        provider.tree = self.editor_tree()
        live = LiveCompositor(provider)
        self.assertTrue(live.key_supported)
        snap = live.snapshot()
        live.apply(Action("key", snap.rev, arg="ctrl+s"))
        self.assertEqual(sent, ["ctrl+s"])
        self.assertEqual(live.last_key, "ctrl+s")

    def test_unwired_live_excludes_key_from_grammar(self):
        live = LiveCompositor(lambda: self.editor_tree())
        self.assertFalse(live.key_supported)
        grammars = []

        def model(prompt, grammar):
            grammars.append(grammar)
            return 'done "ok"'

        result = run_task(live, "Finish.", model, max_steps=3,
                          batch=True, optimistic=False)
        self.assertTrue(result.done, result.errors)
        self.assertTrue(grammars)
        self.assertNotIn('"key "', grammars[0])
        # Explicit force-disable beats a capable provider.
        live2 = LiveCompositor(lambda: self.editor_tree(),
                               key_sender=lambda k: None)
        self.assertTrue(live2.key_supported)
        live3 = LiveCompositor(lambda: self.editor_tree(),
                               key_sender=False)
        self.assertFalse(live3.key_supported)


# ------------------------------------------------------- 保存(S) matching

class SaveCandidateTests(unittest.TestCase):
    def test_core_label_variants(self):
        for label in ("保存(S)", "保存（S）", "_保存(_S)",
                      "保存(S) Ctrl+S", "Save (S)…"):
            self.assertIn(core_label(label), ("保存", "save"), label)
        self.assertEqual(core_label("保存しない"), "保存しない")
        self.assertEqual(core_label("保存のコピー"), "保存のコピー")
        self.assertEqual(core_label("ダーク(R)"), "ダーク")
        self.assertEqual(core_label("24時制(2)"), "24時制")

    def test_resolve_save_menu_item_over_lookalikes(self):
        objs = {k: FakeObj(k) for k in ("save", "discard", "copy")}
        tree = [raw("frame", "hello.txt", FakeObj("frame"),
                    states=SHOW + ["active"], children=[
                        raw("menu", "", None, children=[
                            raw("menu item", "保存(S)", objs["save"]),
                            raw("menu item", "保存のコピー",
                                objs["copy"]),
                            raw("push button", "保存しない",
                                objs["discard"]),
                        ])])]
        cands = flatten_candidates(tree)
        cand = resolve(Node("b1", "btn", "保存"), "hello.txt", cands)
        self.assertIs(cand.obj, objs["save"])

    def test_resolve_check_menu_item_with_shortcut_tail(self):
        objs = {k: FakeObj(k) for k in ("save", "discard")}
        tree = [raw("frame", "hello.txt", FakeObj("frame"),
                    states=SHOW + ["active"], children=[
                        raw("check menu item", "保存(S) Ctrl+S",
                            objs["save"]),
                        raw("push button", "保存しない",
                            objs["discard"]),
                    ])]
        cands = flatten_candidates(tree)
        cand = resolve(Node("b1", "btn", "保存(S)"), "hello.txt",
                       cands)
        self.assertIs(cand.obj, objs["save"])
        self.assertEqual(cand.kind, "chk")

    def test_resolve_menu_item_child_label(self):
        save = FakeObj("save")
        tree = [raw("frame", "hello.txt", FakeObj("frame"),
                    states=SHOW + ["active"], children=[
                        raw("menu item", "", save, children=[
                            raw("label", "保存(S)")])])]
        cand = resolve(Node("b1", "btn", "保存"), "hello.txt",
                       flatten_candidates(tree))
        self.assertIs(cand.obj, save)

    def test_convert_radio_menu_item_is_btn(self):
        tree = [raw("frame", "hello.txt", states=SHOW + ["active"],
                    children=[
                        raw("radio menu item", "保存(S)",
                            FakeObj("save"), n_actions=1)])]
        snap, _ = convert(tree)
        save = next(n for n in snap.walk() if n.label == "保存(S)")
        self.assertEqual(save.kind, "btn")

    def editor_snap(self, save_node):
        return Snapshot(0, (Node("w1", "win", "hello.txt",
                                 focused=True, children=(
            Node("c-menu", "chk", "メインメニュー", checked=True),
            Node("t1", "txt", "", value="hello aios"),
            save_node)),))

    def test_editor_rule_decorated_chk_save(self):
        snap = self.editor_snap(
            Node("b-save", "chk", "保存(S) Ctrl+S", checked=False))
        hit = match_rule(
            "Write 'hello aios' in the editor and save the file.",
            snap, history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "editor-save")
        self.assertEqual(lines(hit), ["chk b-save on"])

    def test_editor_rule_duplicate_exact_saves_press_first(self):
        snap = Snapshot(0, (Node("w1", "win", "hello.txt",
                                 focused=True, children=(
            Node("c-menu", "chk", "メインメニュー", checked=True),
            Node("t1", "txt", "", value="hello aios"),
            Node("b-save1", "btn", "保存"),
            Node("b-save2", "btn", "保存(S)"),
            Node("b-copy", "btn", "保存のコピー"),
        )),))
        hit = match_rule(
            "Write 'hello aios' in the editor and save the file.",
            snap, history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "editor-save")
        self.assertEqual(lines(hit), ["act b-save1"])


# ------------------------------------------------------------ tab close

class TabCloseTests(unittest.TestCase):
    def tree(self, active_index=1, active_state="selected"):
        objs = [FakeObj("close-a"), FakeObj("close-b")]
        tabs = []
        for i, name in enumerate(("a.txt", "b.txt")):
            states = SHOW + ([active_state]
                             if i == active_index else [])
            tabs.append(raw("page tab", name, FakeObj(name),
                            states=states, children=[
                                raw("label", name),
                                raw("push button", "タブを閉じる",
                                    objs[i])]))
        tree = [raw("frame", "b.txt", FakeObj("frame"),
                    states=SHOW + ["active"], children=[
                        raw("page tab list", "", None,
                            children=tabs)])]
        return tree, objs

    def test_prefers_selected_tab(self):
        tree, objs = self.tree(active_index=1)
        cand = resolve(Node("b9", "btn", "タブを閉じる"), "b.txt",
                       flatten_candidates(tree))
        self.assertIs(cand.obj, objs[1])

    def test_prefers_focused_tab(self):
        tree, objs = self.tree(active_index=0,
                               active_state="focused")
        cand = resolve(Node("b9", "btn", "タブを閉じる"), "b.txt",
                       flatten_candidates(tree))
        self.assertIs(cand.obj, objs[0])

    def test_no_active_tab_title_names_active(self):
        # Round 7: no selected state -- the focused window title
        # (b.txt) names the active tab; no ambiguity refusal.
        tree, objs = self.tree(active_index=-1)
        cand = resolve(Node("b9", "btn", "タブを閉じる"), "b.txt",
                       flatten_candidates(tree))
        self.assertIs(cand.obj, objs[1])

    def test_convert_selected_tab_reads_as_focus(self):
        tree, _ = self.tree(active_index=1)
        snap, _ = convert(tree)
        tabs = [n for n in snap.walk() if n.label in
                ("a.txt", "b.txt") and n.kind == "btn"]
        focused = [n.label for n in tabs if n.focused]
        self.assertEqual(focused, ["b.txt"])


# ------------------------------------------------- subpage / Files rules

def settings_snap(extra=(), sidebar=("外観", "電源", "ディスプレイ",
                                     "アクセシビリティ", "システム")):
    kids = [Node(f"b-{i}", "btn", label)
            for i, label in enumerate(sidebar)]
    kids += list(extra)
    return Snapshot(0, (Node("w1", "win", "設定", focused=True,
                             children=tuple(kids)),))


class SubpageRuleTests(unittest.TestCase):
    def test_appearance_nav_then_target(self):
        snap = settings_snap()
        hit = match_rule("Set the appearance to dark style.", snap)
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b-0"])   # 外観
        # Already navigated once, target still absent: no loop.
        self.assertIsNone(match_rule(
            "Set the appearance to dark style.", snap,
            history=["act b-0"]))
        snap2 = settings_snap(extra=[
            Node("b-dark", "btn", "ダーク(R)"),
            Node("b-light", "btn", "ライト")])
        hit = match_rule("Set the appearance to dark style.", snap2)
        self.assertEqual(hit.rule, "settings-target")
        self.assertEqual(lines(hit), ["act b-dark"])
        hit = match_rule("Set the appearance to dark style.", snap2,
                         history=["act b-dark"])
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_power_subpage_then_screen_blank_sel(self):
        snap = settings_snap(extra=[Node("b-eco", "btn", "省電力")])
        hit = match_rule("Set screen blank to 10 minutes.", snap)
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b-eco"])
        snap2 = settings_snap(extra=[
            Node("s-blank", "sel", "画面が暗くなるまでの時間",
                 value="5分", options=("5分", "10分", "しない"))])
        hit = match_rule("Set screen blank to 10 minutes.", snap2)
        self.assertEqual(hit.rule, "settings-target")
        self.assertEqual(lines(hit), ['sel s-blank "10分"'])

    def test_accessibility_seeing_subpage_then_large_text(self):
        snap = settings_snap()
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", snap)
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b-3"])  # アクセシビリティ
        snap2 = settings_snap(extra=[
            Node("b-see", "btn", "見る"),
            Node("b-hear", "btn", "聞く")])
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", snap2)
        self.assertEqual(lines(hit), ["act b-see"])
        snap3 = settings_snap(extra=[
            Node("c-large", "chk", "大きなテキスト", checked=False)])
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", snap3)
        self.assertEqual(lines(hit), ["chk c-large on"])
        snap4 = settings_snap(extra=[
            Node("c-large", "chk", "大きなテキスト", checked=True)])
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", snap4)
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_night_light_and_clock(self):
        snap = settings_snap()
        hit = match_rule("Turn night light on.", snap)
        self.assertEqual(lines(hit), ["act b-2"])  # ディスプレイ
        snap2 = settings_snap(extra=[
            Node("c-night", "chk", "夜間モード", checked=False)])
        hit = match_rule("Turn night light on.", snap2)
        self.assertEqual(lines(hit), ["chk c-night on"])
        snap3 = settings_snap(extra=[
            Node("b-date", "btn", "日付と時刻")])
        hit = match_rule("Set the clock format to 24-hour.", snap3)
        self.assertEqual(lines(hit), ["act b-date"])
        snap4 = settings_snap(extra=[
            Node("b-24", "btn", "24時制(2)")])
        hit = match_rule("Set the clock format to 24-hour.", snap4)
        self.assertEqual(lines(hit), ["act b-24"])

    def test_no_settings_context_no_nav(self):
        snap = Snapshot(0, (Node("w1", "win", "ドキュメント",
                                 focused=True, children=(
            Node("b-see", "btn", "見る"),)),))
        self.assertIsNone(match_rule(
            "Set text scaling factor to 1.25 (large text).", snap))


class FilesNewFolderTests(unittest.TestCase):
    TASK = "Create a new folder named 'reports' in this folder."

    def test_menu_item_dialog_sequence(self):
        snap = Snapshot(0, (Node("w1", "win", "aios-tier1",
                                 focused=True, children=(
            Node("c-menu", "chk", "メインメニュー", checked=True),
            Node("b-new", "btn", "新しいフォルダー(N)"),
        )),))
        hit = match_rule(self.TASK, snap)
        self.assertEqual(lines(hit), ["act b-new"])
        # Pressed once, dialog never appeared: decline, no loop.
        self.assertIsNone(match_rule(
            self.TASK, snap, history=["act b-new"]))
        dialog = Snapshot(0, (Node("w1", "win", "新しいフォルダー",
                                   focused=True, children=(
            Node("t-name", "txt", "フォルダー名",
                 value="新しいフォルダー"),
            Node("b-create", "btn", "作成"),
            Node("b-cancel", "btn", "キャンセル"),
        )),))
        hit = match_rule(self.TASK, dialog,
                         history=["act b-new"])
        self.assertEqual(hit.rule, "files-new-folder")
        self.assertEqual(lines(hit),
                         ['set t-name "reports"', "act b-create"])

    def test_dialog_enter_fallback_and_prefilled(self):
        dialog = Snapshot(0, (Node("w1", "win", "新しいフォルダー",
                                   focused=True, children=(
            Node("t-name", "txt", "名前", value="新しいフォルダー"),
        )),))
        hit = match_rule(self.TASK, dialog)
        self.assertEqual(lines(hit),
                         ['set t-name "reports"', "key Enter"])
        prefilled = Snapshot(0, (Node(
            "w1", "win", "新しいフォルダー", focused=True, children=(
                Node("t-name", "txt", "名前", value="reports"),
                Node("b-create", "btn", "作成"),
            )),))
        hit = match_rule(self.TASK, prefilled)
        self.assertEqual(lines(hit), ["act b-create"])

    def test_folder_present_done(self):
        snap = Snapshot(0, (Node("w1", "win", "aios-tier1",
                                 focused=True, children=(
            Node("b-reports", "btn", "reports"),
        )),))
        hit = match_rule(self.TASK, snap, history=["act b-create"])
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_rule_through_agent_gates(self):
        state = {"created": False}

        def on_act(comp, node):
            if node.id == "b-create":
                state["created"] = True

        comp = MockCompositor([Node(
            "w1", "win", "新しいフォルダー", focused=True, children=(
                Node("t-name", "txt", "フォルダー名",
                     value="新しいフォルダー"),
                Node("b-create", "btn", "作成"),
            ))], on_act=on_act)
        result = run_task(
            comp, self.TASK,
            lambda p, g: (_ for _ in ()).throw(
                AssertionError("model must not be called")),
            max_steps=6, batch=True, optimistic=False,
            gate_escape=True, commit_gate_until_progress=True,
            strong_commit_gate=True, commit_family_gate=True,
            commit_rearm=True, fail_containment=True,
            rule_layer=True, verify=lambda snap: state["created"])
        self.assertTrue(result.done, result.errors)
        self.assertTrue(state["created"])
        self.assertIn("files-new-folder", result.rule_names)


if __name__ == "__main__":
    unittest.main()
