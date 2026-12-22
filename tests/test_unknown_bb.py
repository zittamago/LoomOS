"""Unknown-app set BB: freeze tests (App-seen/Task-unseen)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_bb_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
P = "org.gnome.Ptyxis.Profile:/org/gnome/Ptyxis/Profiles/{uuid}/"
S = "org.gnome.gnome-system-monitor"
WANT = {(P, "bold-is-bright"): "true",
        (P, "scroll-on-output"): "false",
        (P, "login-shell"): "false",
        (P, "limit-scrollback"): "false",
        (P, "scroll-on-keystroke"): "false",
        (P, "use-custom-command"): "false",
        (P, "use-proxy"): "false",
        (S, "maximized"): "false"}
class UnknownBBTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_bb_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_bb_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
