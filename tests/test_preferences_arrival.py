"""Post-AB preferences arrival + retention shapes.

AB (non-Settings apps) measured 1/8 both conditions; the
trajectory read showed arrival breaking at seams: toggle-noun
pressed Calculator f(x) (core "f" in "preferences"), Ctrl+,
burned on a loading-empty Software snapshot, Nautilus menu
cycling never tried Ctrl+H, Maps sel options absent, Ptyxis
prefs dialog titled 設定 triggered the GNOME-Settings wm
audible-bell native, and Text Editor tab buttons flood the
node cap ahead of the preferences dialog.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.atspi import convert  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402


def snap(*nodes, title="App"):
    return Snapshot(rev=1, windows=(
        Node("w1", "win", title, focused=True,
             children=nodes),))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


CALC = ("Turn on show thousands separator in the "
        "Calculator preferences.")


class Arrival(unittest.TestCase):
    def test_fx_not_toggle_noun_opens_main_menu(self):
        s = snap(
            Node("c4", "chk", "f(x)", checked=False),
            Node("c6", "chk", "メインメニュー", checked=False),
            Node("b1", "btn", "7"), title="電卓")
        hit = match_rule(CALC, s)
        self.assertEqual(hit.rule, "preferences-arrival")
        self.assertEqual(lines(hit), ["chk c6 on"])

    def test_exact_item_pressed_when_menu_open(self):
        s = snap(
            Node("c3", "chk", "メインメニュー", checked=True),
            Node("b16", "btn", "設定(R)"),
            Node("b9", "btn", "新しいウィンドウ(N)"),
            title="note.txt")
        hit = match_rule(
            "Turn on show line numbers in the Text Editor "
            "preferences.", s, history=["chk c3 on"])
        # menu-item owns the open-menu case; arrival is the
        # backup when its open-menu guard declines.
        self.assertIn(hit.rule,
                      ("menu-item", "preferences-arrival"))
        self.assertEqual(lines(hit), ["act b16"])

    def test_empty_snapshot_waits_not_burn_ctrl(self):
        s = snap(title="ソフトウェア")
        hit = match_rule(
            "Turn off download updates notifications in "
            "the Software preferences.", s)
        self.assertEqual(lines(hit), ["wait 1500"])

    def test_menu_open_without_item_escape_then_ctrl(self):
        s = snap(
            Node("c1", "chk", "メインメニュー", checked=True),
            Node("b2", "btn", "関数を追加"), title="電卓")
        hit = match_rule(CALC, s, history=["chk c1 on"])
        self.assertEqual(lines(hit), ["key Escape"])
        hit = match_rule(CALC, s,
                         history=["chk c1 on", "key Escape"])
        self.assertEqual(lines(hit), ["key ctrl+,"])

    def test_arrived_dialog_toggle_by_lexicon(self):
        prefs = Node("w2", "win", "設定", children=(
            Node("c5", "chk", "行番号を表示(L)",
                 checked=False),))
        main = Node("w1", "win", "note.txt", focused=True,
                    children=(Node("c3", "chk",
                                   "メインメニュー",
                                   checked=False),))
        hit = match_rule(
            "Turn on show line numbers in the Text Editor "
            "preferences.",
            Snapshot(rev=1, windows=(main, prefs)),
            history=["chk c3 on", "act b16"])
        self.assertEqual(lines(hit), ["chk c5 on"])

    def test_shutter_sound_lexicon(self):
        prefs = Node("w2", "win", "設定", children=(
            Node("c2", "chk", "シャッター音(S)",
                 checked=True),))
        main = Node("w1", "win", "カメラ", focused=True,
                    children=())
        hit = match_rule(
            "Turn off the shutter sound in the Camera "
            "preferences.",
            Snapshot(rev=1, windows=(main, prefs)))
        self.assertEqual(lines(hit), ["chk c2 off"])

    def test_hidden_files_ctrl_h(self):
        s = snap(Node("c5", "chk", "メインメニュー",
                      checked=False),
                 Node("b1", "btn", "ホーム"), title="ファイル")
        hit = match_rule("Turn on show hidden files in "
                         "Files.", s)
        self.assertEqual(hit.rule, "hidden-files-shortcut")
        self.assertEqual(lines(hit), ["key ctrl+h"])

    def test_sel_value_metric(self):
        prefs = Node("w2", "win", "設定", children=(
            Node("s1", "sel", "Measurement system",
                 value=""),))
        main = Node("w1", "win", "地図", focused=True,
                    children=())
        hit = match_rule(
            "Set the measurement system to metric in the "
            "Maps preferences.",
            Snapshot(rev=1, windows=(main, prefs)))
        self.assertEqual(hit.rule, "sel-value")
        self.assertEqual(lines(hit), ["sel s1 \"メートル法\""])

    def test_app_prefs_title_not_settings_native(self):
        # Ptyxis prefs dialog titled 設定 beside the terminal
        # window must not fire the wm audible-bell native.
        prefs = Node("w2", "win", "設定", focused=True,
                     children=(Node("b16", "btn", "振る舞い"),))
        main = Node("w1", "win", "akua@fedora:~",
                    children=())
        hit = match_rule(
            "Turn off the audible bell in the Terminal "
            "preferences.",
            Snapshot(rev=1, windows=(main, prefs)),
            history=["chk c2 on", "key ctrl+,"])
        self.assertTrue(
            hit is None or all(
                a.verb != "native" for a in hit.actions),
            f"native misfire: {lines(hit)}")


class Retention(unittest.TestCase):
    def _raw(self, role, name, children=(), states=None):
        return {"role": role, "name": name,
                "states": states or ["visible", "showing",
                                     "enabled", "sensitive"],
                "children": list(children), "n_actions": 1}

    def test_prefs_window_survives_node_cap(self):
        tabs = [self._raw("push button", "タブを閉じる")
                for _ in range(30)]
        main = self._raw("frame", "note.txt", tabs)
        prefs = self._raw("frame", "設定", [
            self._raw("check box", "行番号を表示(L)")])
        snapshot, stats = convert([main, prefs], rev=1,
                                  max_nodes=12,
                                  focus_only=False)
        labels = [n.label for w in snapshot.windows
                  for n in w.walk()]
        self.assertIn("行番号を表示(L)", labels)

    def test_duplicate_tab_close_capped(self):
        tabs = [self._raw("push button", "タブを閉じる")
                for _ in range(10)]
        main = self._raw("frame", "note.txt", tabs)
        snapshot, _ = convert([main], rev=1,
                              focus_only=False)
        closes = [n for w in snapshot.windows
                  for n in w.walk()
                  if n.label == "タブを閉じる"]
        self.assertLessEqual(len(closes), 3)


if __name__ == "__main__":
    unittest.main()
