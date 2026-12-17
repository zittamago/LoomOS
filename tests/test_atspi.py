import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.atspi import convert
from aios.serialize import estimate_tokens, to_lines

SHOW = ["showing", "visible", "enabled", "sensitive"]


def node(role, name="", states=SHOW, value=None, children=(), options=(),
         **kw):
    d = {"role": role, "name": name, "states": list(states),
         "value": value, "options": list(options),
         "children": list(children)}
    d.update(kw)
    return d


SETTINGS = node("application", "gnome-control-center", children=[
    node("frame", "設定", SHOW + ["active"], children=[
        node("filler", children=[node("filler", children=[
            node("label", "表示名"),
            node("entry", "表示名", value="zitta"),
            node("password text", "パスワード", value="hunter2"),
            node("combo box", "テーマ", value="dark",
                 options=["light", "dark"]),
            node("check box", "Wi-Fi", SHOW + ["checked"]),
            node("push button", "保存"),
            node("push button", "削除", states=["showing", "visible"]),
            node("push button", "隠しボタン", states=["enabled"]),
            node("label", "あ" * 200),
        ])]),
    ]),
])


class AtspiConvertTest(unittest.TestCase):
    def setUp(self):
        self.snap, self.stats = convert([SETTINGS])
        self.by_label = {n.label: n for n in self.snap.walk() if n.label}

    def test_window_unwrapped_and_kinds_mapped(self):
        self.assertEqual(len(self.snap.windows), 1)
        self.assertEqual(self.snap.windows[0].label, "設定")
        self.assertTrue(self.snap.windows[0].focused)
        self.assertEqual(self.by_label["テーマ"].kind, "sel")
        self.assertEqual(self.by_label["テーマ"].options, ("light", "dark"))
        self.assertEqual(self.by_label["Wi-Fi"].kind, "chk")
        self.assertTrue(self.by_label["Wi-Fi"].checked)

    def test_password_masked_and_delete_destructive_disabled(self):
        pw = self.by_label["パスワード"]
        self.assertTrue(pw.secret)
        self.assertNotIn("hunter2", to_lines(self.snap))
        delete = self.by_label["削除"]
        self.assertTrue(delete.destructive)
        self.assertFalse(delete.enabled)  # no enabled/sensitive state

    def test_invisible_and_prose_pruned_wrappers_collapsed(self):
        self.assertNotIn("隠しボタン", self.by_label)
        self.assertEqual(self.stats.pruned_invisible, 1)
        self.assertEqual(self.stats.pruned_prose, 1)
        self.assertGreaterEqual(self.stats.collapsed_wrappers, 1)

    def test_path_ids_unique_and_stable(self):
        ids = [n.id for n in self.snap.walk()]
        self.assertEqual(len(ids), len(set(ids)))
        again, _ = convert([SETTINGS])
        self.assertEqual(ids, [n.id for n in again.walk()])

    def test_node_cap_is_explicit(self):
        _, stats = convert([SETTINGS], max_nodes=3)
        self.assertTrue(stats.truncated)


def _row(*kids):
    """Settings row: two unnamed wrappers around label + control."""
    return node("filler", children=[node("panel", children=list(kids))])


