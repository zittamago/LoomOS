import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
import tier1_tasks as T  # noqa: E402


class Tier1DefsTest(unittest.TestCase):
    def test_count_and_unique(self):
        self.assertTrue(12 <= len(T.TASKS) <= 15)
        names = [t.name for t in T.TASKS]
        self.assertEqual(len(names), len(set(names)))
        apps = {t.app for t in T.TASKS}
        self.assertEqual(apps, {"settings", "editor", "files", "calculator"})

    def test_checks_on_fake_state(self):
        empty = {"gsettings": {}, "files": {}, "display": ""}
        for t in T.TASKS:
            self.assertIsInstance(t.check(empty), bool, t.name)
            self.assertFalse(t.check(empty), t.name)
        good = {"gsettings": {(T.IFACE, "color-scheme"): "'prefer-dark'"},
                "files": {"hello.txt": "hello aios\n"}, "display": "42"}
        by = {t.name: t for t in T.TASKS}
        self.assertTrue(by["settings-dark-theme"].check(good))
        self.assertTrue(by["editor-write-hello"].check(good))
        self.assertTrue(by["calc-17-plus-25"].check(good))

    def test_no_unexpanded_home_in_reset_or_launch(self):
        # launch argv is exec'd without a shell: a literal $HOME
        # would reach the app verbatim.
        self.assertTrue(os.path.isabs(T.TESTDIR))
        for t in T.TASKS:
            for s in list(t.reset) + list(t.launch):
                self.assertNotIn("$HOME", s, t.name)
                self.assertNotIn("~", s, t.name)
            for arg in t.launch[1:]:
                if "aios-tier1" in arg:
                    self.assertTrue(os.path.isabs(arg), (t.name, arg))

    def test_window_matcher_patterns_present(self):
        for t in T.TASKS:
            self.assertTrue(t.app_patterns, t.name)
            self.assertTrue(t.title_patterns, t.name)
        by = {t.name: t for t in T.TASKS}
        self.assertIn("hello.txt",
                      by["editor-write-hello"].title_patterns)
        self.assertIn("gnome-control-center",
                      by["settings-dark-theme"].app_patterns)

    def test_calc_probe_is_operator_button(self):
        by = {t.name: t for t in T.TASKS}
        div = by["calc-144-div-12"]
        self.assertEqual(div.target_label, "÷")
        self.assertIn("割り算", div.labels)
        # An alternative (localised) label satisfies L1/L2.
        self.assertEqual(
            T.attribute(div, ["割り算"], "btn b1 \"割り算\"",
                        False, False),
            "L3-decision")
        self.assertEqual(by["calc-17-plus-25"].target_label, "+")

    def test_clock_label_24h_alternatives(self):
        # Round 2 (dynabook): ja GNOME says 24時制, not 24時間.
        clock = {t.name: t for t in T.TASKS}["settings-clock-24h"]
        self.assertEqual(clock.target_label, "24時制")
        self.assertIn("24時間", clock.labels)
        self.assertEqual(
            T.attribute(clock, ["24時制"], 'btn b1 "24時制"',
                        False, False),
            "L3-decision")

    def test_settings_deep_link_panels_and_fallbacks(self):
        # Panel ids verified against gnome-control-center(1):
        # appearance is "background", datetime moved under
        # "system"; legacy ids + plain overview stay as fallbacks.
        by = {t.name: t for t in T.TASKS}
        expect = {
            "settings-dark-theme": "background",
            "settings-light-theme": "background",
            "settings-screen-blank-10m": "power",
            "settings-night-light-on": "display",
            "settings-clock-24h": "system",
            "settings-text-scaling-125": "universal-access",
        }
        for name, panel in expect.items():
            t = by[name]
            self.assertEqual(t.launch,
                             ("gnome-control-center", panel), name)
            self.assertEqual(t.launches[0], t.launch, name)
            self.assertEqual(t.launches[-1],
                             ("gnome-control-center",), name)
        self.assertIn(("gnome-control-center", "appearance"),
                      by["settings-dark-theme"].launch_fallbacks)
        self.assertIn(("gnome-control-center", "datetime"),
                      by["settings-clock-24h"].launch_fallbacks)
        for t in T.TASKS:
            if t.app == "settings":
                self.assertTrue(t.launch_fallbacks, t.name)


    def test_substring_raw_probe(self):
        # Round-3 dry-run: mnemonic suffixes / qualifiers in real
        # GNOME names must not misattribute a present target to L1.
        by = {t.name: t for t in T.TASKS}
        dark = by["settings-dark-theme"]
        self.assertTrue(T.probe_present(dark, ["デフォルト", "ダーク(R)"]))
        self.assertEqual(
            T.attribute(dark, ["ダーク(R)"], 'btn b1 "ダーク(R)"',
                        False, False),
            "L3-decision")
        clock = by["settings-clock-24h"]
        self.assertTrue(T.probe_present(clock, ["24時制(2)"]))
        rename = by["files-rename-file"]
        self.assertTrue(T.probe_present(
            rename, ["draft.txt. ファイル"]))
        self.assertFalse(T.probe_present(dark, ["ライト", ""]))
        self.assertFalse(T.probe_present(dark, []))
        self.assertFalse(T.probe_present(dark, None))

    def test_attribution(self):
        t = T.TASKS[0]
        self.assertEqual(T.attribute(t, [], "", False, False),
                         "L1-observation")
        self.assertEqual(T.attribute(t, [t.target_label], "", False, False),
                         "L2-pruning")
        self.assertEqual(T.attribute(t, [t.target_label], t.target_label,
                                     False, False), "L3-decision")
        self.assertEqual(T.attribute(t, [t.target_label], t.target_label,
                                     True, False), "L4-execution")


if __name__ == "__main__":
    unittest.main()
