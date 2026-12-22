"""Practicality eval: scripted-model solvability for every
condition, patch/rollback mechanics, and the hybrid-oracle
upper-bound labelling.  No real model, no network."""
import gc
import sys
import tempfile
import unittest
import weakref
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

import run_practical as rp
from aios.actions import ActionError, parse as parse_action
from aios.agent import run_task
from aios.orchestrator import validate_memo

BOGUS = lambda p, g: "bogus"  # noqa: E731


def oracle_model(task):
    if task.category == "coding":
        return lambda p, g: task.coding.oracle_patch
    script = iter(task.oracle_actions)
    return lambda p, g: next(script, 'done "ok"')


def models_for(condition, task):
    if condition == "3b-alone":
        return {"3b": oracle_model(task), "7b": BOGUS}
    if condition == "7b-alone":
        return {"3b": BOGUS, "7b": oracle_model(task)}
    if condition in ("escalation-3b-7b", "rules-v3"):
        return {"3b": BOGUS, "7b": oracle_model(task)}
    if condition == "practical-v2":
        # Routing proof: the wrong model is bogus, so solving
        # requires compound/coding to start on 7B and artifact
        # to start on 3B.
        if task.category == "artifact":
            return {"3b": oracle_model(task), "7b": BOGUS}
        return {"3b": BOGUS, "7b": oracle_model(task)}
    oracle = oracle_model(task)
    # Hybrid: local models fail until the advisor memo appears
    # in the prompt, then execute it perfectly -- the scripted
    # upper-bound shape.
    hybrid = lambda p, g: oracle(p, g) if "Advisor memo" in p \
        else "bogus"  # noqa: E731
    return {"3b": hybrid, "7b": hybrid}


class TaskShapeTests(unittest.TestCase):
    def test_12_tasks_three_categories(self):
        self.assertEqual(len(rp.TASKS), 12)
        self.assertEqual(len({t.name for t in rp.TASKS}), 12)
        cats = {}
        for t in rp.TASKS:
            cats[t.category] = cats.get(t.category, 0) + 1
            self.assertGreaterEqual(len(t.subgoals), 2, t.name)
            if t.category == "compound":
                self.assertGreaterEqual(len(t.subgoals), 3, t.name)
        self.assertEqual(cats, {"compound": 4, "artifact": 4,
                                "coding": 4})

    def test_oracle_memos_pass_memo_contract(self):
        for t in rp.TASKS:
            memo = validate_memo(t.oracle_memo, 400)
            self.assertTrue(memo.ok, f"{t.name}: {memo.reason}")
            self.assertLessEqual(memo.est_output_tokens, 400)

    def test_coding_repos_fail_before_patch(self):
        for t in rp.TASKS:
            if t.category != "coding":
                continue
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                rp._write_repo(root, t.coding.files)
                ok, out, runner = rp.verify_repo(root)
                self.assertFalse(ok, f"{t.name} passes unpatched")
                self.assertIn(runner,
                              ("pytest", "unittest-fallback"))


class ConditionSolvabilityTests(unittest.TestCase):
    def test_every_condition_solves_every_task_scripted(self):
        for cond in rp.CONDITIONS:
            for task in rp.TASKS:
                with self.subTest(cond=cond, task=task.name):
                    row = rp.run_one(task, cond,
                                     models_for(cond, task))
                    self.assertTrue(
                        row["ok"],
                        f"{cond} {task.name}: {row['history']}")
                    self.assertEqual(row["subgoals_done"],
                                     row["subgoals_total"])
                    for key in ("wall_s", "decodes", "tokens_in",
                                "tokens_out", "tokens_total",
                                "retries", "rollbacks",
                                "rule_steps", "advisor_calls"):
                        self.assertIn(key, row)

    def test_hybrid_rows_labelled_upper_bound(self):
        task = rp.TASKS[0]
        row = rp.run_one(task, "hybrid-oracle",
                         models_for("hybrid-oracle", task))
        self.assertTrue(row["ok"])
        self.assertEqual(row["advisor_calls"], 1)
        self.assertEqual(row["advisor_source"], "scripted-oracle")
        self.assertTrue(row["upper_bound"])
        self.assertGreater(row["advisor_tokens_in"], 0)
        self.assertLessEqual(row["advisor_tokens_in"], 1500)
        self.assertLessEqual(row["advisor_tokens_out"], 400)
        summary = rp.summarize([row])
        self.assertTrue(summary["hybrid-oracle"]["upper_bound"])

    def test_hybrid_advisor_not_called_when_local_succeeds(self):
        task = rp.TASKS[0]
        models = {"3b": oracle_model(task), "7b": BOGUS}
        row = rp.run_one(task, "hybrid-oracle", models)
        self.assertTrue(row["ok"])
        self.assertEqual(row["advisor_calls"], 0)

    def test_escalation_retries_and_rules_steps(self):
        task = next(t for t in rp.TASKS
                    if t.name == "artifact-settings-json")
        esc = rp.run_one(task, "escalation-3b-7b",
                         models_for("escalation-3b-7b", task))
        self.assertTrue(esc["ok"])
        self.assertEqual(esc["retries"], 1)
        self.assertEqual(esc["rule_steps"], 0)
        rules = rp.run_one(task, "rules-v3",
                           models_for("rules-v3", task))
        self.assertTrue(rules["ok"])
        self.assertGreaterEqual(rules["rule_steps"], 1)


class CodingMechanicsTests(unittest.TestCase):
    def setUp(self):
        self.task = next(t for t in rp.TASKS
                         if t.category == "coding")

    def test_patch_parser_and_apply(self):
        patches = rp.parse_patches(self.task.coding.oracle_patch)
        self.assertEqual(len(patches), 1)
        self.assertEqual(rp.parse_patches("no patch here"), [])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rp._write_repo(root, self.task.coding.files)
            rp.apply_patches(root, patches,
                             {"paging.py"})
            ok, _, _ = rp.verify_repo(root)
            self.assertTrue(ok)

    def test_patch_rejects_test_edit_and_bad_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rp._write_repo(root, self.task.coding.files)
            with self.assertRaises(ValueError):
                rp.apply_patches(
                    root,
                    rp.parse_patches(rp._patch(
                        "test_paging.py", "x", "y")),
                    {"paging.py"})
            with self.assertRaises(ValueError):
                rp.apply_patches(
                    root,
                    rp.parse_patches(rp._patch(
                        "paging.py", "not present", "y")),
                    {"paging.py"})

    def test_retry_rolls_back_failed_patch(self):
        calls = {"n": 0}
        bad = rp._patch("paging.py",
                        "    start = page * per_page",
                        "    start = 0")
        def flaky(prompt, grammar):
            calls["n"] += 1
            return bad if calls["n"] == 1 \
                else self.task.coding.oracle_patch
        row = rp.run_one(self.task, "3b-alone",
                         {"3b": flaky, "7b": BOGUS})
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["retries"], 1)
        self.assertGreaterEqual(row["rollbacks"], 1)

    def test_three_failures_then_hybrid_memo_rescues(self):
        row = rp.run_one(self.task, "hybrid-oracle",
                         models_for("hybrid-oracle", self.task))
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["advisor_calls"], 1)
        self.assertEqual(row["decodes"], 4)   # 3 local + 1 post
        self.assertEqual(row["retries"], 3)

    def test_total_failure_leaves_no_success_claim(self):
        row = rp.run_one(self.task, "3b-alone",
                         {"3b": BOGUS, "7b": BOGUS})
        self.assertFalse(row["ok"])
        self.assertEqual(row["decodes"], rp.MAX_CODING_ATTEMPTS)
        self.assertEqual(row["retries"],
                         rp.MAX_CODING_ATTEMPTS - 1)


