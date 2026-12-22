"""Tier-0 deterministic Repo Map, dependency/impact graph, and ArchTest engine.

Zero model tokens.  Enables a 7B local worker to operate safely inside
large multi-file projects (Python + Unity C#/YAML) by keeping every unit's
context small, structured, and mechanically checked:

1. ``build_repo_map(root)``: parses Python via ``ast``, C# via structural
   scanner, and Unity YAML/``.meta`` GUID links to extract:
   - public classes, functions, methods, and exact typed signatures
   - inter-file dependency graph (``dep_graph``) and callers (``reverse_deps``)
2. ``assemble_unit_context(...)``: builds a minimal per-unit prompt context:
   target file(s) full text + read-only contract file(s) + **signatures
   ONLY** of direct dependencies/callers + relevant Decision Log lines.
   If context exceeds budget, flags ``oversized=True`` so the runtime
   splits the unit instead of letting 7B drown or 3B drop types via summary.
3. ``detect_signature_breaks(before, after, touched_files)``: catches
   removed or incompatibly altered public symbols and enumerates every
   affected caller file outside ``touched_files`` (Cross-File Impact Gate).
4. ``verify_arch_rules(root, rules)``: enforces architecture invariants
   (forbidden import directions, repo-wide syntax cleanliness, Unity
   ``.meta`` GUID consistency) as deterministic ``Verdict`` gates.
"""
from __future__ import annotations

import ast
import os
import py_compile
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

from .serialize import estimate_tokens
from .verifier import Verdict

_SKIP_DIRS = frozenset({
    ".git", ".aios", "__pycache__", ".pytest_cache", "node_modules",
    "Library", "Temp", "Logs", "obj", "bin", ".venv", "venv",
})


@dataclass(frozen=True)
class SymbolInfo:
    name: str
    kind: str            # class | function | method | const | interface
    signature: str
    lineno: int
    is_public: bool = True


@dataclass(frozen=True)
class FileIndex:
    relpath: str
    language: str        # python | csharp | unity_yaml | other
    lines: int
    imports: tuple[str, ...] = ()
    symbols: tuple[SymbolInfo, ...] = ()
    syntax_error: str = ""

    def signature_block(self) -> str:
        """Compact signatures-only summary (no implementation bodies)."""
        header = f"--- {self.relpath} ({self.lines}L, signatures only) ---"
        if not self.symbols:
            return f"{header}\n  (no public symbols)"
        body = "\n".join(
            f"  L{s.lineno}: {s.signature}"
            for s in self.symbols if s.is_public)
        return f"{header}\n{body}" if body else f"{header}\n  (no public symbols)"


@dataclass
class RepoMap:
    root: Path
    files: dict[str, FileIndex] = field(default_factory=dict)
    dep_graph: dict[str, tuple[str, ...]] = field(default_factory=dict)
    reverse_deps: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def to_compact_lines(self, max_files: int = 50) -> str:
        out: list[str] = []
        for rel in sorted(self.files)[:max_files]:
            fi = self.files[rel]
            syms = "; ".join(s.signature for s in fi.symbols if s.is_public)
            deps = list(self.dep_graph.get(rel, ()))
            dep_str = f" | deps={deps}" if deps else ""
            out.append(f"{rel} ({fi.lines}L): {syms or '(no public symbols)'}{dep_str}")
        if len(self.files) > max_files:
            out.append(f"... (+{len(self.files) - max_files} more files)")
        return "\n".join(out)

    def callers_of(self, relpath: str) -> tuple[str, ...]:
        return self.reverse_deps.get(relpath, ())

    def deps_of(self, relpath: str) -> tuple[str, ...]:
        return self.dep_graph.get(relpath, ())


# ------------------------------------------------------------ Python AST index

