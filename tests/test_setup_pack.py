import json, tempfile, unittest
from pathlib import Path
from aios.setup_pack import (KnowledgePack, LiteralGate, PackError,
                             load_pack, regression_gate, save_pack,
                             validate_pack)
import sys
sys.path.insert(0, "eval")
from setup_probe import draft_pack, inventory

RAW = [{"role": "application", "name": "gnome-control-center", "children": [
    {"role": "frame", "name": "設定", "children": [
        {"role": "push button", "name": "Wi-Fi", "children": []},
        {"role": "push button", "name": "保存", "children": []},
        {"role": "entry", "name": "名前", "children": []},
        {"role": "check box", "name": "同期", "children": []}]}]}]

class SetupPackTest(unittest.TestCase):
    def test_roundtrip(self):
        p = KnowledgePack(pack="gnome-settings", app_name="gnome-control-center",
                          gates=(LiteralGate(commit_labels=("保存",)),))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "p.json"; save_pack(p, f)
            self.assertEqual(load_pack(f), p)
    def test_rejects_unknown_and_code(self):
        for bad in ({"pack": "x", "evil": 1},
                    {"pack": "x", "app_name": "a; rm -rf"},
                    {"pack": "Bad Id"},
                    {"pack": "x", "affordances": [{"kind": "btn", "verbs": ["exec"]}]}):
            with self.assertRaises(PackError):
                validate_pack(bad)
    def test_probe_draft(self):
        inv = inventory(RAW)
        self.assertEqual(inv[0]["commit_labels"], ["保存"])
        pack = draft_pack(inv[0])
        self.assertEqual(pack.pack, "gnome-control-center")
        self.assertTrue(pack.affordances)
    def test_gate(self):
        p = KnowledgePack(pack="x")
        self.assertTrue(regression_gate(p, lambda _: 31, 31).ok)
        self.assertFalse(regression_gate(p, lambda _: 20, 31).ok)

if __name__ == "__main__":
    unittest.main()

class DriverTest(unittest.TestCase):
    def test_drivers_classified_and_validated(self):
        from setup_probe import drivers_for
        self.assertEqual(drivers_for("vivaldi")[0].driver, "cdp-chromium")
        self.assertEqual(drivers_for("soffice")[0].driver, "uno-libreoffice")
        self.assertEqual(drivers_for("gnome-control-center")[0].driver, "native-gnome")
        self.assertEqual(drivers_for("unknown-app")[0].driver, "at-spi-gtk")
        with self.assertRaises(PackError):
            validate_pack({"pack": "x", "drivers": [{"driver": "shell"}]})