class RepeatOracleActTests(unittest.TestCase):
    """Regression (7820 practical run): a repeated act must
    never crash the runner.  compound-mail-attach-send died
    with RUNNER-ERROR duplicate node id 'w-mail' (decodes=0)
    when the model repeated act b-open-report.  Repeating an
    act whose node left the screen may raise ActionError --
    the agent's handled error path -- but nothing else, and
    the task must still be in its solved state afterwards."""

    def test_repeat_every_oracle_act_twice_no_crash(self):
        for task in rp.TASKS:
            if task.category == "coding":
                continue
            with self.subTest(task=task.name), \
                    tempfile.TemporaryDirectory() as td:
                root = Path(td)
                comp = task.make(root)
                for batch in task.oracle_actions:
                    for line in batch.splitlines():
                        for _ in range(2):
                            try:
                                comp.apply(parse_action(
                                    f"{line} "
                                    f"@{comp.snapshot().rev}"))
                            except ActionError:
                                pass  # node gone: handled path
                            ids = [n.id for n in
                                   comp.snapshot().walk()]
                            self.assertEqual(len(ids), len(set(ids)))
                self.assertTrue(task.check(comp, root, []),
                                task.name)

    def test_mail_repeated_open_send_confirm_idempotent(self):
        task = next(t for t in rp.TASKS
                    if t.name == "compound-mail-attach-send")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            comp = task.make(root)

            def do(line):
                comp.apply(parse_action(
                    f"{line} @{comp.snapshot().rev}"))
                ids = [w.id for w in comp.snapshot().windows]
                self.assertEqual(len(ids), len(set(ids)), line)
                return ids

            do("act b-open-report")
            do("act b-open-notes")     # replace, wrong attach
            self.assertEqual(comp.data["attachment"], "notes.txt")
            do("act b-open-report")    # replace again
            self.assertEqual(comp.data["attachment"],
                             "report.csv")
            do('set t-to "ana@example.com"')
            do('set t-subject "Weekly report"')
            do('set t-body "Attached."')
            do("act b-send")
            do("act b-send")           # replace w-confirm
            # Re-opening drops the pending confirm dialog.
            ids = do("act b-open-report")
            self.assertNotIn("w-confirm", ids)
            do('set t-to "ana@example.com"')
            do('set t-subject "Weekly report"')
            do('set t-body "Attached."')
            do("act b-send")
            do("act b-confirm")
            with self.assertRaises(ActionError):
                do("act b-confirm")    # dialog gone, no crash
            self.assertTrue(task.check(comp, root, []))


class PracticalV2Tests(unittest.TestCase):
    def test_v2_registered(self):
        self.assertIn("practical-v2", rp.CONDITIONS)
        self.assertIn("practical-v2", rp.CONDITION_INFO)
        self.assertEqual(rp._coding_attempts("practical-v2"),
                         ["7b", "7b", "7b"])

    def test_v2_routing_labels_and_no_retry_on_success(self):
        cases = {"compound-onboarding-wizard":
                 ("v2-compound7b", "7b", "3b"),
                 "artifact-settings-json":
                 ("v2-simple3b", "3b", "7b"),
                 "coding-pagination-offbyone":
                 ("v2-coding7b-1", "7b", "3b")}
        for name, (label, model_key, other) in cases.items():
            task = next(t for t in rp.TASKS if t.name == name)
            calls = {"3b": 0, "7b": 0}
            oracle = oracle_model(task)

            def counting(key):
                def fn(p, g):
                    calls[key] += 1
                    return oracle(p, g)
                return fn
            row = rp.run_one(task, "practical-v2",
                             {"3b": counting("3b"),
                              "7b": counting("7b")})
            self.assertTrue(row["ok"], f"{name}: {row['history']}")
            self.assertEqual(
                [(s["label"], s["model"]) for s in row["segments"]],
                [(label, model_key)], name)
            self.assertEqual(row["retries"], 0, name)
            self.assertEqual(row["rollbacks"], 0, name)
            self.assertEqual(calls[other], 0, name)

    def test_v2_compound_clean_slate_after_corruption(self):
        task = next(t for t in rp.TASKS
                    if t.name == "compound-onboarding-wizard")
        oracle = iter(task.oracle_actions)
        prompts, state = [], {"n": 0}

        def model7b(prompt, grammar):
            prompts.append(prompt)
            if "do not repeat its exact action sequence" in prompt:
                return next(oracle, 'done "ok"')
            state["n"] += 1
            if state["n"] == 1:
                # Corrupt the fields and try to advance.  The
                # weak-transition gate now rejects that Next
                # (wrong values stay on Profile, recoverable
                # in place), so the segment fails on the bogus
                # replies that follow; the retry must still be
                # clean-slate, not a mid-state handover.
                return ('set t-name "CORRUPT-XYZ"\n'
                        'set t-city "nowhere"\n'
                        "act b-next-profile")
            return "bogus"

        row = rp.run_one(task, "practical-v2",
                         {"3b": BOGUS, "7b": model7b})
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["retries"], 1)
        self.assertEqual(row["rollbacks"], 1)
        self.assertEqual([s["label"] for s in row["segments"]],
                         ["v2-compound7b", "v2-clean-slate7b"])
        self.assertFalse(row["segments"][0]["done"])
        self.assertTrue(row["segments"][1]["done"])
        retry_prompts = [p for p in prompts
                         if "do not repeat" in p]
        self.assertTrue(retry_prompts)
        for p in retry_prompts:
            # Ban summary present, one line, verb+target only;
            # the full failed history (with its values) is
            # never passed to the retry model.
            ban = [ln for ln in p.splitlines()
                   if "do not repeat" in ln]
            self.assertEqual(len(ban), 1)
            self.assertIn("set t-name", ban[0])
            # The gated Next never applied, so it is not in
            # the applied-action history the ban summarises.
            self.assertNotIn("act b-next-profile", ban[0])
            self.assertNotIn("CORRUPT-XYZ", p)
            self.assertNotIn("nowhere", p)

    def test_v2_artifact_clean_slate_recreates_root(self):
        task = next(t for t in rp.TASKS
                    if t.name == "artifact-rename-archive")
        oracle = iter(task.oracle_actions)
        prompts, state = [], {"n": 0}

        def model3b(prompt, grammar):
            state["n"] += 1
            if state["n"] == 1:
                # draft.txt renamed away: the oracle script
                # can only succeed if root is cleared and
                # make() recreates draft.txt.
                return 'set t-new-name "wrong.txt"\nact b-rename'
            return "bogus"

        def model7b(prompt, grammar):
            prompts.append(prompt)
            return next(oracle, 'done "ok"')

        row = rp.run_one(task, "practical-v2",
                         {"3b": model3b, "7b": model7b})
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual((row["retries"], row["rollbacks"]),
                         (1, 1))
        self.assertEqual(
            [(s["label"], s["model"]) for s in row["segments"]],
            [("v2-simple3b", "3b"), ("v2-clean-slate7b", "7b")])
        self.assertTrue(prompts)
        for p in prompts:
            self.assertIn("do not repeat", p)
            self.assertNotIn("wrong.txt", p)

    def test_v2_coding_7b_compressed_with_rollback(self):
        task = next(t for t in rp.TASKS
                    if t.name == "coding-pagination-offbyone")
        bad = rp._patch("paging.py",
                        "    start = page * per_page",
                        "    start = 0")
        prompts, calls = [], {"n": 0}

        def flaky(prompt, grammar):
            prompts.append(prompt)
            calls["n"] += 1
            return bad if calls["n"] == 1 \
                else task.coding.oracle_patch

        row = rp.run_one(task, "practical-v2",
                         {"3b": BOGUS, "7b": flaky})
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(
            [(s["label"], s["model"]) for s in row["segments"]],
            [("v2-coding7b-1", "7b"), ("v2-coding7b-2", "7b")])
        self.assertEqual(row["retries"], 1)
        self.assertGreaterEqual(row["rollbacks"], 1)
        for p in prompts:
            # Tier-0 compressed context, not the raw dump.
            self.assertIn("ERROR (core):", p)
            self.assertNotIn("FAILING TEST OUTPUT:", p)

    def test_ban_line_is_one_lossy_line(self):
        ban = rp._ban_line(
            ['set t-name "secret-value" @0',
             'set t-name "secret-value" @1',
             "act b-next @2", 'done "ok" @3', "wait 500 @4"])
        self.assertNotIn("\n", ban)
        self.assertNotIn("secret-value", ban)
        self.assertIn("set t-name -> act b-next -> done", ban)
        long_ban = rp._ban_line(
            [f"act b-{i} @{i}" for i in range(40)])
        self.assertNotIn("\n", long_ban)
        self.assertIn("(+24 more)", long_ban)
        self.assertIn("without applying any action",
                      rp._ban_line([]))


