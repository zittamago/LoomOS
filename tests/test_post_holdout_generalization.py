"""Post-holdout generalisation (Tier3 0/12 -> fixes, Tier3b re-measure).

Shapes, not Tier3 tasks: form select/search/checkbox/textarea,
UNO append/row/cell, setup-pack native settings registry,
editor delete-line, files copy, calc display-confirmed done.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))

from aios.actions import (ActionError, canonical_native_spec,  # noqa: E402
                          native_argv, parse_native_text_spec)
from aios.model import Node, Snapshot  # noqa: E402
from aios.native_text import uno_text  # noqa: E402
from aios.rules import match_rule  # noqa: E402
from aios.setup_pack import (DEFAULT_NATIVE_SETTINGS,  # noqa: E402
                             KnowledgePack, PackError, validate_pack)


def snap(*nodes, title="設定"):
    return Snapshot(rev=1, windows=[
        Node("w1", "win", title, children=list(nodes))])


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0] for a in hit.actions]


class FormShapes(unittest.TestCase):
    def test_select_search_checkbox_textarea(self):
        hit = match_rule(
            "Select Japan as the Country and press Submit.",
            snap(Node("s1", "sel", "Country",
                      options=["United States", "Japan"],
                      value="United States"),
                 Node("b1", "btn", "Submit"),
                 title="page - Firefox"))
        self.assertEqual(lines(hit), ['sel s1 "Japan"', "act b1"])
        hit = match_rule(
            "Type 'holdout' in the Query field and press Search.",
            snap(Node("t1", "txt", "Query", value=""),
                 Node("b1", "btn", "Search"), title="page - Firefox"))
        self.assertEqual(lines(hit),
                         ['set t1 "holdout"', "act b1"])
        hit = match_rule(
            "Check the Subscribe box and press Submit.",
            snap(Node("c1", "chk", "Subscribe", checked=False),
                 Node("b1", "btn", "Submit"), title="page - Vivaldi"))
        self.assertEqual(lines(hit), ["chk c1 on", "act b1"])
        hit = match_rule(
            "Uncheck the Subscribe box and press Submit.",
            snap(Node("c1", "chk", "Subscribe", checked=True),
                 Node("b1", "btn", "Submit"), title="page - Vivaldi"))
        self.assertEqual(lines(hit), ["chk c1 off", "act b1"])
        # Chromium textarea goes through CDP, not AT-SPI set.
        hit = match_rule(
            "Write 'a note' in the Note field and press Send.",
            snap(Node("t1", "txt", "Note", value=""),
                 Node("b1", "btn", "Send"), title="page - Vivaldi"))
        self.assertEqual(hit.rule, "cdp-insert")
        # After submit: wait once, never a win-focus loop.
        hit = match_rule(
            "Check the Subscribe box and press Submit.",
            snap(Node("c1", "chk", "Subscribe", checked=True),
                 Node("b1", "btn", "Submit"), title="page - Vivaldi"),
            history=["chk c1 on", "act b1"])
        self.assertEqual(lines(hit), ["wait 500"])
        self.assertIsNone(match_rule(
            "Check the Subscribe box and press Submit.",
            snap(Node("c1", "chk", "Subscribe", checked=True),
                 Node("b1", "btn", "Submit"), title="page - Vivaldi"),
            history=["chk c1 on", "act b1", "wait 500"]))


class UnoShapes(unittest.TestCase):
    def test_append_row_cell_rules_and_specs(self):
        hit = match_rule(
            "Add a new paragraph 'appendix' at the end and save.",
            snap(Node("t1", "txt", "", value="main"),
                 title="memo.txt - LibreOffice Writer"))
        self.assertTrue(lines(hit)[0].startswith(
            "native uno-writer-append:memo.txt:"))
        hit = match_rule(
            "Change the stock count for apples from 3 to 17 "
            "and save.",
            snap(Node("b1", "btn", "apples"),
                 title="stock.csv - LibreOffice Calc"))
        self.assertTrue(lines(hit)[0].startswith(
            "native uno-calc-row:stock.csv:"))
        hit = match_rule(
            "Set cell B2 to 42 and save.",
            snap(Node("b1", "btn", "x"),
                 title="data.csv - LibreOffice Calc"))
        self.assertEqual(
            parse_native_text_spec(lines(hit)[0].split()[1]),
            ("uno-calc-cell", "data.csv", "B2", "42"))
        for spec in ("uno-writer-append:memo.txt:YXBwZW5kaXg",
                     "uno-calc-row:stock.csv:YXBwbGVz:Mw=MTc",
                     "uno-calc-cell:data.csv:B2=NDI"):
            self.assertEqual(canonical_native_spec(spec), spec)
        with self.assertRaises(ActionError):
            canonical_native_spec("uno-calc-cell:data.csv:ZZ9=NDI=x")
        with self.assertRaises(ActionError):
            canonical_native_spec("uno-writer-append:../x.txt:QQ")

    def test_uno_executor_append_idempotent_row_cell(self):
        # pyuno's PropertyValue is absent off-dynabook; stub it.
        import types
        for name in ("com", "com.sun", "com.sun.star",
                     "com.sun.star.beans"):
            sys.modules.setdefault(name, types.ModuleType(name))
        sys.modules["com.sun.star.beans"].PropertyValue = (
            lambda n, h, v, s: (n, v))
        class Cell:
            def __init__(self, s=""):
                self.String, self.Value = s, 0.0
                try:
                    self.Value = float(s)
                except ValueError:
                    pass

        class Sheet:
            def __init__(self):
                self.cells = {(0, 0): Cell("item"),
                              (1, 0): Cell("stock"),
                              (0, 1): Cell("apples"),
                              (1, 1): Cell("3"),
                              (0, 2): Cell("pears"),
                              (1, 2): Cell("5")}

            def getCellByPosition(self, c, r):
                return self.cells.setdefault((c, r), Cell())

        class Doc:
            def __init__(self, url, service):
                self.URL, self._s = url, service
                self.Text = type("T", (), {"String": "main"})()
                self.Sheets = type("S", (), {
                    "getByIndex": lambda _s, i: sheet})()

            def supportsService(self, s):
                return s == self._s

            def storeAsURL(self, url, props):
                pass

            def store(self):
                pass

        sheet = Sheet()
        writer = Doc("file:///x/memo.txt",
                     "com.sun.star.text.TextDocument")
        calc = Doc("file:///x/stock.csv",
                   "com.sun.star.sheet.SpreadsheetDocument")

        class Desktop:
            Components = [writer, calc]

        uno_text(("uno-writer-append", "memo.txt",
                  "appendix", None), desktop=Desktop())
        self.assertEqual(writer.Text.String, "main\nappendix")
        uno_text(("uno-writer-append", "memo.txt",
                  "appendix", None), desktop=Desktop())
        self.assertEqual(writer.Text.String, "main\nappendix")
        uno_text(("uno-calc-row", "stock.csv", "apples",
                  ("3", "17")), desktop=Desktop())
        self.assertEqual(sheet.cells[(1, 1)].Value, 17.0)
        uno_text(("uno-calc-cell", "stock.csv", "B3", "9"),
                 desktop=Desktop())
        self.assertEqual(sheet.cells[(1, 2)].Value, 9.0)


class NativeSettingsRegistry(unittest.TestCase):
    def test_registry_validates_and_pack_cannot_widen(self):
        pack = validate_pack(KnowledgePack(
            pack="gnome",
            native_settings=DEFAULT_NATIVE_SETTINGS).to_dict())
        self.assertGreaterEqual(len(pack.native_settings), 15)
        bad = KnowledgePack(pack="x", native_settings=(
            DEFAULT_NATIVE_SETTINGS[0],)).to_dict()
        bad["native_settings"][0]["key"] = "gtk-theme"
        with self.assertRaises(PackError):
            validate_pack(bad)

    def test_generic_toggle_gui_first_native_absent(self):
        # Real switch visible: GUI chk, no native.
        hit = match_rule(
            "Show the battery percentage in the top bar.",
            snap(Node("c1", "chk", "バッテリー残量を表示",
                      checked=False)))
        self.assertEqual(lines(hit), ["chk c1 on"])
        # Target absent/pruned in Settings: native driver.
        hit = match_rule(
            "Show the battery percentage in the top bar.",
            snap(Node("b1", "btn", "電源")))
        self.assertEqual(lines(hit), [
            "native gsettings:org.gnome.desktop.interface:"
            "show-battery-percentage=true"])
        hit = match_rule(
            "Turn off notification banners.",
            snap(Node("b1", "btn", "通知")))
        self.assertEqual(lines(hit), [
            "native gsettings:org.gnome.desktop.notifications:"
            "show-banners=false"])
        # No Settings context: decline (no native from nowhere).
        self.assertIsNone(match_rule(
            "Show the battery percentage in the top bar.",
            snap(Node("b1", "btn", "電源"), title="Files")))

    def test_probe_keeps_only_present_keys(self):
        import setup_probe
        kept = setup_probe.native_settings_present([
            "org.gnome.desktop.interface show-battery-percentage "
            "false",
            "org.gnome.desktop.interface clock-show-weekday false",
        ])
        self.assertEqual({s.key for s in kept},
                         {"show-battery-percentage",
                          "clock-show-weekday"})


class EditorFilesCalc(unittest.TestCase):
    def test_delete_line_and_copy(self):
        hit = match_rule(
            "Delete the line containing DELETE-ME and save.",
            snap(Node("t1", "txt", "clean.txt",
                      value="keep one\nDELETE-ME\nkeep two\n"),
                 title="clean.txt"))
        self.assertEqual(hit.rule, "editor-delete-line")
        self.assertIn("keep one\\nkeep two", lines(hit)[0])
        s = snap(Node("b1", "btn", "memo.txt. ファイル"),
                 title="folder")
        hit = match_rule(
            "Make a copy of memo.txt named memo-copy.txt.", s)
        self.assertEqual(lines(hit), ["act b1"])
        hit = match_rule(
            "Make a copy of memo.txt named memo-copy.txt.", s,
            history=["act b1"])
        self.assertEqual(lines(hit), ["key ctrl+c"])
        hit = match_rule(
            "Make a copy of memo.txt named memo-copy.txt.", s,
            history=["act b1", "key ctrl+c"])
        self.assertEqual(lines(hit),
                         ["native file-copy:memo.txt=memo-copy.txt"])
        self.assertEqual(
            native_argv("file-copy:memo.txt=memo-copy.txt",
                        root="/x"),
            ["cp", "--no-clobber", "--", "/x/memo.txt",
             "/x/memo-copy.txt"])

    def test_calc_done_needs_display(self):
        buttons = tuple(Node(f"b{i}", "btn", label)
                        for i, label in enumerate(
                            list("0123456789") + ["×", "=", "C"]))
        hist = [f"act b{list('0123456789').index(c)}"
                if c.isdigit() else
                ("act b10" if c == "×" else "act b11")
                for c in "36×7="]
        stale = snap(Node("t1", "txt", "", value="7",
                          readonly=True), *buttons, title="電卓")
        hit = match_rule("Calculate 36 times 7.", stale,
                         history=hist)
        self.assertEqual(lines(hit), ["wait 500"])
        shown = snap(Node("t1", "txt", "", value="252",
                          readonly=True), *buttons, title="電卓")
        hit = match_rule("Calculate 36 times 7.", shown,
                         history=hist)
        self.assertEqual(hit.actions[-1].verb, "done")


if __name__ == "__main__":
    unittest.main()
