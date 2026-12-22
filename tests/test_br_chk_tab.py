"""Set BR: chk flip grab_focus-refused fallback + tab verify.

BQ: dialog-row identified the exact short ja chk row, but it
was focusable/n_actions=0, grab_focus was refused, and the
forced focus+Enter never flipped it; sidebar page-tab presses
kept raising "not verified" despite the 0.5s poll (the state
read used get_state_names(), which real GI accessibles do not
expose -- they expose get_state_set().get_states()).
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.live import Candidate, _do_action, _live_obj_states
from aios.actions import ActionError


class _State:
    def __init__(self, nick):
        self.value_nick = nick


class _StateSet:
    def __init__(self, obj):
        self.obj = obj

    def get_states(self):
        return [_State(s.replace(" ", "-"))
                for s in sorted(self.obj.states)]


class _Obj:
    """GI-shaped fake: state set only, no get_state_names."""

    def __init__(self, states=(), grab=False, actions=()):
        self.states = set(states)
        self.grab = grab
        self.actions = list(actions)
        self.done = []
        self.parent = None
        self.on_action = None

    def get_state_set(self):
        return _StateSet(self)

    def grab_focus(self):
        if self.grab:
            self.states.add("focused")
        return self.grab

    def get_parent(self):
        return self.parent

    def get_role_name(self):
        return "check box"

    def get_action_name(self, i):
        return self.actions[i]

    def do_action(self, i):
        self.done.append(i)
        if self.on_action:
            return self.on_action(i)
        return True


def _chk(obj, children=(), n_actions=0, actions=()):
    return Candidate(kind="chk", name="対象行", role="check box",
                     obj=obj, n_actions=n_actions,
                     actions=actions, children=children,
                     states=frozenset(
                         {"showing", "visible", "enabled",
                          "focusable", "checkable"}))


class LiveObjStates(unittest.TestCase):
    def test_gi_state_set_value_nick(self):
        obj = _Obj(states={"selected", "focusable"})
        self.assertEqual(_live_obj_states(obj),
                         {"selected", "focusable"})


class ChkFlipFallback(unittest.TestCase):
    def test_child_toggle_when_grab_refused(self):
        row = _Obj(states={"checkable", "focusable"}, grab=False)
        child_obj = _Obj(states={"checkable"}, actions=("toggle",))

        def flip(i):
            row.states.add("checked")
            child_obj.states.add("checked")
            return True
        child_obj.on_action = flip
        child = Candidate(kind="chk", name="", role="check box",
                          obj=child_obj, n_actions=1,
                          actions=("toggle",))
        keys = []
        _do_action(_chk(row, children=(child,)),
                   key_sender=keys.append,
                   focus_probe=lambda: ())
        self.assertEqual(child_obj.done, [0])
        self.assertEqual(keys, [])
        self.assertIn("checked", row.states)

    def test_keyboard_walk_space_not_enter(self):
        row = _Obj(states={"checkable", "focusable"}, grab=False)
        keys = []
        focused = [()]

        def sender(key):
            keys.append(key)
            if key == "Tab":
                focused[0] = ("対象行",)
            if key == "Space":
                row.states.add("checked")
        _do_action(_chk(row), key_sender=sender,
                   focus_probe=lambda: focused[0])
        self.assertIn("Space", keys)
        self.assertNotIn("Enter", keys)
        self.assertIn("checked", row.states)

    def test_unverified_chk_press_raises(self):
        row = _Obj(states={"checkable", "focusable"}, grab=True)
        # grab succeeds (focused) but neither Space nor Enter
        # flips: honest error, not silent success.
        with self.assertRaises(ActionError):
            _do_action(_chk(row), key_sender=lambda k: None,
                       focus_probe=lambda: ("対象行",))

    def test_actionable_noop_falls_back_to_space(self):
        row = _Obj(states={"checkable", "focusable"}, grab=True,
                   actions=("toggle",))
        keys = []

        def sender(key):
            keys.append(key)
            if key == "Space":
                row.states.add("checked")
        _do_action(_chk(row, n_actions=1, actions=("toggle",)),
                   key_sender=sender,
                   focus_probe=lambda: ("対象行",))
        self.assertEqual(row.done, [0])
        self.assertEqual(keys, ["Space"])


class TabVerify(unittest.TestCase):
    def _tab(self, obj):
        return Candidate(kind="btn", name="外見", role="page tab",
                         obj=obj, n_actions=1, actions=("click",),
                         states=frozenset(
                             {"showing", "visible", "enabled"}))

    def test_gi_state_set_verifies_tab(self):
        obj = _Obj(states={"showing"}, actions=("click",))
        obj.on_action = lambda i: obj.states.add("selected") or True
        _do_action(self._tab(obj), key_sender=lambda k: None)
        self.assertEqual(obj.done, [0])

    def test_focus_probe_verifies_recreated_tab(self):
        # Pressed object never gains selected/focused (page
        # switch recreated it); fresh-tree focus probe shows
        # the tab focused -- that is the proof.
        obj = _Obj(states={"showing"}, actions=("click",))
        _do_action(self._tab(obj), key_sender=lambda k: None,
                   focus_probe=lambda: ("外見",))
        self.assertEqual(obj.done, [0])

    def test_unverified_tab_still_raises(self):
        obj = _Obj(states={"showing"}, actions=("click",),
                   grab=True)
        obj.grab_focus = lambda: True  # focus never lands
        with self.assertRaises(ActionError):
            _do_action(self._tab(obj), key_sender=lambda k: None,
                       focus_probe=lambda: ())


if __name__ == "__main__":
    unittest.main()