class CalendarInviteGateTests(unittest.TestCase):
    """Regression (practical-v2, 7820): compound-calendar-invite
    failed both segments 0/3.  Two deterministic traps, both
    reproduced scripted here: (1) Next is a weak button, so it
    was ungated -- pressing it with empty/wrong event fields
    stored them and landed on Guests, where Create's exact
    postcondition gate then rejected forever with no way back;
    (2) key was the only uncontained escape in the mock (a
    no-op verb), so repeated key Enter died on the loop
    breaker without pressing Next.  Fixes: weak-transition
    gate against the task's stage predicate (bare Next is
    grammar-undecodable until the fields are right, and
    apply-time rejected otherwise) and no key verb offered
    by the mock compositor."""

    def setUp(self):
        self.task = next(t for t in rp.TASKS
                         if t.name == "compound-calendar-invite")

    def _run_script(self, script):
        grammars = []
        replies = iter(script)

        def model7b(prompt, grammar):
            grammars.append(grammar)
            return next(replies, 'done "ok"')

        row = rp.run_one(self.task, "practical-v2",
                         {"3b": BOGUS, "7b": model7b})
        return row, grammars

    def test_next_before_fields_gated_then_recovers(self):
        row, grammars = self._run_script([
            "act b-new-event",
            "act b-next-event",          # empty fields: gated
            'set t-title "Design review"\nsel s-day "Thu"\n'
            'set t-place "Room 3"\nact b-next-event',
            'set t-guest "ana@example.com"\nchk c-invite on\n'
            "chk c-remind on\nact b-create",
            'done "ok"'])
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["subgoals_done"], 3)
        self.assertEqual(len(row["segments"]), 1)
        # Next applied exactly once, after the fills.
        hist = row["history"]
        self.assertEqual(
            [h.split(" @")[0] for h in hist].count(
                "act b-next-event"), 1)
        # Event-screen grammar: Next only as a state-requiring
        # commit-barrier, never a bare act; no key verb at all.
        event_grammar = grammars[1]
        self.assertIn('commit-id ::= "b-next-event"',
                      event_grammar)
        self.assertNotIn("act-id", event_grammar)
        for grammar in grammars:
            self.assertNotIn('"key "', grammar)

    def test_wrong_title_next_rejected_partial_kept(self):
        row, _ = self._run_script([
            "act b-new-event",
            'set t-title "Design"\nsel s-day "Thu"\n'
            'set t-place "Room 3"\nact b-next-event',
            'set t-title "Design review"\nact b-next-event',
            'set t-guest "ana@example.com"\nchk c-invite on\n'
            "chk c-remind on\nact b-create",
            'done "ok"'])
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["subgoals_done"], 3)
        self.assertEqual(len(row["segments"]), 1)

    def test_enter_escape_and_create_gate(self):
        row, _ = self._run_script([
            "act b-new-event",
            'set t-title "Design review"\nsel s-day "Thu"\n'
            'set t-place "Room 3"',
            "key Enter",                 # no-op escape: gated
            "act b-next-event",
            # Stage predicate holds, but Create must still be
            # decided by the final check: wrong guest rejects.
            'set t-guest "bob@example.com"\nchk c-invite on\n'
            "chk c-remind on\nact b-create",
            'set t-guest "ana@example.com"\nact b-create',
            'done "ok"'])
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["subgoals_done"], 3)
        hist = [h.split(" @")[0] for h in row["history"]]
        self.assertNotIn("key Enter", hist)
        self.assertEqual(hist.count("act b-create"), 1)