# Synthetic Settings screen carrying every waste shape seen in the
# dynabook dump (2026-12-16): deep unnamed grp nesting, sel whose
# label echoes its value with nested lbl/btn/menu-item children,
# duplicate sibling labels, scr 0/0 nodes, long prose button labels,
# a disabled grp.  Before the pruning rules this converted to
# 41 nodes / ~259 estimated tokens; the budget test below pins the
# improvement without pinning the exact tree.
SETTINGS_LIKE = node("application", "settings-app", children=[
    node("frame", "設定", SHOW + ["active"], children=[
        node("filler", children=[node("filler", children=[
            node("panel", children=[
                node("grouping", "外観", children=[
                    _row(node("label", "テーマ"),
                         node("combo box", "ダーク", value="ダーク",
                              options=["ライト", "ダーク"],
                              children=[node("label", "ダーク"),
                                        node("push button", ""),
                                        node("menu item", "ライト"),
                                        node("menu item", "ダーク")])),
                    _row(node("label", "言語"),
                         node("combo box", "言語", value="日本語",
                              options=["日本語", "English"],
                              children=[node("label", "日本語"),
                                        node("push button", "日本語")])),
                    _row(node("label", "表示名"),
                         node("entry", "表示名", value="zitta")),
                    _row(node("label", "パスワード"),
                         node("password text", "パスワード",
                              value="hunter2")),
                ]),
                node("grouping", "ネットワーク", children=[
                    _row(node("label", "Wi-Fi"),
                         node("check box", "Wi-Fi", SHOW + ["checked"])),
                    _row(node("label", "Bluetooth"),
                         node("check box", "")),
                    node("label", "接続済み"),
                    node("label", "接続済み"),
                    node("label",
                         "このネットワークに接続すると、近くのデバイスと"
                         "ファイルを共有したり、プリンターやその他の"
                         "周辺機器を自動的に検出したりできます。"),
                ]),
                node("scroll bar", "", value=0),
                node("scroll bar", "リスト", value=0),
                node("slider", "音量", value=50),
                node("scroll bar", "デバイス一覧",
                     scroll=20, scroll_max=100),
                node("push button",
                     "ソフトウェアアップデートの確認とインストールに"
                     "関する詳細設定を開いて、自動更新のスケジュールを"
                     "変更します"),
                node("push button",
                     "このデバイスに保存されているすべての写真と動画と"
                     "ドキュメントとダウンロードしたファイルを完全に"
                     "削除する"),
                node("filler", children=[node("filler", children=[
                    node("label", "操作"),
                    node("filler", children=[
                        node("push button", "保存"),
                        node("push button", "キャンセル"),
                    ]),
                ])]),
                node("panel", "", states=["showing", "visible"], children=[
                    node("push button", "無効な操作"),
                ]),
            ]),
        ])]),
    ]),
])


class AtspiPruningRulesTest(unittest.TestCase):
    def setUp(self):
        self.snap, self.stats = convert([SETTINGS_LIKE])
        self.lines = to_lines(self.snap)
        self.by_label = {n.label: n for n in self.snap.walk() if n.label}

    def test_node_and_token_budget(self):
        self.assertLessEqual(self.stats.kept_nodes, 20)
        self.assertLessEqual(estimate_tokens(self.lines), 160)

    def test_unnamed_grp_chains_spliced_labelled_kept(self):
        grps = [n for n in self.snap.walk() if n.kind == "grp"]
        # Only the two named sections and the disabled grp survive;
        # every unnamed enabled wrapper was spliced into its parent.
        self.assertEqual(sorted(g.label for g in grps),
                         ["", "ネットワーク", "外観"])
        self.assertIn("保存", self.by_label)
        self.assertIn("キャンセル", self.by_label)

    def test_sel_label_value_echo_and_inner_presentation_folded(self):
        theme = self.by_label["テーマ"]  # recovered from sibling lbl
        self.assertEqual(theme.kind, "sel")
        self.assertEqual(theme.value, "ダーク")
        self.assertEqual(theme.options, ("ライト", "ダーク"))
        self.assertEqual(theme.children, ())
        # ライト survives only as an option, not as a nested btn.
        self.assertEqual(self.lines.count("ライト"), 1)
        lang = self.by_label["言語"]
        self.assertEqual(lang.children, ())
        self.assertEqual(lang.value, "日本語")

    def test_sibling_label_dedupe_and_adoption(self):
        self.assertEqual(self.lines.count('"Wi-Fi"'), 1)
        self.assertEqual(self.lines.count('"表示名"'), 1)
        self.assertEqual(self.lines.count('"接続済み"'), 1)
        bluetooth = self.by_label["Bluetooth"]  # adopted by empty chk
        self.assertEqual(bluetooth.kind, "chk")
        self.assertFalse(bluetooth.checked)

    def test_dead_scr_pruned_live_scr_keeps_range(self):
        scrs = [n for n in self.snap.walk() if n.kind == "scr"]
        self.assertEqual(len(scrs), 1)
        self.assertEqual((scrs[0].label, scrs[0].scroll,
                          scrs[0].scroll_max), ("デバイス一覧", 20, 100))
        self.assertEqual(self.stats.pruned_dead_scr, 3)
        self.assertNotIn("0/0", self.lines)

    def test_long_labels_capped_destructive_tail_still_flagged(self):
        for n in self.snap.walk():
            self.assertLessEqual(len(n.label), 40, n)
        destructive = [n for n in self.snap.walk() if n.destructive]
        self.assertEqual(len(destructive), 1)
        self.assertTrue(destructive[0].label.endswith("…"))
        self.assertGreaterEqual(self.stats.truncated_labels, 2)
        self.assertNotIn("hunter2", self.lines)

    def test_disabled_grp_not_collapsed_away(self):
        btn = self.by_label["無効な操作"]
        self.assertTrue(btn.enabled)  # its own state says enabled...
        # ...but the disabled ancestor must still disable it.
        self.assertFalse(self.snap.effective_enabled(btn.id))
        self.assertIn("disabled", self.lines)


