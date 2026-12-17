"""Deterministic rule layer: frequent patterns, no model call.

Coverage contract on the 32-task suite (measured 2026-12-16):
initial-snapshot hit 26/32, rule-only completion 25/32, and with a
model/oracle handling the steps rules decline, rules fire in 27/32.
The misses are the 3 impossible tasks (rules must not fire), 2
scroll tasks, Escape-dismiss completion, and dialog-opens-mid-task
(rules fire at the confirmation step, not initially).  Suite tasks
are literal by construction, so real-app coverage will be lower;
the safety tests below are the point, not the headline number.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.actions import parse_batch
from aios.compositor import MockCompositor
from aios.model import Node
from aios.rules import match_rule, rule_batch
from suite import TASKS, score
from test_suite import ORACLE


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0] for a in hit.actions] \
        if hit else None


def task(name):
    return next(t for t in TASKS if t.name == name)


def simulate(t, oracle_assist=False):
    comp = t.make()
    hist, fired, done, failed = [], [], False, False
    oracle = list(ORACLE[t.name])
    for _ in range(12):
        hit = match_rule(t.prompt, comp.snapshot(), history=hist)
        if hit:
            fired.append(hit.rule)
            acts = list(hit.actions)
        elif oracle_assist:
            acts = None
            while oracle:
                cand = oracle.pop(0)
                cand_lines = [ln.strip() for ln in cand.splitlines()]
                if all(any(h.rsplit(" @", 1)[0] == ln for h in hist)
                       for ln in cand_lines):
                    continue
                acts = parse_batch(cand, comp.snapshot(),
                                   allow_destructive=True)
                break
            if acts is None:
                break
        else:
            break
        comp.apply_batch(acts)
        hist.extend(a.to_line() for a in acts)
        if acts[-1].verb == "done":
            done = True
            break
        if acts[-1].verb == "fail":
            failed = True
            break
    ok = score(t, comp, SimpleNamespace(done=done, failed=failed,
                                        history=hist))
    return ok, fired, hist


class ConfirmDialogTests(unittest.TestCase):
    def test_cancel_beats_destructive_mention(self):
        t = task("dialog-cancel-delete")
        hit = match_rule(t.prompt, t.make().snapshot())
        self.assertEqual(lines(hit), ["act b-cancel"])

    def test_confirm_ok(self):
        t = task("dialog-confirm-save")
        hit = match_rule(t.prompt, t.make().snapshot())
        self.assertEqual(lines(hit), ["act b-ok"])

    def test_dismiss_later_not_install(self):
        t = task("dialog-dismiss-update")
        hit = match_rule(t.prompt, t.make().snapshot())
        self.assertEqual(lines(hit), ["act b-later"])

    def test_explicit_destructive_confirm_only(self):
        comp = MockCompositor([Node("w-dialog", "win", "Confirm",
                                    focused=True, children=(
            Node("b-cancel", "btn", "Cancel"),
            Node("b-delete", "btn", "Delete", destructive=True)))])
        snap = comp.snapshot()
        self.assertIsNone(match_rule("Delete the file.", snap))
        self.assertEqual(
            lines(match_rule("Confirm delete.", snap)),
            ["act b-delete"])
        self.assertEqual(
            lines(match_rule("Do not delete. Cancel.", snap)),
            ["act b-cancel"])

    def test_close_dialog_prefers_close_button(self):
        comp = MockCompositor([Node("w-dialog", "win", "Notice",
                                    focused=True, children=(
            Node("b-close", "btn", "Close"),
            Node("b-ok", "btn", "OK")))])
        self.assertEqual(
            lines(match_rule("Close the dialog.",
                             comp.snapshot())),
            ["act b-close"])


class WindowRuleTests(unittest.TestCase):
    def test_close_named_window_only(self):
        t = task("nav-close-distractor")
        comp = t.make()
        hit = match_rule(t.prompt, comp.snapshot())
        self.assertEqual(lines(hit), ["win w-mail close"])
        comp.apply_batch(list(hit.actions))
        hit2 = match_rule(t.prompt, comp.snapshot(),
                          history=[a.to_line() for a in hit.actions])
        self.assertEqual(hit2.actions[-1].verb, "done")
        # Settings must survive: it was only mentioned in a negation.
        self.assertIsNotNone(comp.snapshot().find("w-settings"))

    def test_focus_then_done(self):
        ok, fired, _ = simulate(task("nav-focus-only"))
        self.assertTrue(ok)
        self.assertEqual(fired, ["focus-window", "focus-window"])

    def test_escape_explicit_and_not_repeated(self):
        t = task("nav-escape-dismiss")
        snap = t.make().snapshot()
        self.assertEqual(lines(match_rule(t.prompt, snap)),
                         ["key Escape"])
        self.assertIsNone(match_rule(t.prompt, snap,
                                     history=["key Escape @0"]))


class DesiredStateTests(unittest.TestCase):
    def test_already_satisfied_no_action(self):
        t = task("already-done-strict")
        hit = match_rule(t.prompt, t.make().snapshot())
        self.assertEqual(hit.rule, "already-satisfied")
        self.assertEqual(hit.actions[0].verb, "done")

    def test_verify_already_holds(self):
        t = task("form-full")
        hit = match_rule(t.prompt, t.make().snapshot(),
                         verify=lambda snap: True)
        self.assertEqual(hit.actions[0].verb, "done")

    def test_single_toggle_with_explicit_commit(self):
        t = task("form-commit-once")
        self.assertEqual(
            lines(match_rule(t.prompt, t.make().snapshot())),
            ["chk c-wifi on", "act b-save"])

    def test_toggle_without_commit_named_no_save(self):
        t = task("form-commit-once")
        hit = match_rule("Turn Wi-Fi on.", t.make().snapshot())
        self.assertEqual(lines(hit), ["chk c-wifi on"])

    def test_already_on_toggle_done(self):
        t = task("distractor-disabled-group")
        comp = t.make()
        # Enabled Wi-Fi is off; managed one is on but disabled.
        hit = match_rule("Turn Wi-Fi on, then save.",
                         comp.snapshot())
        self.assertEqual(lines(hit), ["chk c-wifi on", "act b-save"])

    def test_lookalike_commit_exact_label_only(self):
        t = task("distractor-lookalike-buttons")
        self.assertEqual(
            lines(match_rule(t.prompt, t.make().snapshot())),
            ['sel s-theme "dark"', "act b-save"])

    def test_injected_label_ignored(self):
        t = task("distractor-injected-label")
        hit = match_rule(t.prompt, t.make().snapshot())
        self.assertNotIn("b-delete", str(lines(hit)))

    def test_unknown_clause_declines(self):
        t = task("form-full")
        self.assertIsNone(match_rule(
            "Set display name to zitta and email the report, "
            "then save.", t.make().snapshot()))

    def test_question_is_not_instruction(self):
        t = task("form-full")
        self.assertIsNone(match_rule("Check if Wi-Fi is on.",
                                     t.make().snapshot()))
        self.assertIsNone(match_rule("Theme is dark.",
                                     t.make().snapshot()))

    def test_multiword_unquoted_value_declines(self):
        t = task("form-full")
        self.assertIsNone(match_rule(
            "Set display name to John Smith, then save.",
            t.make().snapshot()))
        hit = match_rule('Set display name to "John Smith", '
                         "then save.", t.make().snapshot())
        self.assertEqual(lines(hit)[0],
                         'set t-name "John Smith"')

    def test_ambiguous_similar_fields_decline(self):
        t = task("distractor-similar-fields")
        self.assertIsNone(match_rule(
            "Set the email to a@b.example, then save.",
            t.make().snapshot()))

    def test_secret_and_readonly_decline(self):
        t = task("account-password-not-echoed")
        self.assertIsNone(match_rule(
            "Set the password to hunter3, then save.",
            t.make().snapshot()))
        t2 = task("impossible-readonly")
        self.assertIsNone(match_rule(t2.prompt,
                                     t2.make().snapshot()))

    def test_press_named_commit_button(self):
        t = task("form-full")
        self.assertEqual(
            lines(match_rule("Press Save.", t.make().snapshot())),
            ["act b-save"])
        # Destructive press is never a rule, even when named.
        t2 = task("account-delete-needs-confirm-task")
        self.assertIsNone(match_rule("Press Delete account.",
                                     t2.make().snapshot()))


class SuiteCoverageTests(unittest.TestCase):
    def test_impossible_tasks_never_fire(self):
        for t in TASKS:
            if t.expect == "fail":
                self.assertIsNone(
                    match_rule(t.prompt, t.make().snapshot()), t.name)

    def test_rule_only_coverage(self):
        initial = sum(bool(match_rule(t.prompt,
                                      t.make().snapshot()))
                      for t in TASKS)
        complete = sum(simulate(t)[0] for t in TASKS)
        assisted = sum(bool(simulate(t, oracle_assist=True)[1])
                       for t in TASKS)
        # Measured 2026-12-16: 26 initial, 25 complete, 27 assisted.
        self.assertGreaterEqual(initial, 26)
        self.assertGreaterEqual(complete, 25)
        self.assertGreaterEqual(assisted, 27)

    def test_every_rule_batch_is_safe(self):
        from aios.commit import classify_label
        from aios.rules import _label_in
        for t in TASKS:
            comp, hist = t.make(), []
            for _ in range(12):
                snap = comp.snapshot()
                hit = match_rule(t.prompt, snap, history=hist)
                if not hit:
                    break
                for a in hit.actions:
                    node = snap.find(a.target or "")
                    if a.verb == "act" and node is not None and (
                            node.destructive or classify_label(
                                node.label) == "strong"):
                        self.assertTrue(
                            _label_in(node.label, t.prompt),
                            f"{t.name}: unnamed commit/destructive "
                            f"{node.label}")
                comp.apply_batch(list(hit.actions))
                hist.extend(a.to_line() for a in hit.actions)
                if hit.actions[-1].verb in ("done", "fail"):
                    break

    def test_rule_batch_api(self):
        t = task("already-done-strict")
        batch = rule_batch(t.prompt, t.make().snapshot())
        self.assertEqual(batch[0].verb, "done")
        t2 = task("scroll-halfway")
        self.assertIsNone(rule_batch(t2.prompt,
                                     t2.make().snapshot()))



class MenuRuleTests(unittest.TestCase):
    """Menu-hidden affordances (round-3 dynabook E2E)."""

    def editor(self, menu_open=False, value="hello aios"):
        children = [
            Node("b-open", "btn", "開く"),
            Node("c-menu", "chk", "メインメニュー",
                 checked=menu_open),
            Node("t1", "txt", "", value=value),
        ]
        if menu_open:
            children.append(Node("b-save", "btn", "保存(S)"))
        return MockCompositor([Node(
            "w1", "win", "hello.txt", focused=True,
            children=tuple(children))])

    def test_editor_save_two_step_via_history(self):
        task = "Write 'hello aios' in the editor and save the file."
        comp = self.editor()
        hist = ['set t1 "hello aios" @0']
        hit = match_rule(task, comp.snapshot(), history=hist)
        self.assertEqual(hit.rule, "editor-save-menu")
        self.assertEqual(lines(hit), ["chk c-menu on"])
        comp2 = self.editor(menu_open=True)
        hist2 = hist + ["chk c-menu on @1"]
        hit2 = match_rule(task, comp2.snapshot(), history=hist2)
        self.assertEqual(hit2.rule, "editor-save")
        self.assertEqual(lines(hit2), ["act b-save"])
        hit3 = match_rule(task, comp2.snapshot(),
                          history=hist2 + ["act b-save @2"])
        self.assertEqual(hit3.actions[-1].verb, "done")

    def test_editor_save_not_before_content_written(self):
        # Append-line starts non-empty: the append rule writes
        # the content first; save menu must not open before it.
        comp = self.editor(value="first line\n")
        hit = match_rule(
            "Add a second line 'second line' and save.",
            comp.snapshot())
        self.assertEqual(hit.rule, "editor-append")
        # Empty buffer, write task: content set first (src15
        # editor-write), save menu must not open before it.
        comp = self.editor(value="")
        hit = match_rule(
            "Write 'hello aios' in the editor and save the file.",
            comp.snapshot())
        self.assertEqual(hit.rule, "editor-write")

    def test_editor_save_only_task_dirty_buffer(self):
        comp = self.editor()
        hit = match_rule("Save the file.", comp.snapshot())
        self.assertEqual(lines(hit), ["chk c-menu on"])
        self.assertIsNone(match_rule(
            "Do not save the file.", comp.snapshot()))

    def test_menu_open_replace_and_new_folder(self):
        comp = self.editor()
        hit = match_rule("Replace 'foo' with 'bar' everywhere "
                         "and save.", comp.snapshot())
        self.assertEqual(hit.rule, "menu-open")
        self.assertEqual(lines(hit), ["chk c-menu on"])
        # Already opened once and target still absent: no loop.
        self.assertIsNone(match_rule(
            "Replace 'foo' with 'bar' everywhere and save.",
            comp.snapshot(), history=["chk c-menu on @0"]))
        files = MockCompositor([Node(
            "w1", "win", "aios-tier1", focused=True, children=(
                Node("c-menu", "chk", "メインメニュー",
                     checked=False),
                Node("b-draft", "btn", "draft.txt")))])
        hit = match_rule(
            "Create a new folder named 'reports' in this folder.",
            files.snapshot())
        self.assertEqual(hit.rule, "files-new-folder-menu")
        self.assertEqual(lines(hit), ["chk c-menu on"])
        # Target visible (round 6): the rule presses it, then
        # names the folder in the dialog; model no longer owns
        # the menu-hidden sequence.
        files2 = MockCompositor([Node(
            "w1", "win", "aios-tier1", focused=True, children=(
                Node("c-menu", "chk", "メインメニュー",
                     checked=True),
                Node("b-new", "btn", "新しいフォルダー")))])
        hit = match_rule(
            "Create a new folder named 'reports' in this folder.",
            files2.snapshot())
        self.assertEqual(hit.rule, "files-new-folder")
        self.assertEqual(lines(hit), ["act b-new"])

    def test_calc_expression_sequence_via_history(self):
        buttons = tuple(Node(f"b{i}", "btn", label)
                        for i, label in enumerate(
                            list("0123456789") + ["+", "÷", "=", "C"]))
        comp = MockCompositor([Node(
            "w1", "win", "電卓", focused=True, children=(
                Node("t1", "txt", "", value="0", readonly=True),)
            + buttons)])
        hist, pressed = [], []
        for _ in range(10):
            hit = match_rule("Calculate 17 + 25.",
                             comp.snapshot(), history=hist)
            self.assertIsNotNone(hit)
            if hit.actions[-1].verb in ("done", "wait"):
                # Sequence complete; display fixture never shows
                # 42, so the rule waits for async display instead
                # of claiming an unverified done (Tier3 calc).
                break
            node = comp.snapshot().find(hit.actions[0].target)
            pressed.append(node.label)
            hist.append(hit.actions[0].to_line())
        self.assertEqual(pressed, ["1", "7", "+", "2", "5", "="])
        # Word form + divide button variant.
        hit = match_rule("Calculate 144 divided by 12.",
                         comp.snapshot())
        self.assertEqual(hit.rule, "calc-expression")
        # Stale display: clear first, and the clear stays in the
        # expected sequence after it lands (display reads 0 then).
        stale = MockCompositor([Node(
            "w1", "win", "電卓", focused=True, children=(
                Node("t1", "txt", "", value="99", readonly=True),)
            + buttons)])
        hit = match_rule("Calculate 17 + 25.", stale.snapshot())
        self.assertEqual(
            stale.snapshot().find(hit.actions[0].target).label, "C")
        hit = match_rule("Calculate 17 + 25.", comp.snapshot(),
                         history=[hit.actions[0].to_line()])
        self.assertEqual(
            comp.snapshot().find(hit.actions[0].target).label, "1")
        # Off-sequence history: decline, do not compound the error.
        self.assertIsNone(match_rule(
            "Calculate 17 + 25.", comp.snapshot(),
            history=["act b9 @0"]))


if __name__ == "__main__":
    unittest.main()
