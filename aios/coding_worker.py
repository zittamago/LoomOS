"""Production coding worker extracted from eval/run_practical.py.

Measured conclusions (7820, MORNING-REPORT-20261217.md, PRACTICAL-EVAL.md):
- Qwen2.5-7B-Instruct + Qwen ChatML scored 3/4 vs raw completion 1/4
  and Qwen2.5-Coder-7B ChatML 1/4 (raw 0/4).  The coding worker is
  therefore 7B-instruct + ChatML (not Coder-7B).
- Up to 3 local attempts, SEARCH/REPLACE blocks (anchor must occur
  exactly once; test files uneditable), deterministic test verification,
  full rollback to pristine state between attempts, Tier-0 deterministic
  context compression (<=1500 input tokens).
- Optional Tier-0 deterministic AST templates handle execution/format
  classes (e.g., RFC 4180 CSV quoting, mutable default arguments) at
  0 model decodes, always gated by the repo's real test suite (zero
  false success: any failing template patch is immediately rolled back).
- Optional Tier-3 advisor escalation is strictly opt-in and guarded by
  ``aios.orchestrator.request_advice``.  In ``local_only`` mode (the
  default), no external callable is ever invoked.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from .orchestrator import (ApiGuard, OrchestratorConfig, compress_context,
                           request_advice)
from .serialize import estimate_tokens
from .verifier import Verdict

MAX_CODING_ATTEMPTS = 3
CODING_N_CTX = 4096
CODING_MAX_TOKENS = 384

CHAT_SYSTEM_PROMPT = (
    "You are a helpful coding assistant. Reply with "
    "SEARCH/REPLACE patch blocks only, in exactly the format "
    "requested, with no explanation.")
CHAT_STOP_TOKENS = ("<|im_end|>", "<|endoftext|>", "<|im_start|>")
RAW_CODING_STOPS = ["<|im_end|>", "\nFILE: test", "\n\n\n"]

_PATCH_RE = re.compile(
    r"FILE:\s*(\S+)\s*\n<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n"
    r">>>>>>> REPLACE", re.S)

_FULLFILE_RE = re.compile(
    r"FULLFILE:\s*(\S+)\s*\n```(?:\w*)\n(.*?)```", re.S)

MAX_FULLFILE_LINES = 240


# ------------------------------------------------------------ ChatML helpers

def qwen_chat_prompt(user_prompt: str,
                     system: str = CHAT_SYSTEM_PROMPT) -> str:
    """Wrap a coding prompt in Qwen2.5 ChatML (idempotent)."""
    if user_prompt.startswith("<|im_start|>"):
        return user_prompt
    return (f"<|im_start|>system\n{system}<|im_end|>\n"
            f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
            "<|im_start|>assistant\n")


def strip_chat_stop(text: str) -> str:
    """Return assistant text up to the first chat stop token."""
    out = text or ""
    header = "<|im_start|>assistant\n"
    if out.startswith(header):
        out = out[len(header):]
    cut = len(out)
    for tok in CHAT_STOP_TOKENS:
        idx = out.find(tok)
        if idx != -1:
            cut = min(cut, idx)
    return out[:cut]


def coding_stops(chat_template: bool) -> list[str]:
    """llama.cpp stop list for a coding model loader."""
    if chat_template:
        return ["<|im_end|>", "<|endoftext|>"]
    return list(RAW_CODING_STOPS)


def coding_generation_kwargs(chat_template: bool,
                             grammar: Optional[str] = None) -> dict:
    """Generation kwargs for the coding loader (unit-testable model-free)."""
    kwargs = dict(max_tokens=CODING_MAX_TOKENS, temperature=0.0,
                  stop=coding_stops(chat_template))
    if grammar:
        kwargs["max_tokens"] = 256
    return kwargs


# ----------------------------------------------------------- patch + verify

def is_test_path(relpath: str) -> bool:
    """True for standard Python test file paths."""
    p = Path(relpath)
    name = p.name
    if name.startswith("test_") or name.endswith("_test.py"):
        return True
    return any(part in ("tests", "test") for part in p.parts[:-1])


def parse_patches(text: str) -> list[tuple[str, str, str]]:
    """Extract [(file, search, replace)] from model output; [] if none."""
    return [(f, s, r) for f, s, r in _PATCH_RE.findall(text or "")]


def parse_fullfiles(text: str) -> list[tuple[str, str]]:
    """Extract [(file, content)] from FULLFILE fallback blocks; [] if none."""
    return [(f.strip(), body) for f, body in _FULLFILE_RE.findall(text or "")]


def _unique_rstrip_replace(text: str, search: str,
                           replace: str) -> Optional[str]:
    """Match ``search`` ignoring trailing whitespace per line if UNIQUE.

    If that misses and ``search`` has leading/trailing blank lines (e.g.,
    when a 7B model copies prompt section separators around a small file),
    retry with outer blank lines trimmed — still strictly requiring a
    UNIQUE match.
    """
    t_lines = text.splitlines(keepends=True)
    s_lines = search.splitlines()
    if not s_lines:
        return None

    def _try_lines(cand: list[str]) -> Optional[str]:
        if not cand:
            return None
        s_norm = [ln.rstrip() for ln in cand]
        k = len(s_norm)
        hits: list[int] = []
        for i in range(0, len(t_lines) - k + 1):
            if [t_lines[j].rstrip() for j in range(i, i + k)] == s_norm:
                hits.append(i)
        if len(hits) != 1:
            return None
        idx = hits[0]
        had_nl = t_lines[idx + k - 1].endswith("\n")
        rep = replace + ("\n" if had_nl and not replace.endswith("\n") else "")
        return "".join(t_lines[:idx]) + rep + "".join(t_lines[idx + k:])

    hit = _try_lines(s_lines)
    if hit is not None:
        return hit
    trimmed = list(s_lines)
    while trimmed and not trimmed[0].strip():
        trimmed.pop(0)
    while trimmed and not trimmed[-1].strip():
        trimmed.pop()
    if trimmed and len(trimmed) != len(s_lines):
        return _try_lines(trimmed)
    return None


def apply_patches(root: Path, patches: Sequence[tuple[str, str, str]],
                  allowed_files, *, forbid_tests: bool = False,
                  tolerant_anchor: bool = False) -> None:
    """Apply SEARCH/REPLACE blocks atomically; raise ValueError on any miss.

    Every anchor must occur exactly once in the target file.  When
    ``tolerant_anchor=True`` and an exact match fails with 0 hits, a
    trailing-whitespace-normalized line match is tried ONLY if unique.
    All blocks are validated in-memory first so a bad later block never
    leaves partial writes behind.
    """
    root_resolved = Path(root).resolve()
    allowed = set(allowed_files)
    staged: dict[Path, str] = {}
    for fname, search, replace in patches:
        if fname not in allowed:
            raise ValueError(f"patch touches unknown file {fname!r}")
        if forbid_tests and is_test_path(fname):
            raise ValueError(f"patch touches test file {fname!r}")
        path = (root_resolved / fname).resolve()
        try:
            path.relative_to(root_resolved)
        except ValueError:
            raise ValueError(f"patch escapes root: {fname!r}")
        if path in staged:
            text = staged[path]
        else:
            text = path.read_text(encoding="utf-8")
        count = text.count(search)
        if count == 1:
            staged[path] = text.replace(search, replace, 1)
        elif count == 0 and tolerant_anchor:
            alt = _unique_rstrip_replace(text, search, replace)
            if alt is None:
                raise ValueError(
                    f"{fname}: SEARCH anchor occurs 0 times "
                    f"(need exactly 1)")
            staged[path] = alt
        else:
            raise ValueError(
                f"{fname}: SEARCH anchor occurs {count} times "
                f"(need exactly 1)")
    for path, new_text in staged.items():
        path.write_text(new_text, encoding="utf-8")


def apply_fullfiles(root: Path, fullfiles: Sequence[tuple[str, str]],
                    allowed_files, *, forbid_tests: bool = True,
                    max_lines: int = MAX_FULLFILE_LINES) -> None:
    """Apply FULLFILE whole-file replacements atomically for small files."""
    root_resolved = Path(root).resolve()
    allowed = set(allowed_files)
    staged: dict[Path, str] = {}
    for fname, body in fullfiles:
        if fname not in allowed:
            raise ValueError(f"FULLFILE touches unknown file {fname!r}")
        if forbid_tests and is_test_path(fname):
            raise ValueError(f"FULLFILE touches test file {fname!r}")
        path = (root_resolved / fname).resolve()
        try:
            path.relative_to(root_resolved)
        except ValueError:
            raise ValueError(f"FULLFILE escapes root: {fname!r}")
        if path.exists():
            orig_lines = len(path.read_text(encoding="utf-8").splitlines())
            if orig_lines > max_lines:
                raise ValueError(
                    f"FULLFILE refused for {fname} ({orig_lines} > "
                    f"{max_lines} lines); use SEARCH/REPLACE")
        if not body.strip():
            raise ValueError(f"FULLFILE empty body for {fname!r}")
        staged[path] = body if body.endswith("\n") else body + "\n"
    for path, new_text in staged.items():
        path.write_text(new_text, encoding="utf-8")


def verify_repo(root: Path, timeout: int = 60,
                command: Optional[Sequence[str]] = None
                ) -> tuple[bool, str, str]:
    """Run deterministic repo tests -> (ok, output_tail, runner_name)."""
    if command is not None:
        cmd = list(command)
        runner = "custom"
    else:
        try:
            import pytest  # noqa: F401
            cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-p",
                   "no:cacheprovider"]
            runner = "pytest"
        except ImportError:
            cmd = [sys.executable, "-B", "-m", "unittest", "discover", "-q"]
            runner = "unittest-fallback"
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True,
                              text=True, timeout=timeout, env=env)
        return proc.returncode == 0, \
            (proc.stdout + proc.stderr)[-4000:], runner
    except subprocess.TimeoutExpired:
        return False, f"verify timed out after {timeout}s", runner
    except OSError as exc:
        return False, f"verify runner error: {exc}", runner


def verify_repo_verdict(root: Path, timeout: int = 60,
                        command: Optional[Sequence[str]] = None) -> Verdict:
    """Run deterministic repo tests and return a standard Verdict."""
    ok, output, runner = verify_repo(root, timeout=timeout, command=command)
    artifact = f"tests:{runner}@{Path(root).name}"
    if ok:
        return Verdict(True, artifact, "")
    last_lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    reason = last_lines[-1][:200] if last_lines else "tests failed"
    return Verdict(False, artifact, reason)


# ----------------------------------------------------------- rollback helpers

class FileSnapshotRollback:
    """In-process file snapshot rollback for a workspace directory.

    Captures either an explicit ``files`` dict or every regular file
    under ``root`` (excluding ``.git`` / ``__pycache__`` / ``.aios``).
    Calling ``restore()`` restores every pristine file and deletes any
    file created during the failed attempt.
    """

    _SKIP_DIRS = frozenset({".git", "__pycache__", ".aios", ".pytest_cache"})

    def __init__(self, root: Path,
                 files: Optional[dict[str, str]] = None):
        self.root = Path(root)
        if files is not None:
            self._pristine = {rel: content.encode("utf-8")
                              for rel, content in files.items()}
        else:
            self._pristine = self._capture()

    def _capture(self) -> dict[str, bytes]:
        snap: dict[str, bytes] = {}
        if not self.root.exists():
            return snap
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in self._SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                rel = p.relative_to(self.root).as_posix()
                snap[rel] = p.read_bytes()
        return snap

    def restore(self) -> None:
        # Remove files added during the failed attempt.
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in self._SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                rel = p.relative_to(self.root).as_posix()
                if rel not in self._pristine:
                    p.unlink(missing_ok=True)
        # Restore pristine contents.
        for rel, data in self._pristine.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)


class GitRollback:
    """Git-backed rollback to a recorded commit SHA + untracked cleanup."""

    def __init__(self, root: Path, ref: Optional[str] = None,
                 scoped_paths: Optional[Sequence[str]] = None):
        self.root = Path(root)
        self.scoped_paths = tuple(scoped_paths) if scoped_paths else ()
        if ref is None:
            proc = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=self.root,
                capture_output=True, text=True, check=True)
            ref = proc.stdout.strip()
        self.ref = ref

    def restore(self) -> None:
        if self.scoped_paths:
            subprocess.run(
                ["git", "checkout", self.ref, "--", *self.scoped_paths],
                cwd=self.root, capture_output=True, text=True, check=True)
        else:
            subprocess.run(
                ["git", "reset", "--hard", self.ref],
                cwd=self.root, capture_output=True, text=True, check=True)
            subprocess.run(
                ["git", "clean", "-fd", "-e", ".aios"],
                cwd=self.root, capture_output=True, text=True, check=True)


# ---------------------------------------------- Tier-0 deterministic templates

@dataclass(frozen=True)
class Tier0Patch:
    template: str
    patches: tuple[tuple[str, str, str], ...]
    reason: str


def _is_comma_join(node: ast.AST) -> bool:
    """Match ','.join(...) or \",\".join(...)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr == "join"):
        return False
    return (isinstance(func.value, ast.Constant)
            and func.value.value == ","
            and len(node.args) == 1)


