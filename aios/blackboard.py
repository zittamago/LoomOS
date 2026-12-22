"""Project blackboard for multi-unit projects (LARGE-PROJECT.md rung 2).

Provides the deterministic external state machine that keeps local
orchestra units small, verifiable, and restartable across crashes/kills:

1. **Typed Task DAG** persisted in SQLite (WAL + FULL sync) at
   ``<project_root>/.aios/blackboard.sqlite``.
   - Every unit MUST declare a machine-checkable ``PostconditionSpec``
     ("no test / no postcondition, no unit").
   - ``validate_dag`` enforces acyclicity, valid dependencies, required
     postconditions, and ordering between units with overlapping file
     scopes.
   - ``propose_dag`` lets a 7B planner propose a JSON DAG and validates
     it deterministically with one reasoned retry.
2. **Append-only Decision Log** (SQLite + ``.aios/decisions.jsonl``),
   auto-redacted via ``aios.orchestrator.redact``, compressed into
   per-unit prompts so unit 12 never contradicts unit 3.
3. **Artifact Blackboard** under ``.aios/artifacts/<unit_id>/`` passing
   SHA-256 file references between dependent units (never clipboard).
4. **Git State Machine**: one commit per verified unit
   (``aios(<unit_id>): <title>``); automatic ``git reset --hard`` +
   ``git clean -fd -e .aios`` rollback on failure or crash recovery.
5. **Crash-safe Resume-after-Kill**: before executing a unit, the runner
   persists ``status="running"`` + ``pre_unit_sha`` to SQLite.  If the
   process is killed (e.g. ``SIGKILL``) mid-unit leaving dirty files,
   the next run's ``recover_interrupted()`` rolls back the dirty tree
   to ``pre_unit_sha``, resets the interrupted unit to ``pending``,
   skips every already-``verified`` unit, and completes the DAG.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

from .coding_worker import FileSnapshotRollback, verify_repo_verdict
from .orchestrator import redact
from .repo_map import (ArchRule, AssembledContext, RepoMap,
                       assemble_unit_context, build_repo_map,
                       detect_signature_breaks, verify_arch_rules)
from .serialize import estimate_tokens
from .verifier import Verdict, verify_cli, verify_file, verify_gsettings

UNIT_KINDS = ("contract", "coding", "gui", "artifact", "test", "verify")
UNIT_STATUSES = ("pending", "running", "verified", "failed", "blocked")
POSTCONDITION_KINDS = ("tests", "file", "cli", "gsettings", "predicate")
ROLLBACK_METHODS = ("git", "file_snapshot", "none")


class DagValidationError(ValueError):
    """Raised when a project DAG violates safety/verifiability contracts."""


# ------------------------------------------------------------ typed schema

@dataclass(frozen=True)
class PostconditionSpec:
    """Machine-checkable exit condition required on every unit."""
    kind: str                               # tests | file | cli | gsettings | predicate
    target: str = ""                        # path / schema:key / predicate_id / "."
    expect: str = ""                        # substring / expected value
    command: tuple[str, ...] = ()           # for cli or custom tests
    exact: bool = False                     # exact file content match when True

    def validate(self, unit_id: str = "") -> None:
        prefix = f"unit {unit_id!r}: " if unit_id else ""
        if self.kind not in POSTCONDITION_KINDS:
            raise DagValidationError(
                f"{prefix}invalid postcondition kind {self.kind!r} "
                f"(expected one of {POSTCONDITION_KINDS})")
        if self.kind == "file" and not self.target.strip():
            raise DagValidationError(
                f"{prefix}file postcondition requires a target path")
        if self.kind == "cli" and not self.command:
            raise DagValidationError(
                f"{prefix}cli postcondition requires a command")
        if self.kind == "gsettings" and "/" not in self.target:
            raise DagValidationError(
                f"{prefix}gsettings postcondition target must be "
                "'schema/key'")
        if self.kind == "predicate" and not self.target.strip():
            raise DagValidationError(
                f"{prefix}predicate postcondition requires a predicate name")

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "target": self.target,
            "expect": self.expect,
            "command": list(self.command),
            "exact": self.exact,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PostconditionSpec":
        if not isinstance(d, dict):
            raise DagValidationError("postcondition must be a dict")
        return cls(
            kind=str(d.get("kind", "")).strip(),
            target=str(d.get("target", "")),
            expect=str(d.get("expect", "")),
            command=tuple(str(x) for x in d.get("command", ())),
            exact=bool(d.get("exact", False)),
        )

    def check(
        self,
        project_root: Path,
        *,
        predicates: Optional[dict[str, Callable[[], bool]]] = None,
        runner: Optional[Callable] = None,
    ) -> Verdict:
        """Deterministically evaluate this postcondition (never raises)."""
        root = Path(project_root)
        if self.kind == "tests":
            target_dir = (root / self.target) if self.target else root
            cmd = list(self.command) if self.command else None
            return verify_repo_verdict(target_dir, command=cmd)
        if self.kind == "file":
            p = (root / self.target)
            if self.exact and self.expect:
                return verify_file(str(p), exists=True, equals=self.expect)
            if self.expect:
                return verify_file(str(p), exists=True, contains=self.expect)
            return verify_file(str(p), exists=True)
        if self.kind == "cli":
            kw = {}
            if runner is not None:
                kw["runner"] = runner
            if self.expect:
                kw["stdout_contains"] = self.expect
            return verify_cli(self.command, **kw)
        if self.kind == "gsettings":
            schema, _, key = self.target.partition("/")
            kw = {"runner": runner} if runner is not None else {}
            return verify_gsettings(schema, key, self.expect, **kw)
        if self.kind == "predicate":
            fn = (predicates or {}).get(self.target)
            if fn is None:
                return Verdict(False, f"predicate:{self.target}",
                               f"unregistered predicate {self.target!r}")
            try:
                ok = bool(fn())
            except Exception as exc:
                return Verdict(False, f"predicate:{self.target}",
                               f"predicate raised: {exc!r}")
            return Verdict(ok, f"predicate:{self.target}",
                           "" if ok else "predicate returned False")
        return Verdict(False, None, f"unsupported postcondition {self.kind!r}")


@dataclass(frozen=True)
class UnitBudget:
    max_attempts: int = 3
    max_decodes: int = 24
    max_wall_s: float = 300.0

    def to_dict(self) -> dict:
        return {
            "max_attempts": self.max_attempts,
            "max_decodes": self.max_decodes,
            "max_wall_s": self.max_wall_s,
        }

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "UnitBudget":
        d = d or {}
        return cls(
            max_attempts=int(d.get("max_attempts", 3)),
            max_decodes=int(d.get("max_decodes", 24)),
            max_wall_s=float(d.get("max_wall_s", 300.0)),
        )


@dataclass
class ProjectUnit:
    unit_id: str
    title: str
    kind: str
    goal: str
    postcondition: Optional[PostconditionSpec]
    allowed_scope: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    contract_files: tuple[str, ...] = ()
    transaction_id: str = ""
    budget: UnitBudget = field(default_factory=UnitBudget)
    rollback_method: str = "git"
    # Persisted runtime state
    status: str = "pending"
    attempts: int = 0
    pre_unit_sha: Optional[str] = None
    commit_sha: Optional[str] = None
    ban_summaries: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)
    last_error: str = ""
    metrics: dict = field(default_factory=dict)

    def to_spec_dict(self) -> dict:
        return {
            "unit_id": self.unit_id,
            "title": self.title,
            "kind": self.kind,
            "goal": self.goal,
            "postcondition": (self.postcondition.to_dict()
                              if self.postcondition else None),
            "allowed_scope": list(self.allowed_scope),
            "depends_on": list(self.depends_on),
            "contract_files": list(self.contract_files),
            "transaction_id": self.transaction_id,
            "budget": self.budget.to_dict(),
            "rollback_method": self.rollback_method,
        }

    @classmethod
    def from_spec_dict(cls, d: dict) -> "ProjectUnit":
        if not isinstance(d, dict):
            raise DagValidationError("unit must be a mapping")
        pc_raw = d.get("postcondition")
        pc = PostconditionSpec.from_dict(pc_raw) if pc_raw is not None else None
        return cls(
            unit_id=str(d.get("unit_id", "")).strip(),
            title=str(d.get("title", "")).strip(),
            kind=str(d.get("kind", "")).strip(),
            goal=str(d.get("goal", "")).strip(),
            postcondition=pc,
            allowed_scope=tuple(str(x) for x in d.get("allowed_scope", ())),
            depends_on=tuple(str(x) for x in d.get("depends_on", ())),
            contract_files=tuple(str(x) for x in d.get("contract_files", ())),
            transaction_id=str(d.get("transaction_id", "")).strip(),
            budget=UnitBudget.from_dict(d.get("budget")),
            rollback_method=str(d.get("rollback_method", "git")).strip(),
        )


@dataclass(frozen=True)
class DecisionRecord:
    decision_id: int
    timestamp: str
    area: str
    tier: str
    summary: str
    rationale: str = ""
    unit_id: str = ""


# ----------------------------------------------------------- DAG validation

def reachable(adj: dict[str, set[str]], start: str) -> set[str]:
    """Transitive closure of ``adj`` from ``start`` (excluding ``start``
    itself unless a cycle leads back to it).  Public API for architect."""
    seen: set[str] = set()
    stack = list(adj.get(start, ()))
    while stack:
        cur = stack.pop()
        if cur not in seen:
            seen.add(cur)
            stack.extend(adj.get(cur, ()))
    return seen


# Back-compat private alias (internal callers predate the public name).
_reachable = reachable


def validate_dag(units: Sequence[ProjectUnit]) -> list[str]:
    """Deterministically validate a project DAG; return topological order.

    Enforces:
    1. Non-empty DAG, unique valid unit_ids.
    2. Every unit has a non-empty goal, valid kind, positive budget,
       valid rollback_method, and a valid machine-checkable postcondition
       ("no test / no postcondition, no unit").
    3. All dependencies exist and graph is acyclic.
    4. Any two units sharing an ``allowed_scope`` entry must have an
       ordering dependency (direct or transitive) so concurrent/reordered
       execution cannot corrupt shared files.
    """
    if not units:
        raise DagValidationError("DAG must contain at least 1 unit")

    by_id: dict[str, ProjectUnit] = {}
    for u in units:
        if not u.unit_id:
            raise DagValidationError("unit_id must be non-empty")
        if u.unit_id in by_id:
            raise DagValidationError(f"duplicate unit_id {u.unit_id!r}")
        if u.kind not in UNIT_KINDS:
            raise DagValidationError(
                f"unit {u.unit_id!r}: invalid kind {u.kind!r} "
                f"(expected one of {UNIT_KINDS})")
        if not u.goal.strip():
            raise DagValidationError(f"unit {u.unit_id!r}: empty goal")
        if u.postcondition is None:
            raise DagValidationError(
                f"unit {u.unit_id!r}: missing required postcondition "
                "(no test / no postcondition, no unit)")
        u.postcondition.validate(u.unit_id)
        if u.budget.max_attempts < 1 or u.budget.max_decodes < 0 \
                or u.budget.max_wall_s <= 0:
            raise DagValidationError(
                f"unit {u.unit_id!r}: invalid budget {u.budget}")
        if u.rollback_method not in ROLLBACK_METHODS:
            raise DagValidationError(
                f"unit {u.unit_id!r}: invalid rollback_method "
                f"{u.rollback_method!r}")
        by_id[u.unit_id] = u

    # Check dependencies exist + Kahn topological sort
    indeg: dict[str, int] = {uid: 0 for uid in by_id}
    children: dict[str, list[str]] = {uid: [] for uid in by_id}
    dep_adj: dict[str, set[str]] = {uid: set() for uid in by_id}
    for u in units:
        for dep in u.depends_on:
            if dep not in by_id:
                raise DagValidationError(
                    f"unit {u.unit_id!r}: unknown dependency {dep!r}")
            if dep == u.unit_id:
                raise DagValidationError(
                    f"unit {u.unit_id!r}: cannot depend on itself")
            children[dep].append(u.unit_id)
            dep_adj[u.unit_id].add(dep)
            indeg[u.unit_id] += 1

    queue = deque(uid for uid, d in indeg.items() if d == 0)
    topo: list[str] = []
    while queue:
        cur = queue.popleft()
        topo.append(cur)
        for nxt in children[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(topo) != len(by_id):
        cycle_nodes = sorted(uid for uid, d in indeg.items() if d > 0)
        raise DagValidationError(f"DAG contains a cycle: {cycle_nodes}")

    # Scope overlap check: overlapping scopes require transitive ordering.
    ancestors = {uid: _reachable(dep_adj, uid) for uid in by_id}
    unit_list = list(units)
    for i in range(len(unit_list)):
        a = unit_list[i]
        scope_a = {s.strip() for s in a.allowed_scope if s.strip()}
        if not scope_a:
            continue
        for j in range(i + 1, len(unit_list)):
            b = unit_list[j]
            scope_b = {s.strip() for s in b.allowed_scope if s.strip()}
            overlap = scope_a & scope_b
            if not overlap:
                continue
            ordered = (a.unit_id in ancestors[b.unit_id]
                       or b.unit_id in ancestors[a.unit_id])
            if not ordered:
                raise DagValidationError(
                    f"unordered scope overlap between {a.unit_id!r} and "
                    f"{b.unit_id!r} on {sorted(overlap)}; add a dependency")

    return topo


# ----------------------------------------------- 7B planner DAG proposal

DAG_PLANNER_PROMPT = """\
Decompose the project goal into a JSON task DAG of small, verifiable units.
Reply with JSON ONLY:
{{"units": [
  {{"unit_id": "u1", "title": "...", "kind": "coding|artifact|gui|test|verify",
    "goal": "...", "allowed_scope": ["path.py"],
    "depends_on": [],
    "postcondition": {{"kind": "tests|file|cli", "target": "...", "expect": ""}}}}
]}}
Rules:
- Every unit MUST have a machine-checkable postcondition (no unit without test/check).
- Keep units small: one file or one screen per unit.
- If two units touch the same file in allowed_scope, one MUST depend on the other.
- No cycles.

