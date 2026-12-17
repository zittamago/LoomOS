"""Trajectory logging: JSONL writer, redaction, tags, summary."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import Action
from aios.agent import run_task
from aios.compositor import MockCompositor
from aios.model import Node, Snapshot
from aios.trajectory import (FAILURE_TAGS, TrajectoryWriter,
                             detect_step_tags, read_trajectories,
                             redact_task, snapshot_record,
                             summarize_trajectories)


def settings_comp():
    return MockCompositor([Node("w-main", "win", "Settings",
                                focused=True, children=(
        Node("t-name", "txt", "Display name", value="old"),
        Node("t-pw", "txt", "Password", value="hunter2", secret=True),
        Node("c-wifi", "chk", "Wi-Fi", checked=False),
        Node("b-save", "btn", "Save"),
    ))])


def scripted(outputs):
    it = iter(outputs)
    return lambda prompt, grammar: next(it)


def run_collect(comp, task, outputs, **kw):
    events = []
    result = run_task(comp, task, scripted(outputs), optimistic=False,
                      trajectory_callback=events.append, **kw)
    return result, events


def step_tags(events):
    return [t for e in events if e["type"] == "step"
            for t in e["tags"]]


class TestTrajectoryWiring(unittest.TestCase):
    def test_events_shape_and_verdict(self):
        comp = settings_comp()
        result, events = run_collect(
            comp, "Set name to zitta, wifi on, save.",
            ['set t-name "zitta"\nchk c-wifi on\nact b-save',
             'done "saved"'])
        self.assertTrue(result.done)
        self.assertEqual([e["type"] for e in events],
                         ["run_start", "step", "step", "verdict"])
        step = events[1]
        self.assertEqual(step["task"],
                         "Set name to zitta, wifi on, save.")
        snap = step["snapshot"]
        self.assertEqual(len(snap["hash"]), 64)
        self.assertTrue(any("t-name" in ln for ln in snap["lines"]))
        node_ids = {n["id"] for n in snap["nodes"]}
        self.assertTrue({"w-main", "t-name", "b-save"} <= node_ids)
        self.assertEqual([a["verb"] for a in step["actions"]],
                         ["set", "chk", "act"])
        self.assertEqual(step["applied"], 3)
        self.assertEqual(step["verdict"], "ok")
        self.assertEqual(step["tags"], [])
        self.assertEqual(events[2]["verdict"], "done")
        verdict = events[-1]
        self.assertTrue(verdict["done"])
        self.assertEqual(verdict["tags"], [])
        json.dumps(events)  # all JSON-serialisable

    def test_default_none_unchanged(self):
        comp = settings_comp()
        result = run_task(comp, "t", scripted(['done "x"']),
                          optimistic=False)
        self.assertTrue(result.done)

    def test_snapshot_hash_stable_and_sensitive(self):
        snap = settings_comp().snapshot()
        self.assertEqual(snapshot_record(snap)["hash"],
                         snapshot_record(snap)["hash"])
        comp = settings_comp()
        comp.apply(Action("chk", 0, target="c-wifi", arg="on"))
        self.assertNotEqual(snapshot_record(snap)["hash"],
                            snapshot_record(comp.snapshot())["hash"])


class TestRedaction(unittest.TestCase):
    def test_secret_never_logged(self):
        comp = settings_comp()
        task = 'Set the password to "hunter2" and name to zitta.'
        result, events = run_collect(
            comp, task,
            ['set t-pw "hunter2"\nset t-name "zitta"',
             'done "password hunter2 set"'])
        self.assertTrue(result.done)
        blob = json.dumps(events, ensure_ascii=False)
        self.assertNotIn("hunter2", blob)
        self.assertIn("***", blob)
        step = events[1]
        pw_action = step["actions"][0]
        self.assertEqual(pw_action["arg"], "***")
        self.assertNotIn("hunter2", pw_action["line"])
        pw_node = next(n for n in step["snapshot"]["nodes"]
                       if n["id"] == "t-pw")
        self.assertEqual(pw_node["value"], "***")
        self.assertTrue(pw_node["secret"])
        # verdict history redacted too
        self.assertNotIn("hunter2", " ".join(events[-1]["history"]))

    def test_new_secret_value_learned_and_redacted(self):
        # Value not in the initial snapshot: once written to a secret
        # node it must not appear in that step or later events.
        comp = MockCompositor([Node("w", "win", "W", focused=True,
                                    children=(
            Node("t-pw", "txt", "Password", value="", secret=True),
        ))])
        _, events = run_collect(
            comp, 'Set the password to "s3cret-new".',
            ['set t-pw "s3cret-new"', 'done "s3cret-new ok"'])
        self.assertNotIn("s3cret-new", json.dumps(events))

    def test_redact_task_keyword_literal(self):
        self.assertNotIn("abc123", redact_task(
            'パスワードを"abc123"に設定', ()))


class TestFailureTags(unittest.TestCase):
    def test_dummy_mutation_then_done(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta.",
            ['set t-name "old"', 'done "already set"'])
        self.assertIn("dummy_mutation_then_done", step_tags(events))
        self.assertIn("dummy_mutation_then_done", events[-1]["tags"])

    def test_dummy_same_batch_as_commit(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta, save.",
            ['chk c-wifi off\nact b-save', 'done "saved"'])
        self.assertIn("dummy_mutation_then_done", step_tags(events))

    def test_real_change_then_done_not_dummy(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta.",
            ['set t-name "zitta"', 'done "set"'])
        self.assertNotIn("dummy_mutation_then_done", step_tags(events))

    def test_toggle_oscillation(self):
        _, events = run_collect(
            settings_comp(), "Turn wifi on.",
            ["chk c-wifi on", "chk c-wifi off", "chk c-wifi on",
             'done "on"'])
        self.assertIn("toggle_oscillation", step_tags(events))

    def test_set_value_mismatch_label_copy(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta.",
            ['set t-name "Display name"', 'done "set"'])
        self.assertIn("set_value_mismatch", step_tags(events))

    def test_set_value_mismatch_readback(self):
        before = settings_comp().snapshot()
        after = Snapshot(rev=1, windows=(Node(
            "w-main", "win", "Settings", focused=True, children=(
                Node("t-name", "txt", "Display name", value="trunc"),
            )),))
        act = Action("set", 0, target="t-name", arg="zitta")
        tags = detect_step_tags(task="Set name to zitta.",
                                before=before, after=after,
                                actions=[act], applied=[act])
        self.assertIn("set_value_mismatch", tags)

    def test_target_absent_in_pruned_tree(self):
        _, events = run_collect(
            settings_comp(), "Press advanced.",
            ["act b-advanced", 'fail "no such button"'])
        self.assertIn("target_absent_in_pruned_tree",
                      step_tags(events))
        err_step = next(e for e in events if e["type"] == "step")
        self.assertEqual(err_step["verdict"], "error")
        self.assertEqual(err_step["applied"], 0)

    def test_fail_escape(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta.",
            ['fail "cannot"'])
        self.assertIn("fail_escape", step_tags(events))
        self.assertTrue(events[-1]["failed"])

    def test_fail_after_progress_not_escape(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta.",
            ['set t-name "zitta"', 'fail "stuck later"'])
        self.assertNotIn("fail_escape", step_tags(events))

    def test_commit_early(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta, save.",
            ["act b-save", 'done "saved"'])
        self.assertIn("commit_early", step_tags(events))

    def test_commit_after_change_not_early(self):
        _, events = run_collect(
            settings_comp(), "Set name to zitta, save.",
            ['set t-name "zitta"\nact b-save', 'done "saved"'])
        self.assertNotIn("commit_early", step_tags(events))

    def test_all_tags_known(self):
        self.assertEqual(set(FAILURE_TAGS), {
            "dummy_mutation_then_done", "toggle_oscillation",
            "set_value_mismatch", "target_absent_in_pruned_tree",
            "fail_escape", "commit_early"})


class TestWriterReaderSummary(unittest.TestCase):
    def test_jsonl_roundtrip_and_summary(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sub" / "traj.jsonl"
            with TrajectoryWriter(path) as writer:
                run_task(settings_comp(), "Set name to zitta, save.",
                         scripted(["act b-save", 'done "saved"']),
                         optimistic=False,
                         trajectory_callback=writer)
                run_task(settings_comp(), "Set name to zitta.",
                         scripted(['set t-name "zitta"',
                                   'done "set"']),
                         optimistic=False,
                         trajectory_callback=writer)
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("hunter2", raw)
            records = read_trajectories(path)
            self.assertEqual(len(records), 8)
            summary = summarize_trajectories(path)
            self.assertEqual(summary["runs"], 2)
            self.assertEqual(summary["run_starts"], 2)
            self.assertEqual(summary["steps"], 4)
            self.assertEqual(summary["done_runs"], 2)
            self.assertEqual(summary["failed_runs"], 0)
            self.assertEqual(summary["error_steps"], 0)
            self.assertEqual(summary["tag_counts"]["commit_early"], 1)
            self.assertEqual(
                summary["run_tag_counts"]["commit_early"], 1)
            self.assertEqual(summary["tag_counts"]["fail_escape"], 0)
            self.assertEqual(summary["action_verbs"]["act"], 1)
            self.assertEqual(summary["step_verdicts"]["done"], 2)
            # summary from records matches summary from path
            self.assertEqual(summarize_trajectories(records), summary)

    def test_append_mode(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "traj.jsonl"
            with TrajectoryWriter(path) as w:
                w({"type": "verdict", "done": True, "tags": []})
            with TrajectoryWriter(path, append=True) as w:
                w({"type": "verdict", "done": False, "failed": True,
                   "tags": ["fail_escape"]})
            summary = summarize_trajectories(path)
            self.assertEqual(summary["runs"], 2)
            self.assertEqual(summary["failed_runs"], 1)
            self.assertEqual(
                summary["run_tag_counts"]["fail_escape"], 1)


if __name__ == "__main__":
    unittest.main()
