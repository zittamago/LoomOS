import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import tier2_tasks as T2  # noqa: E402


class TestTier2(unittest.TestCase):
    def test_unique_names_and_toolkit_coverage(self):
        names = [t.name for t in T2.TASKS]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual({t.app for t in T2.TASKS},
                         {"writer", "calc", "firefox", "vivaldi"})

    def test_no_unexpanded_paths(self):
        for t in T2.TASKS:
            for arg in t.launch:
                self.assertNotIn("$HOME", arg, t.name)
                self.assertNotIn("~", arg, t.name)
            self.assertTrue(t.app_patterns, t.name)
            self.assertTrue(t.title_patterns, t.name)

    def test_checks_fail_on_empty_state(self):
        empty = {"gsettings": {}, "files": {}, "display": "",
                 "reset_done": True}
        for t in T2.TASKS:
            self.assertFalse(t.check(empty), t.name)

    def test_checks_pass_on_goal_state(self):
        goal = {"files": {
            "note.txt": "tier2 writer\n",
            "doc.txt": "beta beta\n",
            "data.csv": "item,value\nanswer,42\n",
            "download:result.txt": "name=zitta\n",
            "bookmark:firefox": "file:///x/page.html",
            "bookmark:vivaldi": '{"url":"file:///x/page.html"}',
        }, "reset_done": True}
        for t in T2.TASKS:
            self.assertTrue(t.check(goal), t.name)

    def test_collect_state_shape(self):
        import run_tier2
        state = run_tier2.collect_state()
        for key in ("note.txt", "download:result.txt",
                    "bookmark:firefox", "bookmark:vivaldi"):
            self.assertIn(key, state["files"])


if __name__ == "__main__":
    unittest.main()


class TestMenuPruning(unittest.TestCase):
    def test_closed_menu_items_pruned_open_kept(self):
        from aios.atspi import convert
        def item(name, states):
            return {"role": "menu item", "name": name,
                    "states": states, "children": []}
        raw = [{"role": "application", "name": "soffice",
                "states": [], "children": [
                    {"role": "frame", "name": "note.txt — Writer",
                     "states": ["showing", "visible", "active"],
                     "children": [
                         item("保存", ["visible", "enabled"]),
                         item("開く", ["showing", "visible",
                                      "enabled"]),
                     ]}]}]
        snap, stats = convert(raw, app=("soffice",),
                              window_title=("note.txt",))
        labels = [n.label for n in snap.walk()]
        self.assertNotIn("保存", labels)
        self.assertIn("開く", labels)


class TestTier2Rules(unittest.TestCase):
    def _snap(self, children, win_label="aios-tier2 form"):
        from aios.model import Node, Snapshot
        win = Node(id="w1", kind="win", label=win_label,
                   focused=True, children=tuple(children))
        return Snapshot(rev=1, windows=(win,))

    def test_form_submit_picks_named_field_not_address_bar(self):
        from aios.model import Node
        from aios.rules import match_rule
        # Firefox context: AT-SPI set works there; Vivaldi goes
        # through cdp-insert instead (TestNativeTextInsertion).
        snap = self._snap([
            Node(id="t1", kind="txt", label="URL", value="file:///x"),
            Node(id="t2", kind="txt", label="Name", value=""),
            Node(id="b1", kind="btn", label="Submit"),
        ], win_label="aios-tier2 form — Mozilla Firefox")
        hit = match_rule(
            "Fill the Name field with 'zitta' and press Submit.",
            snap)
        self.assertIsNotNone(hit)
        self.assertEqual([a.to_line().rsplit(" @", 1)[0]
                          for a in hit.actions],
                         ['set t2 "zitta"', "act b1"])

    def test_bookmark_exact_button_only(self):
        from aios.model import Node
        from aios.rules import match_rule
        snap = self._snap([
            Node(id="b1", kind="btn", label="ブックマーク"),
            Node(id="b2", kind="btn",
                 label="Bookmark this page (Ctrl+D)"),
        ])
        hit = match_rule("Bookmark this page.", snap)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].target, "b2")

    def test_document_text_is_editor_buffer(self):
        from aios.atspi import convert
        raw = [{"role": "application", "name": "soffice",
                "states": [], "children": [
                    {"role": "frame",
                     "name": "note.txt — LibreOffice Writer",
                     "states": ["showing", "visible", "active"],
                     "children": [
                         {"role": "document text", "name": "",
                          "states": ["showing", "visible",
                                     "editable", "focusable"],
                          "value": "", "children": []},
                         {"role": "button", "name": "Save",
                          "states": ["showing", "visible",
                                     "enabled"],
                          "children": []},
                     ]}]}]
        snap, _stats = convert(raw, app=("soffice",),
                               window_title=("note.txt",))
        txts = [n for n in snap.walk() if n.kind == "txt"]
        self.assertEqual(len(txts), 1)
        self.assertEqual(txts[0].role, "document text")


