"""Tests for LoomOS OS/AT-SPI wall fixes (GTK4 shim, NautilusFileChooser, disabled, checklist/radiolist)."""
from __future__ import annotations

import unittest

from aios.actions import Action
from aios.atspi import convert
from aios.live import LiveCompositor, _mark_disabled_live_nodes


class _FakeObj:
    def __init__(self, actions=(), states=None, on_action=None):
        self._actions = list(actions)
        self.states = set(states or ())
        self._on_action = on_action
        self.calls = []

    def get_n_actions(self):
        return len(self._actions)

    def get_action_name(self, i):
        return self._actions[i]

    def get_state_names(self):
        return list(self.states)

    def do_action(self, i):
        self.calls.append(i)
        if self._on_action:
            return self._on_action(i, self)
        return True


class TestOSWallFixes(unittest.TestCase):
    def test_gtk4_checkable_menu_item_maps_to_chk_with_state(self):
        raw = [{
            "role": "application", "name": "papers", "children": [{
                "role": "frame", "name": "doc.pdf",
                "states": ["showing", "visible", "active", "sensitive"],
                "children": [
                    {"role": "menu item", "name": "連続表示(C)",
                     "actions": ["click"], "n_actions": 1,
                     "states": ["showing", "visible", "sensitive", "focusable", "checkable", "checked"]},
                    {"role": "menu item", "name": "見開き(D)",
                     "actions": ["click"], "n_actions": 1,
                     "states": ["showing", "visible", "sensitive", "focusable", "checkable"]},
                    {"role": "menu item", "name": "印刷(P)…",
                     "actions": ["click"], "n_actions": 1,
                     "states": ["showing", "visible", "sensitive", "focusable"]},
                ],
            }],
        }]
        snap, _ = convert(raw, rev=1)
        nodes = {n.label: n for w in snap.windows for n in w.walk()}
        self.assertEqual(nodes["連続表示(C)"].kind, "chk")
        self.assertIs(nodes["連続表示(C)"].checked, True)
        self.assertEqual(nodes["見開き(D)"].kind, "chk")
        self.assertIs(nodes["見開き(D)"].checked, False)
        self.assertEqual(nodes["印刷(P)…"].kind, "btn")

    def test_nautilus_file_chooser_portal_kept_and_scoped(self):
        raw = [
            {
                "role": "application", "name": "gnome-text-editor", "children": [{
                    "role": "frame", "name": "無題のドキュメント",
                    "states": ["showing", "visible", "sensitive"],
                    "children": [
                        {"role": "push button", "name": "開く", "n_actions": 1,
                         "states": ["showing", "visible", "sensitive", "focusable"]},
                    ],
                }],
            },
            {
                "role": "application", "name": "org.gnome.Nautilus", "children": [{
                    "role": "frame", "name": "ファイルを開く",
                    "accessible_id": "NautilusFileChooser",
                    "states": ["showing", "visible", "active", "modal", "sensitive"],
                    "children": [
                        {"role": "push button", "name": "開く(O)", "n_actions": 1,
                         "states": ["showing", "visible", "sensitive", "focusable"]},
                        {"role": "table cell", "name": "notes.txt", "n_actions": 1,
                         "states": ["showing", "visible", "sensitive", "focusable"]},
                    ],
                }],
            },
        ]
        snap, stats = convert(raw, rev=1, app=("gnome-text-editor",))
        self.assertEqual(stats.scope, "dialog")
        self.assertEqual(len(snap.windows), 1)
        self.assertEqual(snap.windows[0].label, "ファイルを開く")
        labels = [n.label for n in snap.windows[0].walk()]
        self.assertIn("開く(O)", labels)
        self.assertIn("notes.txt", labels)

    def test_mark_disabled_live_nodes_and_propagate_to_inner_switch(self):
        app_raw = {
            "role": "application", "name": "gnome-control-center", "children": [{
                "role": "frame", "name": "設定",
                "states": ["showing", "visible", "active", "sensitive"],
                "children": [
                    {"role": "push button", "name": "有効(N)", "n_actions": 1,
                     "states": ["showing", "visible", "sensitive", "focusable"]},
                    # Disabled AdwSwitchRow: outer lacks sensitive, inner still has sensitive!
                    {"role": "switch", "name": "スクリーンタイム制限(S)", "n_actions": 0,
                     "states": ["showing", "visible", "focusable", "checkable"],
                     "children": [
                         {"role": "switch", "name": "スクリーンタイム制限(S)",
                          "n_actions": 1, "actions": ["toggle"],
                          "states": ["showing", "visible", "sensitive", "focusable", "checkable"]},
                     ]},
                    {"role": "push button", "name": "前の画像", "n_actions": 1,
                     "states": ["showing", "visible", "focusable"]},
                ],
            }],
        }
        _mark_disabled_live_nodes(app_raw)
        snap, _ = convert([app_raw], rev=1)
        nodes = {n.label: n for w in snap.windows for n in w.walk()}
        self.assertTrue(nodes["有効(N)"].enabled)
        self.assertFalse(nodes["スクリーンタイム制限(S)"].enabled)
        self.assertFalse(nodes["前の画像"].enabled)

    def test_synthetic_fixture_without_sensitive_stays_enabled(self):
        # Backwards compatibility: synthetic test dicts never pass "disabled"
        raw = [{
            "role": "application", "name": "settings", "children": [{
                "role": "frame", "name": "設定",
                "states": ["showing", "visible", "active"],
                "children": [
                    {"role": "push button", "name": "システム", "n_actions": 0,
                     "states": ["showing", "visible", "focusable"]},
                ],
            }],
        }]
        snap, _ = convert(raw, rev=1)
        nodes = {n.label: n for w in snap.windows for n in w.walk()}
        self.assertTrue(nodes["システム"].enabled)

    def test_gtk4_zenity_checklist_and_radiolist_loomos_toggle(self):
        for inner_role in ("check box", "radio button"):
            def _flip(_i, o):
                if "checked" in o.states:
                    o.states.remove("checked")
                else:
                    o.states.add("checked")
                return True

            obj_a = _FakeObj(
                actions=["loomos.toggle"],
                states={"showing", "visible", "sensitive", "focusable", "checkable"},
                on_action=_flip,
            )
            obj_b = _FakeObj(
                actions=["loomos.toggle"],
                states={"showing", "visible", "sensitive", "focusable", "checkable", "checked"},
                on_action=_flip,
            )

            def _provider(role=inner_role, oa=obj_a, ob=obj_b):
                return [{
                    "role": "application", "name": "zenity", "children": [{
                        "role": "dialog", "name": "ZProbe",
                        "states": ["showing", "visible", "active", "sensitive"],
                        "children": [{
                            "role": "table row", "name": "Alpha",
                            "states": ["showing", "visible", "sensitive", "focusable"],
                            "children": [
                                {"role": "table cell", "name": "",
                                 "states": ["showing", "visible", "sensitive"],
                                 "children": [
                                     {"role": role, "name": "", "obj": oa,
                                      "n_actions": 1, "actions": ["loomos.toggle"],
                                      "states": list(oa.states)},
                                 ]},
                                {"role": "table cell", "name": "Alpha",
                                 "states": ["showing", "visible", "sensitive"],
                                 "children": [
                                     {"role": "label", "name": "Alpha",
                                      "states": ["showing", "visible", "sensitive"]},
                                 ]},
                            ],
                        }, {
                            "role": "table row", "name": "Beta",
                            "states": ["showing", "visible", "sensitive", "focusable"],
                            "children": [
                                {"role": "table cell", "name": "",
                                 "states": ["showing", "visible", "sensitive"],
                                 "children": [
                                     {"role": role, "name": "", "obj": ob,
                                      "n_actions": 1, "actions": ["loomos.toggle"],
                                      "states": list(ob.states)},
                                 ]},
                                {"role": "table cell", "name": "Beta",
                                 "states": ["showing", "visible", "sensitive"],
                                 "children": [
                                     {"role": "label", "name": "Beta",
                                      "states": ["showing", "visible", "sensitive"]},
                                 ]},
                            ],
                        }],
                    }],
                }]

            comp = LiveCompositor(_provider)
            snap0 = comp.snapshot()
            chks = {n.label: n for w in snap0.windows for n in w.walk() if n.kind == "chk"}
            self.assertIn("Alpha", chks, f"missing Alpha for {inner_role}")
            self.assertIn("Beta", chks, f"missing Beta for {inner_role}")
            self.assertFalse(chks["Alpha"].checked)
            self.assertTrue(chks["Beta"].checked)

            comp.apply(Action("chk", snap0.rev, target=chks["Alpha"].id, arg="on"))
            self.assertEqual(obj_a.calls, [0])
            self.assertIn("checked", obj_a.states)

    def test_adw_combo_row_direct_loomos_activate_select(self):
        state = {"open": False, "cur": "サスペンド"}

        def _open_cb(_i, _o):
            state["open"] = True
            return True

        def _pick_cb(label):
            def _fn(_i, _o):
                state["cur"] = label
                state["open"] = False
                return True
            return _fn

        combo_obj = _FakeObj(actions=["loomos.activate"], on_action=_open_cb)
        opt_objs = {
            lbl: _FakeObj(actions=["listitem.scroll-to", "loomos.activate"], on_action=_pick_cb(lbl))
            for lbl in ("サスペンド", "電源オフ", "何もしない")
        }

        def _provider():
            children = [
                {"role": "list", "name": "", "states": ["showing", "visible", "sensitive"],
                 "children": [
                     {"role": "list item", "name": "", "states": ["showing", "visible", "sensitive"],
                      "actions": ["listitem.scroll-to"], "n_actions": 1,
                      "children": [{"role": "label", "name": state["cur"],
                                    "states": ["showing", "visible", "sensitive"]}]},
                 ]},
            ]
            if state["open"]:
                children.append({
                    "role": "list", "name": "", "states": ["showing", "visible", "sensitive"],
                    "children": [
                        {"role": "list item", "name": "",
                         "obj": opt_objs[lbl],
                         "actions": ["listitem.scroll-to", "loomos.activate"],
                         "n_actions": 2,
                         "states": ["showing", "visible", "sensitive", "focusable"]
                                   + (["selected", "focused"] if lbl == state["cur"] else []),
                         "children": [{"role": "label", "name": lbl,
                                       "states": ["showing", "visible", "sensitive"]}]}
                        for lbl in ("サスペンド", "電源オフ", "何もしない")
                    ],
                })
            return [{
                "role": "application", "name": "gnome-control-center", "children": [{
                    "role": "frame", "name": "設定",
                    "states": ["showing", "visible", "active", "sensitive"],
                    "children": [{
                        "role": "combo box", "name": "電源ボタンの挙動(W)",
                        "obj": combo_obj, "n_actions": 1, "actions": ["loomos.activate"],
                        "states": ["showing", "visible", "sensitive", "focusable"],
                        "children": children,
                    }],
                }],
            }]

        keys_sent = []
        comp = LiveCompositor(
            _provider,
            key_sender=lambda k, **_kw: keys_sent.append(k),
            sleeper=lambda _s: None,
        )
        snap0 = comp.snapshot()
        sel_node = next(n for w in snap0.windows for n in w.walk() if n.kind == "sel")
        self.assertEqual(sel_node.value, "サスペンド")

        comp.apply(Action("sel", snap0.rev, target=sel_node.id, arg="何もしない"))
        self.assertEqual(state["cur"], "何もしない")
        self.assertFalse(state["open"])
        # Zero keyboard events needed when loomos.activate is available!
        self.assertEqual(keys_sent, [])
        self.assertEqual(combo_obj.calls, [0])
        self.assertEqual(opt_objs["何もしない"].calls, [1])

    def test_serialize_never_collapses_when_no_window_is_focused(self):
        from aios.model import Node, Snapshot
        from aios.serialize import to_lines

        # Sole unfocused window (Wayland focus-stealing prevention): must NOT collapse!
        s_unfocused = Snapshot(
            rev=0,
            windows=(Node("w1", "win", "設定", focused=False, children=(
                Node("b1", "btn", "アクセシビリティ"),
            )),),
        )
        rendered = to_lines(s_unfocused, collapse_unfocused=True)
        self.assertNotIn("(collapsed)", rendered)
        self.assertIn("アクセシビリティ", rendered)

        # Two windows with one focused: unfocused background window STILL collapses.
        s_two = Snapshot(
            rev=0,
            windows=(
                Node("w1", "win", "設定", focused=True, children=(
                    Node("b1", "btn", "アクセシビリティ"),
                )),
                Node("w2", "win", "背景窓", focused=False, children=(
                    Node("b2", "btn", "隠れるボタン"),
                )),
            ),
        )
        rendered2 = to_lines(s_two, collapse_unfocused=True)
        self.assertIn("アクセシビリティ", rendered2)
        self.assertIn('win w2 "背景窓" (collapsed)', rendered2)
        self.assertNotIn("隠れるボタン", rendered2)

    def test_adw_entry_row_collapses_wrapper_btn_to_txt(self):
        raw = [{
            "role": "application", "name": "python3", "children": [{
                "role": "frame", "name": "LoomLedger",
                "states": ["showing", "visible", "active", "sensitive"],
                "children": [{
                    "role": "list box", "name": "",
                    "states": ["showing", "visible", "sensitive"],
                    "children": [{
                        "role": "list item", "name": "Description Description",
                        "states": ["showing", "visible", "sensitive", "focusable"],
                        "n_actions": 0,
                        "children": [{
                            "role": "text", "name": "Description", "value": "",
                            "states": ["showing", "visible", "sensitive", "focusable", "editable"],
                        }],
                    }],
                }],
            }],
        }]
        snap, _ = convert(raw)
        nodes = [n for w in snap.windows for n in w.walk()]
        btns = [n for n in nodes if n.kind == "btn"]
        txts = [n for n in nodes if n.kind == "txt"]
        self.assertEqual(btns, [], f"wrapper btn should collapse away, got {btns}")
        self.assertEqual(len(txts), 1)
        self.assertEqual(txts[0].label, "Description")

    def test_move_to_trash_classified_destructive_across_atspi_explore_web(self):
        from aios.atspi import _is_destructive_label
        from aios.explore import is_blocked_label
        from aios.web import page_snapshot

        for dangerous in ("Move to Trash", "Send to Trash", "Move to Rubbish Bin",
                          "Empty Trash", "ゴミ箱へ移動", "ゴミ箱を空にする"):
            self.assertTrue(_is_destructive_label(dangerous), f"atspi missed {dangerous!r}")
            self.assertTrue(is_blocked_label(dangerous), f"explore missed {dangerous!r}")

        # Settings panel navigation row exemption remains intact
        self.assertFalse(_is_destructive_label("File History & Trash"))
        self.assertFalse(_is_destructive_label("ファイルの履歴とゴミ箱"))
        self.assertFalse(is_blocked_label("File History & Trash"))

        # Web HTML layer also marks Move to Trash buttons destructive
        wsnap = page_snapshot('<html><body><button>Move to Trash</button><button>Open</button></body></html>').snapshot
        by_lbl = {n.label: n for w in wsnap.windows for n in w.walk()}
        self.assertTrue(by_lbl["Move to Trash"].destructive)
        self.assertFalse(by_lbl["Open"].destructive)


if __name__ == "__main__":
    unittest.main()
