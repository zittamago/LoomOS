"""Set CD: window cleanup audit/periodic + subpage/content.

CA live: content row カーソルの大きさ(C) ranked equal to
subpage entries, grab_focus refused, errors not in history,
refired to the explore cap.  BZ: leftover 共有 panel started
the next task -- cleanup trusted window classification and
verified_clean was never checked.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "eval"))

from aios.model import Node, Snapshot
from aios.rules import _subpage_entry_shape, match_rule
from aios.setup_pack import validate_pack

TASK = ("Turn on slowkeys beep accept in the "
        "Settings preferences.")


def _pack():
    return validate_pack({
        "pack": "settings-cd",
        "dialog_pages": [
            {"page_label": "アクセシビリティ",
             "entries": ["スローキー"], "negatives": [],
             "window": "設定,Settings",
             "rows": [{"key": "slowkeys beep accept",
                       "labels": ["キー入力を受け付けたら"
                                  "ビープ音"]}],
             "negative_rows": []}]})


def _panel_top():
    kids = [
        Node("b1", "btn", "ネットワーク", n_actions=0,
             focusable=True),
        Node("b3", "btn", "アクセシビリティ", n_actions=0,
             focusable=True, checked=True),
        # content combo row BEFORE the subpage entries
        Node("b24", "btn", "カーソルの大きさ(C)",
             value="既定", n_actions=1, focusable=True),
        Node("b25", "btn", "点滅の速さ", n_actions=1,
             focusable=True,
             children=(Node("s9", "scr", "", scroll=1,
                            scroll_max=10),)),
        Node("b4", "btn", "見る(S)", n_actions=0,
             focusable=True),
        Node("b5", "btn", "タイピング(T)", n_actions=0,
             focusable=True),
        Node("s1", "scr", "", scroll=0, scroll_max=100),
    ]
    return Snapshot(rev=2, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))


class SubpageContent(unittest.TestCase):
    def test_shape_discrimination(self):
        self.assertTrue(_subpage_entry_shape(
            Node("b", "btn", "タイピング(T)", n_actions=0,
                 focusable=True)))
        self.assertTrue(_subpage_entry_shape(
            Node("b", "btn", "プロファイル", role="list item",
                 n_actions=1)))
        self.assertFalse(_subpage_entry_shape(
            Node("b", "btn", "カーソルの大きさ(C)",
                 value="既定", n_actions=1, focusable=True)))
        self.assertFalse(_subpage_entry_shape(
            Node("b", "btn", "点滅", n_actions=0,
                 focusable=True,
                 children=(Node("c", "chk", "x",
                                checked=False),))))
        self.assertFalse(_subpage_entry_shape(
            Node("b", "btn", "通常ボタン", n_actions=1,
                 focusable=True)))

    def test_subpage_beats_content_row(self):
        hit = match_rule(TASK, _panel_top(), packs=[_pack()])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertIn(hit.actions[0].target, ("b4", "b5"))

    def test_failed_attempt_is_visited(self):
        hit = match_rule(
            TASK, _panel_top(),
            history=("act b4 !failed", "act b5 !failed"),
            packs=[_pack()])
        # both subpage entries visited: never refire them
        if hit is not None and hit.rule == "prefs-explore":
            self.assertNotIn(hit.actions[0].target,
                             ("b4", "b5"))


class CleanupAudit(unittest.TestCase):
    def _stub(self, R, running):
        orig = (R.sh, R.time.sleep)
        cmds = []

        def fake_sh(cmd):
            cmds.append(cmd)
            out = "123\n" if (cmd.startswith("pgrep")
                              and running) else ""
            return type("R", (), {"stdout": out,
                                  "returncode": 0 if out
                                  else 1})()
        R.sh = fake_sh
        R.time.sleep = lambda s: None
        return orig, cmds

    def test_target_killed_even_if_window_unclassified(self):
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS
                    if t.app == "settings")
        orig, cmds = self._stub(R, running=False)
        try:
            # leftover panel title classifies as nothing
            info = R.cleanup_inter_task(
                task, window_info=lambda: [
                    {"app": "不明", "title": "共有",
                     "role": "frame"}])
        finally:
            R.sh, R.time.sleep = orig
        self.assertIn("settings", info["terminated"])
        self.assertTrue(any("pkill -TERM" in c
                            and "gnome-control-center" in c
                            for c in cmds))

    def test_audit_cross_checks_processes(self):
        import run_tier1 as R
        orig, _ = self._stub(R, running=True)
        try:
            audit = R.window_cleanup_audit(
                window_info=lambda: [], apps=["settings"])
        finally:
            R.sh, R.time.sleep = orig
        self.assertFalse(audit["clean"])
        self.assertEqual(audit["leftover_processes"],
                         ["settings"])

    def test_periodic_cleanup_cadence(self):
        import run_tier1 as R
        orig, _ = self._stub(R, running=False)
        try:
            self.assertIsNone(R.periodic_cleanup(
                3, every=4, window_info=lambda: []))
            due = R.periodic_cleanup(
                4, every=4, window_info=lambda: [])
            forced = R.periodic_cleanup(
                0, every=4, window_info=lambda: [],
                force=True)
        finally:
            R.sh, R.time.sleep = orig
        self.assertIsNotNone(due)
        self.assertTrue(due["audit"]["clean"])
        self.assertIsNone(due["cleanup"])
        self.assertIsNotNone(forced)


if __name__ == "__main__":
    unittest.main()