class ChatTemplateTests(unittest.TestCase):
    """Qwen ChatML coding path (7820: 7B instruct ChatML 3/4
    vs raw 1/4, Coder-7B ChatML 1/4): wrapping shape,
    <|im_end|> stop parsing, flag/env/default resolution --
    practical-v2 defaults to ChatML, other conditions raw --
    and proof --no-chat-template reproduces the raw path and
    GUI prompts are untouched."""

    def setUp(self):
        self.task = next(t for t in rp.TASKS
                         if t.name == "coding-pagination-offbyone")

    def test_wrap_shape_exact(self):
        wrapped = rp.qwen_chat_prompt("Fix it.\nLine two.")
        self.assertEqual(
            wrapped,
            "<|im_start|>system\n" + rp.CHAT_SYSTEM_PROMPT
            + "<|im_end|>\n<|im_start|>user\nFix it.\nLine two."
              "<|im_end|>\n<|im_start|>assistant\n")
        # System/user/assistant exactly once, in order, and the
        # user prompt is verbatim between its markers.
        self.assertEqual(wrapped.count("<|im_start|>"), 3)
        self.assertEqual(wrapped.count("<|im_end|>"), 2)
        self.assertTrue(wrapped.endswith(
            "<|im_start|>assistant\n"))

    def test_wrap_idempotent_and_custom_system(self):
        once = rp.qwen_chat_prompt("x", system="SYS")
        self.assertIn("<|im_start|>system\nSYS<|im_end|>", once)
        self.assertEqual(rp.qwen_chat_prompt(once), once)

    def test_strip_chat_stop(self):
        patch = self.task.coding.oracle_patch
        self.assertEqual(
            rp.strip_chat_stop(patch + "<|im_end|>\n"
                               "<|im_start|>user\njunk"),
            patch)
        self.assertEqual(rp.strip_chat_stop("a<|im_start|>b"),
                         "a")
        self.assertEqual(rp.strip_chat_stop("a<|endoftext|>b"),
                         "a")
        self.assertEqual(
            rp.strip_chat_stop(
                "<|im_start|>assistant\n" + patch + "<|im_end|>"),
            patch)
        # No stop token: byte-for-byte unchanged (raw path).
        self.assertEqual(rp.strip_chat_stop(patch), patch)
        self.assertEqual(rp.strip_chat_stop(""), "")
        self.assertEqual(rp.strip_chat_stop(None), "")

    def test_coding_stops_chat_vs_raw(self):
        self.assertEqual(rp.coding_stops(True),
                         ["<|im_end|>", "<|endoftext|>"])
        # Raw stops are the exact 0/4-run list, blank-line stop
        # included; chat mode must not carry it (it truncates
        # replacements containing blank lines).
        self.assertEqual(rp.coding_stops(False),
                         ["<|im_end|>", "\nFILE: test", "\n\n\n"])
        self.assertNotIn("\n\n\n", rp.coding_stops(True))

    def test_resolve_flag_env_default(self):
        # Default: on with a coder path, on for practical-v2
        # (the 3/4-vs-1/4 evidence), off for other conditions
        # (raw baseline kept comparable in a mixed run).
        self.assertTrue(rp.resolve_chat_template(
            None, "coder.gguf", env={}))
        self.assertFalse(rp.resolve_chat_template(
            None, None, env={}))
        self.assertTrue(rp.resolve_chat_template(
            None, None, env={}, condition="practical-v2"))
        for cond in rp.CONDITIONS:
            if cond != "practical-v2":
                self.assertFalse(rp.resolve_chat_template(
                    None, None, env={}, condition=cond), cond)
        # --no-chat-template / env=0 override the v2 default:
        # that is the raw-reproduction path.
        self.assertFalse(rp.resolve_chat_template(
            False, None, env={}, condition="practical-v2"))
        self.assertFalse(rp.resolve_chat_template(
            None, None, env={"AIOS_CHAT_TEMPLATE": "0"},
            condition="practical-v2"))
        # Explicit flag beats both default and env.
        self.assertFalse(rp.resolve_chat_template(
            False, "coder.gguf",
            env={"AIOS_CHAT_TEMPLATE": "1"}))
        self.assertTrue(rp.resolve_chat_template(
            True, None, env={"AIOS_CHAT_TEMPLATE": "0"}))
        # Env beats the coder default, both ways.
        self.assertFalse(rp.resolve_chat_template(
            None, "coder.gguf",
            env={"AIOS_CHAT_TEMPLATE": "off"}))
        self.assertTrue(rp.resolve_chat_template(
            None, None, env={"AIOS_CHAT_TEMPLATE": "yes"}))
        with self.assertRaises(ValueError):
            rp.resolve_chat_template(
                None, None, env={"AIOS_CHAT_TEMPLATE": "maybe"})

    def test_parse_main_args_chat(self):
        base = ["--category", "coding", "practical-v2"]
        opts = rp._parse_main_args(
            base + ["--coder7b-path", "c.gguf"], env={})
        self.assertTrue(opts["chat_template"])   # coder default
        opts = rp._parse_main_args(
            base + ["--coder7b-path", "c.gguf",
                    "--no-chat-template"], env={})
        self.assertFalse(opts["chat_template"])  # raw rerun
        opts = rp._parse_main_args(base + ["--chat-template"],
                                   env={})
        self.assertTrue(opts["chat_template"])   # 7B instruct
        self.assertIsNone(opts["coder_path"])
        # No flag at all: practical-v2 defaults to ChatML,
        # coding-only and full mixed-category alike.
        opts = rp._parse_main_args(base, env={})
        self.assertTrue(opts["chat_template"])
        self.assertEqual(opts["chat_templates"],
                         {"practical-v2": True})
        self.assertIsNone(opts["chat_flag"])
        self.assertIsNone(opts["coder_path"])
        # The exact full-run command shape: no category, no
        # chat flag, no coder path.
        opts = rp._parse_main_args(
            ["practical-v2", "--out", "practical_v2_full.json"],
            env={})
        self.assertIsNone(opts["category"])
        self.assertEqual(opts["conditions"], ["practical-v2"])
        self.assertEqual(opts["chat_templates"],
                         {"practical-v2": True})
        # All conditions: only practical-v2 defaults on.
        opts = rp._parse_main_args([], env={})
        self.assertEqual(
            opts["chat_templates"],
            {c: c == "practical-v2" for c in rp.CONDITIONS})
        # Other conditions alone keep the raw baseline.
        opts = rp._parse_main_args(["7b-alone"], env={})
        self.assertFalse(opts["chat_template"])
        # --no-chat-template / env=0 force raw everywhere.
        for args, env in (
                (["practical-v2", "--no-chat-template"], {}),
                (["practical-v2"],
                 {"AIOS_CHAT_TEMPLATE": "0"}),
                ([], {"AIOS_CHAT_TEMPLATE": "0"})):
            opts = rp._parse_main_args(args, env=env)
            self.assertFalse(any(opts["chat_templates"].values()),
                             args)
        opts = rp._parse_main_args(
            base, env={"AIOS_CHAT_TEMPLATE": "1"})
        self.assertTrue(opts["chat_template"])
        with self.assertRaises(ValueError):
            rp._parse_main_args(["--chat-templat"], env={})

    def test_coding_chat_run_wraps_and_stops(self):
        prompts = []
        # A hallucinated second turn after <|im_end|> carries a
        # test-file patch: if stop parsing leaked, apply would
        # reject the whole attempt.
        reply = (self.task.coding.oracle_patch + "<|im_end|>\n"
                 "<|im_start|>user\n"
                 + rp._patch("test_paging.py", "x", "y")
                 + "<|im_end|>")

        def model(prompt, grammar):
            prompts.append(prompt)
            return reply

        row = rp.run_one(self.task, "practical-v2",
                         {"3b": BOGUS, "7b": model},
                         chat_template=True)
        self.assertTrue(row["ok"], row["history"])
        self.assertTrue(row["chat_template"])
        self.assertTrue(row["segments"][0]["chat_template"])
        self.assertEqual(len(prompts), 1)
        self.assertTrue(prompts[0].startswith(
            "<|im_start|>system\n"))
        self.assertIn("<|im_start|>user\nYou are fixing",
                      prompts[0])
        self.assertTrue(prompts[0].endswith(
            "<|im_start|>assistant\n"))

    def test_coding_raw_run_unchanged(self):
        # --no-chat-template (chat_template=False): unwrapped
        # prompt on the GUI 7B slot; a coding7b slot in the
        # dict is never called, hence never loaded.
        prompts = []

        def model(prompt, grammar):
            prompts.append(prompt)
            return self.task.coding.oracle_patch

        row = rp.run_one(self.task, "practical-v2",
                         {"3b": BOGUS, "7b": model,
                          "coding7b": BOGUS},
                         chat_template=False)
        self.assertTrue(row["ok"], row["history"])
        self.assertFalse(row["chat_template"])
        self.assertFalse(row["segments"][0]["chat_template"])
        self.assertEqual(row["segments"][0]["model"], "7b")
        self.assertNotIn("<|im_start|>", prompts[0])
        self.assertTrue(prompts[0].startswith("You are fixing"))

    def test_gui_prompts_mt_chatml_by_default(self):
        # 2026-12-17: GUI operator prompts are MT-ChatML by
        # default (measured Mock32 30->32, Practical GUI
        # 4/8->7/8, JA-12 7->9/12, same 3B weights).  The
        # coding chat_template flag stays separate.
        task = next(t for t in rp.TASKS
                    if t.name == "compound-onboarding-wizard")
        prompts = []
        oracle = oracle_model(task)

        def model(prompt, grammar):
            prompts.append(prompt)
            return oracle(prompt, grammar)

        row = rp.run_one(task, "practical-v2",
                         {"3b": BOGUS, "7b": model},
                         chat_template=True)
        self.assertTrue(row["ok"], row["history"])
        self.assertFalse(row["chat_template"])
        self.assertTrue(prompts)
        for p in prompts:
            self.assertTrue(p.startswith("<|im_start|>system"), p[:80])


