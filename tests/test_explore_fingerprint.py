import unittest

from aios.explore_fingerprint import (Observation, fingerprint_similarity,
                                      is_variant, normalize_title,
                                      screen_fingerprint)

NAV = ("一般", "プライバシー", "外観")
ROWS = tuple(f"行{i}" for i in range(10))


def obs(**kw):
    base = dict(window_role="dialog", window_title="設定",
                nav_labels=NAV, row_labels=ROWS)
    return Observation(**{**base, **kw})


class FingerprintTest(unittest.TestCase):
    def test_order_independent_and_scroll_substate(self):
        a = obs()
        b = obs(nav_labels=tuple(reversed(NAV)),
                row_labels=tuple(reversed(ROWS)), scroll_band=3)
        self.assertEqual(screen_fingerprint(a), screen_fingerprint(b))

    def test_dynamic_title_nav_folded_row_digits_not(self):
        a = obs(window_title="設定 12:30", nav_labels=NAV + ("未読 3件",))
        b = obs(window_title="設定 9:05", nav_labels=NAV + ("未読 9件",))
        self.assertEqual(screen_fingerprint(a), screen_fingerprint(b))
        # Column rows stay distinct: no digit folding for plain rows.
        c = obs(row_labels=("列16を表示",))
        d = obs(row_labels=("列17を表示",))
        self.assertNotEqual(screen_fingerprint(c), screen_fingerprint(d))
        # Counter rows fold.
        e = obs(row_labels=("未読 3件",))
        f = obs(row_labels=("未読 9件",))
        self.assertEqual(screen_fingerprint(e), screen_fingerprint(f))

    def test_nav_or_row_change_distinguishes(self):
        self.assertNotEqual(screen_fingerprint(obs()),
                            screen_fingerprint(obs(nav_labels=NAV + ("同期",))))
        self.assertNotEqual(screen_fingerprint(obs()),
                            screen_fingerprint(obs(window_role="frame")))

    def test_normalize_title(self):
        self.assertEqual(normalize_title("Preferences…"), "preferences")
        self.assertEqual(normalize_title("設定(_P)"), "設定(p)")

    def test_variant_threshold_boundary(self):
        # 9/10 shared => Jaccard 0.9 exactly: variant.
        a = obs(nav_labels=(), row_labels=tuple(f"r{i}" for i in range(9)))
        b = obs(nav_labels=(), row_labels=tuple(f"r{i}" for i in range(10)))
        self.assertAlmostEqual(fingerprint_similarity(a, b), 0.9)
        self.assertTrue(is_variant(a, b))
        # Just below: 8/10 = 0.8, not a variant (small-screen 1-label
        # difference is a new screen; composite rule rejected).
        c = obs(nav_labels=(), row_labels=tuple(f"r{i}" for i in range(8)))
        self.assertFalse(is_variant(c, b))

    def test_variant_requires_role_title_and_nonempty(self):
        a, b = obs(), obs()
        self.assertTrue(is_variant(a, b))
        self.assertFalse(is_variant(obs(window_role=""), b))
        self.assertFalse(is_variant(obs(window_role="frame"), b))
        self.assertFalse(is_variant(obs(window_title="同期"), b))
        empty = obs(nav_labels=(), row_labels=())
        self.assertFalse(is_variant(empty, empty))   # exact fp only
        self.assertEqual(screen_fingerprint(empty), screen_fingerprint(empty))
        # Both empty titles: label set carries the evidence.
        self.assertTrue(is_variant(obs(window_title=""), obs(window_title="")))


if __name__ == "__main__":
    unittest.main()
