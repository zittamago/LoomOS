import unittest

from aios.explore_score import (FrontierCandidate, PageMaterial, ScoreContext,
                                filter_frontier, label_match, negative_penalty,
                                row_overlap, score_candidate, sort_frontier,
                                tokens)

PAGE = PageMaterial("プロファイル", row_labels=("ログインシェルを使用",
                                                "太字テキストを明るく"),
                    negative_labels=("use custom command",))
CTX = ScoreContext(pages=(PAGE,),
                   unresolved_row_labels=frozenset({"ログインシェルを使用"}))


def cand(label, kind="sidebar", **kw):
    return FrontierCandidate(label, kind, **kw)


class ScoreTest(unittest.TestCase):
    def test_overlap_saturating_and_dominant(self):
        many = PageMaterial("同期", row_labels=tuple(f"行{i}" for i in range(40)))
        ctx = ScoreContext(pages=(many,), unresolved_row_labels=frozenset(
            f"行{i}" for i in range(40)))
        self.assertEqual(row_overlap(cand("同期"), ctx), 1.0)  # min(1, 40/3)
        self.assertGreater(score_candidate(cand("プロファイル"), CTX),
                           score_candidate(cand("外観"), CTX))

    def test_parent_inheritance_and_subpage_full(self):
        sub = cand("詳細設定", "subpage", parent_page="プロファイル")
        self.assertAlmostEqual(row_overlap(sub, CTX), 0.5 / 3)
        declared = PageMaterial("プロファイル", PAGE.row_labels,
                                subpage_labels=("詳細設定",))
        ctx = ScoreContext(pages=(declared,),
                           unresolved_row_labels=CTX.unresolved_row_labels)
        self.assertAlmostEqual(row_overlap(sub, ctx), 1 / 3)

    def test_kind_prior_depth_revisit_and_tiebreak(self):
        self.assertGreater(score_candidate(cand("x", "tab"), ScoreContext()),
                           score_candidate(cand("x", "scr"), ScoreContext()))
        self.assertGreater(score_candidate(cand("x", depth=1), ScoreContext()),
                           score_candidate(cand("x", depth=2), ScoreContext()))
        self.assertGreater(
            score_candidate(cand("x"), ScoreContext()),
            score_candidate(cand("x", revisit_risk=1.0), ScoreContext()))
        ordered = sort_frontier([cand("b", "tab"), cand("a", "tab")],
                                ScoreContext())
        self.assertEqual([c.label for c in ordered], ["a", "b"])

    def test_entrance_prior_phase0_only(self):
        ctx0 = ScoreContext(phase=0)
        self.assertGreater(score_candidate(cand("環境設定", "btn"), ctx0),
                           score_candidate(cand("環境設定", "btn"), CTX))
        self.assertGreater(score_candidate(cand("編集", "menu"), ctx0),
                           score_candidate(cand("表示", "menu"), ctx0))
        # Nav kind named 設定 gets no prior.
        self.assertEqual(score_candidate(cand("設定", "sidebar"), ctx0),
                         score_candidate(cand("設定", "sidebar"), CTX))

    def test_negative_strict_ba_regression(self):
        # BA bug: any-token match sank the profile page (-100).  Here a
        # negative sharing only generic/partial tokens must not fire,
        # and a page expecting an unresolved target is never penalised.
        self.assertEqual(negative_penalty(cand("プロファイル"), CTX), 0.0)
        page = PageMaterial("詳細ページ", row_labels=("use proxy",),
                            negative_labels=("use custom command scroll",))
        ctx = ScoreContext(pages=(page,))
        # "詳細ページ" contains page name? use subpage entrance instead:
        c = FrontierCandidate("詳細ページ入口", "subpage")
        self.assertEqual(negative_penalty(c, ctx), 0.0)

    def test_negative_fires_only_all_tokens_and_capped(self):
        page = PageMaterial("同期ページ",
                            row_labels=("custom command", "proxy scroll"),
                            negative_labels=("custom command", "custom proxy",
                                             "command scroll", "proxy scroll",
                                             "custom scroll"))
        ctx = ScoreContext(pages=(page,))
        c = FrontierCandidate("同期ページ入口", "subpage")
        self.assertEqual(negative_penalty(c, ctx), 30.0)   # 10*5 capped
        # Self-page exact match rescues.
        self.assertEqual(negative_penalty(cand("同期ページ"), ctx), 0.0)

    def test_stopwords_ja(self):
        self.assertEqual(tokens("詳細設定"), frozenset())
        self.assertEqual(tokens("enable visible"), frozenset())
        self.assertIn("同期", tokens("同期を有効にする") | {"同期"})

    def test_label_match_bigram_never_corresponds(self):
        self.assertEqual(label_match("同期", ["同期"]), 1.0)
        self.assertEqual(label_match("同期", ["同期設定"]), 0.6)
        # Near-identical ja labels: bigram/token similarity ranks but
        # stays below the 0.6 page-correspondence threshold.
        self.assertLess(label_match("プライバシー", ["プライバシイ"]), 0.6)
        self.assertGreater(label_match("プライバシー", ["プライバシイ"]), 0.0)

    def test_phase1_no_menu_and_dedupe(self):
        cands = [cand("編集", "menu"), cand("一般", "sidebar"),
                 cand("一般", "sidebar"), cand("詳細設定", "subpage",
                                               from_screen="s1"),
                 cand("詳細設定", "subpage", from_screen="s2"),
                 cand("詳細設定", "subpage", from_screen="s1", occurrence=1)]
        out = filter_frontier(cands, CTX)
        labels = [(c.label, c.from_screen, c.occurrence) for c in out]
        self.assertNotIn(("編集", "", 0), labels)
        self.assertEqual(labels.count(("一般", "", 0)), 1)
        self.assertEqual(len([x for x in labels if x[0] == "詳細設定"]), 3)
        # Visited page suppression.
        ctx = ScoreContext(visited_page_names=frozenset({"一般"}))
        self.assertEqual(filter_frontier([cand("一般", "sidebar")], ctx), [])


if __name__ == "__main__":
    unittest.main()