def _format_py_args(args: ast.arguments) -> str:
    parts: list[str] = []
    pos_args = list(args.posonlyargs) + list(args.args)
    defaults = [None] * (len(pos_args) - len(args.defaults)) + list(args.defaults)
    for a, d in zip(pos_args, defaults):
        s = a.arg
        if a.annotation is not None:
            s += f": {ast.unparse(a.annotation)}"
        if d is not None:
            s += f"={ast.unparse(d)}"
        parts.append(s)
    if args.vararg is not None:
        s = f"*{args.vararg.arg}"
        if args.vararg.annotation is not None:
            s += f": {ast.unparse(args.vararg.annotation)}"
        parts.append(s)
    elif args.kwonlyargs:
        parts.append("*")
    for a, d in zip(args.kwonlyargs, args.kw_defaults):
        s = a.arg
        if a.annotation is not None:
            s += f": {ast.unparse(a.annotation)}"
        if d is not None:
            s += f"={ast.unparse(d)}"
        parts.append(s)
    if args.kwarg is not None:
        s = f"**{args.kwarg.arg}"
        if args.kwarg.annotation is not None:
            s += f": {ast.unparse(args.kwarg.annotation)}"
        parts.append(s)
    return ", ".join(parts)


def _index_python_file(rel: str, text: str) -> FileIndex:
    n_lines = len(text.splitlines())
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return FileIndex(rel, "python", n_lines, syntax_error=str(exc))

    imports: list[str] = []
    symbols: list[SymbolInfo] = []

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = ("." * node.level) + (node.module or "")
            if mod:
                imports.append(mod)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            pref = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
            ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
            sig = f"{pref}{node.name}({_format_py_args(node.args)}){ret}"
            symbols.append(SymbolInfo(
                name=node.name, kind="function", signature=sig,
                lineno=node.lineno, is_public=not node.name.startswith("_")))
        elif isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases)
            csig = f"class {node.name}({bases})" if bases else f"class {node.name}"
            symbols.append(SymbolInfo(
                name=node.name, kind="class", signature=csig,
                lineno=node.lineno, is_public=not node.name.startswith("_")))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if sub.name.startswith("_") and sub.name != "__init__":
                        continue
                    ret = f" -> {ast.unparse(sub.returns)}" if sub.returns else ""
                    msig = f"  def {node.name}.{sub.name}({_format_py_args(sub.args)}){ret}"
                    symbols.append(SymbolInfo(
                        name=f"{node.name}.{sub.name}", kind="method",
                        signature=msig, lineno=sub.lineno, is_public=True))
    return FileIndex(rel, "python", n_lines,
                     imports=tuple(dict.fromkeys(imports)),
                     symbols=tuple(symbols))


# ----------------------------------------------------------- C# structural idx

_CS_USING_RE = re.compile(r"^\s*using\s+([A-Za-z0-9_.]+)\s*;", re.M)
_CS_TYPE_RE = re.compile(
    r"^\s*(public|internal)\s+(?:static\s+|abstract\s+|sealed\s+|partial\s+)*"
    r"(class|interface|struct|enum)\s+([A-Za-z_]\w*)(?:\s*:\s*([^{\n]+))?",
    re.M)
_CS_METHOD_RE = re.compile(
    r"^\s*public\s+(?:static\s+|virtual\s+|override\s+|async\s+)*"
    r"([A-Za-z_][\w<>.,\[\]? ]*?)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)",
    re.M)


def _index_csharp_file(rel: str, text: str) -> FileIndex:
    n_lines = len(text.splitlines())
    imports = tuple(dict.fromkeys(_CS_USING_RE.findall(text)))
    symbols: list[SymbolInfo] = []
    for m in _CS_TYPE_RE.finditer(text):
        lineno = text.count("\n", 0, m.start()) + 1
        kind = m.group(2)
        name = m.group(3)
        base = (m.group(4) or "").strip()
        sig = f"public {kind} {name}" + (f" : {base}" if base else "")
        symbols.append(SymbolInfo(name, kind, sig, lineno,
                                  is_public=(m.group(1) == "public")))
    for m in _CS_METHOD_RE.finditer(text):
        lineno = text.count("\n", 0, m.start()) + 1
        ret = " ".join(m.group(1).split())
        name = m.group(2)
        args = " ".join(m.group(3).split())
        if ret in ("class", "struct", "interface", "enum", "event"):
            continue
        sig = f"public {ret} {name}({args})"
        symbols.append(SymbolInfo(name, "method", sig, lineno, is_public=True))
    return FileIndex(rel, "csharp", n_lines, imports=imports,
                     symbols=tuple(symbols))


