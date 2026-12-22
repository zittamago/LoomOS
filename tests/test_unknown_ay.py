"""Unknown-app set AY: freeze tests (App-seen/Task-unseen)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_ay_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {
    ("org.gnome.gnome-system-monitor.proctree", "col-24-visible"): "false",
    ("org.gnome.gnome-system-monitor.proctree", "col-25-visible"): "false",
    ("org.gnome.Ptyxis.Profile:/org/gnome/Ptyxis/Profiles/{uuid}/",
     "scroll-on-output"): "true",
    ("org.gnome.Ptyxis.Profile:/org/gnome/Ptyxis/Profiles/{uuid}/",
     "bold-is-bright"): "false",
    ("org.gnome.boxes", "first-run"): "false",
    ("org.gnome.Contacts", "did-initial-setup"): "true",
    ("org.gnome.software", "first-run"): "false",
    ("org.gnome.Epiphany.sync", "sync-passwords-initial"): "false",
}
class UnknownAYTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert all(t.toggle_labels for t in U.TASKS)
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        state = {"gsettings": dict(WANT), "files": {},
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name
    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval", "unknown_ay_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_ay_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
