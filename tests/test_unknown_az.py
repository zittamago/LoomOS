"""Unknown-app set AZ: freeze tests (App-seen/Task-unseen)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_az_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
P = "org.gnome.Ptyxis.Profile:/org/gnome/Ptyxis/Profiles/{uuid}/"
S = "org.gnome.gnome-system-monitor.proctree"
W = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
WANT = {(P, k): "true" for k in (
    "login-shell", "limit-scrollback", "scroll-on-keystroke",
    "use-custom-command", "use-proxy")}
WANT[(S, "col-26-visible")] = "false"
WANT[(W, "enable-popups")] = "true"
WANT[(W, "enable-cookie-banner")] = "true"
class UnknownAZTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_az_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_az_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