Project goal: {goal}
Context:
{context}
"""


def parse_dag_json(text: str) -> list[ProjectUnit]:
    """Parse planner JSON into ProjectUnit objects."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise DagValidationError("planner output contains no JSON object")
    data = json.loads(text[start:end + 1])
    raw_units = data.get("units")
    if not isinstance(raw_units, list) or not raw_units:
        raise DagValidationError("planner JSON must have non-empty 'units' list")
    return [ProjectUnit.from_spec_dict(item) for item in raw_units]


def propose_dag(
    goal: str,
    planner: Callable[[str, str], str],
    *,
    context: str = "",
    max_retries: int = 1,
) -> tuple[list[ProjectUnit], list[str], int]:
    """7B proposes a typed DAG -> runtime validates deterministically.

    Retries with the exact validation error up to ``max_retries`` times.
    Returns ``(units, topo_order, planner_calls)``.
    """
    prompt = DAG_PLANNER_PROMPT.format(goal=goal.strip(),
                                       context=context.strip())
    last_err: Optional[Exception] = None
    calls = 0
    for attempt in range(max_retries + 1):
        calls += 1
        raw = planner(prompt, "") or ""
        try:
            units = parse_dag_json(raw)
            topo = validate_dag(units)
            return units, topo, calls
        except Exception as exc:
            last_err = exc
            if attempt < max_retries:
                prompt += (f"\nYour previous DAG was rejected: {exc}\n"
                           "Fix the error and reply with valid JSON only.\n")
    raise DagValidationError(f"DAG proposal rejected after {calls} call(s): "
                             f"{last_err}")


