"""Runtime commit-gate classification tests (aios/commit.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.commit import auto_gate_ids, classify_label, gate_for_subgoal
from aios.model import Node, Snapshot


def snap(*nodes):
    return Snapshot(rev=1, windows=(Node("w-main", "win", "Settings",
                                         children=tuple(nodes)),))


class TestClassify(unittest.TestCase):
    def test_strong_en_ja(self):
        for label in ("Save", "Apply", "Submit", "Save changes",
                      "保存", "適用する", "送信", "&Save", "保存して閉じる"):
            self.assertEqual(classify_label(label), "strong", label)

    def test_weak_not_auto_gated(self):
        for label in ("OK", "Yes", "Confirm", "はい", "次へ"):
            self.assertEqual(classify_label(label), "weak", label)

    def test_never_gate(self):
        for label in ("Cancel", "Close", "Back", "キャンセル", "閉じる"):
            self.assertEqual(classify_label(label), "never", label)

    def test_plain_buttons_ungated(self):
        for label in ("Wi-Fi", "Dark mode", "Account", ""):
            self.assertEqual(classify_label(label), "none", label)


class TestAutoGate(unittest.TestCase):
    def test_only_strong_enabled_buttons(self):
        s = snap(
            Node("b-save", "btn", "Save"),
            Node("b-cancel", "btn", "Cancel"),
            Node("b-ok", "btn", "OK"),
            Node("b-del", "btn", "Save", destructive=True),
            Node("b-off", "btn", "Apply", enabled=False),
            Node("l-save", "lnk", "Save"),
        )
        self.assertEqual(auto_gate_ids(s), frozenset({"b-save"}))

    def test_disabled_ancestor_excluded(self):
        s = snap(Node("g", "grp", "", enabled=False,
                      children=(Node("b-save", "btn", "Save"),)))
        self.assertEqual(auto_gate_ids(s), frozenset())

    def test_union_with_planner_gate_and_final_unlock(self):
        s = snap(Node("b-save", "btn", "Save"),
                 Node("b-ok", "btn", "OK"))
        self.assertEqual(
            gate_for_subgoal(s, {"b-ok"}, is_final=False),
            frozenset({"b-save", "b-ok"}))
        self.assertEqual(
            gate_for_subgoal(s, {"b-ok"}, is_final=True), frozenset())

    def test_planner_omits_gate_still_blocked(self):
        # The measured failure: planner returns no gate at all.
        s = snap(Node("b-save", "btn", "保存"))
        self.assertEqual(gate_for_subgoal(s, (), is_final=False),
                         frozenset({"b-save"}))


if __name__ == "__main__":
    unittest.main()
