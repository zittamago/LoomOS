"""Unknown-app set F: pure-check + freeze + pack tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_f_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
class UnknownFTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS: assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        gs = {(U._EYES,"notify"):"true",(U._MOVE,"fade-screen"):"false",
              ("org.gnome.shell","always-show-log-out"):"true"}
        state={"gsettings":gs,
               "files":{"zenity-f.txt":"unknown-f\n",
                        "clipboard":"#fff unknown-f-cert CPU akua"},
               "display":"","reset_done":True}
        for t in U.TASKS: assert t.check(state), t.name
    def test_definitions_frozen(self):
        here=os.path.dirname(__file__)
        src=os.path.join(here,"..","eval","unknown_f_tasks.py")
        digest=hashlib.sha256(open(src,"rb").read()).hexdigest()
        recorded=open(os.path.join(here,"..","eval",
            "unknown_f_tasks.sha256")).read().split()[0]
        assert digest==recorded
    def test_pack_native_setting_fires_only_with_pack(self):
        # With-pack mechanism: probed NativeSetting mapping is
        # pack data; without it the same snapshot gets no
        # native hit for an unregistered intent.
        from aios.model import Node, Snapshot
        from aios.rules import match_rule
        from aios.setup_pack import NativeSetting, KnowledgePack
        win = Node("w1","win","設定")
        snap = Snapshot(rev=1, windows=[win])
        task = "Turn on notify for eye break reminders in the wellbeing settings."
        hit = match_rule(task, snap, history=())
        assert hit is None or "native" not in str(
            [a.verb for a in hit.actions]), hit
        pack = KnowledgePack(pack="wellbeing", app_name="Settings",
            native_settings=(NativeSetting(
                ("notify",), ("notify",), U._EYES, "notify"),))
        hit = match_rule(task, snap, history=(), packs=(pack,))
        assert hit is not None and hit.actions[0].verb == "native", hit
        assert "notify=true" in hit.actions[0].arg
if __name__=="__main__": unittest.main()