class MixedRunChatDefaultTests(unittest.TestCase):
    """practical-v2 coding ChatML by default in a full
    mixed-category run, without three resident models.

    Evidence (7820): 7B instruct ChatML coding 3/4 vs raw
    1/4, Coder-7B ChatML 1/4.  So the default coding worker
    is a separate 7B-instruct coding loader (chat stops,
    max_tokens 384, n_ctx 4096) sharing a SwapSlot with the
    GUI 7B: loaded only for the coding category, GUI 7B
    released first.  --no-chat-template reproduces raw."""

    def setUp(self):
        self.task = next(t for t in rp.TASKS
                         if t.name == "coding-pagination-offbyone")

    def test_chat_template_for_resolution(self):
        # None = per-condition default; bool forces; dict is
        # the CLI resolution, missing = default.
        self.assertTrue(rp.chat_template_for("practical-v2"))
        self.assertFalse(rp.chat_template_for("7b-alone"))
        self.assertFalse(rp.chat_template_for(
            "practical-v2", False))
        self.assertTrue(rp.chat_template_for("7b-alone", True))
        self.assertTrue(rp.chat_template_for(
            "practical-v2", {"7b-alone": False}))
        self.assertFalse(rp.chat_template_for(
            "7b-alone", {"practical-v2": True}))

    def test_v2_coding_defaults_to_chatml_coding_slot(self):
        # No chat_template argument at all: ChatML prompt,
        # served by coding7b; the GUI 7B slot is bogus, so
        # solving proves the routing.
        prompts = []

        def coding(prompt, grammar):
            prompts.append(prompt)
            return self.task.coding.oracle_patch + "<|im_end|>"

        row = rp.run_one(self.task, "practical-v2",
                         {"3b": BOGUS, "7b": BOGUS,
                          "coding7b": coding})
        self.assertTrue(row["ok"], row["history"])
        self.assertTrue(row["chat_template"])
        self.assertEqual(
            [(s["label"], s["model"], s["chat_template"])
             for s in row["segments"]],
            [("v2-coding7b-1", "coding7b", True)])
        self.assertTrue(prompts[0].startswith("<|im_start|>"))
        self.assertIn("ERROR (core):", prompts[0])

    def test_other_condition_defaults_raw_gui_slot(self):
        # Same models dict, 7b-alone: raw prompt on the GUI
        # slot, coding7b never called.
        prompts = []

        def gui7b(prompt, grammar):
            prompts.append(prompt)
            return self.task.coding.oracle_patch

        row = rp.run_one(self.task, "7b-alone",
                         {"3b": BOGUS, "7b": gui7b,
                          "coding7b": BOGUS})
        self.assertTrue(row["ok"], row["history"])
        self.assertFalse(row["chat_template"])
        self.assertEqual(row["segments"][0]["model"], "7b")
        self.assertNotIn("<|im_start|>", prompts[0])

    def test_explicit_chat_uses_coding3b_slot(self):
        # --chat-template escalation: the 3b first attempt is
        # ChatML too, so it routes to coding3b when present;
        # raw escalation never touches it.
        row = rp.run_one(
            self.task, "escalation-3b-7b",
            {"3b": BOGUS, "7b": BOGUS, "coding7b": BOGUS,
             "coding3b": lambda p, g:
                 self.task.coding.oracle_patch},
            chat_template=True)
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["segments"][0]["model"], "coding3b")
        row = rp.run_one(
            self.task, "escalation-3b-7b",
            {"3b": lambda p, g: self.task.coding.oracle_patch,
             "7b": BOGUS, "coding3b": BOGUS},
            chat_template=False)
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["segments"][0]["model"], "3b")

    def test_coder_slot_precedence_and_label(self):
        # Explicitly staged Coder-7B still wins over coding7b
        # and is labelled as itself, never as the 7B instruct.
        row = rp.run_one(
            self.task, "practical-v2",
            {"3b": BOGUS, "7b": BOGUS, "coding7b": BOGUS,
             "coder7b": lambda p, g:
                 self.task.coding.oracle_patch})
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["segments"][0]["model"], "coder7b")

    def test_needs_coding_slot_matrix(self):
        full = rp.TASKS
        gui_only = [t for t in rp.TASKS
                    if t.category != "coding"]
        v2 = {"practical-v2": True}
        raw = {"practical-v2": False}
        # Full v2 default: coding7b needed, coding3b not
        # ([7B,7B,7B] attempts).
        self.assertTrue(rp._needs_coding_slot(
            full, ["practical-v2"], None, v2, key="7b"))
        self.assertFalse(rp._needs_coding_slot(
            full, ["practical-v2"], None, v2, key="3b"))
        # --no-chat-template: no coding slot at all (raw).
        self.assertFalse(rp._needs_coding_slot(
            full, ["practical-v2"], None, raw, key="7b"))
        # No coding tasks selected: never load it.
        self.assertFalse(rp._needs_coding_slot(
            gui_only, ["practical-v2"], None, v2, key="7b"))
        # Explicit ChatML escalation needs both sizes.
        esc = {"escalation-3b-7b": True}
        self.assertTrue(rp._needs_coding_slot(
            full, ["escalation-3b-7b"], None, esc, key="3b"))
        self.assertTrue(rp._needs_coding_slot(
            full, ["escalation-3b-7b"], None, esc, key="7b"))
        # Staged coder: 7b slot even raw; 3b slot never.
        self.assertTrue(rp._needs_coding_slot(
            full, ["practical-v2"], "c.gguf", raw, key="7b"))
        self.assertFalse(rp._needs_coding_slot(
            full, ["practical-v2"], "c.gguf", raw, key="3b"))

    def test_coding_loader_shape_constants(self):
        # The separate coding loader's fixed shape, pinned
        # model-free: n_ctx 4096, max_tokens 384, chat stops.
        self.assertEqual(rp.CODING_N_CTX, 4096)
        self.assertEqual(rp.CODING_MAX_TOKENS, 384)
        self.assertEqual(
            rp.coding_generation_kwargs(True),
            {"max_tokens": 384, "temperature": 0.0,
             "stop": ["<|im_end|>", "<|endoftext|>"]})
        self.assertEqual(
            rp.coding_generation_kwargs(False)["stop"],
            rp.RAW_CODING_STOPS)

    def test_swap_slot_lazy_release_before_load(self):
        events = []

        def factory(name):
            def load():
                events.append(f"load {name}")

                class Model:
                    def __call__(self, prompt, grammar=None):
                        return name

                    def __del__(self):
                        events.append(f"release {name}")
                return Model()
            return load

        slot = rp.SwapSlot({"7b": factory("7b"),
                            "coding7b": factory("coding7b")})
        gui = slot.model("7b")
        coding = slot.model("coding7b")
        self.assertEqual(events, [])          # lazy: no load
        self.assertEqual(gui("p"), "7b")
        self.assertEqual(gui("p"), "7b")      # resident reuse
        self.assertEqual(slot.load_counts,
                         {"7b": 1, "coding7b": 0})
        self.assertEqual(coding("p"), "coding7b")
        # GUI instance released BEFORE the coding load: the
        # two 7B configurations are never resident together.
        self.assertEqual(events, ["load 7b", "release 7b",
                                  "load coding7b"])
        self.assertEqual(slot.active, "coding7b")
        self.assertEqual(gui("p"), "7b")      # swap back
        self.assertEqual(events[-2:], ["release coding7b",
                                       "load 7b"])
        self.assertEqual(slot.load_counts,
                         {"7b": 2, "coding7b": 1})
        with self.assertRaises(KeyError):
            slot.model("coder7b")

    def test_mixed_run_swaps_once_at_coding_boundary(self):
        # Scripted full-run shape: GUI task then coding task,
        # practical-v2, no chat flag.  GUI 7B loads for the
        # compound task; coding7b loads only at coding, after
        # the GUI instance is freed; exactly one swap.
        wizard = next(t for t in rp.TASKS
                      if t.name == "compound-onboarding-wizard")
        gui_script = iter(wizard.oracle_actions)
        refs = {}

        def gui_factory():
            fn = lambda p, g: next(gui_script, 'done "ok"')  # noqa: E731
            refs["gui"] = weakref.ref(fn)
            return fn

        def coding_factory():
            # By the time the coding loader runs, the GUI 7B
            # instance must already be released.
            gc.collect()
            refs["gui_alive_at_coding_load"] = \
                refs["gui"]() is not None
            return lambda p, g: \
                self.task.coding.oracle_patch + "<|im_end|>"

        slot = rp.SwapSlot({"7b": gui_factory,
                            "coding7b": coding_factory})
        models = {"3b": BOGUS, "7b": slot.model("7b"),
                  "coding7b": slot.model("coding7b")}
        logs = []
        rows = rp.run_practical(
            [wizard, self.task], ["practical-v2"], models,
            log=lambda *a, **k: logs.append(a[0]))
        self.assertEqual([r["ok"] for r in rows], [True, True],
                         [r["history"] for r in rows])
        self.assertFalse(rows[0]["chat_template"])
        self.assertTrue(rows[1]["chat_template"])
        self.assertEqual(rows[1]["segments"][0]["model"],
                         "coding7b")
        self.assertEqual(slot.load_counts,
                         {"7b": 1, "coding7b": 1})
        self.assertEqual(slot.active, "coding7b")
        self.assertFalse(refs["gui_alive_at_coding_load"])