class TestTier2ProbeFixes(unittest.TestCase):
    def test_download_dirs_include_ja(self):
        self.assertTrue(any(d.endswith("ダウンロード")
                            for d in T2.DOWNLOAD_DIRS))

    def test_keep_format_rule(self):
        from aios.model import Node, Snapshot
        from aios.rules import match_rule
        win = Node(id="w1", kind="win", label="", focused=True,
                   children=(
                       Node(id="l1", kind="lbl",
                            label="Use the default ODF file format"),
                       Node(id="b1", kind="btn",
                            label="Use ODF Format"),
                       Node(id="b2", kind="btn",
                            label="Use Text Format")))
        hit = match_rule("Write 'x' and save the file.",
                         Snapshot(rev=1, windows=(win,)),
                         history=['set t1 "x"', "act b5"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "keep-format-dialog")
        self.assertEqual(hit.actions[0].target, "b2")

    def test_convert_empty_selection_fallback(self):
        from aios.atspi import convert
        raw = [{"role": "application", "name": "soffice",
                "states": [], "children": [
                    {"role": "dialog",
                     "name": "Text Import - [data.csv]",
                     "states": ["showing", "visible"],
                     "children": [
                         {"role": "button", "name": "OK",
                          "states": ["showing", "visible",
                                     "enabled"],
                          "children": []}]}]}]
        snap, stats = convert(raw, app=("nomatch",),
                              window_title=("nomatch",))
        self.assertTrue(snap.windows)
        self.assertIn("OK", [n.label for n in snap.walk()])

    def test_trajectory_empty_snapshot_marker(self):
        from aios.model import Snapshot
        from aios.trajectory import snapshot_record
        rec = snapshot_record(Snapshot(rev=4, windows=()))
        self.assertEqual(rec["lines"],
                         ["@rev 4", "(no windows in snapshot)"])


class TestMutterKeySender(unittest.TestCase):
    def test_rd_sender_chord_sequence(self):
        from aios.live import MutterRemoteDesktopKeySender

        events = []

        class FakeSession:
            def notify_keysym(self, keysym, press):
                events.append((keysym, press))

        sender = MutterRemoteDesktopKeySender(
            session_factory=FakeSession)
        sender("ctrl+d")
        self.assertEqual(events, [(0xFFE3, True), (ord("d"), True),
                                  (ord("d"), False),
                                  (0xFFE3, False)])

    def test_rd_sender_releases_modifier_on_error(self):
        from aios.actions import ActionError
        from aios.live import MutterRemoteDesktopKeySender

        events = []

        class FlakySession:
            def notify_keysym(self, keysym, press):
                events.append((keysym, press))
                if keysym == ord("d") and press:
                    raise RuntimeError("boom")

        sender = MutterRemoteDesktopKeySender(
            session_factory=FlakySession)
        with self.assertRaises(ActionError):
            sender("ctrl+d")
        self.assertEqual(events[-1], (0xFFE3, False))

    def test_chained_sender_falls_through(self):
        from aios.actions import ActionError
        from aios.live import ChainedKeySender

        calls = []

        def bad(key):
            raise ActionError("nope")

        chained = ChainedKeySender([bad, calls.append])
        chained("Enter")
        self.assertEqual(calls, ["Enter"])


class TestDownloadConfirmRule(unittest.TestCase):
    def test_vivaldi_download_dialog(self):
        from aios.model import Node, Snapshot
        from aios.rules import match_rule
        win = Node(id="w1", kind="win", label="", focused=True,
                   children=(
                       Node(id="d1", kind="grp",
                            label="「result.txt」をダウンロードしますか？",
                            children=(
                                Node(id="b1", kind="btn", label="保存"),
                                Node(id="b2", kind="btn",
                                     label="名前を付けて保存..."),
                                Node(id="b3", kind="btn",
                                     label="ダウンロード"))),))
        hit = match_rule(
            "Fill the Name field with 'zitta' and press Submit.",
            Snapshot(rev=1, windows=(win,)),
            history=["set t1 \"zitta\"", "act b9"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "download-confirm")
        self.assertEqual(hit.actions[0].target, "b1")


class TestNativeTextInsertion(unittest.TestCase):
    def _snap(self, children, label):
        from aios.model import Node, Snapshot
        win = Node(id="w1", kind="win", label=label,
                   focused=True, children=tuple(children))
        return Snapshot(rev=1, windows=(win,))

    def test_spec_roundtrip_and_rejects(self):
        from aios.actions import (ActionError, native_text_action,
                                  parse_native_text_spec)
        a = native_text_action(1, "uno-writer-set", "note.txt",
                               "tier2 writer")
        self.assertEqual(parse_native_text_spec(a.arg),
                         ("uno-writer-set", "note.txt",
                          "tier2 writer", None))
        for bad in ("uno-writer-set:../x.txt:AAAA",
                    "uno-writer-set:note.txt:not!b64",
                    "uno-calc-replace:data.csv:MQ",
                    "cdp-insert:TmFtZQ",
                    "uno-shell:note.txt:AAAA"):
            with self.assertRaises(ActionError, msg=bad):
                parse_native_text_spec(bad)

    def test_uno_writer_and_calc_rules(self):
        from aios.model import Node
        from aios.rules import match_rule
        hit = match_rule(
            "Write 'tier2 writer' in the document and save.",
            self._snap([Node(id="t1", kind="txt", label="",
                             value="")],
                       "note.txt — LibreOffice Writer"))
        self.assertEqual(hit.rule, "uno-writer-set")
        hit = match_rule(
            "Change the value 1 to 42 in the spreadsheet "
            "and save.",
            self._snap([Node(id="b1", kind="btn",
                             label="answer")],
                       "data.csv — LibreOffice Calc"))
        self.assertEqual(hit.rule, "uno-calc-replace")
        # GNOME editor window: no UNO, editor-write owns it
        hit = match_rule(
            "Write 'tier2 writer' in the document and save.",
            self._snap([Node(id="t1", kind="txt", label="",
                             value="")], "note.txt"))
        self.assertNotEqual(hit.rule, "uno-writer-set")

    def test_cdp_rule_vivaldi_not_firefox(self):
        from aios.model import Node
        from aios.rules import match_rule
        kids = [Node(id="t1", kind="txt", label="URL",
                     value="file:///x"),
                Node(id="t2", kind="txt", label="Name", value=""),
                Node(id="b1", kind="btn", label="Submit")]
        hit = match_rule(
            "Fill the Name field with 'zitta' and press Submit.",
            self._snap(kids, "aios-tier2 form - Vivaldi"))
        self.assertEqual(hit.rule, "cdp-insert")
        hit = match_rule(
            "Fill the Name field with 'zitta' and press Submit.",
            self._snap(kids, "aios-tier2 form — Mozilla Firefox"))
        self.assertEqual(hit.rule, "form-submit")
        # after cdp-insert, form-submit only presses Submit
        hit = match_rule(
            "Fill the Name field with 'zitta' and press Submit.",
            self._snap(kids, "aios-tier2 form - Vivaldi"),
            history=["native cdp-insert:TmFtZQ=eml0dGE"])
        self.assertEqual(hit.rule, "form-submit")
        self.assertEqual([a.verb for a in hit.actions], ["act"])

    def test_live_dispatches_native_text(self):
        from aios.actions import native_text_action
        from aios.live import LiveCompositor
        calls = []
        comp = LiveCompositor(lambda: [],
                              native_text_runner=calls.append)
        action = native_text_action(0, "cdp-insert", None,
                                    "Name", "zitta")
        comp.apply(action)
        self.assertEqual(calls, [action.arg])
        self.assertEqual(comp.last_native, action.arg)

    def test_launch_args_carry_bypass_endpoints(self):
        launches = {t.name: " ".join(t.launch) for t in T2.TASKS}
        for name in ("writer-write-save", "writer-replace-save",
                     "calc-csv-edit-save"):
            self.assertIn("--accept=socket", launches[name])
        self.assertIn("--infilter=", launches["calc-csv-edit-save"])
        for name in ("vivaldi-form-download",
                     "vivaldi-bookmark-page"):
            self.assertIn("--remote-debugging-port=9222",
                          launches[name])
