"""Set DG: Alt+mnemonic press for grab_focus-refused rows.

DF slowkeys: タイピング(T) entry focusable, n_actions=0,
grab_focus raises atspi_error, Tab walk never proved focus,
nav entry press failed twice into the cap.  Dynabook probe
2026-12-19: Alt+T via Mutter RemoteDesktop activates the
row.  The press fires only after grab refusal, only when
the mnemonic is unique among pressable names in the window,
and only counts when focus demonstrably moves (candidate
focused -> press key; focus elsewhere -> navigated); no
focus change falls through to the keyboard walk unchanged.
alt+<alnum> is live/rule-only: canonical_key accepts it,
GRAMMAR_KEYS (model-decodable) does not.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.actions import GRAMMAR_KEYS, canonical_key
from aios.live import (AtspiProvider, Candidate,
                       MutterRemoteDesktopKeySender,
                       _focus_press, _mnemonic_key,
                       _mnemonic_unique)


class _Obj:
    def __init__(self, role="button", states=(), grab=False):
        self.role, self.states, self.grab = role, set(states), grab
        self.parent = None

    def get_state_names(self):
        return sorted(self.states)

    def grab_focus(self):
        return self.grab

    def get_parent(self):
        return self.parent

    def get_role_name(self):
        return self.role


def _entry(name="タイピング(T)", window="設定"):
    obj = _Obj(states={"showing", "visible", "sensitive",
                       "focusable"})
    frame = _Obj(role="frame", states={"active", "showing"})
    panel = _Obj(role="panel", states={"showing"})
    panel.parent = frame
    obj.parent = panel
    return Candidate(kind="btn", name=name, role="button",
                     obj=obj, n_actions=0, window=window,
                     states=frozenset(obj.states))


class MnemonicKey(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(_mnemonic_key("タイピング(T)"), "t")
        self.assertEqual(_mnemonic_key("保存(_S)"), "s")
        self.assertEqual(_mnemonic_key("見る（S）"), "s")
        self.assertEqual(_mnemonic_key("夜間モード(N)"), "n")

    def test_no_mnemonic(self):
        self.assertIsNone(_mnemonic_key("タイピング"))
        self.assertIsNone(_mnemonic_key("設定 (詳細)"))
        self.assertIsNone(_mnemonic_key(""))
        self.assertIsNone(_mnemonic_key(None))

    def test_canonical_alt_live_only(self):
        self.assertEqual(canonical_key("alt+t"), "alt+t")
        self.assertEqual(canonical_key("Alt+T"), "alt+t")
        self.assertNotIn("alt+t", GRAMMAR_KEYS)
        self.assertIsNone(canonical_key("alt+tabx"))
        self.assertIsNone(canonical_key("ctrl+t2"))


class MnemonicUnique(unittest.TestCase):
    def test_unique_in_window(self):
        cand = _entry()
        others = [_entry("見る(S)"), _entry("聞く(H)"),
                  Candidate(kind="lbl", name="タイピング(T)",
                            role="label", obj=_Obj(),
                            window="設定")]
        self.assertTrue(_mnemonic_unique(cand, [cand] + others))

    def test_duplicate_mnemonic_not_unique(self):
        cand = _entry()
        self.assertFalse(_mnemonic_unique(
            cand, [cand, _entry("テスト(T)")]))

    def test_other_window_ignored(self):
        cand = _entry()
        self.assertTrue(_mnemonic_unique(
            cand, [cand, _entry("テスト(T)", window="別")]))

    def test_no_mnemonic_not_unique(self):
        cand = _entry("タイピング")
        self.assertFalse(_mnemonic_unique(cand, [cand]))


class MnemonicPress(unittest.TestCase):
    def test_alt_activates_and_focus_moves(self):
        cand = _entry()
        sent, focus = [], ["アクセシビリティ"]
        def sender(key, hold_ms=0):
            sent.append((key, hold_ms))
            if key == "alt+t":
                focus[:] = ["スクリーンキーボード(K)"]
        self.assertTrue(_focus_press(
            cand, sender, focus_probe=lambda: tuple(focus),
            mnemonic_unique=True))
        # Held chord (slowkeys acceptance), no blind Enter.
        self.assertEqual(sent, [("alt+t", 600)])

    def test_alt_only_focuses_then_press_key(self):
        cand = _entry()
        sent, focus = [], ["アクセシビリティ"]
        def sender(key, hold_ms=0):
            sent.append(key)
            if key == "alt+t":
                focus[:] = ["タイピング(T)"]
        self.assertTrue(_focus_press(
            cand, sender, focus_probe=lambda: tuple(focus),
            mnemonic_unique=True))
        self.assertEqual(sent, ["alt+t", "Enter"])

    def test_retry_after_settle_when_first_chord_lost(self):
        # Set DJ: held chord failed twice in-set (focus
        # never moved) while probes entered; one bounded
        # retry after a settle, same focus proof.
        cand = _entry()
        sent, focus = [], ["アクセシビリティ"]
        def sender(key, hold_ms=0):
            sent.append((key, hold_ms))
            if key == "alt+t" and sent.count(("alt+t", 600)) == 2:
                focus[:] = ["スクリーンキーボード(K)"]
        self.assertTrue(_focus_press(
            cand, sender, focus_probe=lambda: tuple(focus),
            mnemonic_unique=True))
        self.assertEqual(sent, [("alt+t", 600), ("alt+t", 600)])

    def test_no_focus_change_falls_through_to_walk(self):
        cand = _entry()
        sent = []
        # Walk: focus probe never shows the candidate; the
        # tuple cycles so phases break.  Press must fail,
        # not claim the alt chord as success.
        self.assertFalse(_focus_press(
            cand, sent.append,
            focus_probe=lambda: ("アクセシビリティ",),
            mnemonic_unique=True))
        self.assertEqual(sent[0], "alt+t")
        self.assertIn("Tab", sent)

    def test_not_unique_never_sends_alt(self):
        cand = _entry()
        sent, focus = [], ["アクセシビリティ"]
        def sender(key):
            sent.append(key)
            if key == "Tab":
                focus[:] = ["タイピング(T)"]
        self.assertTrue(_focus_press(
            cand, sender, focus_probe=lambda: tuple(focus),
            mnemonic_unique=False))
        self.assertNotIn("alt+t", sent)
        self.assertEqual(sent[-1], "Enter")


if __name__ == "__main__":
    unittest.main()


class ProviderSendKeyHold(unittest.TestCase):
    def test_hold_ms_passes_through_provider(self):
        # Set DJ root cause: AtspiProvider.send_key rejected
        # hold_ms, so the runner path sent an instant chord
        # that slowkeys rejected; probes bypassed the
        # provider wrapper and entered fine.
        sent = []
        def sender(key, hold_ms=0):
            sent.append((key, hold_ms))
        provider = AtspiProvider(key_sender=sender)
        provider.send_key("alt+t", hold_ms=600)
        self.assertEqual(sent, [("alt+t", 600)])


class HeldChordSender(unittest.TestCase):
    def test_mutter_hold_keeps_key_down(self):
        events = []
        class _Sess:
            def notify_keysym(self, keysym, press):
                events.append((keysym, press))
        sender = MutterRemoteDesktopKeySender(
            session_factory=_Sess)
        sender("alt+t", hold_ms=50)
        self.assertEqual(events, [(0xFFE9, True), (ord("t"), True),
                                  (ord("t"), False),
                                  (0xFFE9, False)])