class WizardVpnGateTests(unittest.TestCase):
    """Regression (variance rerun): wizard flipped ok->FAIL
    with 0/3 in both practical-v2 segments -- the calendar
    dead-end class, still ungated in wizard/VPN.  Wizard Next
    (x2) stored empty/wrong fields and landed on Review,
    where Finish's postcondition gate rejected forever; the
    Preferences Back button was a no-op trap.  The settings
    VPN button stored Wi-Fi=False and left for a screen with
    no way back, where Apply rejected forever -- and "VPN"
    is a destination label, not a weak verb, so label
    classification alone could never gate it.  Fixes: stage
    predicates for both tasks, explicit stage_gate_ids for
    the transition buttons, a working Back, and Wi-Fi state
    that survives Network-page re-entry."""

    def _task(self, name):
        return next(t for t in rp.TASKS if t.name == name)

    def _run_script(self, task, script):
        grammars = []
        replies = iter(script)

        def model7b(prompt, grammar):
            grammars.append(grammar)
            return next(replies, 'done "ok"')

        row = rp.run_one(task, "practical-v2",
                         {"3b": BOGUS, "7b": model7b})
        return row, grammars

    def test_all_compound_tasks_declare_stage_predicate(self):
        # Audit pin: every compound task has an irreversible
        # transition, so every one must declare the predicate
        # the weak-transition gate simulates against.
        for t in rp.TASKS:
            if t.category == "compound":
                self.assertIsNotNone(t.predicted_check, t.name)
        wizard = self._task("compound-onboarding-wizard")
        self.assertEqual(wizard.stage_gate_ids,
                         ("b-next-profile", "b-next-prefs"))
        vpn = self._task("compound-settings-vpn")
        self.assertEqual(vpn.stage_gate_ids, ("b-vpn",))

    def test_wizard_wrong_field_next_gated_both_stages(self):
        task = self._task("compound-onboarding-wizard")
        row, grammars = self._run_script(task, [
            "act b-next-profile",          # empty: gated
            'set t-name "wrong"\nset t-city "tokyo"\n'
            "act b-next-profile",          # wrong name: gated
            'set t-name "zitta"\nact b-next-profile',
            "act b-next-prefs",            # defaults: gated
            'sel s-theme "dark"\nact b-next-prefs',
            # ^ Wi-Fi still off: gated even though Profile
            # was correct (stage-aware predicate).
            "chk c-wifi on\nact b-next-prefs",
            "act b-finish",                # Newsletter on: gated
            "chk c-news off\nact b-finish",
            'done "ok"'])
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["subgoals_done"], 3)
        self.assertEqual(len(row["segments"]), 1)
        hist = [h.split(" @")[0] for h in row["history"]]
        self.assertEqual(hist.count("act b-next-profile"), 1)
        self.assertEqual(hist.count("act b-next-prefs"), 1)
        self.assertEqual(hist.count("act b-finish"), 1)
        # Bare Next undecodable on the empty Profile screen:
        # only as a state-requiring commit-barrier.
        self.assertIn('commit-id ::= "b-next-profile"',
                      grammars[0])
        self.assertNotIn("act-id", grammars[0])

    def test_wizard_back_round_trip_preserves_values(self):
        task = self._task("compound-onboarding-wizard")
        with tempfile.TemporaryDirectory() as td:
            comp = task.make(Path(td))

            def do(line):
                comp.apply(parse_action(
                    f"{line} @{comp.snapshot().rev}"))

            do('set t-name "zitta"')
            do('set t-city "tokyo"')
            do("act b-next-profile")
            do('sel s-theme "dark"')
            do("chk c-wifi on")
            do("act b-back")               # was a no-op trap
            snap = comp.snapshot()
            self.assertIsNotNone(snap.find("w-profile"))
            self.assertEqual(snap.find("t-name").value, "zitta")
            self.assertEqual(snap.find("t-city").value, "tokyo")
            do("act b-next-profile")       # prefs restored
            snap = comp.snapshot()
            self.assertEqual(snap.find("s-theme").value, "dark")
            self.assertTrue(snap.find("c-wifi").checked)
            do("act b-next-prefs")
            do("chk c-news off")
            do("act b-finish")
            do("act b-finish")             # repeat: idempotent
            self.assertTrue(task.check(comp, Path(td), []))

    def test_vpn_button_gated_until_wifi_on(self):
        task = self._task("compound-settings-vpn")
        row, grammars = self._run_script(task, [
            "act lnk-network",
            "act b-vpn",                   # Wi-Fi off: gated
            "chk c-wifi on",
            "act lnk-network",             # repeat keeps Wi-Fi
            "act b-vpn",
            'set t-server "wrong.example.com"\n'
            'set t-user "zitta"\nchk c-vpn-on on\nact b-apply',
            # ^ wrong server: Apply decided by final check
            'set t-server "vpn.example.com"\nact b-apply',
            'done "ok"'])
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["subgoals_done"], 3)
        self.assertEqual(len(row["segments"]), 1)
        hist = [h.split(" @")[0] for h in row["history"]]
        self.assertEqual(hist.count("act b-vpn"), 1)
        self.assertEqual(hist.count("act b-apply"), 1)
        # On the Network screen with Wi-Fi off, bare b-vpn is
        # grammar-undecodable (commit-barrier only) even
        # though its label is not a weak verb.
        self.assertIn('commit-id ::= "b-vpn"', grammars[1])

    def test_vpn_wifi_survives_renavigation_and_repeats(self):
        task = self._task("compound-settings-vpn")
        with tempfile.TemporaryDirectory() as td:
            comp = task.make(Path(td))

            def do(line):
                comp.apply(parse_action(
                    f"{line} @{comp.snapshot().rev}"))

            do("act lnk-network")
            do("chk c-wifi on")
            do("act lnk-network")          # repeated click
            self.assertTrue(
                comp.snapshot().find("c-wifi").checked)
            do("act lnk-general")          # round trip
            do("act lnk-network")
            self.assertTrue(
                comp.snapshot().find("c-wifi").checked)
            do("act b-vpn")
            with self.assertRaises(ActionError):
                do("act b-vpn")            # gone: handled path
            do('set t-server "vpn.example.com"')
            do('set t-user "zitta"')
            do("chk c-vpn-on on")
            do("act b-apply")
            do("act b-apply")              # repeat: idempotent
            self.assertTrue(task.check(comp, Path(td), []))

    def test_never_label_stays_ungated_even_if_listed(self):
        # Escape must always remain possible: listing Back in
        # weak_transition_ids must not gate it.
        task = self._task("compound-onboarding-wizard")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            comp = task.make(root)
            script = iter([
                'set t-name "zitta"\nset t-city "tokyo"\n'
                "act b-next-profile",
                "act b-back",
                "act b-next-profile",
                'sel s-theme "dark"\nchk c-wifi on\n'
                "act b-next-prefs",
                "chk c-news off\nact b-finish",
                'done "ok"'])
            result = run_task(
                comp, task.prompt,
                lambda p, g: next(script, 'done "ok"'),
                max_steps=task.max_steps,
                verify=lambda snap: bool(task.check(comp, root,
                                                    [])),
                batch=True, optimistic=False, append_only=True,
                weak_transition_gate=True,
                weak_transition_ids=frozenset(
                    (*task.stage_gate_ids, "b-back")),
                predicted_verify=lambda clone: bool(
                    task.check(clone, root, [])
                    or task.predicted_check(clone, root)),
                **rp.V3_GATES)
            self.assertTrue(result.done, result.history)
            hist = [h.split(" @")[0] for h in result.history]
            self.assertEqual(hist.count("act b-back"), 1)
            self.assertTrue(task.check(comp, root, []))