class AtspiPruningEdgeTest(unittest.TestCase):
    def convert_one(self, *kids):
        raw = [node("frame", "w", SHOW + ["active"], children=list(kids))]
        return convert(raw)

    def test_sel_keeps_destructive_and_disabled_inner_buttons(self):
        snap, _ = self.convert_one(
            node("combo box", "対象", value="a", options=["a", "b"],
                 children=[
                     node("panel", children=[node("label", "a"),
                                             node("push button", "")]),
                     node("push button", "削除"),
                     node("push button", "固定",
                          states=["showing", "visible"]),
                 ]))
        sel = [n for n in snap.walk() if n.kind == "sel"][0]
        kept = {c.label: c for c in sel.children}
        self.assertEqual(sorted(kept), ["削除", "固定"])
        self.assertTrue(kept["削除"].destructive)
        self.assertFalse(kept["固定"].enabled)

    def test_sel_options_deduped_and_single_option_dropped(self):
        snap, _ = self.convert_one(
            node("combo box", "一択", value="のみ",
                 options=["のみ", "のみ", ""]))
        sel = [n for n in snap.walk() if n.kind == "sel"][0]
        self.assertEqual(sel.value, "のみ")
        self.assertEqual(sel.options, ())

    def test_scr_range_from_value_min_max(self):
        snap, stats = self.convert_one(
            node("slider", "音量", value=50, min_value=0, max_value=100),
            node("scroll bar", "空", value=0, min_value=0, max_value=0))
        scrs = [n for n in snap.walk() if n.kind == "scr"]
        self.assertEqual([(s.label, s.scroll, s.scroll_max) for s in scrs],
                         [("音量", 50, 100)])
        self.assertEqual(stats.pruned_dead_scr, 1)

    def test_grp_repeating_parent_label_spliced(self):
        snap, _ = self.convert_one(
            node("grouping", "w", children=[node("push button", "保存")]),
            node("grouping", "節", children=[node("push button", "適用")]))
        grps = [n.label for n in snap.walk() if n.kind == "grp"]
        self.assertEqual(grps, ["節"])

    def test_adopted_label_recomputes_destructive(self):
        # Row label + unlabelled chevron btn: adopting 削除 must not
        # smuggle a destructive action past the confirmation gate.
        snap, _ = self.convert_one(
            node("label", "削除"), node("push button", ""))
        btn = [n for n in snap.walk() if n.kind == "btn"][0]
        self.assertEqual(btn.label, "削除")
        self.assertTrue(btn.destructive)

    def test_child_label_adopted_by_unnamed_button_is_destructive(self):
        snap, _ = self.convert_one(
            node("push button", "", children=[node("label", "削除")]))
        btn = [n for n in snap.walk() if n.kind == "btn"][0]
        self.assertEqual(btn.label, "削除")
        self.assertTrue(btn.destructive)