# --------------------------------------------------------- git state helpers

def _is_git_repo(root: Path) -> bool:
    return (Path(root) / ".git").exists()


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=Path(root),
        capture_output=True,
        text=True,
        check=check,
    )


def _git_head(root: Path) -> Optional[str]:
    if not _is_git_repo(root):
        return None
    proc = _git(root, "rev-parse", "HEAD", check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def _git_rollback(root: Path, sha: str) -> None:
    """Hard-reset working tree to ``sha`` while preserving ``.aios/``."""
    _git(root, "reset", "--hard", sha, check=True)
    _git(root, "clean", "-fd", "-e", ".aios", check=True)


def _git_commit_unit(root: Path, unit: ProjectUnit) -> Optional[str]:
    """Stage project changes (never .aios/) and commit a verified unit."""
    if not _is_git_repo(root):
        return None
    # Stage tracked + untracked changes except .aios
    status = _git(root, "status", "--porcelain", check=True).stdout
    changed = []
    for line in status.splitlines():
        if not line.strip():
            continue
        rel = line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1]
        if rel == ".aios" or rel.startswith(".aios/"):
            continue
        changed.append(rel)
    if not changed:
        return _git_head(root)
    _git(root, "add", "--", *changed, check=True)
    msg = f"aios({unit.unit_id}): {unit.title or unit.goal[:60]}"
    _git(root, "commit", "-m", msg, check=True)
    return _git_head(root)


