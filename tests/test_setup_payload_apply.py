import json, unittest
from aios.setup_apply import apply_cloud_pack, parse_cloud_pack
from aios.setup_pack import KnowledgePack, LiteralGate, PackError
from aios.setup_payload import (assert_redacted, build_payload,
                                payload_json, scrub_label)

RAW = [{"role": "application", "name": "gnome-control-center", "children": [
    {"role": "frame", "name": "設定 /home/akua/docs", "states": ["showing"],
     "children": [
        {"role": "entry", "name": "名前", "value": "zitta-secret-name",
         "states": ["showing", "enabled"], "children": []},
        {"role": "password text", "name": "パスワード", "value": "hunter2",
         "states": ["showing"], "children": []},
        {"role": "combo box", "name": "テーマ", "value": "dark",
         "options": ["light", "dark"], "states": ["showing"],
         "children": []},
        {"role": "push button", "name": "保存 akua@example.com",
         "states": ["showing", "enabled"], "children": [],
         "evil_field": "drop me"},
        {"role": "label", "name": "x" * 200, "children": []}]}]}]

DRAFT = KnowledgePack(pack="gnome-settings",
                      app_name="gnome-control-center",
                      gates=(LiteralGate(commit_labels=("保存",)),))

class PayloadTest(unittest.TestCase):
    def test_redaction(self):
        p = build_payload(RAW, DRAFT, app_version="45.1")
        blob = payload_json(p)
        assert_redacted(p, ["zitta-secret-name", "hunter2", "/home/akua",
                            "akua@example.com", "evil_field", "drop me"])
        self.assertEqual(p["schema"], 1)
        self.assertGreater(p["size_bytes"], 0)
        self.assertEqual(p["est_tokens"], p["size_bytes"] // 4)
        # structure survives: roles, capped labels, has_value, options
        self.assertIn('"has_value":true', blob)
        self.assertIn('"secret":true', blob)
        self.assertIn('"option_count":2', blob)
        self.assertNotIn("x" * 41, blob)
        self.assertEqual(p["draft_pack"]["pack"], "gnome-settings")

    def test_scrub(self):
        self.assertEqual(scrub_label("a /home/u/f.txt b"), "a <path> b")
        self.assertIn("<url>", scrub_label("see https://x.example/y"))
        self.assertLessEqual(len(scrub_label("y" * 100)), 40)

class ApplyTest(unittest.TestCase):
    def test_accept_good_pack(self):
        good = DRAFT.to_dict(); good["version"] = "0.2.0"
        r = apply_cloud_pack(json.dumps(good), DRAFT, lambda _: 31, 31)
        self.assertTrue(r.accepted)
        self.assertEqual(r.pack.version, "0.2.0")

    def test_reject_identity_and_code(self):
        for mutate in (
                lambda d: d.update(pack="other-app"),
                lambda d: d.update(version="0.0.1"),
                lambda d: d.update(app_name="evil; rm -rf"),
                lambda d: d.update(unknown=1)):
            bad = DRAFT.to_dict(); mutate(bad)
            r = apply_cloud_pack(bad, DRAFT, lambda _: 31, 31)
            self.assertFalse(r.accepted, bad)

    def test_reject_regression_keeps_draft(self):
        good = DRAFT.to_dict(); good["version"] = "0.2.0"
        r = apply_cloud_pack(good, DRAFT, lambda _: 20, 31)
        self.assertFalse(r.accepted)
        self.assertIsNone(r.pack)
        self.assertIn("draft kept", r.reason)

    def test_parse_bounds(self):
        with self.assertRaises(PackError):
            parse_cloud_pack("{not json")
        with self.assertRaises(PackError):
            parse_cloud_pack("x" * 300_000)

if __name__ == "__main__":
    unittest.main()