def _is_newline_join_of_comma_join(node: ast.AST) -> Optional[str]:
    """Match '\\n'.join(','.join(...) for ...) -> newline literal or None."""
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr == "join"):
        return None
    if not (isinstance(func.value, ast.Constant)
            and func.value.value in ("\n", "\r\n")):
        return None
    if len(node.args) != 1 or not isinstance(node.args[0], ast.GeneratorExp):
        return None
    gen = node.args[0]
    if _is_comma_join(gen.elt) and len(gen.generators) == 1:
        return str(func.value.value)
    return None


def _template_csv_writer(root: Path, allowed_files: Sequence[str],
                         task: str, issue: str,
                         error_log: str) -> Optional[Tier0Patch]:
    """Generalizable RFC 4180 CSV writer template (single-row or multi-row).

    Triggers only when the task/issue/error explicitly involves CSV
    quoting/round-trip AND a function in an allowed source file builds
    CSV output via hand-rolled ``','.join(...)`` (or ``'\\n'.join(','.join(...))``).
    Never hardcoded to any task or function name.
    """
    signal = f"{task}\n{issue}\n{error_log}".lower()
    if "csv" not in signal:
        return None
    if not any(k in signal for k in ("quot", "rfc 4180", "rfc4180",
                                     "csv.reader", "comma", "round-trip",
                                     "round_trip", "escape")):
        return None

    for rel in sorted(allowed_files):
        if not rel.endswith(".py") or is_test_path(rel):
            continue
        path = root / rel
        if not path.exists():
            continue
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        lines = source.splitlines()
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            if not node.args.args:
                continue
            arg_name = node.args.args[0].arg
            # Skip optional docstring when inspecting the return body.
            body = list(node.body)
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                body = body[1:]
            if len(body) != 1 or not isinstance(body[0], ast.Return):
                continue
            ret_val = body[0].value
            if ret_val is None:
                continue
            start_ln = node.lineno - 1
            end_ln = node.end_lineno
            if end_ln is None:
                continue
            old_block = "\n".join(lines[start_ln:end_ln])
            header_line = lines[start_ln]
            indent = " " * (len(header_line) - len(header_line.lstrip()))
            inner = indent + "    "

            has_csv = bool(re.search(r"(?m)^import csv\b|^from csv import\b",
                                     source))
            has_io = bool(re.search(r"(?m)^import io\b|^from io import\b",
                                    source))
            imports = []
            if not has_csv:
                imports.append("import csv")
            if not has_io:
                imports.append("import io")
            prefix = ("\n".join(imports) + "\n\n\n") if imports else ""

            if _is_comma_join(ret_val):
                new_block = (
                    f"{prefix}{header_line}\n"
                    f"{inner}buf = io.StringIO()\n"
                    f"{inner}csv.writer(buf, lineterminator='')"
                    f".writerow({arg_name})\n"
                    f"{inner}return buf.getvalue()")
                return Tier0Patch(
                    template="tier0-csv-writer-row",
                    patches=((rel, old_block, new_block),),
                    reason=f"replaced hand-rolled comma join in "
                           f"{rel}:{node.name}() with csv.writer")

            nl = _is_newline_join_of_comma_join(ret_val)
            if nl is not None:
                nl_repr = repr(nl)
                new_block = (
                    f"{prefix}{header_line}\n"
                    f"{inner}buf = io.StringIO()\n"
                    f"{inner}csv.writer(buf, lineterminator={nl_repr})"
                    f".writerows({arg_name})\n"
                    f"{inner}out = buf.getvalue()\n"
                    f"{inner}return out[:-len({nl_repr})] "
                    f"if out.endswith({nl_repr}) else out")
                return Tier0Patch(
                    template="tier0-csv-writer-rows",
                    patches=((rel, old_block, new_block),),
                    reason=f"replaced hand-rolled multi-row comma join in "
                           f"{rel}:{node.name}() with csv.writer")
    return None


