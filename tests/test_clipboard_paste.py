import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.actions import Action, ActionError  # noqa: E402
from aios.live import LiveCompositor, WlClipboardPaste  # noqa: E402


class FakeClipboard:
    """wl-copy/wl-paste fake: one text selection, call log."""

    def __init__(self, prior="old clipboard", types=None):
        self.selection = prior
        self.types = types
        self.calls = []

    def __call__(self, argv, input=None):
        self.calls.append((tuple(argv), input))
        if argv[:2] == ["wl-paste", "--list-types"]:
            if self.selection is None and self.types is None:
                return SimpleNamespace(returncode=1, stdout="")
            types = self.types or ["text/plain;charset=utf-8"]
            return SimpleNamespace(
                returncode=0, stdout="\n".join(types) + "\n")
        if argv[:2] == ["wl-paste", "--no-newline"]:
            if self.selection is None:
                return SimpleNamespace(returncode=1, stdout="")
            return SimpleNamespace(returncode=0,
                                   stdout=self.selection)
        if argv[:2] == ["wl-copy", "--clear"]:
            self.selection = None
            return SimpleNamespace(returncode=0, stdout="")
        if argv[0] == "wl-copy":
            self.selection = input
            return SimpleNamespace(returncode=0, stdout="")
        raise AssertionError(argv)


class TestWlClipboardPaste(unittest.TestCase):
    def _paste(self, clip):
        return WlClipboardPaste(runner=clip,
                                sleeper=lambda s: None)

    def test_paste_and_restore_prior(self):
        clip = FakeClipboard()
        keys = []
        seen = []

        def sender(key):
            keys.append(key)
            seen.append(clip.selection)

        self._paste(clip)("new text", sender)
        self.assertEqual(keys, ["ctrl+a", "ctrl+v"])
        # The new text was on the clipboard during the chords...
        self.assertEqual(seen, ["new text", "new text"])
        # ...and the user's clipboard is back afterwards.
        self.assertEqual(clip.selection, "old clipboard")

    def test_restore_clears_when_no_prior(self):
        clip = FakeClipboard(prior=None)
        self._paste(clip)("x", lambda key: None)
        self.assertIsNone(clip.selection)

    def test_restore_even_when_chord_fails(self):
        clip = FakeClipboard()

        def sender(key):
            raise ActionError("rd session died")

        with self.assertRaises(ActionError):
            self._paste(clip)("x", sender)
        self.assertEqual(clip.selection, "old clipboard")

    def test_non_text_clipboard_refused_untouched(self):
        clip = FakeClipboard(prior="<png>",
                             types=["image/png"])
        with self.assertRaises(ActionError):
            self._paste(clip)("x", lambda key: None)
        self.assertEqual(clip.selection, "<png>")
        self.assertFalse(any(c[0][0] == "wl-copy"
                             for c in clip.calls))

    def test_empty_text_deletes_without_clipboard(self):
        clip = FakeClipboard()
        keys = []
        self._paste(clip)("", keys.append)
        self.assertEqual(keys, ["ctrl+a", "Backspace"])
        self.assertEqual(clip.calls, [])
        self.assertEqual(clip.selection, "old clipboard")

    def test_missing_wl_copy_is_action_error(self):
        def runner(argv, input=None):
            raise FileNotFoundError(argv[0])

        paste = WlClipboardPaste(runner=runner,
                                 sleeper=lambda s: None)
        with self.assertRaises(ActionError):
            paste("x", lambda key: None)


def _tree(obj, role="entry", name="Name"):
    show = ["showing", "visible", "enabled", "sensitive",
            "editable", "focusable"]
    return [{"role": "application", "name": "vivaldi",
             "states": [], "children": [
                 {"role": "frame", "name": "form",
                  "states": show + ["active"], "children": [
                      {"role": role, "name": name,
                       "states": show, "value": "",
                       "obj": obj, "n_actions": 0,
                       "actions": [], "children": []}]}]}]


class RefusingObj:
    def __init__(self):
        self.focused = False

    def set_text_contents(self, text):
        return False

    def grab_focus(self):
        self.focused = True
        return True


class TestSetFallbackOrder(unittest.TestCase):
    def _comp(self, obj, role="entry", paste=None):
        keys, typed = [], []
        comp = LiveCompositor(
            lambda: _tree(obj, role=role),
            key_sender=keys.append, clipboard_paste=paste)
        comp.type_text = typed.append
        return comp, keys, typed

    def _set(self, comp):
        snap = comp.snapshot()
        txt = next(n for n in snap.walk() if n.kind == "txt")
        comp.apply(Action("set", snap.rev, target=txt.id,
                          arg="zitta"))

    def test_paste_before_typing(self):
        clip = FakeClipboard()
        paste = WlClipboardPaste(runner=clip,
                                 sleeper=lambda s: None)
        comp, keys, typed = self._comp(RefusingObj(), paste=paste)
        self._set(comp)
        self.assertEqual(keys, ["ctrl+a", "ctrl+v"])
        self.assertEqual(typed, [])
        self.assertEqual(clip.selection, "old clipboard")

    def test_typing_when_paste_unavailable(self):
        def runner(argv, input=None):
            raise FileNotFoundError(argv[0])

        paste = WlClipboardPaste(runner=runner,
                                 sleeper=lambda s: None)
        comp, keys, typed = self._comp(RefusingObj(), paste=paste)
        self._set(comp)
        self.assertEqual(keys, ["ctrl+a"])
        self.assertEqual(typed, ["zitta"])

    def test_password_never_pastes(self):
        clip = FakeClipboard()
        paste = WlClipboardPaste(runner=clip,
                                 sleeper=lambda s: None)
        comp, keys, typed = self._comp(
            RefusingObj(), role="password text", paste=paste)
        self._set(comp)
        self.assertEqual(clip.calls, [])
        self.assertEqual(typed, ["zitta"])

    def test_fake_provider_no_clipboard_by_default(self):
        comp, _keys, _typed = self._comp(RefusingObj())
        self.assertIsNone(comp.clipboard_paste)


if __name__ == "__main__":
    unittest.main()
