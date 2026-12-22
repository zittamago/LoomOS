"""Unknown-app set CI: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_ci_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {
        ("org.gnome.desktop.remote-desktop.rdp", "negotiate-port"): "false",
        ("org.gnome.crypto.pgp", "ascii-armor"): "false",
        ("org.gnome.crypto.pgp", "encrypt-to-self"): "false",
        ("org.gnome.evolution-data-server", "camel-cipher-load-photos"): "false",
        ("org.gnome.evolution-data-server", "limit-operations-in-power-saver-mode"): "true",
        ("org.gtk.exampleapp", "show-words"): "true",
        ("org.gtk.gtk4.Inspector.Recorder", "debug-nodes"): "true",
        ("org.gtk.gtk4.Inspector.Recorder", "highlight-sequences"): "true",
}
class UnknownCITest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_ci_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_ci_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