def _is_mutable_literal(node: ast.AST) -> Optional[str]:
    """Return constructor snippet for mutable default literals ({}, [], set())."""
    if isinstance(node, ast.Dict) and not node.keys:
        return "{}"
    if isinstance(node, ast.List) and not node.elts:
        return "[]"
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "set" and not node.args and not node.keywords):
        return "set()"
    return None


def _param_is_mutated(func: ast.FunctionDef, param: str) -> bool:
    """True if ``param`` is mutated via subscript assign or mutator method."""
    mutators = {"append", "extend", "insert", "pop", "remove", "clear",
                "update", "add", "discard", "setdefault"}
    for n in ast.walk(func):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if (isinstance(t, ast.Subscript)
                        and isinstance(t.value, ast.Name)
                        and t.value.id == param):
                    return True
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name)
                and n.func.value.id == param
                and n.func.attr in mutators):
            return True
    return False


def _template_mutable_default(root: Path, allowed_files: Sequence[str],
                              task: str, issue: str,
                              error_log: str) -> Optional[Tier0Patch]:
    """Generalizable mutable-default-argument template (dict / list / set).

    Rewrites ``def f(..., x={})`` (or ``[]`` / ``set()``) to ``x=None``
    plus ``if x is None: x = {}`` when ``x`` is mutated inside ``f``.
    """
    for rel in sorted(allowed_files):
        if not rel.endswith(".py") or is_test_path(rel):
            continue
        path = root / rel
        if not path.exists():
            continue
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        lines = source.splitlines()
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            args = node.args.args
            defaults = node.args.defaults
            if not defaults:
                continue
            offset = len(args) - len(defaults)
            for idx, dflt in enumerate(defaults):
                ctor = _is_mutable_literal(dflt)
                if ctor is None:
                    continue
                param = args[offset + idx].arg
                if not _param_is_mutated(node, param):
                    continue
                start_ln = node.lineno - 1
                end_ln = node.end_lineno
                if end_ln is None:
                    continue
                old_block = "\n".join(lines[start_ln:end_ln])
                # Only rewrite single-line def headers safely.
                header = lines[start_ln]
                pattern = re.compile(
                    rf"\b{re.escape(param)}\s*=\s*{re.escape(ctor)}")
                new_header, nsubs = pattern.subn(f"{param}=None", header,
                                                 count=1)
                if nsubs != 1:
                    continue
                body_lines = lines[start_ln + 1:end_ln]
                if not body_lines:
                    continue
                # Preserve docstring if first body statement is a string.
                insert_at = 0
                if (isinstance(node.body[0], ast.Expr)
                        and isinstance(node.body[0].value, ast.Constant)
                        and isinstance(node.body[0].value.value, str)
                        and node.body[0].end_lineno is not None):
                    insert_at = node.body[0].end_lineno - node.lineno
                body_indent = " " * (
                    len(body_lines[0]) - len(body_lines[0].lstrip()))
                guard = [
                    f"{body_indent}if {param} is None:",
                    f"{body_indent}    {param} = {ctor}",
                ]
                new_lines = ([new_header] + body_lines[:insert_at]
                             + guard + body_lines[insert_at:])
                new_block = "\n".join(new_lines)
                return Tier0Patch(
                    template="tier0-mutable-default-arg",
                    patches=((rel, old_block, new_block),),
                    reason=f"replaced mutable default {param}={ctor} "
                           f"in {rel}:{node.name}() with None guard")
    return None