class EditorTextAreaTest(unittest.TestCase):
    """Fresh Text Editor buffer: role "text", empty, unnamed.

    Regression: atspi_dump did not collect EDITABLE/MULTI_LINE
    states, so pruning saw static prose and dropped the node.
    """

    def editor(self, text_states, value=""):
        return [node("application", "gnome-text-editor", children=[
            node("frame", "hello.txt", SHOW + ["active"], children=[
                node("scroll pane", children=[
                    node("text", "", text_states, value=value)]),
                node("push button", "保存"),
            ])])]

    def txts(self, snap):
        return [n for n in snap.walk() if n.kind == "txt"]

    def test_editable_empty_text_area_kept(self):
        snap, _ = convert(self.editor(SHOW + ["editable", "multi line"]))
        self.assertEqual(len(self.txts(snap)), 1)
        self.assertFalse(self.txts(snap)[0].readonly)

    def test_multi_line_alone_keeps_text_area(self):
        snap, _ = convert(self.editor(SHOW + ["multi line"]))
        self.assertEqual(len(self.txts(snap)), 1)

    def test_static_empty_text_still_pruned(self):
        snap, _ = convert(self.editor(SHOW))
        self.assertEqual(self.txts(snap), [])

    def test_readonly_text_area_kept_but_readonly(self):
        snap, _ = convert(self.editor(SHOW + ["read only"],
                                      value="log line"))
        self.assertEqual(len(self.txts(snap)), 1)
        self.assertTrue(self.txts(snap)[0].readonly)

    def test_empty_unnamed_entry_kept_for_label_adoption(self):
        raw = [node("frame", "w", SHOW + ["active"], children=[
            node("label", "表示名"), node("entry", "", value="")])]
        snap, _ = convert(raw)
        txt = self.txts(snap)
        self.assertEqual(len(txt), 1)
        self.assertEqual(txt[0].label, "表示名")


class FilesItemsTest(unittest.TestCase):
    """Nautilus rows: file names live in table cells / list items.

    Regression (round 2): table cell fell through to grp and
    dead-grp pruning deleted every file name.
    """

    def files(self, rows, **kw):
        raw = [node("application", "nautilus", children=[
            node("frame", "aios-tier1", SHOW + ["active"], children=[
                node("table", children=rows),
                node("push button", "新しいフォルダー"),
            ])])]
        return convert(raw, **kw)

    def test_table_cells_with_labels_kept_as_btn(self):
        snap, stats = self.files([
            node("table column header", "名前"),
            node("table cell", "draft.txt"),
            node("table cell", "", children=[node("label", "junk.txt")]),
            node("table cell", ""),
            node("list item", "reports"),
            node("list item", ""),
        ])
        by_label = {n.label: n for n in snap.walk() if n.label}
        for name in ("draft.txt", "junk.txt", "reports"):
            self.assertIn(name, by_label)
            self.assertEqual(by_label[name].kind, "btn")
        self.assertIn("draft.txt", to_lines(snap))
        self.assertEqual(stats.pruned_unlabelled_items, 2)
        self.assertEqual(stats.pruned_capped_items, 0)

    def test_items_capped_and_counted(self):
        rows = [node("table cell", f"file{i:03d}.txt")
                for i in range(10)]
        snap, stats = self.files(rows, max_items=4)
        kept = [n for n in snap.walk()
                if n.label.startswith("file")]
        self.assertEqual(len(kept), 4)
        self.assertEqual(stats.pruned_capped_items, 6)
        self.assertTrue(stats.truncated)

    def test_combo_option_list_items_exempt_from_cap(self):
        raw = [node("frame", "w", SHOW + ["active"], children=[
            node("combo box", "テーマ", value="ダーク",
                 options=["ライト", "ダーク"],
                 children=[node("list item", "ライト"),
                           node("list item", "ダーク")]),
            node("table cell", "draft.txt"),
        ])]
        snap, stats = convert(raw, max_items=1)
        self.assertIn("draft.txt",
                      [n.label for n in snap.walk()])
        self.assertEqual(stats.pruned_capped_items, 0)


