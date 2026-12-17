"""Unknown-app set B: pure-check + freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
import unknown_b_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
class UnknownBTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS: assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        gs = {("org.gnome.Maps","show-scale"):"true",
              ("org.gnome.Contacts","sort-on-surname"):"true",
              ("org.gnome.Logs","ignore-warning"):"true",
              ("org.gnome.Snapshot","show-composition-guidelines"):"true",
              ("org.gnome.SimpleScan","postproc-enabled"):"true",
              ("org.gnome.gnome-system-monitor","show-dependencies"):"true",
              ("org.gnome.Maps","last-viewed-location"):"('Kyoto',)"}
        state={"gsettings":gs,"files":{"ptyxis-b.txt":"unknown-b-ok\n"},
               "display":"","reset_done":True}
        for t in U.TASKS: assert t.check(state), t.name
    def test_definitions_frozen(self):
        here=os.path.dirname(__file__)
        src=os.path.join(here,"..","eval","unknown_b_tasks.py")
        digest=hashlib.sha256(open(src,"rb").read()).hexdigest()
        recorded=open(os.path.join(here,"..","eval",
            "unknown_b_tasks.sha256")).read().split()[0]
        assert digest==recorded
if __name__=="__main__": unittest.main()