Tier0TemplateFn = Callable[[Path, Sequence[str], str, str, str],
                           Optional[Tier0Patch]]

DEFAULT_TIER0_TEMPLATES: tuple[Tier0TemplateFn, ...] = (
    _template_csv_writer,
    _template_mutable_default,
)


def match_tier0_template(root: Path, allowed_files: Sequence[str],
                         task: str, issue: str, error_log: str,
                         templates: Sequence[Tier0TemplateFn] =
                         DEFAULT_TIER0_TEMPLATES) -> Optional[Tier0Patch]:
    """Return the first matching deterministic Tier-0 patch, or None."""
    for fn in templates:
        hit = fn(root, allowed_files, task, issue, error_log)
        if hit is not None:
            return hit
    return None


# ------------------------------------------------------ coding prompt + loop

def build_coding_prompt(root: Path, *, task: str, issue: str,
                        source_files: Sequence[str],
                        test_files: Sequence[str],
                        error_log: str,
                        failed_attempts: Sequence[str] = (),
                        compressed: bool = True,
                        memo: str = "",
                        decisions_context: str = "",
                        repo_context: str = "",
                        hint: str = "",
                        allow_fullfile: bool = False) -> str:
    """Build the SEARCH/REPLACE coding prompt with optional Tier-0 compression."""
    sources = "\n\n".join(
        f"--- {name} ---\n{(root / name).read_text(encoding='utf-8')}"
        for name in sorted(source_files) if (root / name).exists())
    tests = "\n\n".join(
        f"--- {name} ---\n{(root / name).read_text(encoding='utf-8')}"
        for name in sorted(test_files) if (root / name).exists())
    if compressed:
        ctx = compress_context(
            task + (" " + issue if issue else ""),
            error_log=error_log,
            failed_attempts=failed_attempts,
            max_input_tokens=1500,
            include_memo_instruction=False)
        failure = (ctx.text
                   + "\n\nReply with SEARCH/REPLACE patch blocks only.")
    else:
        failure = (
            "FAILING TEST OUTPUT:\n" + error_log[-2000:]
            + ("\nALREADY TRIED AND FAILED:\n" + "\n".join(failed_attempts)
               if failed_attempts else ""))
    dec_block = (f"\n\nPROJECT DECISIONS (must respect):\n"
                 f"{decisions_context.strip()}\n"
                 if decisions_context.strip() else "")
    repo_block = (
        f"\n\nREAD-ONLY REPO CONTEXT (contracts & dependency signatures; "
        f"NEVER edit these files):\n{repo_context.strip()}\n"
        if repo_context.strip() else "")
    scope_note = (
        f" Only edit: {', '.join(sorted(source_files))}."
        if repo_context.strip() and source_files else "")
    hint_block = f"\n\n{hint}\n" if hint else ""
    memo_block = f"\n\nAdvisor memo:\n{memo}\n" if memo else ""
    fullfile_hint = (
        "\nAlternatively, because an earlier SEARCH anchor missed on this "
        "small file, you may reply with the complete fixed file as:\n"
        "FULLFILE: <path>\n```python\n<complete updated file>\n```\n"
        if allow_fullfile else "")
    return (
        "You are fixing a small Python repo. Reply with "
        "SEARCH/REPLACE patch blocks ONLY, in exactly this "
        "format, no explanation:\n"
        "FILE: <path>\n<<<<<<< SEARCH\n<exact existing lines>\n"
        "=======\n<replacement lines>\n>>>>>>> REPLACE\n"
        "The SEARCH text must occur exactly once. Do not edit "
        f"test files.{scope_note}{fullfile_hint}\n\n"
        f"ISSUE: {issue}\nTASK: {task}\n\n"
        f"SOURCE:\n{sources}\n\nTESTS (read-only):\n{tests}"
        f"{repo_block}{dec_block}\n\n{failure}{hint_block}{memo_block}")


