"""Set BS: window activation + focus proof before the walk.

BR: the first chk press raised grab_focus refused and only
the second attempt's keyboard walk landed.  Probe 2026-12-18
(Typing Booster appearance page): the frame is ACTIVE and Tab
reaches chk rows immediately, but unnamed toggle/spin/combo
focusables sit between chk rows -- the focus probe dropped
unnamed controls, so the walk's cycle detection saw an
unchanged label tuple across distinct Tab stops and broke
the phase as "wrapped" before a deep row.  Nothing also
proved the candidate's window was the active one before keys
were sent, and a grab reporting success was trusted without
focus actually landing on the candidate.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.live import (Candidate, LiveCompositor, _activate_window,
                       _focus_press, _keyboard_walk,
                       _window_activation_proven)


class _Obj:
    def __init__(self, role="check box", states=(), grab=False,
                 on_grab=None):
        self.role = role
        self.states = set(states)
        self.grab = grab
        self.on_grab = on_grab
        self.parent = None
        self.grabs = 0

    def get_state_names(self):
        return sorted(self.states)

    def grab_focus(self):
        self.grabs += 1
        if self.grab and self.on_grab:
            self.on_grab()
        return self.grab

    def get_parent(self):
        return self.parent

    def get_role_name(self):
        return self.role


def _chk(obj, name="対象行"):
    return Candidate(kind="chk", name=name, role="check box",
                     obj=obj, n_actions=0,
                     states=frozenset({"showing", "visible",
                                       "enabled", "focusable",
                                       "checkable"}))


def _with_frame(chk_obj, frame_states, frame_grab=False,
                on_frame_grab=None):
    frame = _Obj(role="frame", states=frame_states,
                 grab=frame_grab, on_grab=on_frame_grab)
    panel = _Obj(role="panel", states={"showing"})
    panel.parent = frame
    chk_obj.parent = panel
    return frame


class WindowActivation(unittest.TestCase):
    def test_active_frame_is_proof_without_grab(self):
        row = _Obj(states={"checkable", "focusable"})
        frame = _with_frame(row, {"active", "showing"})
        cand = _chk(row)
        self.assertTrue(_window_activation_proven(cand))
        self.assertTrue(_activate_window(cand))
        self.assertEqual(frame.grabs, 0)

    def test_focused_ancestor_is_proof(self):
        row = _Obj(states={"checkable", "focusable"})
        frame = _with_frame(row, {"showing"})
        row.parent.states.add("focused")  # grouping holds focus
        self.assertTrue(_window_activation_proven(_chk(row)))

    def test_inactive_window_activated_and_proven(self):
        row = _Obj(states={"checkable", "focusable"})
        frame = _with_frame(
            row, {"showing"}, frame_grab=True,
            on_frame_grab=lambda: frame.states.add("active"))
        self.assertTrue(_activate_window(_chk(row)))
        self.assertEqual(frame.grabs, 1)

    def test_lying_frame_grab_is_not_proof(self):
        row = _Obj(states={"checkable", "focusable"})
        _with_frame(row, {"showing"}, frame_grab=True)
        self.assertFalse(
            _activate_window(_chk(row), timeout=0.1))


class FocusProof(unittest.TestCase):
    def test_lying_grab_falls_through_to_walk(self):
        # grab reports success, focus never lands on the row:
        # no blind Space; the walk must prove arrival first.
        row = _Obj(states={"checkable", "focusable"}, grab=True)
        _with_frame(row, {"active", "showing"})
        keys = []
        focused = [()]

        def sender(key):
            keys.append(key)
            if key == "Tab":
                focused[0] = ("対象行",)
            if key == "Space":
                row.states.add("checked")
        self.assertTrue(_focus_press(
            _chk(row), sender,
            focus_probe=lambda: focused[0],
            press_key="Space"))
        self.assertEqual(keys, ["Tab", "Space"])
        self.assertIn("checked", row.states)

    def test_proven_grab_presses_without_walk(self):
        row = _Obj(states={"checkable", "focusable"}, grab=True,
                   on_grab=lambda: row.states.add("focused"))
        _with_frame(row, {"active", "showing"})
        keys = []
        self.assertTrue(_focus_press(
            _chk(row), keys.append,
            focus_probe=lambda: (), press_key="Space"))
        self.assertEqual(keys, ["Space"])

    def test_activation_before_walk_when_window_inactive(self):
        row = _Obj(states={"checkable", "focusable"}, grab=False)
        frame = _with_frame(
            row, {"showing"}, frame_grab=True,
            on_frame_grab=lambda: frame.states.add("active"))
        keys = []
        focused = [()]

        def sender(key):
            # Keys only land once the window is active.
            keys.append(key)
            if key == "Tab" and "active" in frame.states:
                focused[0] = ("対象行",)
        self.assertTrue(_focus_press(
            _chk(row), sender,
            focus_probe=lambda: focused[0],
            press_key="Space"))
        self.assertGreaterEqual(frame.grabs, 1)
        self.assertEqual(keys[-1], "Space")


class WalkIdentityTokens(unittest.TestCase):
    def test_unnamed_stops_do_not_break_walk(self):
        # Appearance-page shape: selected tab label constant,
        # unnamed focusables between chk rows.  With identity
        # tokens each stop is distinct; the deep row is reached
        # in one walk instead of the second attempt.
        seq = [("外見", f"\x00toggle button#{i}")
               for i in range(6)] + [("外見", "対象行")]
        keys = []
        state = {"i": 0}

        def probe():
            return seq[min(state["i"], len(seq) - 1)]

        def sender(key):
            keys.append(key)
            if key == "Tab":
                state["i"] += 1
        self.assertTrue(_keyboard_walk(
            "対象行", sender, probe, press_key="Space"))
        self.assertEqual(keys.count("Tab"), 6)
        self.assertEqual(keys[-1], "Space")

    def test_focus_probe_keeps_unnamed_identity(self):
        tree = [{"role": "frame", "name": "設定",
                 "states": ["active", "showing"],
                 "children": [
                     {"role": "page tab", "name": "外見",
                      "states": ["selected", "showing"],
                      "children": []},
                     {"role": "spin button", "name": "",
                      "states": ["focused", "showing"],
                      "children": []},
                     {"role": "spin button", "name": "",
                      "states": ["focused", "showing"],
                      "children": []}]}]
        live = LiveCompositor(lambda: tree)
        labels = live._focus_probe()
        self.assertIn("外見", labels)
        tokens = [t for t in labels if t.startswith("\x00")]
        self.assertEqual(len(tokens), 2)
        self.assertEqual(len(set(tokens)), 2)


if __name__ == "__main__":
    unittest.main()
