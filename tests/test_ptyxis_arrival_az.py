"""Set AZ: Ptyxis arrival seed + profile page exploration.

AY measured Ptyxis profile rows failing both conditions:
the pack had dialog_pages rows but no gtk-action seed, and
preferences arrival hunted an exact 設定 item -- the Ptyxis
menu entry is プロファイルを編集 (probe-verified on dynabook
2026-12-18; app.preferences exists parameterless and opens
the 設定 dialog with 外観/振る舞い/ショートカット/プロファイル
pages).  Fixes: profile-edit entry labels in arrival +
cheap snapshot candidates, and dialog-page-labelled page
candidates outrank same-dialog content rows in explore.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.arrival_probe import cheap_snapshot_candidates  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402
from aios.setup_pack import DialogPageRule, KnowledgePack  # noqa: E402

TASK = "Turn on login shell in the Terminal preferences."


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class ProfileEntryArrival(unittest.TestCase):
    def test_edit_profile_item_pressed(self):
        s = Snapshot(rev=1, windows=(Node(
            "w1", "win", "akua@fedora:~", focused=True,
            children=(
                Node("b1", "btn", "プロファイルを編集"),
                Node("t1", "txt", "Terminal", value=""),
                Node("c3", "chk", "メインメニュー",
                     checked=True),
                Node("b3", "btn", "閉じる"))),))
        hit = match_rule(TASK, s, history=["chk c3 on"])
        self.assertIn(hit.rule,
                      ("menu-item", "preferences-arrival"))
        self.assertEqual(lines(hit), ["act b1"])

    def test_cheap_candidate_profile_edit(self):
        cands = cheap_snapshot_candidates([
            {"label": "プロファイルを編集", "kind": "btn"},
            {"label": "akua@fedora:~", "kind": "win"}])
        prefs = [c for c in cands if c.kind == "preferences"]
        self.assertEqual([c.label for c in prefs],
                         ["プロファイルを編集"])
        self.assertTrue(prefs[0].safe)


class ProfilePageExplore(unittest.TestCase):
    def test_profile_page_outranks_content_rows(self):
        # Arrived 設定 dialog on 外観 page: palette content
        # rows precede the page buttons in tree order; the
        # pack knows プロファイル is a dialog page holding
        # the login-shell row.
        dialog = Node("w1", "win", "設定", focused=True,
                      children=(
                          Node("b2", "btn", "Campbell"),
                          Node("c1", "chk", "Campbell",
                               checked=False),
                          Node("b13", "btn", "カスタムフォント"),
                          Node("c12", "chk",
                               "システムフォントを使用 (F)",
                               checked=False),
                          Node("b15", "btn", "外観",
                               focused=True),
                          Node("b16", "btn", "振る舞い"),
                          Node("b17", "btn", "ショートカット"),
                          Node("b18", "btn", "プロファイル"),
                          Node("v1", "scr", "", scroll=6699,
                               scroll_max=6699),
                          Node("b19", "btn", "閉じる")))
        pack = KnowledgePack(
            pack="ptyxis", app_name="ptyxis",
            dialog_pages=(DialogPageRule(
                "プロファイル",
                ("Login Shell", "ログインシェル"),
                (), "ターミナル,Terminal,Ptyxis",
                (("login shell",
                  ("Login Shell", "ログインシェル")),)),))
        hit = match_rule(
            TASK, Snapshot(rev=1, windows=(dialog,)),
            history=["native gtk-action:app.preferences@"
                     "org.gnome.Ptyxis/org/gnome/Ptyxis"],
            rule_history=["pack-gtk-action",
                          "gtk-action-settle"],
            packs=[pack])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(lines(hit), ["act b18"])


if __name__ == "__main__":
    unittest.main()


class PrefsFrameRetention(unittest.TestCase):
    def test_settings_frame_of_target_app_kept(self):
        # AZ trajectory: gtk-action opened the 設定 dialog
        # (frame role) but the runner title filter dropped
        # it; snapshot only ever showed the main window.
        from aios.atspi import convert

        def raw(role, name, children=(), states=()):
            return {"role": role, "name": name,
                    "states": list(states),
                    "children": list(children),
                    "actions": ["click"], "n_actions": 1}
        show = ("visible", "showing", "enabled",
                "sensitive")
        tree = [raw("application", "ptyxis", children=[
            raw("frame", "akua@fedora:~", states=show,
                children=[raw("push button",
                              "プロファイルを編集",
                              states=show)]),
            raw("frame", "設定", states=show, children=[
                raw("push button", "プロファイル",
                    states=show),
                raw("check box", "ログインシェル",
                    states=show)]),
        ])]
        snap, stats = convert(
            tree, app=("ptyxis", "ターミナル", "Terminal"),
            window_title=("Ptyxis", "ターミナル", "Terminal",
                          "akua@fedora"))
        labels = [n.label for n in snap.walk()]
        self.assertIn("プロファイル", labels)
        self.assertGreaterEqual(stats.dialog_windows_kept, 1)
