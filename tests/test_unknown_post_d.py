"""Post-D shape fixes (2026-12-17): terminal paste chord,
targetless rev rebind, clipboard-set copy-visible, label-after
adoption.  D 7B rerun showed policy failures are not model
size; these are the actuator/shape fixes measured on set E.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.actions import (ActionError, canonical_key,
                          canonical_native_spec, parse_and_validate,
                          parse_native_text_spec)
from aios.atspi import convert
from aios.live import WlClipboardPaste, _set_text, Candidate
from aios.model import Node, Snapshot
from aios.rules import match_rule


def snap(rev=5, children=()):
    return Snapshot(rev=rev, windows=(Node(
        id="w1", kind="win", label="App",
        children=tuple(children)),))


class TerminalPasteTest(unittest.TestCase):
    def test_ctrl_shift_v_is_known_key(self):
        assert canonical_key("ctrl+shift+v") == "ctrl+shift+v"
        assert canonical_key("ctrl+shift+c") == "ctrl+shift+c"

    def test_terminal_paste_uses_shift_chord_no_select_all(self):
        sent = []
        paste = WlClipboardPaste(
            runner=lambda argv, input=None: type(
                "R", (), {"returncode": 0, "stdout": ""})(),
            sleeper=lambda s: None)
        cand = Candidate(name="term", kind="txt", role="terminal",
                         obj=object())
        # _grab_focus on a bare object must not explode the path:
        # it returns False/None for objects without the method.
        _set_text(cand, "echo hi", key_sender=sent.append,
                  clipboard_paste=paste)
        assert "ctrl+shift+v" in sent, sent
        assert "ctrl+v" not in sent, sent
        assert "ctrl+a" not in sent, sent


class TargetlessRevTest(unittest.TestCase):
    def test_stale_wait_rebinds(self):
        a = parse_and_validate("wait 10000 @9", snap(rev=10))
        assert a.rev == 10 and a.amount == 10000

    def test_stale_targeted_still_rejected(self):
        s = snap(rev=10, children=[Node(id="b1", kind="btn",
                                        label="OK")])
        with self.assertRaises(ActionError):
            parse_and_validate("act b1 @9", s)


class ClipboardSetTest(unittest.TestCase):
    def test_spec_roundtrip(self):
        spec = canonical_native_spec(
            "clipboard-set:" + "dG9uZS1k")  # tone-d
        assert parse_native_text_spec(spec) == (
            "clipboard-set", None, "tone-d", None)

    def test_copy_visible_label_rule(self):
        s = snap(children=[
            Node(id="l1", kind="lbl", label="tone-d.wav"),
            Node(id="b1", kind="btn", label="閉じる")])
        hit = match_rule(
            "Copy the name tone-d to the clipboard from the "
            "audio player.", s)
        assert hit is not None and hit.rule == "copy-visible-label"
        assert hit.actions[0].verb == "native"
        assert parse_native_text_spec(
            hit.actions[0].arg)[2] == "tone-d.wav"

    def test_copy_visible_declines_when_not_visible(self):
        s = snap(children=[Node(id="l1", kind="lbl",
                                label="something else")])
        hit = match_rule(
            "Copy the name tone-d to the clipboard.", s)
        assert hit is None

    def test_copy_heading_rule(self):
        s = snap(children=[
            Node(id="l1", kind="lbl", label="ようこそ Fedora へ")])
        hit = match_rule(
            "Copy the welcome heading to the clipboard in "
            "the welcome tour.", s)
        assert hit is not None
        assert "ようこそ" in parse_native_text_spec(
            hit.actions[0].arg)[2]


class LabelAfterAdoptionTest(unittest.TestCase):
    def test_switch_label_after_control_adopted(self):
        raw = [{"role": "frame", "name": "Rygel 設定",
                "states": ["showing", "active"], "children": [
                    {"role": "toggle button", "name": "",
                     "states": ["showing", "visible", "focusable"],
                     "n_actions": 1, "children": []},
                    {"role": "label", "name": "メディア共有",
                     "states": ["showing", "visible"],
                     "children": []},
                ]}]
        snapshot, _stats = convert(raw, rev=1)
        labels = [n.label for n in snapshot.walk()]
        assert "メディア共有" in labels, labels


if __name__ == "__main__":
    unittest.main()