class EditorTxtValueTest(unittest.TestCase):
    def test_buffer_content_shown_in_lines(self):
        raw = [node("application", "gnome-text-editor", children=[
            node("frame", "notes.txt", SHOW + ["active"], children=[
                node("text", "", SHOW + ["editable", "multi line"],
                     value="first line\n"),
                node("push button", "保存"),
            ])])]
        snap, _ = convert(raw)
        txt = [n for n in snap.walk() if n.kind == "txt"][0]
        self.assertEqual(txt.value, "first line\n")
        # Quoted in line format: newline escaped, one physical line.
        lines = to_lines(snap)
        self.assertIn('="first line\\n"', lines)

    def test_long_buffer_capped_with_ellipsis(self):
        raw = [node("frame", "w", SHOW + ["active"], children=[
            node("text", "", SHOW + ["editable", "multi line"],
                 value="x" * 1000)])]
        snap, _ = convert(raw)
        txt = [n for n in snap.walk() if n.kind == "txt"][0]
        self.assertLessEqual(len(txt.value), 240)
        self.assertTrue(txt.value.endswith("…"))


class DumpReadTextValueTest(unittest.TestCase):
    """atspi_dump.read_text_value with fake accessibles."""

    def setUp(self):
        sys.path.insert(0, os.path.join(
            os.path.dirname(__file__), "..", "eval"))
        import atspi_dump
        self.read = atspi_dump.read_text_value

    def test_count_zero_still_reads_text(self):
        class Fake:
            def get_character_count(self):
                return 0

            def get_text(self, start, end):
                return "first line\n"
        self.assertEqual(self.read(Fake(), "text"), "first line\n")

    def test_password_never_read(self):
        class Fake:
            def get_character_count(self):
                raise AssertionError("must not be called")

            def get_text(self, start, end):
                raise AssertionError("must not be called")
        self.assertIsNone(self.read(Fake(), "password text"))

    def test_text_iface_fallback(self):
        class Iface:
            def get_text(self, start, end):
                return "via iface"

        class Fake:
            def get_character_count(self):
                return 9

            def get_text(self, start, end):
                raise RuntimeError("no direct text")

            def get_text_iface(self):
                return Iface()
        self.assertEqual(self.read(Fake(), "entry"), "via iface")


class WindowMatcherTest(unittest.TestCase):
    """Launched app without focus must not be pruned by focus_only."""

    def desktop(self):
        return [
            node("application", "org.gnome.Terminal", children=[
                node("frame", "btop", SHOW + ["active"], children=[
                    node("push button", "終了")])]),
            node("application", "gnome-control-center", children=[
                node("frame", "設定", SHOW, children=[
                    node("push button", "ダーク")])]),
        ]

    def test_matcher_beats_focus(self):
        snap, stats = convert(self.desktop(),
                              app=("gnome-control-center",),
                              window_title=("設定",))
        self.assertEqual([w.label for w in snap.windows], ["設定"])
        self.assertEqual(stats.window_selected_by, "match")
        self.assertTrue(stats.window_matched)

    def test_matcher_relaxes_to_either_criterion(self):
        snap, stats = convert(self.desktop(), app=("設定",),
                              window_title=("存在しない",))
        self.assertEqual([w.label for w in snap.windows], ["設定"])
        self.assertTrue(stats.window_matched)

    def test_no_match_falls_back_to_focus_and_says_so(self):
        snap, stats = convert(self.desktop(), app=("no-such-app",))
        self.assertEqual([w.label for w in snap.windows], ["btop"])
        self.assertEqual(stats.window_selected_by, "focus")
        self.assertFalse(stats.window_matched)

    def test_no_matcher_keeps_focus_only(self):
        snap, stats = convert(self.desktop())
        self.assertEqual([w.label for w in snap.windows], ["btop"])
        self.assertEqual(stats.window_selected_by, "focus")


if __name__ == "__main__":
    unittest.main()
