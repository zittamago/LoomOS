"""Tests for aios.bilingual offline .mo reverse-translation."""
import unittest

from aios.bilingual import (
    has_japanese,
    is_english_task,
    match_option_label,
    strip_mnemonic,
    translate_label,
)


class BilingualTest(unittest.TestCase):
    def test_strip_mnemonic(self):
        self.assertEqual(strip_mnemonic("サムネイルを表示(T)"), "サムネイルを表示")
        self.assertEqual(strip_mnemonic("サムネイルを表示(_T)"), "サムネイルを表示")
        self.assertEqual(strip_mnemonic("_Appearance"), "Appearance")
        self.assertEqual(strip_mnemonic("見る（S）"), "見る")

    def test_language_detection(self):
        self.assertTrue(has_japanese("設定"))
        self.assertFalse(has_japanese("Settings"))
        self.assertTrue(is_english_task("Set the clock format to 12h."))
        self.assertFalse(is_english_task("時計を12時間表示にして"))

    def test_translate_label(self):
        cat = {
            "システム": "System",
            "サムネイルを表示": "Show Thumbnails",
            "ホーム": "Home",
            "パスワード": "Password",
            "しない": "Never",
            "スペース": "Spaces",
        }
        self.assertEqual(translate_label("システム", catalog=cat), "System")
        self.assertEqual(
            translate_label("サムネイルを表示(T)", catalog=cat),
            "Show Thumbnails",
        )
        self.assertEqual(translate_label("ホーム ホーム", catalog=cat), "Home")
        self.assertEqual(
            translate_label("パスワード(A) パスワード(A)", catalog=cat),
            "Password",
        )
        self.assertIsNone(translate_label("Already English", catalog=cat))

    def test_match_option_label(self):
        cat = {
            "このデバイスのみ": "On This Computer Only",
            "すべてのファイル": "All Files",
            "しない": "Never",
            "スペース": "Spaces",
            "タブ": "Tabs",
        }
        opts = ("このデバイスのみ", "すべてのファイル", "しない")
        self.assertEqual(match_option_label("しない", opts, catalog=cat), "しない")
        self.assertEqual(match_option_label("Never", opts, catalog=cat), "しない")
        self.assertEqual(match_option_label("never", opts, catalog=cat), "しない")
        self.assertEqual(match_option_label("All Files", opts, catalog=cat), "すべてのファイル")
        self.assertEqual(
            match_option_label("space", ("スペース", "タブ"), catalog=cat),
            "スペース",
        )
        # Ambiguous match returns None
        self.assertIsNone(
            match_option_label("a", ("alpha", "beta"), catalog={})
        )

    def test_reverse_dns_and_token_app_matching(self):
        from aios.bilingual import _compact_id, _meaningful_tokens, _norm_app_hints
        self.assertEqual(_compact_id("org.gnome.Weather"), "orggnomeweather")
        self.assertEqual(_meaningful_tokens("org.gnome.Weather"), ("weather",))
        self.assertEqual(_meaningful_tokens("gnome-system-monitor"), ("system", "monitor"))
        hints = _norm_app_hints(["org.gnome.Weather", "天気"], fallback_catalog={"天気": "Weather"})
        self.assertIn("org.gnome.weather", hints)
        self.assertIn("weather", hints)


if __name__ == "__main__":
    unittest.main()
