"""Residual-window audit 2026-12-19.

Dynabook AT-SPI inventory before cleanup: 19 leftover frames
(tecla/yelp ~23h, loupe x3 ~22h, simple-scan, snapshot,
showtime, Maps, ptyxis, papers, clocks, characters, weather,
baobab, boxes, contacts, sysmon, calendar, software) while
Settings/editor/files/calculator were gone.  Root cause: the
cleanup registry held only Tier1 apps and each unknown set
added only its own, so earlier sets' windows were never
classified or killed; verified_clean was recorded, never
checked.  These tests pin the global registry and the retry.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "eval"))

RESIDUAL = ("loupe", "yelp", "tecla", "simple-scan",
            "snapshot", "showtime", "maps", "ptyxis",
            "papers", "clocks", "characters", "weather",
            "baobab", "boxes", "contacts", "sysmon",
            "calendar", "software", "epiphany", "zenity",
            "libreoffice", "firefox", "vivaldi", "seahorse")


class ResidualRegistry(unittest.TestCase):
    def test_registry_covers_residual_apps(self):
        import run_tier1 as R
        import tier1_tasks as T
        for key in RESIDUAL:
            self.assertIn(key, R.APP_PROCESSES, key)
            self.assertIn(key, T.APP_PATTERNS, key)

    def test_known_app_classifies_leftovers(self):
        import run_tier1 as R
        cases = [
            ({"app": "loupe", "title": "画像ビューアー"},
             "loupe"),
            ({"app": "yelp", "title": ""}, "yelp"),
            ({"app": "org.gnome.Maps", "title": "地図"},
             "maps"),
            ({"app": "snapshot", "title": "カメラ"},
             "snapshot"),
            ({"app": "gnome-software",
              "title": "ソフトウェア"}, "software"),
            ({"app": "gnome-shell", "title": "Main stage"},
             None),
        ]
        for info, want in cases:
            self.assertEqual(R.known_app(info), want, info)

    def test_cleanup_kills_residual_not_in_set(self):
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS
                    if t.app == "settings")
        orig = (R.sh, R.time.sleep)
        cmds = []

        def fake_sh(cmd):
            cmds.append(cmd)
            return type("R", (), {"stdout": "",
                                  "returncode": 1})()
        R.sh = fake_sh
        R.time.sleep = lambda s: None
        try:
            info = R.cleanup_inter_task(
                task, window_info=lambda: [
                    {"app": "loupe",
                     "title": "画像ビューアー",
                     "role": "frame"}])
        finally:
            R.sh, R.time.sleep = orig
        self.assertIn("loupe", info["terminated"])
        self.assertTrue(any("pkill -TERM" in c
                            and "loupe" in c for c in cmds))

    def test_cleanup_until_clean_retries(self):
        import run_tier1 as R
        orig = R.cleanup_inter_task
        calls = []

        def fake(task=None, **kw):
            calls.append(1)
            return {"verified_clean": len(calls) >= 2}
        R.cleanup_inter_task = fake
        try:
            info = R.cleanup_until_clean()
        finally:
            R.cleanup_inter_task = orig
        self.assertEqual(len(calls), 2)
        self.assertTrue(info["verified_clean"])


if __name__ == "__main__":
    unittest.main()
