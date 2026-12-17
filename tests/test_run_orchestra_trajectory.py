"""run_orchestra trajectory wiring: env/flag, per-condition append
JSONL, printed summary, default off unchanged."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.compositor import MockCompositor
from aios.model import Node
from aios.orchestra import run_orchestra
from aios.trajectory import read_trajectories
import run_orchestra as ro


class TestParseTrajectoryArgs(unittest.TestCase):
    def test_default_off(self):
        path, rest = ro.parse_trajectory_args(
            ["expanded", "escalation-contained-v3"], {})
        self.assertIsNone(path)
        self.assertEqual(rest, ["expanded", "escalation-contained-v3"])

    def test_env(self):
        path, rest = ro.parse_trajectory_args(
            ["expanded"], {"AIOS_TRAJECTORY": "traj.jsonl"})
        self.assertEqual(path, "traj.jsonl")
        self.assertEqual(rest, ["expanded"])

    def test_empty_env_is_off(self):
        path, _ = ro.parse_trajectory_args([], {"AIOS_TRAJECTORY": "  "})
        self.assertIsNone(path)

    def test_flag_wins_over_env_both_forms(self):
        for argv in (["--trajectory", "flag.jsonl", "expanded"],
                     ["expanded", "--trajectory=flag.jsonl"]):
            path, rest = ro.parse_trajectory_args(
                argv, {"AIOS_TRAJECTORY": "env.jsonl"})
            self.assertEqual(path, "flag.jsonl")
            self.assertEqual(rest, ["expanded"])

    def test_flag_without_value_is_error(self):
        for argv in (["--trajectory"], ["--trajectory="],
                     ["--trajectory", "--other"]):
            with self.assertRaises(ValueError):
                ro.parse_trajectory_args(argv, {})


class TestTrajectoryPathFor(unittest.TestCase):
    def test_file_base_inserts_condition(self):
        self.assertEqual(
            ro.trajectory_path_for("traj.jsonl", "escalation-contained-v3"),
            Path("traj.escalation-contained-v3.jsonl"))
        self.assertEqual(
            ro.trajectory_path_for("a/b/traj", "single7b-batch"),
            Path("a/b/traj.single7b-batch.jsonl"))

    def test_directory_and_placeholder(self):
        self.assertEqual(
            ro.trajectory_path_for("logs/", "single7b-batch"),
            Path("logs/single7b-batch.jsonl"))
        self.assertEqual(
            ro.trajectory_path_for("logs/{condition}.jsonl", "x"),
            Path("logs/x.jsonl"))


class TestTrajectoryLogs(unittest.TestCase):
    def test_default_off_no_callback_no_files(self):
        with tempfile.TemporaryDirectory() as td:
            logs = ro.TrajectoryLogs(None)
            self.assertIsNone(logs.callback(
                "c", "t", "expanded32", "form", "operator3b"))
            out = io.StringIO()
            with redirect_stdout(out):
                logs.print_summaries_and_close(["c"])
            self.assertEqual(out.getvalue(), "")
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_per_condition_append_and_summary(self):
        with tempfile.TemporaryDirectory() as td:
            base = str(Path(td) / "traj.jsonl")
            # Earlier measurement already in the v3 file: append,
            # never truncate.
            v3_path = ro.trajectory_path_for(base, "cond-v3")
            v3_path.write_text('{"type": "verdict", "done": true}\n',
                               encoding="utf-8")
            logs = ro.TrajectoryLogs(base)
            cb = logs.callback("cond-v3", "form-full", "expanded32",
                               "form", "operator3b")
            cb({"type": "step", "tags": ["commit_early"],
                "actions": [{"verb": "act"}]})
            cb({"type": "verdict", "done": False, "failed": True,
                "tags": ["commit_early"]})
            logs.callback("cond-other", "form-full", "expanded32",
                          "form", "single7b")(
                {"type": "verdict", "done": True, "failed": False,
                 "tags": []})
            out = io.StringIO()
            with redirect_stdout(out):
                logs.print_summaries_and_close(["cond-other", "cond-v3"])
                logs.print_summaries_and_close()  # idempotent
            lines = out.getvalue().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn("TRAJECTORY cond-other:", lines[0])
            # Summary counts this run only (1 segment), not the
            # pre-existing appended verdict.
            self.assertIn("TRAJECTORY cond-v3:", lines[1])
            self.assertIn("records=2 segments=1 steps=1", lines[1])
            self.assertIn("commit_early", lines[1])
            records = read_trajectories(v3_path)
            self.assertEqual(len(records), 3)  # old + 2 new
            self.assertEqual(records[1]["condition"], "cond-v3")
            self.assertEqual(records[1]["task_name"], "form-full")
            self.assertEqual(records[1]["segment"], "operator3b")
            other = read_trajectories(
                ro.trajectory_path_for(base, "cond-other"))
            self.assertEqual(len(other), 1)
            self.assertEqual(other[0]["segment"], "single7b")


class TestOrchestraForwarding(unittest.TestCase):
    def test_callback_reaches_operator_subgoals(self):
        comp = MockCompositor([Node("w", "win", "Settings",
                                    focused=True, children=(
            Node("t-name", "txt", "Name", value="old"),
            Node("b-save", "btn", "Save"),
        ))])
        plan = json.dumps({"subgoals": [
            {"task": 'Set name to "zitta".', "gate": ["b-save"]},
            {"task": "Press Save and finish.", "gate": []}]})
        outputs = iter(['set t-name "zitta"', 'done "set"',
                        "act b-save", 'done "saved"'])
        events = []
        result = run_orchestra(
            comp, "Set name to zitta, save.",
            lambda p, g: plan, lambda p, g: next(outputs),
            trajectory_callback=events.append)
        self.assertTrue(result.done)
        self.assertEqual(
            [e["type"] for e in events].count("verdict"), 2)
        self.assertEqual(
            [e["type"] for e in events].count("run_start"), 2)


if __name__ == "__main__":
    unittest.main()
