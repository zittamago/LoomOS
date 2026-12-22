"""Unknown-app set EB: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_eb_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.desktop.peripherals.mouse', 'speed'): '-0.5', ('org.gnome.desktop.peripherals.touchpad', 'speed'): '-0.5', ('org.gnome.settings-daemon.plugins.color', 'night-light-temperature'): 'uint32 4700', ('org.gnome.desktop.session', 'idle-delay'): 'uint32 900', ('org.gnome.desktop.peripherals.keyboard', 'delay'): 'uint32 700', ('org.gnome.desktop.peripherals.keyboard', 'repeat-interval'): 'uint32 50', ('org.gnome.desktop.interface', 'cursor-blink-time'): '1600', ('org.gnome.settings-daemon.plugins.power', 'sleep-inactive-ac-timeout'): '3600'}
class UnknownEBTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_eb_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_eb_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
