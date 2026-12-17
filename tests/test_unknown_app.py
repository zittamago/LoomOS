"""Unknown-app definitions: pure-check + freeze tests."""
import hashlib
import unittest
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                "..", "eval"))

import unknown_app_tasks as U  # noqa: E402

EMPTY = {"gsettings": {}, "files": {}, "display": "",
         "reset_done": True}



class UnknownAppTest(unittest.TestCase):
    def test_eight_tasks_eight_apps(self):
        assert len(U.TASKS) == 8
        assert len({t.app for t in U.TASKS}) == 8
        assert len({t.name for t in U.TASKS}) == 8


    def test_no_task_passes_on_empty_state(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name


    def test_checks_pass_on_backend_state(self):
        gs = {
            ("org.gnome.clocks", "world-clocks"):
                "[{'location': <(uint32 2, <('Tokyo', 'RJTT', "
                "True, [(0.61, 2.44)], [(0.61, 2.44)])>)>}]",
            ("org.gnome.Weather", "locations"):
                "[<(uint32 2, <('Osaka', 'RJOO', True, [], [])>)>]",
            ("org.gnome.Papers", "night-mode"): "true",
            ("org.gnome.desktop.background", "picture-uri"):
                "'file:///home/akua/aios-unknown/unknown.png'",
            ("org.gnome.Characters", "recent-characters"):
                "['★']",
            ("org.gnome.software", "download-updates"): "false",
        }
        files = {"clipboard": "aios-sentinel",
                 "calendar:event": "aios-unknown-event",
                 "ptyxis.txt": "unknown-ok\n"}
        state = {"gsettings": gs, "files": files,
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name


    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval",
                           "unknown_app_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(
            here, "..", "eval",
            "unknown_app_tasks.sha256")).read().split()[0]
        assert digest == recorded
