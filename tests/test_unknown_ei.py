"""Unknown-app set EI: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
import unknown_ei_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.desktop.input-sources', 'sources'): "[('ibus', 'anthy'), ('xkb', 'us')]", ('org.gnome.desktop.input-sources', 'xkb-options'): "['compose:ralt']", ('org.gnome.nautilus.list-view', 'default-visible-columns'): "['name', 'size', 'type', 'date_modified']", ('org.gnome.nautilus.list-view', 'default-column-order'): "['name', 'type', 'size', 'owner', 'group', 'permissions', 'mime_type', 'where', 'date_modified', 'date_modified_with_time', 'date_accessed', 'date_created', 'recency', 'starred']", ('org.gnome.calculator', 'favorite-currencies'): "['USD']", ('org.gnome.clocks', 'alarms'): "[{'name': <'Alarm'>, 'hour': <7>, 'minute': <0>}]", ('org.gnome.calculator', 'source-units'): "['radian']", ('org.gnome.shell', 'favorite-apps'): "['org.mozilla.firefox.desktop', 'org.gnome.Calendar.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Software.desktop', 'org.gnome.TextEditor.desktop', 'org.gnome.Calculator.desktop', 'vivaldi-stable.desktop', 'org.gnome.Weather.desktop']"}
class UnknownEITest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_ei_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_ei_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__": unittest.main()