# --------------------------------------------------------- ProjectBlackboard

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ProjectBlackboard:
    """Crash-safe SQLite + JSONL external state for multi-unit projects."""

    def __init__(self, project_root: Path):
        self.project_root = Path(project_root).resolve()
        self.state_dir = self.project_root / ".aios"
        self.db_path = self.state_dir / "blackboard.sqlite"
        self.decisions_path = self.state_dir / "decisions.jsonl"
        self.events_path = self.state_dir / "events.jsonl"
        self.artifacts_dir = self.state_dir / "artifacts"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS units (
                    unit_id TEXT PRIMARY KEY,
                    seq INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    postcondition_json TEXT NOT NULL,
                    allowed_scope_json TEXT NOT NULL,
                    depends_on_json TEXT NOT NULL,
                    contract_files_json TEXT NOT NULL DEFAULT '[]',
                    transaction_id TEXT NOT NULL DEFAULT '',
                    budget_json TEXT NOT NULL,
                    rollback_method TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    pre_unit_sha TEXT,
                    commit_sha TEXT,
                    ban_summaries_json TEXT NOT NULL DEFAULT '[]',
                    artifact_refs_json TEXT NOT NULL DEFAULT '[]',
                    last_error TEXT NOT NULL DEFAULT '',
                    metrics_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS decisions (
                    decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    area TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    unit_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)
            # Safe migration for DBs created before contract_files/transaction_id
            cols = {r["name"] for r in conn.execute(
                "PRAGMA table_info(units)").fetchall()}
            if "contract_files_json" not in cols:
                conn.execute(
                    "ALTER TABLE units ADD COLUMN contract_files_json "
                    "TEXT NOT NULL DEFAULT '[]'")
            if "transaction_id" not in cols:
                conn.execute(
                    "ALTER TABLE units ADD COLUMN transaction_id "
                    "TEXT NOT NULL DEFAULT ''")

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value))

    def get_meta(self, key: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row is not None else None

    def delete_meta(self, key: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM meta WHERE key = ?", (key,))

    def _log_event(self, event: dict) -> None:
        payload = {"ts": _utc_now(), **event}
        line = redact(json.dumps(payload, ensure_ascii=False))
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()

    def register_dag(self, units: Sequence[ProjectUnit]) -> list[str]:
        """Validate and persist a DAG (idempotent on already-registered IDs)."""
        topo = validate_dag(units)
        by_id = {u.unit_id: u for u in units}
        with self._connect() as conn:
            for seq, uid in enumerate(topo):
                u = by_id[uid]
                existing = conn.execute(
                    "SELECT unit_id FROM units WHERE unit_id = ?",
                    (uid,)).fetchone()
                if existing is not None:
                    continue
                conn.execute(
                    """INSERT INTO units (
                        unit_id, seq, title, kind, goal,
                        postcondition_json, allowed_scope_json,
                        depends_on_json, contract_files_json, transaction_id,
                        budget_json, rollback_method,
                        status, attempts, pre_unit_sha, commit_sha,
                        ban_summaries_json, artifact_refs_json,
                        last_error, metrics_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        u.unit_id, seq, u.title, u.kind, u.goal,
                        json.dumps(u.postcondition.to_dict()),
                        json.dumps(list(u.allowed_scope)),
                        json.dumps(list(u.depends_on)),
                        json.dumps(list(u.contract_files)),
                        u.transaction_id,
                        json.dumps(u.budget.to_dict()),
                        u.rollback_method,
                        "pending", 0, None, None,
                        "[]", "[]", "", "{}",
                    ),
                )
        self._log_event({"event": "dag_registered", "units": topo})
        return topo

    def _row_to_unit(self, row: sqlite3.Row) -> ProjectUnit:
        return ProjectUnit(
            unit_id=row["unit_id"],
            title=row["title"],
            kind=row["kind"],
            goal=row["goal"],
            postcondition=PostconditionSpec.from_dict(
                json.loads(row["postcondition_json"])),
            allowed_scope=tuple(json.loads(row["allowed_scope_json"])),
            depends_on=tuple(json.loads(row["depends_on_json"])),
            contract_files=tuple(json.loads(row["contract_files_json"])),
            transaction_id=str(row["transaction_id"]),
            budget=UnitBudget.from_dict(json.loads(row["budget_json"])),
            rollback_method=row["rollback_method"],
            status=row["status"],
            attempts=int(row["attempts"]),
            pre_unit_sha=row["pre_unit_sha"],
            commit_sha=row["commit_sha"],
            ban_summaries=list(json.loads(row["ban_summaries_json"])),
            artifact_refs=list(json.loads(row["artifact_refs_json"])),
            last_error=row["last_error"],
            metrics=dict(json.loads(row["metrics_json"])),
        )

    def get_unit(self, unit_id: str) -> Optional[ProjectUnit]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM units WHERE unit_id = ?",
                (unit_id,)).fetchone()
        return self._row_to_unit(row) if row is not None else None

    def list_units(self) -> list[ProjectUnit]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM units ORDER BY seq ASC").fetchall()
        return [self._row_to_unit(r) for r in rows]

    def ready_units(self,
                    transaction_id: Optional[str] = None) -> list[ProjectUnit]:
        """Pending units whose dependencies are all verified."""
        units = self.list_units()
        statuses = {u.unit_id: u.status for u in units}
        return [
            u for u in units
            if u.status == "pending"
            and (transaction_id is None or u.transaction_id == transaction_id)
            and all(statuses.get(dep) == "verified" for dep in u.depends_on)
        ]

    # --- Decision log (append-only, redacted) ----------------------------

    def add_decision(self, area: str, summary: str, *,
                     tier: str = "tier0", rationale: str = "",
                     unit_id: str = "") -> DecisionRecord:
        ts = _utc_now()
        clean_summary = redact(summary.strip())
        clean_rationale = redact(rationale.strip())
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO decisions (
                    timestamp, area, tier, summary, rationale, unit_id
                ) VALUES (?, ?, ?, ?, ?, ?)""",
                (ts, area.strip(), tier.strip(), clean_summary,
                 clean_rationale, unit_id.strip()),
            )
            did = int(cur.lastrowid)
        rec = DecisionRecord(
            decision_id=did, timestamp=ts, area=area.strip(),
            tier=tier.strip(), summary=clean_summary,
            rationale=clean_rationale, unit_id=unit_id.strip())
        with self.decisions_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "decision_id": rec.decision_id,
                "timestamp": rec.timestamp,
                "area": rec.area,
                "tier": rec.tier,
                "summary": rec.summary,
                "rationale": rec.rationale,
                "unit_id": rec.unit_id,
            }, ensure_ascii=False) + "\n")
            f.flush()
        return rec

    def list_decisions(self) -> list[DecisionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM decisions ORDER BY decision_id ASC").fetchall()
        return [
            DecisionRecord(
                decision_id=int(r["decision_id"]),
                timestamp=r["timestamp"],
                area=r["area"],
                tier=r["tier"],
                summary=r["summary"],
                rationale=r["rationale"],
                unit_id=r["unit_id"],
            ) for r in rows
        ]

    def relevant_decisions(self, scope: Sequence[str] = (),
                           max_tokens: int = 300) -> str:
        """Compressed decision-log excerpt relevant to a unit's scope."""
        decs = self.list_decisions()
        if not decs:
            return ""
        tokens_set = {s.lower() for s in scope if s}
        matched = []
        for d in decs:
            area_l = d.area.lower()
            if (not tokens_set or area_l in ("global", "all", "*")
                    or any(t in area_l or area_l in t for t in tokens_set)):
                matched.append(d)
        lines: list[str] = []
        used = 0
        for d in matched:
            ln = f"- [{d.area}] {d.summary}"
            cost = estimate_tokens(ln)
            if used + cost > max_tokens:
                break
            lines.append(ln)
            used += cost
        return "\n".join(lines)

    # --- Artifact blackboard ---------------------------------------------

    def store_artifact(self, unit_id: str, filename: str,
                       data: bytes | str) -> str:
        """Store a typed artifact under .aios/artifacts/<unit_id>/."""
        safe_name = Path(filename).name
        if not safe_name or safe_name in (".", ".."):
            raise ValueError(f"invalid artifact filename {filename!r}")
        unit_dir = self.artifacts_dir / unit_id
        unit_dir.mkdir(parents=True, exist_ok=True)
        path = unit_dir / safe_name
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        path.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        rel = path.relative_to(self.project_root).as_posix()
        ref = f"file:{rel}#sha256={digest[:16]}"
        with self._connect() as conn:
            row = conn.execute(
                "SELECT artifact_refs_json FROM units WHERE unit_id = ?",
                (unit_id,)).fetchone()
            if row is not None:
                refs = list(json.loads(row["artifact_refs_json"]))
                if ref not in refs:
                    refs.append(ref)
                conn.execute(
                    "UPDATE units SET artifact_refs_json = ? "
                    "WHERE unit_id = ?",
                    (json.dumps(refs), unit_id))
        self._log_event({"event": "artifact_stored",
                         "unit_id": unit_id, "ref": ref})
        return ref

    def dependency_artifacts(self, unit_id: str) -> dict[str, list[str]]:
        """Return {dep_unit_id: [artifact_refs]} for a unit's dependencies."""
        unit = self.get_unit(unit_id)
        if unit is None:
            return {}
        out: dict[str, list[str]] = {}
        for dep_id in unit.depends_on:
            dep = self.get_unit(dep_id)
            if dep is not None and dep.artifact_refs:
                out[dep_id] = list(dep.artifact_refs)
        return out

    # --- Atomic state transitions & crash recovery -----------------------

    def mark_running(self, unit_id: str,
                     pre_unit_sha: Optional[str] = None) -> None:
        with self._connect() as conn:
            conn.execute(
                """UPDATE units
                   SET status = 'running',
                       attempts = attempts + 1,
                       pre_unit_sha = ?
                   WHERE unit_id = ?""",
                (pre_unit_sha, unit_id))
        self._log_event({"event": "unit_started",
                         "unit_id": unit_id, "pre_unit_sha": pre_unit_sha})

    def mark_verified(self, unit_id: str, *,
                      commit_sha: Optional[str] = None,
                      artifact_ref: Optional[str] = None,
                      metrics: Optional[dict] = None) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT artifact_refs_json, metrics_json FROM units "
                "WHERE unit_id = ?", (unit_id,)).fetchone()
            refs = list(json.loads(row["artifact_refs_json"])) if row else []
            if artifact_ref and artifact_ref not in refs:
                refs.append(artifact_ref)
            merged_metrics = _merge_metrics(
                json.loads(row["metrics_json"]) if row else {},
                metrics or {})
            conn.execute(
                """UPDATE units
                   SET status = 'verified',
                       commit_sha = ?,
                       artifact_refs_json = ?,
                       last_error = '',
                       metrics_json = ?
                   WHERE unit_id = ?""",
                (commit_sha, json.dumps(refs),
                 json.dumps(merged_metrics), unit_id))
        self._log_event({"event": "unit_verified", "unit_id": unit_id,
                         "commit_sha": commit_sha})

    def mark_attempt_failed(self, unit_id: str, *,
                            error: str,
                            ban_note: str = "",
                            metrics: Optional[dict] = None) -> str:
        """Record failure; return new status ('pending' or 'failed')."""
        clean_err = redact(error.strip()[:400])
        clean_ban = redact(ban_note.strip()[:240]) if ban_note else ""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT attempts, budget_json, ban_summaries_json, "
                "metrics_json FROM units WHERE unit_id = ?",
                (unit_id,)).fetchone()
            attempts = int(row["attempts"])
            budget = UnitBudget.from_dict(json.loads(row["budget_json"]))
            bans = list(json.loads(row["ban_summaries_json"]))
            if clean_ban:
                bans.append(clean_ban)
            merged_metrics = _merge_metrics(
                json.loads(row["metrics_json"]), metrics or {})
            new_status = ("pending" if attempts < budget.max_attempts
                          else "failed")
            conn.execute(
                """UPDATE units
                   SET status = ?,
                       ban_summaries_json = ?,
                       last_error = ?,
                       metrics_json = ?
                   WHERE unit_id = ?""",
                (new_status, json.dumps(bans), clean_err,
                 json.dumps(merged_metrics), unit_id))
        self._log_event({"event": "unit_attempt_failed",
                         "unit_id": unit_id, "status": new_status,
                         "error": clean_err})
        if new_status == "failed":
            self._block_dependents(unit_id)
        return new_status

    def _block_dependents(self, failed_id: str) -> None:
        units = self.list_units()
        blocked = {failed_id}
        changed = True
        while changed:
            changed = False
            for u in units:
                if (u.unit_id not in blocked and u.status == "pending"
                        and any(d in blocked for d in u.depends_on)):
                    blocked.add(u.unit_id)
                    changed = True
        blocked.discard(failed_id)
        if not blocked:
            return
        with self._connect() as conn:
            for uid in sorted(blocked):
                conn.execute(
                    "UPDATE units SET status = 'blocked', "
                    "last_error = ? WHERE unit_id = ? AND status = 'pending'",
                    (f"blocked by failed dependency {failed_id}", uid))

    def recover_interrupted(self) -> list[dict]:
        """Recover units left in 'running' after a crash or SIGKILL.

        Rolls back dirty git state to ``pre_unit_sha`` (preserving
        ``.aios/``), resets the interrupted unit to ``pending`` (or
        ``failed`` if its attempt budget is exhausted), and records a
        recovery audit entry.  Already-``verified`` units are untouched.
        """
        recovered: list[dict] = []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM units WHERE status = 'running' "
                "ORDER BY seq ASC").fetchall()
        for r in rows:
            u = self._row_to_unit(r)
            rolled_back = False
            if (u.rollback_method == "git" and u.pre_unit_sha
                    and _is_git_repo(self.project_root)):
                _git_rollback(self.project_root, u.pre_unit_sha)
                rolled_back = True
            new_status = self.mark_attempt_failed(
                u.unit_id,
                error="interrupted mid-execution (recovered after crash/kill)",
                ban_note=f"attempt {u.attempts} interrupted before verification",
                metrics={"rollbacks": 1 if rolled_back else 0, "recoveries": 1},
            )
            info = {
                "unit_id": u.unit_id,
                "rolled_back_to": u.pre_unit_sha if rolled_back else None,
                "new_status": new_status,
            }
            recovered.append(info)
            self._log_event({"event": "crash_recovered", **info})
        return recovered

    def summary(self) -> dict:
        units = self.list_units()
        counts = {s: 0 for s in UNIT_STATUSES}
        totals = {
            "rule_steps": 0,
            "native_steps": 0,
            "model_decodes": 0,
            "tokens_total": 0,
            "wall_s": 0.0,
            "retries": 0,
            "rollbacks": 0,
            "recoveries": 0,
        }
        commits = 0
        for u in units:
            counts[u.status] = counts.get(u.status, 0) + 1
            if u.commit_sha:
                commits += 1
            for k in totals:
                val = u.metrics.get(k, 0)
                if k == "wall_s":
                    totals[k] = round(totals[k] + float(val), 3)
                else:
                    totals[k] += int(val)
        return {
            "total_units": len(units),
            "counts": counts,
            "all_verified": (len(units) > 0
                             and counts["verified"] == len(units)),
            "commits": commits,
            "decisions": len(self.list_decisions()),
            **totals,
        }