@dataclass
class CodingResult:
    ok: bool = False
    verdict: Optional[Verdict] = None
    wall_s: float = 0.0
    rule_steps: int = 0          # verified Tier-0 deterministic template hits
    tier0_attempts: int = 0
    model_decodes: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    retries: int = 0
    rollbacks: int = 0
    advisor_calls: int = 0
    advisor_status: str = ""
    advisor_tokens_in: int = 0
    advisor_tokens_out: int = 0
    segments: list[dict] = field(default_factory=list)
    history: list[str] = field(default_factory=list)
    failure_reason: str = ""
    last_error_log: str = ""
    runner: str = ""

    @property
    def tokens_total(self) -> int:
        return (self.tokens_in + self.tokens_out
                + self.advisor_tokens_in + self.advisor_tokens_out)


def _discover_repo_files(root: Path,
                         allowed_files: Optional[Sequence[str]] = None
                         ) -> tuple[list[str], list[str]]:
    """Split repo files into (editable_source_files, readonly_test_files)."""
    skip = {".git", "__pycache__", ".aios", ".pytest_cache"}
    all_files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in filenames:
            p = Path(dirpath) / fn
            all_files.append(p.relative_to(root).as_posix())
    all_files.sort()
    tests = [f for f in all_files if is_test_path(f)]
    if allowed_files is not None:
        sources = [f for f in allowed_files if not is_test_path(f)]
    else:
        sources = [f for f in all_files if not is_test_path(f)]
    return sources, tests


