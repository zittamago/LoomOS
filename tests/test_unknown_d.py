"""Unknown-app set D: pure-check + freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
import unknown_d_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
class UnknownDTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS: assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        gs = {("org.gnome.Connections","first-run"):"false",
              ("org.gnome.Disks","image-dir-uri"):"'file:///home/x/ダウンロード'",
              ("org.gnome.desktop.lockdown","disable-printing"):"true"}
        state={"gsettings":gs,
               "files":{"ptyxis-d.txt":"unknown-d-ok\n",
                        "rygel.conf":"enabled=true",
                        "clipboard":"tone-d Fedora Workstation ようこそ"},
               "display":"","reset_done":True}
        for t in U.TASKS: assert t.check(state), t.name
    def test_definitions_frozen(self):
        here=os.path.dirname(__file__)
        src=os.path.join(here,"..","eval","unknown_d_tasks.py")
        digest=hashlib.sha256(open(src,"rb").read()).hexdigest()
        recorded=open(os.path.join(here,"..","eval",
            "unknown_d_tasks.sha256")).read().split()[0]
        assert digest==recorded
if __name__== "__main__": unittest.main()
