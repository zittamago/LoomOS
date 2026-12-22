"""Pack intent schema-context disambiguation (set V misfire).

Pack probed break-reminders.eyesight lock-screen with bare
intent "lock screen"; a notifications task ("lock screen
notifications") flipped it instead of
notifications show-in-lock-screen.  Fixes: built-in intent
term added, candidates ranked by schema context named in
the task then longest match, bare-key matches skipped when
the task names another context, probe emits context-only
terms for key names ambiguous across schemas.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import NativeSetting, KnowledgePack

EYES = "org.gnome.desktop.break-reminders.eyesight"
NOTIF = "org.gnome.desktop.notifications"

def snap():
    return Snapshot(rev=1, windows=[Node("w1", "win", "設定")])

def pack_with_bare_lock_screen():
    return KnowledgePack(pack="wellbeing", app_name="Settings",
        native_settings=(NativeSetting(
            ("lock screen for eye", "lock screen", "lock-screen"),
            ("lock screen", "lock-screen"), EYES, "lock-screen"),))

class PackIntentDisambiguation(unittest.TestCase):
    def test_notifications_task_not_break_reminders(self):
        hit = match_rule(
            "Turn off lock screen notifications in the "
            "notifications settings.",
            snap(), history=(), packs=(pack_with_bare_lock_screen(),))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].verb, "native")
        self.assertIn("show-in-lock-screen=false", hit.actions[0].arg)
        self.assertNotIn("break-reminders", hit.actions[0].arg)

    def test_eye_context_still_fires_pack(self):
        hit = match_rule(
            "Turn off lock screen for eye break reminders "
            "in the wellbeing settings.",
            snap(), history=(), packs=(pack_with_bare_lock_screen(),))
        self.assertIsNotNone(hit)
        self.assertIn("lock-screen=false", hit.actions[0].arg)

    def test_bare_key_skipped_when_other_context_named(self):
        # No built-in covers this phrasing; bare pack term must
        # not fire when the task names notifications context.
        hit = match_rule(
            "Turn off the lock screen in the notifications "
            "settings.",
            snap(), history=(), packs=(pack_with_bare_lock_screen(),))
        if hit is not None:
            self.assertNotIn("break-reminders",
                             str([a.arg for a in hit.actions]))

    def test_probe_ambiguous_key_context_only(self):
        import probe_unknown_f as P
        lines = [
            f"{EYES} lock-screen true",
            "org.gnome.desktop.break-reminders.movement "
            "lock-screen true",
            f"{NOTIF} show-in-lock-screen true",
        ]
        settings = P.probed_settings(lines)
        for st in settings:
            if st.key == "lock-screen":
                self.assertNotIn("lock screen", st.intent_terms)
                self.assertNotIn("lock-screen", st.intent_terms)

if __name__ == "__main__":
    unittest.main()