def run_coding_task(
    root: Path,
    task: str,
    model: Callable[[str, Optional[str]], str],
    *,
    task_id: str = "coding-task",
    issue: str = "",
    allowed_files: Optional[Sequence[str]] = None,
    test_files: Optional[Sequence[str]] = None,
    max_attempts: int = MAX_CODING_ATTEMPTS,
    chat_template: bool = True,
    compressed: bool = True,
    verify_cmd: Optional[Sequence[str]] = None,
    verify_timeout: int = 60,
    require_initial_fail: bool = False,
    rollback=None,
    tier0_templates: bool = False,
    templates: Sequence[Tier0TemplateFn] = DEFAULT_TIER0_TEMPLATES,
    decisions_context: str = "",
    repo_context: str = "",
    hint: str = "",
    orchestrator_config: Optional[OrchestratorConfig] = None,
    api_guard: Optional[ApiGuard] = None,
    advisor_callable: Optional[Callable[[str], str]] = None,
    confirm_callable: Optional[Callable[[dict], bool]] = None,
    summarizer: Optional[Callable[[str], str]] = None,
    repo_map: str = "",
    model_label: str = "coding7b",
    allow_fullfile_first: bool = False,
    iterative_on_test_fail: bool = False,
) -> CodingResult:
    """Execute one coding unit through the practical-v2 coding loop.

    Order:
    1. Initial deterministic test verification (0 decodes if already green
       unless ``require_initial_fail=True``).
    2. Optional Tier-0 deterministic AST template pass (0 decodes;
       verified by tests, rolled back immediately on failure).
    3. Up to ``max_attempts`` (default 3) local 7B instruct + ChatML
       SEARCH/REPLACE attempts with rollback between retries.
    4. Optional Tier-3 advisor memo escalation ONLY after rollback when
       ``orchestrator_config.api_enabled`` is True (NEVER in
       ``local_only`` mode) and ``ApiGuard`` + ``confirm_callable``
       approve.  One final local attempt uses the validated memo.
    """
    t0 = time.monotonic()
    root = Path(root)
    res = CodingResult()

    disc_src, disc_tests = _discover_repo_files(root, allowed_files)
    editable = list(disc_src)
    ro_tests = list(test_files) if test_files is not None else disc_tests

    if rollback is None:
        rollback = FileSnapshotRollback(root)

    ok0, error_log, runner = verify_repo(
        root, timeout=verify_timeout, command=verify_cmd)
    res.runner = runner
    if ok0:
        if require_initial_fail:
            raise ValueError(
                f"{task_id}: repo passes before any patch; task is broken")
        res.ok = True
        res.verdict = Verdict(True, f"tests:{runner}@{root.name}", "")
        res.history.append("verify: already passing")
        res.wall_s = round(time.monotonic() - t0, 3)
        return res

    # Step 2: optional Tier-0 deterministic templates (0 decodes, verified!)
    if tier0_templates:
        hit = match_tier0_template(
            root, editable, task, issue, error_log, templates=templates)
        if hit is not None:
            res.tier0_attempts += 1
            try:
                apply_patches(root, hit.patches, editable, forbid_tests=True)
                ok_t0, err_t0, runner = verify_repo(
                    root, timeout=verify_timeout, command=verify_cmd)
                note = "tests pass" if ok_t0 else "tests still fail"
            except Exception as exc:
                ok_t0 = False
                err_t0 = f"tier0 patch rejected: {exc}\n{error_log}"
                note = f"patch rejected: {exc}"
            res.segments.append(dict(
                label=hit.template, model="tier0-template",
                done=ok_t0, failed=not ok_t0,
                chat_template=False, advisor_memo=False,
                patches=len(hit.patches), note=note, reason=hit.reason))
            res.history.append(f"{hit.template}: {note}")
            if ok_t0:
                res.ok = True
                res.rule_steps += 1
                res.verdict = Verdict(True, f"tests:{runner}@{root.name}", "")
                res.wall_s = round(time.monotonic() - t0, 3)
                return res
            # Roll back immediately if the template didn't solve the tests.
            rollback.restore()
            res.rollbacks += 1

    # Step 3: local 7B instruct + ChatML attempts with rollback between tries
    failed: list[str] = []
    attempts: list[tuple[str, str]] = [
        (f"coding-{i + 1}", "") for i in range(max_attempts)
    ]
    all_small = all(
        (not (root / f).exists())
        or len((root / f).read_text(encoding="utf-8").splitlines())
        <= MAX_FULLFILE_LINES
        for f in editable)
    anchor_missed = False
    advisor_tried = False
    last_patch_clean_compile = False
    idx = 0
    while idx < len(attempts):
        label, memo = attempts[idx]
        if idx > 0:
            if not (iterative_on_test_fail and last_patch_clean_compile):
                rollback.restore()
                res.rollbacks += 1
            res.retries += 1

        allow_ff = bool((allow_fullfile_first or (idx > 0 and anchor_missed)) and all_small)
        prompt = build_coding_prompt(
            root, task=task, issue=issue,
            source_files=editable, test_files=ro_tests,
            error_log=error_log, failed_attempts=failed,
            compressed=compressed, memo=memo,
            decisions_context=decisions_context,
            repo_context=repo_context, hint=hint,
            allow_fullfile=allow_ff)
        if chat_template:
            prompt = qwen_chat_prompt(prompt)

        res.model_decodes += 1
        res.tokens_in += estimate_tokens(prompt)
        raw = model(prompt, None) or ""
        res.tokens_out += estimate_tokens(raw)
        if chat_template:
            raw = strip_chat_stop(raw)

        patches = parse_patches(raw)
        fullfiles = parse_fullfiles(raw) if allow_ff else []
        if allow_ff and not patches and not fullfiles and len(editable) == 1:
            m_py = re.search(r"```(?:python|py)?\s*\n(.*?)```", raw, re.S)
            if m_py:
                fullfiles = [(editable[0], m_py.group(1))]
        last_patch_clean_compile = False
        try:
            if not patches and not fullfiles:
                raise ValueError("no SEARCH/REPLACE block in reply")
            if patches:
                apply_patches(root, patches, editable, forbid_tests=True,
                              tolerant_anchor=True)
            if fullfiles:
                apply_fullfiles(root, fullfiles, editable, forbid_tests=True)
            # Check syntax on edited Python files before deciding whether iterative
            # retry can safely build on this state (syntax errors always roll back).
            syntax_ok = True
            for ef in editable:
                ep = root / ef
                if ef.endswith(".py") and ep.exists():
                    try:
                        ast.parse(ep.read_text(encoding="utf-8"))
                    except SyntaxError:
                        syntax_ok = False
                        break
            ok, error_log, runner = verify_repo(
                root, timeout=verify_timeout, command=verify_cmd)
            last_patch_clean_compile = syntax_ok
            note = "tests pass" if ok else "tests still fail"
        except Exception as exc:
            ok = False
            note = f"patch rejected: {exc}"
            if "SEARCH anchor occurs" in str(exc) or "no SEARCH/REPLACE" in str(exc):
                anchor_missed = True
            error_log = f"{note}\n{error_log}"

        res.history.append(f"{label}: {note}")
        res.segments.append(dict(
            label=label, model=model_label,
            done=ok, failed=not ok,
            chat_template=bool(chat_template),
            advisor_memo=bool(memo),
            patches=len(patches) + len(fullfiles), note=note))
        if ok:
            res.ok = True
            res.verdict = Verdict(True, f"tests:{runner}@{root.name}", "")
            res.wall_s = round(time.monotonic() - t0, 3)
            return res

        touched = [p[0] for p in patches] + [f[0] for f in fullfiles]
        failed.append(
            f"{label}: {note}; patch files {touched}")
        idx += 1

        # Step 4: opt-in guarded Tier-3 advisor after max local retries
        if (idx == len(attempts) and not advisor_tried
                and orchestrator_config is not None
                and orchestrator_config.api_enabled
                and advisor_callable is not None):
            advisor_tried = True
            # Rollback BEFORE advisor trigger (breakwater 3 contract).
            rollback.restore()
            res.rollbacks += 1
            guard = api_guard or ApiGuard(orchestrator_config)
            adv = request_advice(
                orchestrator_config, guard,
                task_id=task_id,
                task=task + (" " + issue if issue else ""),
                trigger="rollback_after_max_retries",
                api_callable=advisor_callable,
                repo_map=repo_map,
                error_log=error_log,
                failed_attempts=failed,
                summarizer=summarizer,
                confirm=confirm_callable)
            res.advisor_status = adv.status
            if adv.status in ("memo", "invalid_memo"):
                res.advisor_calls += 1
                if adv.context is not None:
                    res.advisor_tokens_in += adv.context.est_input_tokens
                if adv.memo is not None:
                    res.advisor_tokens_out += adv.memo.est_output_tokens
            if adv.status == "memo" and adv.memo is not None:
                attempts.append(("post-advisor", adv.memo.text))

    # Leave repo clean on failure.
    rollback.restore()
    res.rollbacks += 1
    res.ok = False
    last_note = res.history[-1] if res.history else "coding attempts failed"
    res.failure_reason = last_note
    res.last_error_log = (error_log or "")[-1500:]
    res.verdict = Verdict(False, f"tests:{runner}@{root.name}", last_note)
    res.wall_s = round(time.monotonic() - t0, 3)
    return res