# ------------------------------------------------------------- repo map build

def _resolve_py_import(src_rel: str, mod: str,
                       all_py: dict[str, str]) -> Optional[str]:
    """Map a Python import string to a local project relpath if it exists."""
    if mod.startswith("."):
        dots = len(mod) - len(mod.lstrip("."))
        tail = mod[dots:]
        base_parts = list(Path(src_rel).parent.parts)
        up = max(0, dots - 1)
        if up <= len(base_parts):
            prefix = base_parts[:len(base_parts) - up]
            cand_mod = ".".join(prefix + ([tail] if tail else []))
            if cand_mod in all_py:
                return all_py[cand_mod]
        return None
    if mod in all_py:
        return all_py[mod]
    # Try parent package match (e.g., `from pkg.mod import fn` -> `pkg/mod.py`)
    parts = mod.split(".")
    for k in range(len(parts), 0, -1):
        sub = ".".join(parts[:k])
        if sub in all_py:
            return all_py[sub]
    return None


def build_repo_map(root: Path) -> RepoMap:
    """Deterministically build a multi-file RepoMap + dependency/caller graph."""
    root = Path(root).resolve()
    files: dict[str, FileIndex] = {}
    py_mod_to_rel: dict[str, str] = {}
    cs_type_to_rel: dict[str, str] = {}

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            rel = p.relative_to(root).as_posix()
            suf = p.suffix.lower()
            if suf == ".py":
                txt = p.read_text(encoding="utf-8", errors="replace")
                fi = _index_python_file(rel, txt)
                files[rel] = fi
                # Register module name(s)
                no_ext = rel[:-3]
                if no_ext.endswith("/__init__"):
                    mod_name = no_ext[:-9].replace("/", ".")
                else:
                    mod_name = no_ext.replace("/", ".")
                py_mod_to_rel[mod_name] = rel
                if "/" in rel:
                    py_mod_to_rel.setdefault(Path(rel).stem, rel)
            elif suf == ".cs":
                txt = p.read_text(encoding="utf-8", errors="replace")
                fi = _index_csharp_file(rel, txt)
                files[rel] = fi
                for s in fi.symbols:
                    if s.kind in ("class", "interface", "struct", "enum"):
                        cs_type_to_rel[s.name] = rel

    dep_sets: dict[str, set[str]] = {rel: set() for rel in files}
    rev_sets: dict[str, set[str]] = {rel: set() for rel in files}

    for rel, fi in files.items():
        if fi.language == "python":
            for imp in fi.imports:
                target = _resolve_py_import(rel, imp, py_mod_to_rel)
                if target and target != rel:
                    dep_sets[rel].add(target)
                    rev_sets[target].add(rel)
        elif fi.language == "csharp":
            txt = (root / rel).read_text(encoding="utf-8", errors="replace")
            for tname, target in cs_type_to_rel.items():
                if target != rel and re.search(rf"\b{re.escape(tname)}\b", txt):
                    dep_sets[rel].add(target)
                    rev_sets[target].add(rel)

    return RepoMap(
        root=root,
        files=files,
        dep_graph={k: tuple(sorted(v)) for k, v in dep_sets.items()},
        reverse_deps={k: tuple(sorted(v)) for k, v in rev_sets.items()},
    )


# -------------------------------------------- per-unit minimal context builder

def _is_test_relpath(relpath: str) -> bool:
    """True for Python or C# test files so they don't pollute dep signatures."""
    p = Path(relpath)
    name = p.name
    if (name.startswith("test_") or name.endswith("_test.py")
            or name.endswith("Tests.cs") or name.endswith("Test.cs")):
        return True
    return any(part.lower() in ("tests", "test") for part in p.parts[:-1])


@dataclass(frozen=True)
class AssembledContext:
    text: str
    est_tokens: int
    oversized: bool
    budget_tokens: int
    included_targets: tuple[str, ...]
    included_contracts: tuple[str, ...]
    included_dep_sigs: tuple[str, ...]
    split_hint: str = ""
    readonly_context: str = ""