class CodingVariantTests(unittest.TestCase):
    """Opt-in csv-holdout probes (practical-v2 11/12 twice on
    the 7820, only coding-csv-quoting failing, ChatML 7B
    instruct): --coding-prompt-variant csv-hint and
    --coding-advisor-memo-after 2.  Default prompts/attempts
    must be unchanged; the hint touches only the csv task;
    the memo is scripted-oracle, injected into attempt 3 of
    3 (no extra attempt), and upper-bound labelled only when
    actually injected."""

    def setUp(self):
        self.csv = next(t for t in rp.TASKS
                        if t.name == "coding-csv-quoting")
        self.other = next(t for t in rp.TASKS
                          if t.name == "coding-pagination-offbyone")

    def _prompt(self, task, **kw):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rp._write_repo(root, task.coding.files)
            return rp._coding_prompt(task, root, "err", [],
                                     compressed=True, **kw)

    def test_default_prompt_unchanged_no_hint_no_memo(self):
        default = self._prompt(self.csv)
        self.assertEqual(default, self._prompt(
            self.csv, prompt_variant="none"))
        self.assertNotIn("HINT (csv-hint", default)
        self.assertNotIn("Advisor memo:", default)
        row = rp.run_one(self.csv, "practical-v2", {
            "3b": BOGUS, "7b": BOGUS,
            "coding7b": lambda p, g: self.csv.coding.oracle_patch})
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["coding_prompt_variant"], "none")
        self.assertFalse(row["coding_hint_applied"])
        self.assertIsNone(row["coding_advisor_memo_after"])
        self.assertEqual(row["advisor_calls"], 0)
        self.assertNotIn("upper_bound", row)
        self.assertNotIn("advisor_source", row)

    def test_csv_hint_only_csv_task(self):
        hinted = self._prompt(self.csv, prompt_variant="csv-hint")
        self.assertIn(rp.CSV_HINT, hinted)
        self.assertIn("csv.writer", hinted)
        self.assertIn("no trailing newline", hinted)
        # Every other coding task: byte-for-byte default.
        self.assertEqual(
            self._prompt(self.other, prompt_variant="csv-hint"),
            self._prompt(self.other))
        self.assertEqual(rp.coding_hint_for(self.other,
                                            "csv-hint"), "")
        self.assertEqual(rp.coding_hint_for(self.csv), "")

    def test_csv_hint_run_labelled_chatml(self):
        prompts = []

        def model(prompt, grammar):
            prompts.append(prompt)
            return self.csv.coding.oracle_patch \
                if "HINT (csv-hint" in prompt else "bogus"

        row = rp.run_one(self.csv, "practical-v2",
                         {"3b": BOGUS, "7b": BOGUS,
                          "coding7b": model},
                         coding_prompt_variant="csv-hint")
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["decodes"], 1)
        self.assertTrue(row["chat_template"])
        self.assertEqual(row["coding_prompt_variant"], "csv-hint")
        self.assertTrue(row["coding_hint_applied"])
        self.assertIsNone(row["coding_advisor_memo_after"])
        self.assertNotIn("upper_bound", row)
        seg = row["segments"][0]
        self.assertEqual(seg["label"], "v2-coding7b-1")
        self.assertEqual(seg["coding_prompt_variant"], "csv-hint")
        self.assertTrue(seg["coding_hint_applied"])
        self.assertFalse(seg["advisor_memo"])
        # Hint is in the ChatML user turn, not the system turn.
        self.assertTrue(prompts[0].startswith("<|im_start|>system\n"))
        self.assertLess(prompts[0].index("<|im_start|>user\n"),
                        prompts[0].index("HINT (csv-hint"))

    def test_csv_hint_gui_and_other_coding_not_applied(self):
        gui = next(t for t in rp.TASKS
                   if t.name == "artifact-settings-json")
        prompts = []
        oracle = oracle_model(gui)

        def model(prompt, grammar):
            prompts.append(prompt)
            return oracle(prompt, grammar)

        row = rp.run_one(gui, "practical-v2",
                         {"3b": model, "7b": BOGUS},
                         coding_prompt_variant="csv-hint",
                         coding_advisor_memo_after=2)
        self.assertTrue(row["ok"], row["history"])
        self.assertFalse(row["coding_hint_applied"])
        self.assertEqual(row["advisor_calls"], 0)
        for p in prompts:
            self.assertNotIn("HINT (csv-hint", p)
            self.assertNotIn("Advisor memo:", p)
        row = rp.run_one(self.other, "practical-v2", {
            "3b": BOGUS, "7b": BOGUS,
            "coding7b": lambda p, g: self.other.coding.oracle_patch},
            coding_prompt_variant="csv-hint")
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["coding_prompt_variant"], "csv-hint")
        self.assertFalse(row["coding_hint_applied"])

    def test_advisor_memo_after_2_into_attempt_3_of_3(self):
        prompts = []

        def model(prompt, grammar):
            prompts.append(prompt)
            return self.csv.coding.oracle_patch \
                if "Advisor memo:" in prompt else "bogus"

        row = rp.run_one(self.csv, "practical-v2",
                         {"3b": BOGUS, "7b": BOGUS,
                          "coding7b": model},
                         coding_advisor_memo_after=2)
        self.assertTrue(row["ok"], row["history"])
        # No extra attempt (hybrid-oracle would be 4 decodes).
        self.assertEqual(row["decodes"], 3)
        self.assertEqual(row["retries"], 2)
        self.assertEqual(row["advisor_calls"], 1)
        self.assertGreater(row["advisor_tokens_in"], 0)
        self.assertLessEqual(row["advisor_tokens_in"], 1500)
        self.assertGreater(row["advisor_tokens_out"], 0)
        self.assertLessEqual(row["advisor_tokens_out"], 400)
        self.assertEqual(row["coding_advisor_memo_after"], 2)
        self.assertEqual(row["advisor_source"], "scripted-oracle")
        self.assertTrue(row["upper_bound"])
        self.assertEqual(
            [s["label"] for s in row["segments"]],
            ["v2-coding7b-1", "v2-coding7b-2",
             "v2-coding7b-3-advisor-memo"])
        self.assertEqual([s["advisor_memo"]
                          for s in row["segments"]],
                         [False, False, True])
        self.assertEqual(
            row["segments"][2]["advisor_source"],
            "scripted-oracle")
        self.assertTrue(row["segments"][2]["upper_bound"])
        # Memo only in attempt 3, in orchestrator format, and
        # it is the task's scripted oracle memo verbatim.
        self.assertEqual(["Advisor memo:" in p for p in prompts],
                         [False, False, True])
        self.assertIn(self.csv.oracle_memo, prompts[2])
        for section in ("Root cause:", "Files to touch:",
                        "Steps:"):
            self.assertIn(section, prompts[2])
        self.assertTrue(validate_memo(self.csv.oracle_memo,
                                      400).ok)
        summary = rp.summarize([row])
        self.assertTrue(summary["practical-v2"]["upper_bound"])
        self.assertEqual(
            summary["practical-v2"]["advisor_source"],
            "scripted-oracle")
        self.assertEqual(
            summary["practical-v2"]
            ["coding_advisor_memo_after"], [2])

    def test_advisor_memo_not_injected_when_solved_early(self):
        calls = {"n": 0}

        def flaky(prompt, grammar):
            calls["n"] += 1
            self.assertNotIn("Advisor memo:", prompt)
            return "bogus" if calls["n"] == 1 \
                else self.csv.coding.oracle_patch

        row = rp.run_one(self.csv, "practical-v2",
                         {"3b": BOGUS, "7b": BOGUS,
                          "coding7b": flaky},
                         coding_advisor_memo_after=2)
        self.assertTrue(row["ok"], row["history"])
        self.assertEqual(row["decodes"], 2)
        self.assertEqual(row["advisor_calls"], 0)
        self.assertEqual(row["coding_advisor_memo_after"], 2)
        self.assertNotIn("upper_bound", row)
        self.assertNotIn("advisor_source", row)
        summary = rp.summarize([row])
        self.assertNotIn("upper_bound",
                         summary["practical-v2"])

    def test_advisor_memo_all_fail_still_3_attempts(self):
        row = rp.run_one(self.csv, "practical-v2",
                         {"3b": BOGUS, "7b": BOGUS,
                          "coding7b": BOGUS},
                         coding_advisor_memo_after=2)
        self.assertFalse(row["ok"])
        self.assertEqual(row["decodes"], rp.MAX_CODING_ATTEMPTS)
        self.assertEqual(row["advisor_calls"], 1)
        self.assertTrue(row["upper_bound"])
        self.assertEqual(row["advisor_source"], "scripted-oracle")

    def test_hint_and_memo_compose(self):
        prompts = []

        def model(prompt, grammar):
            prompts.append(prompt)
            return self.csv.coding.oracle_patch \
                if "Advisor memo:" in prompt else "bogus"

        row = rp.run_one(self.csv, "practical-v2",
                         {"3b": BOGUS, "7b": BOGUS,
                          "coding7b": model},
                         coding_prompt_variant="csv-hint",
                         coding_advisor_memo_after=2)
        self.assertTrue(row["ok"], row["history"])
        self.assertTrue(row["coding_hint_applied"])
        self.assertTrue(row["upper_bound"])
        for p in prompts:
            self.assertIn("HINT (csv-hint", p)
        self.assertIn("Advisor memo:", prompts[2])

    def test_variant_validation_and_parse_args(self):
        base = ["--category", "coding", "--task",
                "coding-csv-quoting", "practical-v2"]
        opts = rp._parse_main_args(base, env={})
        self.assertEqual(opts["coding_prompt_variant"], "none")
        self.assertIsNone(opts["coding_advisor_memo_after"])
        opts = rp._parse_main_args(
            base + ["--coding-prompt-variant", "csv-hint",
                    "--out", "practical_csv_hint.json"], env={})
        self.assertEqual(opts["coding_prompt_variant"], "csv-hint")
        self.assertEqual(opts["task_name"], "coding-csv-quoting")
        self.assertTrue(opts["chat_templates"]["practical-v2"])
        opts = rp._parse_main_args(
            base + ["--coding-advisor-memo-after", "2"], env={})
        self.assertEqual(opts["coding_advisor_memo_after"], 2)
        opts = rp._parse_main_args(
            base + ["--coding-advisor-memo"], env={})
        self.assertEqual(opts["coding_advisor_memo_after"], 2)
        opts = rp._parse_main_args(
            base + ["--coding-advisor-memo-after", "0"], env={})
        self.assertIsNone(opts["coding_advisor_memo_after"])
        for args in (
                base + ["--coding-prompt-variant", "csv_hint"],
                base + ["--coding-prompt-variant"],
                base + ["--coding-advisor-memo-after", "3"],
                base + ["--coding-advisor-memo-after", "-1"],
                base + ["--coding-advisor-memo-after", "two"],
                ["hybrid-oracle", "--coding-advisor-memo-after",
                 "2"],
                ["--coding-advisor-memo"]):  # all conditions
            with self.assertRaises(ValueError, msg=str(args)):
                rp._parse_main_args(args, env={})
        with self.assertRaises(ValueError):
            rp.run_one(self.csv, "practical-v2",
                       {"3b": BOGUS, "7b": BOGUS},
                       coding_prompt_variant="nope")
        with self.assertRaises(ValueError):
            rp.run_one(self.csv, "hybrid-oracle",
                       {"3b": BOGUS, "7b": BOGUS},
                       coding_advisor_memo_after=2)
        with self.assertRaises(ValueError):
            rp.validate_coding_variant("none", 3)


class ArtifactSafetyTests(unittest.TestCase):
    def test_predicted_simulation_does_not_write_artifact(self):
        # Regression: predicted_verify must be None (not a lambda
        # returning None) for artifact tasks, or the gate
        # simulation writes the file before Save is decided.
        task = next(t for t in rp.TASKS
                    if t.name == "artifact-editor-report")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            comp = task.make(root)
            r = rp._gui_segment(task, comp, root, BOGUS,
                                task.prompt, rule_layer=False)
            self.assertFalse(r.done)
            self.assertEqual(list(root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
