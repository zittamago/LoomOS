import unittest

from aios.explore_funnel import FunnelStage, TaskRecord, classify_failure, summarize

FULL = dict(seed_candidates=1, arrived=True, dialog_rows_observed=5,
            target_label_observed=True, target_pressable=True,
            target_identified_uniquely=True, flip_changed_state=True)


class FunnelTest(unittest.TestCase):
    def test_each_stage(self):
        cases = [
            (TaskRecord(), "F0"),
            (TaskRecord(seed_candidates=1), "F1"),
            (TaskRecord(seed_candidates=1, arrived=True), "F2"),
            # rows observed but target label absent: F2 (spec table)
            (TaskRecord(seed_candidates=1, arrived=True,
                        dialog_rows_observed=5), "F2"),
            (TaskRecord(**{**FULL, "target_pressable": False}), "F3"),
            (TaskRecord(**{**FULL, "target_identified_uniquely": False}), "F4"),
            (TaskRecord(**{**FULL, "flip_changed_state": False}), "F5"),
            (TaskRecord(**FULL), "F6"),
            (TaskRecord(**FULL, verified=True), "pass"),
        ]
        for rec, want in cases:
            self.assertEqual(classify_failure(rec).value, want, rec)

    def test_f2_f3_boundary_present_not_pressable(self):
        # Label in snapshot + present_not_pressable record => F3,
        # even though siblings pressable / rows observed.
        rec = TaskRecord(seed_candidates=1, arrived=True,
                         dialog_rows_observed=5, target_label_observed=True,
                         present_not_pressable=True)
        self.assertEqual(classify_failure(rec), FunnelStage.F3)

    def test_native_and_already_satisfied_separate(self):
        recs = [TaskRecord(**FULL, verified=True),
                TaskRecord(route="native", verified=True),
                TaskRecord(route="already_satisfied", verified=True),
                TaskRecord(route="native"),
                TaskRecord()]
        s = summarize(recs)
        self.assertEqual(s.total_gui, 2)       # native/already excluded
        self.assertEqual(s.gui_pass, 1)
        self.assertEqual(s.native_pass, 1)
        self.assertEqual(s.native_fail, 1)
        self.assertEqual(s.already_satisfied_pass, 1)
        self.assertEqual(s.counts["F0"], 1)

    def test_denominators_are_survivors(self):
        recs = ([TaskRecord()] * 2
                + [TaskRecord(seed_candidates=1)] * 2
                + [TaskRecord(**FULL, verified=True)] * 4)
        s = summarize(recs)
        self.assertEqual(s.denominators["F0"], 8)
        self.assertEqual(s.denominators["F1"], 6)
        self.assertEqual(s.denominators["F2"], 4)
        self.assertAlmostEqual(s.conditional_fail_rate["F0"], 0.25)
        self.assertAlmostEqual(s.conditional_fail_rate["F1"], 2 / 6)

    def test_exclusive_and_family(self):
        recs = [TaskRecord(family="web"), TaskRecord(family="web", **FULL,
                                                     verified=True),
                TaskRecord(family="sysmon", seed_candidates=1)]
        s = summarize(recs)
        self.assertEqual(sum(s.counts.values()) + s.gui_pass, s.total_gui)
        self.assertEqual(s.by_family["web"].total_gui, 2)
        self.assertEqual(s.by_family["sysmon"].counts["F1"], 1)

    def test_empty(self):
        s = summarize([])
        self.assertEqual(s.total_gui, 0)
        self.assertEqual(s.conditional_fail_rate["F0"], 0.0)


if __name__ == "__main__":
    unittest.main()