def _merge_metrics(old: dict, new: dict) -> dict:
    out = dict(old)
    for k, v in new.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            prev = out.get(k, 0)
            out[k] = round(prev + v, 4) if isinstance(v, float) else int(prev) + int(v)
        else:
            out[k] = v
    return out


# ------------------------------------------------------------ ProjectRunner

@dataclass(frozen=True)
class UnitContext:
    project_root: Path
    blackboard: ProjectBlackboard
    decisions_context: str
    dependency_artifacts: dict[str, list[str]]
    ban_summaries: tuple[str, ...]
    attempt: int
    repo_map: Optional[RepoMap] = None
    assembled_context: Optional[AssembledContext] = None


@dataclass
class UnitExecOutcome:
    """Minimal outcome returned by any unit executor."""
    ok: bool = True
    rule_steps: int = 0
    native_steps: int = 0
    model_decodes: int = 0
    tokens_total: int = 0
    wall_s: float = 0.0
    retries: int = 0
    rollbacks: int = 0
    ban_note: str = ""
    error: str = ""
    artifact_ref: Optional[str] = None

    def metrics_dict(self) -> dict:
        return {
            "rule_steps": self.rule_steps,
            "native_steps": self.native_steps,
            "model_decodes": self.model_decodes,
            "tokens_total": self.tokens_total,
            "wall_s": self.wall_s,
            "retries": self.retries,
            "rollbacks": self.rollbacks,
        }


