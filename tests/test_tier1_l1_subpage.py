"""Tier1 L1 subpage/menu navigation (dynabook src9/src10, 5/14).

The four L1 failures -- light-theme, screen-blank, text-scaling,
files-create-folder -- have their target on a subpage or behind a
menu.  Round-6 rules covered the first-cut shapes; these tests
pin the real-app shapes that still missed: ja Appearance offers
デフォルト/ダーク (no ライト), screen blank as a popover button
with duration options, 大きなテキスト as a row button, and a
Files menu closed again before the item was pressed.  Every
extension stays conservative: sibling/context proof required,
history-guarded, mnemonic suffixes tolerated via core_label.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot
from aios.rules import match_rule


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0] for a in hit.actions] \
        if hit else None


def settings(extra=(), title="設定",
             sidebar=("外観", "電源", "ディスプレイ",
                      "アクセシビリティ", "システム")):
    kids = [Node(f"b-{i}", "btn", label)
            for i, label in enumerate(sidebar)]
    kids += list(extra)
    return Snapshot(0, (Node("w1", "win", title, focused=True,
                             children=tuple(kids)),))


class LightThemeTests(unittest.TestCase):
    TASK = "Set the appearance to light style."

    def test_default_is_light_with_dark_sibling(self):
        snap = settings(extra=[
            Node("b-def", "btn", "デフォルト(D)"),
            Node("b-dark", "btn", "ダーク(R)")], title="外観")
        hit = match_rule(self.TASK, snap)
        self.assertEqual(hit.rule, "settings-target")
        self.assertEqual(lines(hit), ["act b-def"])
        hit = match_rule(self.TASK, snap, history=["act b-def"])
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_default_already_checked_done(self):
        snap = settings(extra=[
            Node("b-def", "btn", "デフォルト", checked=True),
            Node("b-dark", "btn", "ダーク")])
        hit = match_rule(self.TASK, snap)
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_lone_default_is_not_light_evidence(self):
        # No ダーク sibling: デフォルト could be anything; the
        # rule must navigate to 外観 instead of pressing it.
        snap = settings(extra=[Node("b-def", "btn", "デフォルト")])
        hit = match_rule(self.TASK, snap)
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b-0"])   # 外観

    def test_light_button_still_preferred(self):
        snap = settings(extra=[
            Node("b-light", "btn", "ライト(L)"),
            Node("b-dark", "btn", "ダーク(R)")])
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["act b-light"])

    def test_style_sel_default_option(self):
        snap = settings(extra=[
            Node("s-style", "sel", "スタイル", value="ダーク",
                 options=("デフォルト", "ダーク"))])
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ['sel s-style "デフォルト"'])
        snap2 = settings(extra=[
            Node("s-style", "sel", "スタイル", value="デフォルト",
                 options=("デフォルト", "ダーク"))])
        hit = match_rule(self.TASK, snap2)
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_dark_task_unchanged(self):
        snap = settings(extra=[
            Node("b-def", "btn", "デフォルト"),
            Node("b-dark", "btn", "ダーク(R)")])
        self.assertEqual(
            lines(match_rule("Set the appearance to dark style.",
                             snap)), ["act b-dark"])


class ScreenBlankTests(unittest.TestCase):
    TASK = "Set screen blank to 10 minutes."

    def test_power_then_eco_subtab_mnemonic(self):
        snap = settings()
        hit = match_rule(self.TASK, snap)
        self.assertEqual(lines(hit), ["act b-1"])   # 電源
        snap2 = settings(extra=[Node("b-eco", "btn", "省電力(E)")],
                         title="電源")
        hit = match_rule(self.TASK, snap2, history=["act b-1"])
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b-eco"])
        # Nav exhausted, target still absent: native bypass
        # (src14), not a nav loop.
        hit = match_rule(
            self.TASK, snap2, history=["act b-1", "act b-eco"])
        self.assertEqual(hit.rule, "settings-native")

    def test_duplicate_eco_rows_press_first(self):
        snap = settings(extra=[Node("b-eco1", "btn", "省電力"),
                               Node("b-eco2", "btn", "省電力")])
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["act b-eco1"])

    def test_sel_space_and_kan_options(self):
        for opts, want in ((("5 分", "10 分", "しない"), "10 分"),
                           (("5分間", "10分間"), "10分間")):
            snap = settings(extra=[
                Node("s-blank", "sel", "画面が暗くなるまでの時間",
                     value=opts[0], options=opts)])
            self.assertEqual(lines(match_rule(self.TASK, snap)),
                             [f'sel s-blank "{want}"'])

    def test_popover_button_then_option(self):
        snap = settings(extra=[
            Node("b-blank", "btn", "画面が暗くなるまでの時間")],
            title="電源")
        hit = match_rule(self.TASK, snap)
        self.assertEqual(lines(hit), ["act b-blank"])
        snap2 = settings(extra=[
            Node("b-blank", "btn", "画面が暗くなるまでの時間"),
            Node("b-5", "btn", "5分"),
            Node("b-10", "btn", "10分")], title="電源")
        hit = match_rule(self.TASK, snap2, history=["act b-blank"])
        self.assertEqual(lines(hit), ["act b-10"])
        hit = match_rule(self.TASK, snap2,
                         history=["act b-blank", "act b-10"])
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_bare_duration_button_declines(self):
        # 10分 with no screen-blank context in the window.
        snap = Snapshot(0, (Node("w1", "win", "タイマー",
                                 focused=True, children=(
            Node("b-10", "btn", "10分"),)),))
        self.assertIsNone(match_rule(self.TASK, snap))


class TextScalingTests(unittest.TestCase):
    TASK = "Set text scaling factor to 1.25 (large text)."

    def test_accessibility_then_seeing_mnemonic(self):
        snap = settings()
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["act b-3"])   # アクセシビリティ
        snap2 = settings(extra=[Node("b-see", "btn", "見る(V)"),
                                Node("b-hear", "btn", "聞く")],
                         title="アクセシビリティ")
        hit = match_rule(self.TASK, snap2, history=["act b-3"])
        self.assertEqual(lines(hit), ["act b-see"])
        self.assertIsNone(match_rule(
            self.TASK, snap2, history=["act b-3", "act b-see"]))

    def test_large_text_chk_mnemonic_and_suffix(self):
        for label in ("大きなテキスト(T)",
                      "大きなテキスト テキストを大きくします"):
            snap = settings(extra=[
                Node("c-large", "chk", label, checked=False)])
            self.assertEqual(lines(match_rule(self.TASK, snap)),
                             ["chk c-large on"], label)

    def test_large_text_row_button(self):
        snap = settings(extra=[
            Node("b-large", "btn", "大きなテキスト")])
        hit = match_rule(self.TASK, snap)
        self.assertEqual(lines(hit), ["act b-large"])
        hit = match_rule(self.TASK, snap, history=["act b-large"])
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_panel_title_is_settings_context(self):
        # Deep link landed on the panel: title is the panel
        # name and the sidebar is pruned away.
        snap = Snapshot(0, (Node(
            "w1", "win", "アクセシビリティ", focused=True,
            children=(Node("b-see", "btn", "見る"),
                      Node("b-hear", "btn", "聞く"))),))
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["act b-see"])


class FilesCreateFolderTests(unittest.TestCase):
    TASK = "Create a new folder named 'reports' in this folder."

    def files(self, extra=()):
        return Snapshot(0, (Node("w1", "win", "aios-tier1",
                                 focused=True,
                                 children=tuple(extra)),))

    def test_menu_item_label_variants(self):
        for label in ("新しいフォルダー(N)", "新規フォルダー",
                      "フォルダーを作成(C)"):
            snap = self.files([
                Node("c-menu", "chk", "メインメニュー",
                     checked=True),
                Node("b-new", "btn", label)])
            self.assertEqual(lines(match_rule(self.TASK, snap)),
                             ["act b-new"], label)

    def test_menu_reopen_bounded(self):
        snap = self.files([
            Node("c-menu", "chk", "メインメニュー", checked=False),
            Node("b-draft", "btn", "draft.txt")])
        hit = match_rule(self.TASK, snap)
        self.assertEqual(lines(hit), ["chk c-menu on"])
        # Menu closed again without the item: one reopen.
        hit = match_rule(self.TASK, snap,
                         history=["chk c-menu on"])
        self.assertEqual(lines(hit), ["chk c-menu on"])
        # Third open would be a loop: decline.
        self.assertIsNone(match_rule(
            self.TASK, snap,
            history=["chk c-menu on", "chk c-menu on"]))

    def test_menu_open_target_absent_declines(self):
        snap = self.files([
            Node("c-menu", "chk", "メインメニュー", checked=True),
            Node("b-draft", "btn", "draft.txt")])
        self.assertIsNone(match_rule(self.TASK, snap))

    def test_focused_files_toggle_beats_stale_editor(self):
        snap = Snapshot(0, (
            Node("w1", "win", "hello.txt", focused=False,
                 children=(Node("c-ed", "chk", "メインメニュー",
                                checked=False),)),
            Node("w2", "win", "aios-tier1", focused=True,
                 children=(Node("c-files", "chk", "表示オプション",
                                checked=False),))))
        hit = match_rule(self.TASK, snap)
        self.assertEqual(lines(hit), ["chk c-files on"])

    def test_folder_row_suffix_done(self):
        snap = self.files([Node("b-rep", "btn",
                                "reports. フォルダー")])
        hit = match_rule(self.TASK, snap, history=["act b-create"])
        self.assertEqual(hit.actions[-1].verb, "done")
        # No create in history: presence alone is not done.
        hit = match_rule(self.TASK, snap)
        self.assertNotEqual(
            hit.actions[-1].verb if hit else None, "done")


if __name__ == "__main__":
    unittest.main()
