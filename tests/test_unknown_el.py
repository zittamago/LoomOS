"""Unknown-app set EL: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
import unknown_el_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.desktop.interface', 'accent-color'): "'red'", ('org.gnome.gnome-system-monitor', 'mem-color'): "'#e01b24'", ('org.gnome.gnome-system-monitor', 'swap-color'): "'#33d17a'", ('org.gnome.gnome-system-monitor', 'net-in-color'): "'#3584e4'", ('org.gnome.gnome-system-monitor', 'disk-read-color'): "'#3584e4'", ('org.gnome.Papers.Default', 'highlight-color'): "'yellow'", ('org.gnome.Papers.Default', 'pen-color'): "'blue'", ('org.gnome.desktop.a11y.magnifier', 'cross-hairs-color'): "'#ff0000'"}
class UnknownELTest(unittest.TestCase):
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
    def test_color_spelling_normalized(self):
        state = {"gsettings": dict(WANT), "files": {},
                 "display": "", "reset_done": True}
        state["gsettings"][("org.gnome.gnome-system-monitor",
                            "mem-color")] = "'rgba(53,132,228,1)'" if 1 == 0 else "'#E01B24'"
        mem = [t for t in U.TASKS if "mem-color" in t.name][0]
        assert mem.check(state)
    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval", "unknown_el_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_el_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__": unittest.main()