class ProjectRunner:
    """Drives a ProjectBlackboard DAG with independent verification,
    Tier-0 RepoMap context assembly, ArchRule & signature-impact gates,
    per-unit git commits, clean-slate rollback, and automatic resume."""

    def __init__(
        self,
        blackboard: ProjectBlackboard,
        *,
        predicates: Optional[dict[str, Callable[[], bool]]] = None,
        cmd_runner: Optional[Callable] = None,
        on_unit_done: Optional[Callable[[ProjectUnit, Verdict], None]] = None,
        arch_rules: Sequence[ArchRule] = (),
        enforce_impact_gate: bool = False,
        context_budget_tokens: int = 2500,
    ):
        self.bb = blackboard
        self.predicates = predicates or {}
        self.cmd_runner = cmd_runner
        self.on_unit_done = on_unit_done
        self.arch_rules = tuple(arch_rules)
        self.enforce_impact_gate = enforce_impact_gate
        self.context_budget_tokens = context_budget_tokens

    def run_all(
        self,
        executor: Callable[[ProjectUnit, UnitContext], object],
        *,
        max_steps: Optional[int] = None,
        transaction_id: Optional[str] = None,
    ) -> dict:
        """Recover any interrupted units, then execute ready units until done."""
        recoveries = self.bb.recover_interrupted()
        executed: list[str] = []
        step = 0
        while True:
            if max_steps is not None and step >= max_steps:
                break
            ready = self.bb.ready_units(transaction_id=transaction_id)
            if not ready:
                break
            unit = ready[0]
            step += 1
            self._run_one(unit, executor)
            executed.append(unit.unit_id)
        summary = self.bb.summary()
        summary["recovered_on_start"] = recoveries
        summary["executed_this_run"] = executed
        return summary

    def _run_one(
        self,
        unit: ProjectUnit,
        executor: Callable[[ProjectUnit, UnitContext], object],
    ) -> Verdict:
        root = self.bb.project_root
        pre_sha = _git_head(root) if unit.rollback_method == "git" else None
        file_rb = (FileSnapshotRollback(root)
                   if unit.rollback_method == "file_snapshot" else None)

        # Persist running state BEFORE executing so SIGKILL is recoverable!
        self.bb.mark_running(unit.unit_id, pre_unit_sha=pre_sha)
        refreshed = self.bb.get_unit(unit.unit_id)
        assert refreshed is not None

        # Tier-0 RepoMap & minimal per-unit context (0 model tokens)
        before_map = (build_repo_map(root)
                      if (refreshed.kind in ("contract", "coding", "verify")
                          or self.arch_rules or self.enforce_impact_gate)
                      else None)
        decisions_ctx = self.bb.relevant_decisions(refreshed.allowed_scope)
        assembled = (
            assemble_unit_context(
                before_map,
                refreshed.allowed_scope,
                contract_files=refreshed.contract_files,
                decisions_context=decisions_ctx,
                budget_tokens=self.context_budget_tokens,
            )
            if (before_map is not None and refreshed.allowed_scope) else None)

        ctx = UnitContext(
            project_root=root,
            blackboard=self.bb,
            decisions_context=decisions_ctx,
            dependency_artifacts=self.bb.dependency_artifacts(unit.unit_id),
            ban_summaries=tuple(refreshed.ban_summaries),
            attempt=refreshed.attempts,
            repo_map=before_map,
            assembled_context=assembled,
        )

        t0 = time.monotonic()
        try:
            raw_out = executor(refreshed, ctx)
            outcome = _coerce_outcome(raw_out, time.monotonic() - t0)
        except Exception as exc:
            outcome = UnitExecOutcome(
                ok=False,
                wall_s=round(time.monotonic() - t0, 3),
                error=f"executor raised: {exc!r}",
                ban_note=f"executor crashed: {type(exc).__name__}",
            )

        # Independent deterministic postcondition check (ZERO FALSE SUCCESS!)
        assert refreshed.postcondition is not None
        verdict = refreshed.postcondition.check(
            root, predicates=self.predicates, runner=self.cmd_runner)

        # Cross-file ArchRule & Signature Impact gates
        if outcome.ok and verdict.ok and (
                self.arch_rules or self.enforce_impact_gate):
            after_map = build_repo_map(root)
            if self.arch_rules:
                av = verify_arch_rules(root, self.arch_rules,
                                       repo_map=after_map)
                if not av.ok:
                    verdict = av
            if (verdict.ok and self.enforce_impact_gate
                    and before_map is not None and refreshed.allowed_scope):
                imp = detect_signature_breaks(
                    before_map, after_map, refreshed.allowed_scope)
                if not imp.safe:
                    verdict = imp.to_verdict()

        if outcome.ok and verdict.ok:
            commit_sha = (
                _git_commit_unit(root, refreshed)
                if refreshed.rollback_method == "git" else None)
            self.bb.mark_verified(
                unit.unit_id,
                commit_sha=commit_sha,
                artifact_ref=outcome.artifact_ref or verdict.artifact,
                metrics=outcome.metrics_dict(),
            )
            if self.on_unit_done:
                self.on_unit_done(self.bb.get_unit(unit.unit_id), verdict)
            return verdict

        # Failed: roll back cleanly to pre-unit state.
        rolled = False
        if refreshed.rollback_method == "git" and pre_sha:
            _git_rollback(root, pre_sha)
            rolled = True
        elif file_rb is not None:
            file_rb.restore()
            rolled = True

        err_msg = (outcome.error if not outcome.ok and outcome.error
                   else verdict.reason or "postcondition failed")
        metrics = outcome.metrics_dict()
        if rolled:
            metrics["rollbacks"] = metrics.get("rollbacks", 0) + 1
        if refreshed.attempts > 1:
            metrics["retries"] = metrics.get("retries", 0) + 1
        self.bb.mark_attempt_failed(
            unit.unit_id,
            error=err_msg,
            ban_note=outcome.ban_note or f"attempt {refreshed.attempts}: {err_msg[:120]}",
            metrics=metrics,
        )
        if self.on_unit_done:
            self.on_unit_done(self.bb.get_unit(unit.unit_id), verdict)
        return verdict