def assemble_unit_context(
    repo_map: RepoMap,
    target_files: Sequence[str],
    *,
    contract_files: Sequence[str] = (),
    decisions_context: str = "",
    budget_tokens: int = 2500,
    include_callers: bool = True,
    include_test_callers: bool = False,
    include_target_source: bool = True,
) -> AssembledContext:
    """Assemble minimal, lossless per-unit context (0 model tokens).

    Includes:
    1. Full text of ``target_files`` (only the 1-2 files in scope) when
       ``include_target_source=True``.
    2. Full text of ``contract_files`` (read-only interfaces/schemas).
    3. Signatures ONLY of direct non-test dependencies & callers from
       ``repo_map`` (test callers excluded by default to prevent prompt
       duplication and stop 7B from trying to patch test files).
    4. Relevant Decision Log lines.

    Also populates ``readonly_context`` (contracts + dep signatures only,
    without target source or decisions) for coding workers that render
    ``SOURCE:`` and ``PROJECT DECISIONS:`` in their own sections.

    If the result exceeds ``budget_tokens``, marks ``oversized=True`` with a
    ``split_hint`` instead of lossily summarizing away types/arguments.
    """
    root = repo_map.root
    targets = tuple(sorted(set(target_files)))
    contracts = tuple(sorted(set(contract_files) - set(targets)))

    dep_neighbors: set[str] = set()
    for t in targets:
        dep_neighbors.update(repo_map.deps_of(t))
        if include_callers:
            dep_neighbors.update(repo_map.callers_of(t))
    dep_neighbors -= set(targets)
    dep_neighbors -= set(contracts)
    if not include_test_callers:
        dep_neighbors = {d for d in dep_neighbors if not _is_test_relpath(d)}
    dep_sigs = tuple(sorted(d for d in dep_neighbors if d in repo_map.files))

    readonly_sections: list[str] = []
    if contracts:
        c_blocks = []
        for rel in contracts:
            p = root / rel
            if p.exists():
                c_blocks.append(
                    f"--- {rel} (CONTRACT, read-only) ---\n"
                    f"{p.read_text(encoding='utf-8')}")
        if c_blocks:
            readonly_sections.append("CONTRACTS:\n" + "\n\n".join(c_blocks))
    if dep_sigs:
        s_blocks = [repo_map.files[d].signature_block() for d in dep_sigs]
        readonly_sections.append(
            "DIRECT DEPENDENCIES & CALLERS (signatures only):\n"
            + "\n\n".join(s_blocks))
    readonly_text = "\n\n".join(readonly_sections)

    sections: list[str] = []
    if decisions_context.strip():
        sections.append("PROJECT DECISIONS (must respect):\n"
                        + decisions_context.strip())
    sections.extend(readonly_sections)
    if include_target_source and targets:
        t_blocks = []
        for rel in targets:
            p = root / rel
            body = (p.read_text(encoding="utf-8") if p.exists()
                    else "(new file to create)")
            t_blocks.append(f"--- {rel} (EDITABLE TARGET) ---\n{body}")
        sections.append("TARGET SOURCE:\n" + "\n\n".join(t_blocks))

    text = "\n\n".join(sections)
    est = estimate_tokens(text)
    oversized = est > budget_tokens
    hint = ""
    if oversized:
        hint = (f"unit context ~{est} tok > budget {budget_tokens} tok; "
                f"split target_files={list(targets)} into smaller single-file "
                f"units or trim contract files")
    return AssembledContext(
        text=text,
        est_tokens=est,
        oversized=oversized,
        budget_tokens=budget_tokens,
        included_targets=targets,
        included_contracts=contracts,
        included_dep_sigs=dep_sigs,
        split_hint=hint,
        readonly_context=readonly_text,
    )


# ------------------------------------------------ cross-file impact gate

@dataclass(frozen=True)
class ImpactReport:
    safe: bool
    breaking_changes: tuple[str, ...] = ()
    affected_callers: tuple[str, ...] = ()

    def to_verdict(self) -> Verdict:
        art = "impact:signatures"
        if self.safe:
            return Verdict(True, art)
        return Verdict(
            False, art,
            f"breaking signature change(s): {list(self.breaking_changes)}; "
            f"unupdated callers: {list(self.affected_callers)}")


