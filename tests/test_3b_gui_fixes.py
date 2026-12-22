"""Regression tests for Layer A + Layer B Qwen2.5-3B GUI operation fixes."""
import unittest

from aios.actions import Action, parse
from aios.agent import run_task
from aios.atspi import _is_destructive_label, combo_value_and_options, convert
from aios.compositor import MockCompositor
from aios.gbnf import grammar_for, validate_grammar
from aios.live import Candidate, LiveCompositor, _do_action_once, _mark_terminal_surfaces
from aios.model import Node, Snapshot
from aios.serialize import to_lines


class LayerAGuiFixesTest(unittest.TestCase):
    def test_move_to_trash_destructive_and_nav_exempt(self):
        self.assertTrue(_is_destructive_label("Move to Trash"))
        self.assertTrue(_is_destructive_label("Empty Trash"))
        self.assertTrue(_is_destructive_label("Trash"))
        self.assertFalse(_is_destructive_label("File History & Trash"))
        self.assertFalse(_is_destructive_label("ファイルの履歴とゴミ箱(F)"))

    def test_terminal_surface_ignores_container_with_controls(self):
        raw = {
            "role": "frame",
            "name": "設定",
            "states": ["showing", "visible", "active"],
            "children": [
                {
                    "role": "panel",
                    "name": "設定",
                    "states": ["showing", "visible"],
                    "children": [
                        {
                            "role": "list",
                            "name": "設定カテゴリ",
                            "states": ["showing", "visible"],
                            "children": [
                                {"role": "button", "name": "外観", "states": ["showing", "visible"], "children": []},
                            ],
                        }
                    ],
                }
            ],
        }
        _mark_terminal_surfaces(raw)
        self.assertEqual(raw["children"][0]["role"], "panel")

    def test_slider_real_float_range_and_gbnf(self):
        raw = [{
            "role": "frame", "name": "Settings",
            "states": ["showing", "visible", "active", "sensitive"],
            "children": [{
                "role": "slider", "name": "Pointer Speed",
                "accessible_id": "mouse_speed_scale",
                "states": ["showing", "visible", "sensitive", "focusable"],
                "value": 0.0, "min_value": -1.0, "max_value": 1.0,
                "children": [],
            }],
        }]
        snap, _ = convert(raw, rev=1)
        scr = [n for n in snap.walk() if n.kind == "scr"][0]
        self.assertEqual((scr.val_min, scr.val_max, scr.val_cur), (-1.0, 1.0, 0.0))
        lines = to_lines(snap, show_aid=True)
        self.assertIn("=0 [-1..1]", lines)
        self.assertIn("#mouse_speed_scale", lines)
        g = grammar_for(snap, batch=True, include_rev=False)
        self.assertEqual(validate_grammar(g), [])
        self.assertIn('slider-sgn-amount ::= "=" "-"?', g)
        self.assertEqual(parse("scr v1 =0.5", default_rev=1).amount, 0.5)
        self.assertEqual(parse("scr v1 =-0.5", default_rev=1).amount, -0.5)

    def test_decorative_readonly_txt_in_button_pruned(self):
        raw = [{
            "role": "frame", "name": "Preferences",
            "states": ["showing", "visible", "active", "sensitive"],
            "children": [{
                "role": "push button", "name": "Adwaita Dark",
                "states": ["showing", "visible", "sensitive"],
                "n_actions": 1,
                "children": [{
                    "role": "text", "name": "",
                    "states": ["showing", "visible", "read only"],
                    "value": "XXXXXXXXXXX   XXXXXXXXXXXXXXXX",
                    "children": [],
                }],
            }],
        }]
        snap, _ = convert(raw, rev=1)
        txts = [n for n in snap.walk() if n.kind == "txt"]
        self.assertEqual(txts, [])

    def test_combo_descendant_label_readback(self):
        val, opts = combo_value_and_options([{
            "role": "list item", "name": "",
            "states": ["showing", "visible", "selected"],
            "children": [{"role": "label", "name": "地域の標準", "children": []}],
        }])
        self.assertEqual(val, "地域の標準")
        self.assertEqual(opts, ["地域の標準"])

    def test_free_sel_and_think_line_gbnf(self):
        snap = Snapshot(rev=1, windows=(
            Node(id="w1", kind="win", label="Preferences", focused=True, children=(
                Node(id="s1", kind="sel", label="Character", value="Tabs", options=()),
            )),
        ))
        g = grammar_for(snap, batch=True, include_rev=False,
                        allow_free_sel=True, think_line=True)
        self.assertEqual(validate_grammar(g), [])
        self.assertIn("sel-free-id", g)
        self.assertIn("plan-line", g)

    def test_focusable_button_does_not_early_return_on_select_child(self):
        class ParentList:
            def __init__(self):
                self.selected = []
            def get_role_name(self): return "list"
            def get_child_count(self): return 1
            def get_child_at_index(self, i): return self.child
            def select_child(self, i):
                self.selected.append(i)
                return True

        class SidebarBtn:
            def __init__(self, parent):
                self._parent = parent
                self.grabbed = False
            def get_parent(self): return self._parent
            def get_role_name(self): return "button"
            def get_name(self): return "外観"
            def grab_focus(self):
                self.grabbed = True
                return True

        plist = ParentList()
        btn = SidebarBtn(plist)
        plist.child = btn
        keys = []
        cand = Candidate(
            obj=btn, role="button", kind="btn", name="外観",
            n_actions=0, states=frozenset({"focusable", "showing", "visible"}),
        )
        _do_action_once(cand, key_sender=keys.append, focus_probe=lambda: ("外観",))
        self.assertEqual(keys, ["Enter"])
        self.assertEqual(plist.selected, [])

    def test_live_relative_scr_uses_current_value(self):
        class SliderObj:
            def __init__(self):
                self.val = 100.0
            def get_minimum_value(self): return 0.0
            def get_maximum_value(self): return 500.0
            def get_current_value(self): return self.val
            def set_current_value(self, v): self.val = v

        sobj = SliderObj()
        raw = [{
            "role": "frame", "name": "W",
            "states": ["showing", "visible", "active", "sensitive"],
            "children": [{
                "role": "slider", "name": "Temp",
                "states": ["showing", "visible", "sensitive", "focusable"],
                "value": 100.0, "min_value": 0.0, "max_value": 500.0,
                "obj": sobj, "children": [],
            }],
        }]
        comp = LiveCompositor(lambda: raw)
        snap = comp.snapshot()
        scr = [n for n in snap.walk() if n.kind == "scr"][0]
        comp.apply(Action("scr", snap.rev, target=scr.id, amount=50, absolute=False))
        self.assertEqual(sobj.val, 150.0)

    def test_agent_close_btn_excluded_and_bilingual_unalias(self):
        # Verify close button excluded under gate_escape + key_wait_containment
        # and failed live acts excluded on same screen.
        win = Node(
            id="w1", kind="win", label="Settings", focused=True,
            children=(
                Node(id="b1", kind="btn", label="Appearance"),
                Node(id="b2", kind="btn", label="閉じる"),
            ),
        )
        comp = MockCompositor([win])
        seen_grammars = []
        def fake_model(prompt, grammar):
            seen_grammars.append(grammar)
            return 'done "ok"'
        run_task(
            comp, "Turn on dark mode in Settings.", fake_model,
            max_steps=1, batch=True, optimistic=False,
            gate_escape=True, key_wait_containment=True,
        )
        self.assertTrue(seen_grammars)
        self.assertIn('"b1"', seen_grammars[0])
        self.assertNotIn('"b2"', seen_grammars[0])

    def test_bilingual_view_translates_prompt_and_unaliases_sel(self):
        from aios import agent as agent_mod
        orig_translate = agent_mod.translate_label
        cat = {
            "設定": "Preferences",
            "文字": "Character",
            "タブ": "Tabs",
            "スペース": "Spaces",
        }
        agent_mod.translate_label = lambda s, **_kw: cat.get(s)
        try:
            win = Node(
                id="w1", kind="win", label="設定", focused=True,
                children=(
                    Node(id="s1", kind="sel", label="文字",
                         value="タブ", options=("タブ", "スペース")),
                ),
            )
            comp = MockCompositor([win])
            seen_prompts = []
            def fake_model(prompt, grammar):
                seen_prompts.append(prompt)
                if len(seen_prompts) == 1:
                    return 'sel s1 "Spaces"'
                return 'done "done"'
            res = run_task(
                comp, "Set the indentation character to Spaces.", fake_model,
                max_steps=4, batch=True, optimistic=False,
                bilingual_view=True, nav_guidance=True,
            )
            self.assertTrue(res.done)
            self.assertIn('"Character"', seen_prompts[0])
            self.assertIn('"Spaces"', seen_prompts[0])
            # Real compositor received the exact Japanese option "スペース"!
            self.assertEqual(comp.snapshot().find("s1").value, "スペース")
        finally:
            agent_mod.translate_label = orig_translate

    def test_closed_menu_chk_presented_as_btn_and_unaliased(self):
        win = Node(
            id="w1", kind="win", label="Editor", focused=True,
            children=(
                Node(id="c3", kind="chk", label="Main Menu", checked=False),
            ),
        )
        comp = MockCompositor([win])
        seen_prompts = []
        def fake_model(prompt, grammar):
            seen_prompts.append(prompt)
            if len(seen_prompts) == 1:
                return "# Target not on screen; open Main Menu\nact c3"
            return "# Done\ndone \"ok\""
        res = run_task(
            comp, "Turn on Word Wrap in preferences.", fake_model,
            max_steps=4, batch=True, optimistic=False,
            nav_guidance=True, think_line=True,
        )
        self.assertTrue(res.done)
        self.assertIn('btn c3 "Main Menu"', seen_prompts[0])
        self.assertTrue(comp.snapshot().find("c3").checked)

    def test_wayland_window_activation_and_sibling_arrow_walk(self):
        from aios.live import _activate_window_wayland, _do_action

        class FakeFrame:
            def __init__(self):
                self.states = {"showing", "visible"}
            def get_role_name(self): return "frame"
            def get_parent(self): return None
            def get_state_names(self): return sorted(self.states)

        class FakeRow:
            def __init__(self, parent, name):
                self._parent = parent
                self._name = name
                self.states = {"showing", "visible", "focusable"}
            def get_role_name(self): return "button"
            def get_parent(self): return self._parent
            def get_name(self): return self._name
            def get_state_names(self): return sorted(self.states)
            def grab_focus(self): return False

        frame = FakeFrame()
        row_app = FakeRow(frame, "外観")
        row_mouse = FakeRow(frame, "マウスとタッチパッド")
        cand_app = Candidate(
            obj=row_app, role="button", kind="btn", name="外観",
            window="設定", ancestor_names=("設定", "設定カテゴリ"),
            order=8, n_actions=0,
            states=frozenset({"showing", "visible", "focusable"}),
        )
        cand_mouse = Candidate(
            obj=row_mouse, role="button", kind="btn", name="マウスとタッチパッド",
            window="設定", ancestor_names=("設定", "設定カテゴリ"),
            order=15, n_actions=0,
            states=frozenset({"showing", "visible", "focusable", "focused"}),
        )

        # Plain callable without supports_window_cycle never sends alt+Escape
        plain_keys = []
        self.assertFalse(_activate_window_wayland(cand_app, plain_keys.append))
        self.assertEqual(plain_keys, [])

        # Wayland sender activates on 2nd alt+Escape, then ArrowUp walks to 外観
        class WaylandSender:
            supports_window_cycle = True
            def __init__(self):
                self.keys = []
                self.cycles = 0
                self.focus_idx = 2  # 0=外観, 1=アプリ, 2=マウスとタッチパッド
                self.items = ["外観", "アプリ", "マウスとタッチパッド"]
            def __call__(self, key):
                self.keys.append(key)
                if key == "alt+Escape":
                    self.cycles += 1
                    if self.cycles >= 2:
                        frame.states.add("active")
                elif key == "ArrowUp" and "active" in frame.states:
                    self.focus_idx = max(0, self.focus_idx - 1)
            def probe(self):
                return (self.items[self.focus_idx],)

        sender = WaylandSender()
        _do_action(
            cand_app, key_sender=sender, focus_probe=sender.probe,
            candidates=[cand_app, cand_mouse],
        )
        self.assertEqual(sender.cycles, 2)
        self.assertIn("ArrowUp", sender.keys)
        self.assertEqual(sender.keys[-1], "Enter")

    def test_nested_modal_dialog_and_open_menu_scoping(self):
        # Nested modal dialog inside main window hoists to !scope: dialog and
        # drops long decorative readonly preview text while keeping real controls.
        win = Node(
            id="w1", kind="win", label="note.txt", focused=True,
            children=(
                Node(id="b1", kind="btn", label="Old Tab 1"),
                Node(id="b2", kind="btn", label="Close"),
                Node(
                    id="w2", kind="win", label="Preferences",
                    children=(
                        Node(id="t2", kind="txt", label="Preview", readonly=True,
                             value="# Markdown\n1. Numbered list item preview that is over forty characters long"),
                        Node(id="c7", kind="chk", label="Show Overview Map", checked=False),
                        Node(id="b9", kind="btn", label="Close"),
                    ),
                ),
            ),
        )
        comp = MockCompositor([win])
        seen_prompts = []
        seen_grammars = []
        def fake_model(prompt, grammar):
            seen_prompts.append(prompt)
            seen_grammars.append(grammar)
            return "# Target on screen\nchk c7 on\ndone \"ok\""
        res = run_task(
            comp, "Turn on Show Overview Map.", fake_model,
            max_steps=2, batch=True, optimistic=False,
            gate_escape=True, key_wait_containment=True,
            nav_guidance=True, think_line=True,
        )
        self.assertTrue(res.done)
        self.assertIn("!scope: dialog", seen_prompts[0])
        self.assertNotIn("Old Tab 1", seen_prompts[0])
        self.assertNotIn("Markdown", seen_prompts[0])
        self.assertIn("Show Overview Map", seen_prompts[0])
        # Nested dialog's own Close button b9 stays pressable (not blocked as main win Close).
        self.assertIn('"b9"', seen_grammars[0])
        self.assertTrue(comp.snapshot().find("c7").checked)

    def test_stale_rev_rebase_in_bilingual_and_id_shift(self):
        # Simulate a live app (e.g. System Monitor) inserting a dynamic row above
        # a static header button between snapshot() and apply(), advancing rev
        # and shifting the button's sequential id while its identity is unchanged.
        from aios import agent as agent_mod
        orig_translate = agent_mod.translate_label
        agent_mod.translate_label = lambda s, **_kw: {"メインメニュー": "Main Menu", "設定": "Preferences"}.get(s)
        try:
            class FakeObj:
                def __init__(self, name, role="toggle button"):
                    self._name = name
                    self._role = role
                    self.clicked = 0
                    self.states = {"showing", "visible", "focusable", "has-popup"}
                def get_role_name(self): return self._role
                def get_name(self): return self._name
                def get_state_names(self): return sorted(self.states)
                def do_action(self, idx):
                    self.clicked += 1
                    self.states.add("checked")
                    return True

            menu_obj = FakeObj("メインメニュー")
            step_state = {"ticks": 0}

            def provider():
                step_state["ticks"] += 1
                rows = [
                    {"role": "push button", "name": f"CPU {step_state['ticks']}%",
                     "states": ["showing", "visible", "sensitive"], "n_actions": 1, "children": []},
                ]
                if step_state["ticks"] >= 2:
                    # Extra dynamic row shifts following control ids on apply!
                    rows.insert(0, {"role": "push button", "name": "New Process Row",
                                    "states": ["showing", "visible", "sensitive"], "n_actions": 1, "children": []})
                rows.append({
                    "role": "toggle button", "name": "メインメニュー",
                    "states": sorted(menu_obj.states),
                    "n_actions": 1, "actions": ["click"], "obj": menu_obj, "children": [],
                })
                return [{"role": "frame", "name": "System Monitor",
                         "states": ["showing", "visible", "active", "sensitive"],
                         "children": rows}]

            comp = LiveCompositor(provider, sleeper=lambda _: None)
            calls = []
            def fake_model(prompt, grammar):
                calls.append(prompt)
                if len(calls) == 1:
                    return "# Open Main Menu\nact c1"
                return '# Done\ndone "ok"'

            res = run_task(
                comp, "Open Preferences in System Monitor.", fake_model,
                max_steps=4, batch=True, optimistic=False,
                bilingual_view=True, nav_guidance=True, think_line=True,
            )
            self.assertTrue(res.done, f"errors={res.errors}")
            self.assertEqual(menu_obj.clicked, 1)
            self.assertEqual(res.errors, [])
        finally:
            agent_mod.translate_label = orig_translate

    def test_unnamed_has_popup_menu_button_and_open_popover_scoping(self):
        # GTK4 unlabeled menu button (has_popup=True, label="") presents as
        # `btn c2 "Menu"` when closed, maps back to `chk c2 on`, and scopes
        # directly to the menu items when opened.
        win_closed = Node(
            id="w1", kind="win", label="", focused=True,
            children=(
                Node(id="b1", kind="btn", label="", n_actions=0, children=(
                    Node(id="c2", kind="chk", label="", checked=False, has_popup=True),
                )),
                Node(id="b2", kind="btn", label="Close"),
            ),
        )
        comp = MockCompositor([win_closed])
        orig_apply = comp.apply_batch
        def apply_and_open(actions):
            res = orig_apply(actions)
            if any(a.verb == "chk" and a.target == "c2" and a.arg == "on" for a in actions):
                comp._windows = [Node(
                    id="w1", kind="win", label="", focused=True,
                    children=(
                        Node(id="b1", kind="btn", label="", n_actions=0, children=(
                            Node(id="c2", kind="chk", label="", checked=True, has_popup=True),
                            Node(id="g2", kind="grp", label="", children=(
                                Node(id="b3", kind="btn", label="Celsius"),
                                Node(id="b4", kind="btn", label="Fahrenheit"),
                            )),
                        )),
                        Node(id="b5", kind="btn", label="Close"),
                    ),
                )]
            return res
        comp.apply_batch = apply_and_open
        prompts = []
        clicked = []
        comp.on_act = lambda _c, node: clicked.append(node.label)
        def fake_model(prompt, grammar):
            prompts.append(prompt)
            if len(prompts) == 1:
                return "# Open Menu\nact c2"
            if len(prompts) == 2:
                return "# Pick Fahrenheit\nact b4"
            return '# Done\ndone "Fahrenheit selected"'
        res = run_task(
            comp, "Set temperature unit to Fahrenheit.", fake_model,
            max_steps=4, batch=True, optimistic=False,
            nav_guidance=True, think_line=True,
        )
        self.assertTrue(res.done)
        self.assertIn('btn c2 "Menu"', prompts[0])
        # Second turn scoped directly to open popover items (c2 toggle & Close hidden!)
        turn1_full = prompts[1].split("!full:")[-1]
        self.assertIn('btn b4 "Fahrenheit"', turn1_full)
        self.assertNotIn("Close", turn1_full)
        self.assertNotIn("c2", turn1_full)
        self.assertEqual(clicked, ["Fahrenheit"])

    def test_dedupe_cloned_adw_view_stack_tab_pages(self):
        # Libadwaita AdwPreferencesDialog exposes identical cloned children
        # under all 3 tab panels; convert() keeps only the active tab's panel.
        def _panel(name):
            return {
                "role": "panel", "name": name,
                "states": ["showing", "visible"],
                "children": [
                    {"role": "check box", "name": "Show all filesystems",
                     "states": ["showing", "visible", "focusable", "sensitive"],
                     "n_actions": 1, "children": []},
                ],
            }
        raw = [{
            "role": "dialog", "name": "Preferences",
            "states": ["showing", "visible", "active", "sensitive"],
            "children": [
                _panel("Resources"),
                _panel("Processes"),
                _panel("File Systems"),
                {"role": "page tab", "name": "Resources",
                 "states": ["showing", "visible", "focusable"], "n_actions": 1, "children": []},
                {"role": "page tab", "name": "Processes",
                 "states": ["showing", "visible", "focusable"], "n_actions": 1, "children": []},
                {"role": "page tab", "name": "File Systems",
                 "states": ["showing", "visible", "focusable", "selected"], "n_actions": 1, "children": []},
            ],
        }]
        snap, _ = convert(raw, rev=0)
        chks = [n for n in snap.walk() if n.kind == "chk"]
        grps = [n for n in snap.walk() if n.kind == "grp"]
        self.assertEqual(len(chks), 1)
        self.assertEqual([g.label for g in grps], ["File Systems"])

    def test_sibling_arrow_hint_ignores_selected_without_focused(self):
        from aios.live import _sibling_arrow_hint
        cand_a = Candidate(
            obj=None, role="button", kind="btn", name="Sound",
            window="Settings", ancestor_names=("Settings", "Categories"),
            order=5, states=frozenset({"showing", "visible", "focusable"}),
        )
        cand_b_selected_only = Candidate(
            obj=None, role="button", kind="btn", name="Mouse",
            window="Settings", ancestor_names=("Settings", "Categories"),
            order=15, states=frozenset({"showing", "visible", "focusable", "selected"}),
        )
        # Selected sidebar row without keyboard focus must NOT trigger arrow walk!
        self.assertIsNone(_sibling_arrow_hint(cand_a, [cand_a, cand_b_selected_only]))
        # Focused sibling DOES trigger directional arrow walk.
        cand_b_focused = Candidate(
            obj=None, role="button", kind="btn", name="Mouse",
            window="Settings", ancestor_names=("Settings", "Categories"),
            order=15, states=frozenset({"showing", "visible", "focusable", "focused"}),
        )
        self.assertEqual(
            _sibling_arrow_hint(cand_a, [cand_a, cand_b_focused]),
            ("ArrowUp", "ArrowDown"),
        )

    def test_quit_with_mnemonic_excluded_on_main_window(self):
        win = Node(
            id="w1", kind="win", label="Setup", focused=True,
            children=(
                Node(id="b1", kind="btn", label="Local Store"),
                Node(id="b2", kind="btn", label="終了(Q)"),
                Node(id="b3", kind="btn", label="完了(D)"),
            ),
        )
        comp = MockCompositor([win])
        seen_grammars = []
        def fake_model(prompt, grammar):
            seen_grammars.append(grammar)
            return 'done "ok"'
        run_task(
            comp, "Complete setup.", fake_model,
            max_steps=1, batch=True, optimistic=False,
            gate_escape=True, key_wait_containment=True,
        )
        self.assertIn('"b1"', seen_grammars[0])
        self.assertIn('"b3"', seen_grammars[0])
        self.assertNotIn('"b2"', seen_grammars[0])

    def test_where_header_orientation_tabs_trail_and_flipped_button(self):
        # Verify !where: tracks active panel, tabs (*active), scroll, trail,
        # and flipped view-toggle button labels (e.g. Grid View -> List View).
        win0 = Node(
            id="w1", kind="win", label="PodDeck", focused=True,
            children=(
                Node(id="b1", kind="btn", label="Grid View"),
                Node(id="c1", kind="chk", label="", checked=False, has_popup=True),
            ),
        )
        comp = MockCompositor([win0])
        orig_apply = comp.apply_batch
        def flip_on_click(actions):
            r = orig_apply(actions)
            if any(a.verb == "act" and a.target == "b1" for a in actions):
                comp._windows = [Node(
                    id="w1", kind="win", label="PodDeck", focused=True,
                    children=(
                        Node(id="b1", kind="btn", label="List View"),
                        Node(id="c1", kind="chk", label="", checked=False, has_popup=True),
                    ),
                )]
            return r
        comp.apply_batch = flip_on_click
        prompts = []
        def fake_model(prompt, grammar):
            prompts.append(prompt)
            if len(prompts) == 1:
                return "# At PodDeck; click Grid View\nact b1"
            return '# Flipped Grid View -> List View; done\ndone "Grid View enabled"'
        res = run_task(
            comp, "Switch to Grid View.", fake_model,
            max_steps=4, batch=True, optimistic=False,
            nav_guidance=True, think_line=True, where_header=True,
        )
        self.assertTrue(res.done)
        # Unnamed has_popup chk c1 presented as btn c1 "Menu"!
        self.assertIn('btn c1 "Menu"', prompts[0])
        # Turn 0 plain single-panel stays clean (no redundant !where:),
        # Turn 1 immediately surfaces !where: with the flipped toggle note!
        self.assertNotIn("!where:", prompts[0])
        self.assertIn("!where: PodDeck", prompts[1])
        self.assertIn('flipped: b1 "Grid View" -> "List View"', prompts[1])

    def test_where_header_tabs_scroll_and_trail(self):
        # Verify !where: emits active tab (*), scroll cur/max, and trail A -> B.
        win0 = Node(
            id="w1", kind="win", label="Preferences", focused=True,
            children=(
                Node(id="b1", kind="btn", label="General", role="page tab", focused=True),
                Node(id="b2", kind="btn", label="Storage", role="page tab", focused=False),
                Node(id="g1", kind="grp", label="General", children=(
                    Node(id="v1", kind="scr", label="Pane", scroll=0, scroll_max=400),
                )),
            ),
        )
        comp = MockCompositor([win0])
        from dataclasses import replace as _dc_replace
        orig_snap = comp.snapshot
        comp.snapshot = lambda: _dc_replace(orig_snap(), scope="dialog")
        orig_apply = comp.apply_batch
        def switch_tab(actions):
            r = orig_apply(actions)
            if any(a.verb == "act" and a.target == "b2" for a in actions):
                comp._windows = [Node(
                    id="w1", kind="win", label="Preferences", focused=True,
                    children=(
                        Node(id="b1", kind="btn", label="General", role="page tab", focused=False),
                        Node(id="b2", kind="btn", label="Storage", role="page tab", focused=True),
                        Node(id="g2", kind="grp", label="Storage", children=(
                            Node(id="c1", kind="chk", label="Auto-Clean", checked=False),
                        )),
                    ),
                )]
            return r
        comp.apply_batch = switch_tab
        prompts = []
        def fake_model(prompt, grammar):
            prompts.append(prompt)
            if len(prompts) == 1:
                return "# At General tab; switch to Storage\nact b2"
            return '# At Storage tab; turn on Auto-Clean\nchk c1 on\ndone "enabled"'
        res = run_task(
            comp, "Enable Auto-Clean in Storage preferences.", fake_model,
            max_steps=4, batch=True, optimistic=False,
            nav_guidance=True, think_line=True, where_header=True,
        )
        self.assertTrue(res.done)
        self.assertIn("!where: [dialog: Preferences] > General | tabs: [*General, Storage] | scroll: 0/400", prompts[0])
        self.assertIn("!where: [dialog: Preferences] > Storage | tabs: [General, *Storage] | trail: General -> Storage", prompts[1])


if __name__ == "__main__":
    unittest.main()
