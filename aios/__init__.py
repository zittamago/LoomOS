"""AI-native OS GUI layer prototype (reconstructed 2026-12-15)."""
from .actions import (NATIVE_ALLOWLIST, Action, ActionError,
                      extract_action_line, extract_action_lines,
                      native_action, native_argv, parse,
                      parse_and_validate, parse_batch,
                      parse_native_spec, validate)
from .agent import RunResult, run_task
from .compositor import MockCompositor, StaleRevError
from .gbnf import grammar_for
from .model import Node, Snapshot
from .serialize import (estimate_tokens, to_diff_first_lines,
                        to_diff_lines, to_json, to_lines,
                        token_ratio)
from .trajectory import (FAILURE_TAGS, TrajectoryWriter,
                         read_trajectories, summarize_trajectories)

__all__ = [
    "Action", "ActionError", "MockCompositor", "Node", "RunResult",
    "Snapshot", "StaleRevError", "estimate_tokens", "extract_action_line",
    "extract_action_lines", "grammar_for", "parse_batch",
    "to_diff_first_lines", "to_diff_lines",
    "NATIVE_ALLOWLIST", "native_action", "native_argv",
    "parse_native_spec",
    "parse", "parse_and_validate", "run_task", "to_json", "to_lines",
    "token_ratio", "validate", "FAILURE_TAGS", "TrajectoryWriter",
    "read_trajectories", "summarize_trajectories",
]