def _public_sig_map(fi: FileIndex) -> dict[str, str]:
    return {s.name: s.signature for s in fi.symbols if s.is_public}


def detect_signature_breaks(
    before: RepoMap,
    after: RepoMap,
    touched_files: Sequence[str],
) -> ImpactReport:
    """Detect removed/altered public symbols that have external callers.

    Safe if either:
    - no public symbol's signature changed/disappeared, OR
    - every caller of the changed file is also inside ``touched_files``
      (e.g., updated together inside the same multi-unit transaction).
    """
    touched = set(touched_files)
    breaks: list[str] = []
    callers: set[str] = set()

    for rel in sorted(touched):
        old_fi = before.files.get(rel)
        new_fi = after.files.get(rel)
        if old_fi is None:
            continue  # newly created file cannot break existing callers
        ext_callers = [c for c in before.callers_of(rel) if c not in touched]
        if not ext_callers:
            continue
        old_sigs = _public_sig_map(old_fi)
        new_sigs = _public_sig_map(new_fi) if new_fi is not None else {}
        for name, osig in old_sigs.items():
            nsig = new_sigs.get(name)
            if nsig is None:
                breaks.append(f"{rel}:{name} removed")
                callers.update(ext_callers)
            elif nsig != osig:
                breaks.append(f"{rel}:{name} changed ({osig} -> {nsig})")
                callers.update(ext_callers)

    return ImpactReport(
        safe=not breaks,
        breaking_changes=tuple(breaks),
        affected_callers=tuple(sorted(callers)),
    )


# ----------------------------------------------- Architecture Invariant Tests

@dataclass(frozen=True)
class ArchRule:
    """Deterministic architecture invariant (e.g., layered dependency rule)."""
    kind: str            # forbid_import | max_file_lines | py_syntax_all | unity_meta
    source_prefix: str = ""
    target_prefix: str = ""
    max_lines: int = 300
    reason: str = ""


def verify_arch_rules(root: Path, rules: Sequence[ArchRule], *,
                      repo_map: Optional[RepoMap] = None) -> Verdict:
    """Verify repository-wide architecture invariants deterministically."""
    root = Path(root).resolve()
    rmap = repo_map or build_repo_map(root)
    violations: list[str] = []

    for rule in rules:
        if rule.kind == "forbid_import":
            for src, deps in rmap.dep_graph.items():
                if not src.startswith(rule.source_prefix):
                    continue
                for dst in deps:
                    if dst.startswith(rule.target_prefix):
                        why = f" ({rule.reason})" if rule.reason else ""
                        violations.append(
                            f"forbidden dependency {src} -> {dst}{why}")
        elif rule.kind == "max_file_lines":
            for rel, fi in rmap.files.items():
                if rule.source_prefix and not rel.startswith(rule.source_prefix):
                    continue
                if fi.lines > rule.max_lines:
                    violations.append(
                        f"{rel} has {fi.lines} lines > max {rule.max_lines}")
        elif rule.kind == "py_syntax_all":
            for rel, fi in rmap.files.items():
                if fi.language != "python":
                    continue
                if fi.syntax_error:
                    violations.append(f"syntax error in {rel}: {fi.syntax_error}")
                else:
                    try:
                        py_compile.compile(str(root / rel), doraise=True)
                    except py_compile.PyCompileError as exc:
                        violations.append(f"compile error in {rel}: {exc}")
        elif rule.kind == "unity_meta":
            try:
                from .unity_bridge import verify_unity_meta_integrity
            except ImportError:
                violations.append("unity meta: unity_bridge not merged (first wave)")
                continue
            mv = verify_unity_meta_integrity(root)
            if not mv.ok:
                violations.append(f"unity meta: {mv.reason}")
        else:
            violations.append(f"unknown ArchRule kind {rule.kind!r}")

    art = f"arch:{root.name}#rules={len(rules)}"
    if violations:
        return Verdict(False, art, "; ".join(violations[:4]))
    return Verdict(True, art)