# ----------------------------------------------- Multi-unit Git Transactions

def _git_current_branch(root: Path) -> str:
    proc = _git(root, "rev-parse", "--abbrev-ref", "HEAD", check=True)
    return proc.stdout.strip()


class TransactionRunner:
    """Atomic multi-file git branch transaction for coupled design units.

    Groups a contract unit + N single-file implementation units + final
    integration verify unit onto an ephemeral branch ``aios/tx/<tx_id>``:
    - Crash-safe across SIGKILL (base branch/SHA persisted in SQLite meta).
    - Mid-transaction units may alter shared signatures cleanly as long as
      sibling units update callers before transaction commit.
    - At transaction end, enforces full repo-wide ``ArchRule``s + cross-
      file ``detect_signature_breaks`` across all touched files:
      * ALL verified + gates pass -> merges into ``base_branch`` & deletes
        ephemeral branch (atomic multi-file landing!).
      * ANY unit/gate fails -> checks out ``base_branch``, hard-resets to
        ``base_sha``, deletes ephemeral branch (ZERO partial corruption!).
    """

    def __init__(
        self,
        blackboard: ProjectBlackboard,
        *,
        predicates: Optional[dict[str, Callable[[], bool]]] = None,
        cmd_runner: Optional[Callable] = None,
        arch_rules: Sequence[ArchRule] = (),
        enforce_impact_gate: bool = True,
        context_budget_tokens: int = 2500,
    ):
        self.bb = blackboard
        self.predicates = predicates or {}
        self.cmd_runner = cmd_runner
        self.arch_rules = tuple(arch_rules)
        self.enforce_impact_gate = enforce_impact_gate
        self.context_budget_tokens = context_budget_tokens

    def run_transaction(
        self,
        tx_id: str,
        units: Sequence[ProjectUnit],
        executor: Callable[[ProjectUnit, UnitContext], object],
    ) -> dict:
        root = self.bb.project_root
        if not _is_git_repo(root):
            raise RuntimeError("TransactionRunner requires a git repository")

        tx_branch = f"aios/tx/{tx_id}"
        meta_key = f"tx:{tx_id}"
        saved_meta = self.bb.get_meta(meta_key)

        if saved_meta is not None:
            tx_info = json.loads(saved_meta)
            base_branch = tx_info["base_branch"]
            base_sha = tx_info["base_sha"]
            # Ensure we are on the transaction branch before resuming.
            if _git_current_branch(root) != tx_branch:
                _git(root, "checkout", tx_branch, check=True)
            before_tx_map = build_repo_map(root)
        else:
            base_branch = _git_current_branch(root)
            base_sha = _git_head(root)
            assert base_sha is not None
            before_tx_map = build_repo_map(root)
            _git(root, "checkout", "-B", tx_branch, base_sha, check=True)
            self.bb.set_meta(meta_key, json.dumps({
                "tx_id": tx_id,
                "base_branch": base_branch,
                "base_sha": base_sha,
                "tx_branch": tx_branch,
            }))
            self.bb._log_event({
                "event": "tx_started", "tx_id": tx_id,
                "base_branch": base_branch, "base_sha": base_sha,
            })

        tagged = [
            ProjectUnit(
                unit_id=u.unit_id, title=u.title, kind=u.kind, goal=u.goal,
                postcondition=u.postcondition, allowed_scope=u.allowed_scope,
                depends_on=u.depends_on, contract_files=u.contract_files,
                transaction_id=tx_id, budget=u.budget,
                rollback_method="git",
            ) for u in units
        ]
        self.bb.register_dag(tagged)

        # Mid-transaction units run with arch_rules; signature-impact gate
        # runs atomically at transaction commit across ALL touched files.
        runner = ProjectRunner(
            self.bb,
            predicates=self.predicates,
            cmd_runner=self.cmd_runner,
            arch_rules=self.arch_rules,
            enforce_impact_gate=False,
            context_budget_tokens=self.context_budget_tokens,
        )
        summary = runner.run_all(executor, transaction_id=tx_id)

        # Transaction-wide commit gate
        tx_units = [self.bb.get_unit(u.unit_id) for u in tagged]
        all_ok = all(u is not None and u.status == "verified" for u in tx_units)
        gate_reason = ""
        if all_ok:
            after_tx_map = build_repo_map(root)
            if self.arch_rules:
                av = verify_arch_rules(root, self.arch_rules,
                                       repo_map=after_tx_map)
                if not av.ok:
                    all_ok = False
                    gate_reason = av.reason
            if all_ok and self.enforce_impact_gate:
                all_touched = sorted({
                    p for u in tagged for p in u.allowed_scope
                })
                imp = detect_signature_breaks(
                    before_tx_map, after_tx_map, all_touched)
                if not imp.safe:
                    all_ok = False
                    gate_reason = imp.to_verdict().reason

        if all_ok:
            tx_head = _git_head(root)
            _git(root, "checkout", base_branch, check=True)
            _git(root, "merge", "--ff-only", tx_branch, check=False)
            if _git_head(root) != tx_head:
                _git(root, "merge", "--no-ff", "-m",
                     f"aios-tx({tx_id}): verified multi-file transaction",
                     tx_branch, check=True)
            _git(root, "branch", "-D", tx_branch, check=False)
            self.bb.delete_meta(meta_key)
            self.bb._log_event({
                "event": "tx_committed", "tx_id": tx_id,
                "head": _git_head(root),
            })
            summary["tx_all_verified"] = True
            summary["transaction"] = {
                "tx_id": tx_id, "status": "committed",
                "all_verified": True,
                "base_branch": base_branch, "head": _git_head(root),
            }
            return summary

        # Failed -> atomic clean-slate rollback of entire transaction!
        _git(root, "checkout", base_branch, check=True)
        _git_rollback(root, base_sha)
        _git(root, "branch", "-D", tx_branch, check=False)
        self.bb.delete_meta(meta_key)
        self.bb._log_event({
            "event": "tx_rolled_back", "tx_id": tx_id,
            "base_sha": base_sha, "reason": gate_reason or "unit failure",
        })
        summary["all_verified"] = False
        summary["tx_all_verified"] = False
        summary["transaction"] = {
            "tx_id": tx_id, "status": "rolled_back",
            "all_verified": False,
            "base_branch": base_branch, "restored_sha": base_sha,
            "reason": gate_reason or "one or more transaction units failed",
        }
        return summary


def _coerce_outcome(raw: object, elapsed: float) -> UnitExecOutcome:
    if isinstance(raw, UnitExecOutcome):
        if raw.wall_s == 0.0:
            raw.wall_s = round(elapsed, 3)
        return raw
    # Accept OrchestraRunResult or CodingResult duck-typed objects seamlessly!
    return UnitExecOutcome(
        ok=bool(getattr(raw, "ok", False)),
        rule_steps=int(getattr(raw, "rule_steps", 0)),
        native_steps=int(getattr(raw, "native_steps", 0)),
        model_decodes=int(getattr(raw, "model_decodes", 0)),
        tokens_total=int(getattr(raw, "tokens_total", 0)),
        wall_s=round(float(getattr(raw, "wall_s", elapsed)), 3),
        retries=int(getattr(raw, "retries", 0)),
        rollbacks=int(getattr(raw, "rollbacks", 0)),
        error=str(getattr(raw, "failure_reason", "")),
        artifact_ref=(getattr(getattr(raw, "verdict", None), "artifact", None)),
    )
