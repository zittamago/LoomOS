"""Orchestra vs single-7B eval (7820 GPU / Colab).

Conditions:
  single7b-batch       7B operator only, batch+GBNF (Gemini's default)
  orchestra-grammar    7B planner (GBNF-forced decomposition) + 1.5B
  orchestra-nogrammar  planner decomposition validated+retried, no GBNF
  orchestra-legacy     pre-2026-12-16 planner (single subgoal allowed);
                       reproduces the 2/4 failure for comparison
  orchestra-7b-1.5b    alias of orchestra-grammar (old name)
  escalation-3b-7b     3B operator first; 7B takeover only if the 3B
                       run does not finish (done/fail).  Both models
                       resident (~7.6GB with KV), no unload/swap.
  operator3b-contained 3B only + escape containment (wait/win-close
                       grammar gates, commit-after-progress gate)
                       + done verification.  The 2026-12-16 result
                       (8/32, 7/8 successes 3B-alone, takeover
                       rescued 1/25) says the 3B is the protagonist;
                       this isolates containment from takeover.
  escalation-contained contained 3B, then contained 7B takeover
                       only when the deterministic postcondition
                       fails (no wait/close escape heuristic: it
                       misfired on nav-close-distractor, where
                       closing was the correct action).

  escalation-affordance-shortid-dedupe-breaker
                       escalation-affordance-shortid + batch dedupe
                       (keep last duplicate state target) + commit-
                       repeat loop breaker (2nd no-change Save
                       removes it from the grammar), failure-
                       classification fixes 4+6.  Both default off
                       in run_task, so every condition above is
                       unchanged and stays comparable.
  escalation-contained-v2
                       contained + dedupe + breaker + impossibility
                       pre-check + strong commit gate (fixes 1+2),
                       affordance/shortid OFF (A/B 2026-12-16:
                       contained 25/32 vs affordance 23/32,
                       shortid 23/32 -- no gain).
  escalation-contained-v3
                       v2 + FAILURE-V2 fixes 1-4: postcondition
                       commit unlock (predicted verify via clone
                       simulation), fail containment, commit-family
                       exactly-once, one re-arm.  v2 was 27/32.
  escalation-contained-v3-rules
                       v3 + deterministic rule layer (rule_layer):
                       frequent patterns (confirm dialog, literal
                       fields + named commit, already-satisfied,
                       explicit close/focus/Escape) apply without a
                       model decode, through the same v3 gates;
                       the model only decodes steps rules decline.
                       Rule hits count as steps, not decodes, and
                       are recorded per row as rule_steps (summed
                       over the 3B and 7B segments; the takeover
                       segment inherits the operator history as
                       rule initial_history so a commit/confirm is
                       not re-fired).

Contained conditions pass verify=suite check (expect=done tasks
only) as the stand-in for typed check predicates, same stand-in
the escalation trigger already uses; impossible tasks keep
verify=None so an honest fail stays reachable.

Usage: python run_orchestra.py [expanded] [condition ...]
             [--trajectory PATH]
  expanded   use eval/suite.py (32 tasks, strict scoring) instead of
             the original 4 tasks.  Strict scoring applies either way
             for expanded; legacy 4 keep their original scoring so
             old numbers stay comparable, and are marked as such.
  --trajectory PATH
             opt-in trajectory logging (or env AIOS_TRAJECTORY=PATH;
             the flag wins).  Default off: no files, no behaviour or
             output change.  When on, each condition appends its own
             JSONL file derived from PATH (traj.jsonl ->
             traj.<condition>.jsonl; a directory PATH gets
             <condition>.jsonl inside it; "{condition}" in PATH is
             substituted), events are enriched with condition /
             task_name / suite / category / segment, and a
             TRAJECTORY summary line per condition is printed at
             the end.  Append mode: reruns add to the same files
             instead of truncating earlier measurements.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.agent import default_chat_template, run_task
from aios.orchestra import run_orchestra
from aios.trajectory import TrajectoryWriter, summarize_trajectories
from run_multistep import TASKS as LEGACY_TASKS
import suite as suite_mod

CONDITIONS = ("single7b-batch", "orchestra-grammar",
              "orchestra-nogrammar", "orchestra-legacy",
              "escalation-3b-7b", "operator3b-contained",
              "escalation-contained", "operator3b-affordance",
              "escalation-affordance",
              "operator3b-affordance-shortid",
              "escalation-affordance-shortid",
              "escalation-affordance-shortid-dedupe-breaker",
              "escalation-contained-v2",
              "escalation-contained-v3",
              "escalation-contained-v3-rules")
CONTAINED = ("operator3b-contained", "escalation-contained",
             "operator3b-affordance", "escalation-affordance",
             "operator3b-affordance-shortid",
             "escalation-affordance-shortid",
             "escalation-affordance-shortid-dedupe-breaker",
             "escalation-contained-v2",
             "escalation-contained-v3",
             "escalation-contained-v3-rules")
ALIASES = {"orchestra-7b-1.5b": "orchestra-grammar"}


def parse_trajectory_args(argv, environ=None):
    """Split --trajectory out of argv; fall back to AIOS_TRAJECTORY.

    Returns (path_or_None, remaining_args).  The flag wins over the
    env var; an empty env var means off.  A flag without a value is
    an error, never a silent unlogged measurement.
    """
    environ = os.environ if environ is None else environ
    path = (environ.get("AIOS_TRAJECTORY") or "").strip() or None
    rest, i = [], 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--trajectory":
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                raise ValueError("--trajectory needs a PATH value")
            path = argv[i + 1]
            i += 2
        elif arg.startswith("--trajectory="):
            path = arg[len("--trajectory="):]
            if not path.strip():
                raise ValueError("--trajectory needs a PATH value")
            i += 1
        else:
            rest.append(arg)
            i += 1
    return (path.strip() if path else None), rest


def trajectory_path_for(base, condition) -> Path:
    """Per-condition JSONL path derived from the --trajectory base."""
    if "{condition}" in str(base):
        return Path(str(base).replace("{condition}", condition))
    p = Path(base)
    if str(base).endswith(("/", "\\")) or p.is_dir():
        return p / f"{condition}.jsonl"
    if p.suffix:
        return p.with_name(f"{p.stem}.{condition}{p.suffix}")
    return p.with_name(f"{p.name}.{condition}.jsonl")


class TrajectoryLogs:
    """One append-mode JSONL writer per condition (opt-in).

    ``callback(...)`` returns None when disabled, so call sites pass
    it straight to run_task/run_orchestra and the default-off path
    is byte-for-byte the old behaviour.  Events are enriched with
    eval metadata and also kept in memory so the printed summary
    covers only this run, not earlier appended measurements.
    """

    def __init__(self, base):
        self.base = base
        self._logs = {}          # condition -> {path, writer, records}
        self._summarised = False

    def callback(self, condition, task_name, suite, category, segment):
        if not self.base:
            return None
        log = self._logs.get(condition)
        if log is None:
            path = trajectory_path_for(self.base, condition)
            log = self._logs[condition] = {
                "path": path,
                "writer": TrajectoryWriter(path, append=True),
                "records": [],
            }

        def write(event, _log=log):
            record = dict(event)
            record.update(condition=condition, task_name=task_name,
                          suite=suite, category=category,
                          segment=segment)
            _log["records"].append(record)
            _log["writer"].write(record)

        return write

    def print_summaries_and_close(self, conditions=()):
        """Print one TRAJECTORY line per condition, then close.

        Idempotent: main() registers this with atexit so a crashed
        measurement still summarises what was flushed to disk, and
        calls it explicitly on the normal path before FINAL.
        """
        if self._summarised:
            return
        self._summarised = True
        ordered = [c for c in conditions if c in self._logs]
        ordered += [c for c in self._logs if c not in ordered]
        for cond in ordered:
            log = self._logs[cond]
            s = summarize_trajectories(log["records"])
            tags = {k: v for k, v in s["tag_counts"].items() if v}
            print(f"TRAJECTORY {cond}: path={log['path']} "
                  f"records={s['records']} segments={s['runs']} "
                  f"steps={s['steps']} done={s['done_runs']} "
                  f"failed={s['failed_runs']} "
                  f"error_steps={s['error_steps']} tags={tags}",
                  flush=True)
        for log in self._logs.values():
            log["writer"].close()

MODELS = {
    # Official Qwen GGUF is split into two shards; llama.cpp loads
    # part 1 and finds part 2 beside it.
    "7b": ("qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
           "https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/resolve/main/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"),
    "3b": ("qwen2.5-3b-instruct-q4_k_m.gguf",
           "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf"),
    "1.5b": ("qwen2.5-1.5b-instruct-q4_k_m.gguf",
             "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"),
}


def load(name):
    from llama_cpp import Llama, LlamaGrammar
    fname, url = MODELS[name]
    if not Path(fname).exists():
        print(f"downloading {fname}", flush=True)
        urllib.request.urlretrieve(url, fname)
    if "-00001-of-00002" in fname:
        part2 = fname.replace("-00001-", "-00002-")
        if not Path(part2).exists():
            print(f"downloading {part2}", flush=True)
            urllib.request.urlretrieve(url.replace("-00001-", "-00002-"), part2)
    llm = Llama(model_path=fname, n_ctx=4096,
                n_threads=int(os.environ.get("AIOS_THREADS", "8")),
                n_gpu_layers=int(os.environ.get("AIOS_NGL", "99")),
                seed=42, verbose=False)

    def model(prompt, grammar):
        kwargs = dict(max_tokens=256, temperature=0.0,
                      stop=["\n\n", "\nTask:", "\nSnapshot", "\nDiff:"])
        if grammar:
            kwargs["grammar"] = LlamaGrammar.from_string(grammar)
            # Planner JSON (grammar mentions subgoals) needs more room
            # than one operator action batch.
            kwargs["max_tokens"] = 384 if "subgoals" in grammar else 96
            if "subgoals" in grammar:
                kwargs.pop("stop")
        return llm(prompt, **kwargs)["choices"][0]["text"]
    return model


def main():
    # Windows consoles default to cp932; planner output may contain
    # Japanese/Chinese.  Never let printing a result kill the run
    # (2026-12-16: expanded run died mid-suite on UnicodeEncodeError).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        traj_base, raw_args = parse_trajectory_args(sys.argv[1:])
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr, flush=True)
        return 2
    args = [ALIASES.get(a, a) for a in raw_args]
    expanded = "expanded" in args
    conditions = [a for a in args if a in CONDITIONS] or list(CONDITIONS[:2])
    traj_logs = TrajectoryLogs(traj_base)
    if traj_base:
        import atexit
        atexit.register(traj_logs.print_summaries_and_close, conditions)
        print(f"TRAJECTORY enabled: base={traj_base} "
              "(per-condition append JSONL)", flush=True)
    planner = load("7b")
    operator = load("1.5b")
    small = load("3b") if any(c.startswith(("escalation", "operator3b"))
                              for c in conditions) else None
    results = []

    if expanded:
        work = [(t.name, t.prompt, t.make, None, t) for t in suite_mod.TASKS]
    else:
        work = [(n, p, m, v, None) for n, p, m, v in LEGACY_TASKS]

    for task_name, task, make_comp, verify, suite_task in work:
        for cond in conditions:
            comp = make_comp()
            t0 = time.time()

            def traj(segment, _cond=cond, _task=task_name,
                     _suite_task=suite_task):
                return traj_logs.callback(
                    _cond, _task,
                    "expanded32" if expanded else "legacy4",
                    _suite_task.category if _suite_task else None,
                    segment)
            plan, planner_calls, planner_retries = None, 0, 0
            gate_steps = dict(escape=0, commit=0, done=0, breaker=0)
            rule_steps = 0
            if cond.startswith(("escalation", "operator3b")):
                contained = cond in CONTAINED
                steps = suite_task.max_steps if suite_task else 12
                # Done verification for contained runs: suite check
                # as typed-predicate stand-in (see module docstring).
                run_verify = verify
                if contained and suite_task is not None \
                        and suite_task.expect == "done":
                    run_verify = (lambda snap, t=suite_task, c=comp:
                                  bool(t.check(c, [])))
                gate_kw = dict(chat_template=default_chat_template(),
                               gate_escape=True,
                               commit_gate_until_progress=True) \
                    if contained else dict(
                        chat_template=default_chat_template())
                if "affordance" in cond:
                    gate_kw["affordance"] = True
                if "shortid" in cond:
                    gate_kw["short_ids"] = True
                if "dedupe" in cond:
                    gate_kw["dedupe_batch"] = True
                if "breaker" in cond:
                    gate_kw["commit_loop_breaker"] = True
                if cond in ("escalation-contained-v2",
                            "escalation-contained-v3",
                            "escalation-contained-v3-rules"):
                    gate_kw.update(dedupe_batch=True,
                                   commit_loop_breaker=True,
                                   impossibility_precheck=True,
                                   strong_commit_gate=True)
                if cond in ("escalation-contained-v3",
                            "escalation-contained-v3-rules"):
                    gate_kw.update(
                        postcondition_commit_gate=True,
                        fail_containment=True,
                        commit_family_gate=True,
                        commit_rearm=True,
                        predicted_verify=(
                            (lambda c, t=suite_task:
                             bool(t.check(c, [])))
                            if suite_task is not None
                            and suite_task.expect == "done"
                            else None))
                if cond == "escalation-contained-v3-rules":
                    gate_kw["rule_layer"] = True
                r = run_task(comp, task, small, max_steps=steps,
                             verify=run_verify, batch=True,
                             optimistic=False, append_only=True,
                             trajectory_callback=traj("operator3b"),
                             **gate_kw)
                hist = list(r.history)
                rule_steps = r.rule_steps
                decodes, batches = r.decodes, list(r.batch_sizes)
                gate_steps = dict(escape=r.escape_gate_steps,
                                  commit=r.commit_gate_steps,
                                  done=r.done_gate_steps,
                                  breaker=r.commit_loop_breaker_steps)
                done, failed = r.done, r.failed
                # Deterministic trigger (2026-12-16 fix): the old
                # "neither done nor fail" trigger never fired (0/19)
                # because 3B always terminates.  Escalate when the
                # deterministic postcondition check fails -- suite
                # check stands in for typed check predicates -- or
                # the run escaped via wait/window-close.
                if suite_task is not None:
                    ok_small = suite_mod.score(
                        suite_task, comp, SimpleNamespace(
                            done=done, failed=failed, history=hist))
                elif verify is not None:
                    ok_small = done and verify(comp.snapshot())
                else:
                    ok_small = done
                escaped = any(h.startswith("wait") or " close " in h
                              for h in hist)
                # Contained: postcondition only.  The escape
                # heuristic misfired when closing was correct
                # (nav-close-distractor) and containment already
                # makes wait/close escapes undecodable.
                escalated = (not ok_small) if contained else \
                    ((not ok_small) or escaped)
                if cond.startswith("operator3b"):
                    escalated = False
                if escalated:
                    gate_kw2 = dict(gate_kw)
                    if gate_kw.get("rule_layer"):
                        # Rules must see what the 3B segment already
                        # did (commit/confirm already applied), or
                        # they would re-fire it in the takeover.
                        gate_kw2["initial_history"] = tuple(hist)
                    r2 = run_task(comp, task, planner, max_steps=steps,
                                  verify=run_verify, batch=True,
                                  optimistic=False, append_only=True,
                                  trajectory_callback=traj("escalation7b"),
                                  **gate_kw2)
                    hist += r2.history
                    rule_steps += r2.rule_steps
                    decodes += r2.decodes
                    batches += r2.batch_sizes
                    gate_steps["escape"] += r2.escape_gate_steps
                    gate_steps["commit"] += r2.commit_gate_steps
                    gate_steps["done"] += r2.done_gate_steps
                    gate_steps["breaker"] += \
                        r2.commit_loop_breaker_steps
                    done, failed = r2.done, r2.failed
                    planner_calls = 1
                plan = [f"escalated={escalated}"]
            elif cond == "single7b-batch":
                r = run_task(comp, task, planner,
                             max_steps=(suite_task.max_steps
                                        if suite_task else 12),
                             verify=verify, batch=True, optimistic=False,
                             append_only=True,
                             trajectory_callback=traj("single7b"))
                done, failed = r.done, r.failed
                decodes, batches, hist = r.decodes, r.batch_sizes, r.history
            else:
                r = run_orchestra(
                    comp, task, planner, operator, verify=verify,
                    use_planner_grammar=(cond == "orchestra-grammar"),
                    enforce_decomposition=(cond != "orchestra-legacy"),
                    trajectory_callback=traj("orchestra-operator"))
                done, failed = r.done, r.failed
                decodes = r.operator.decodes + r.planner_calls
                batches, hist = r.operator.batch_sizes, r.history
                plan = [s.task for s in r.subgoals]
                planner_calls, planner_retries = (r.planner_calls,
                                                  r.planner_retries)
            secs = time.time() - t0
            if suite_task is not None:
                try:
                    ok = suite_mod.score(suite_task, comp, SimpleNamespace(
                        done=done, failed=failed, history=hist))
                except Exception as e:  # a scoring bug must not kill
                    ok = False           # the remaining conditions
                    print(f"SCORE-ERROR {cond} {task_name}: {e!r}",
                          flush=True)
            else:  # legacy scoring, kept only for comparability
                ok = (failed if task_name == "delete-disabled"
                      else done and (verify is None
                                     or verify(comp.snapshot())))
                if task_name == "dialog-cancel":
                    ok = done or any("b-cancel" in h for h in hist)
            row = dict(condition=cond, task=task_name,
                       suite=("expanded32" if expanded else "legacy4"),
                       category=(suite_task.category if suite_task else None),
                       ok=bool(ok), done=done, failed=failed,
                       decodes=decodes, batch_sizes=batches,
                       planner_calls=planner_calls,
                       planner_retries=planner_retries,
                       plan_len=(len(plan) if plan else None),
                       time=round(secs, 1), history=hist, plan=plan,
                       gate_steps=gate_steps,
                       rule_steps=rule_steps)
            if traj_base:
                row["trajectory"] = str(
                    trajectory_path_for(traj_base, cond))
            results.append(row)
            out_name = ("orchestra_expanded_results.json" if expanded
                        else "orchestra_results.json")
            Path(out_name).write_text(
                json.dumps(results, indent=1, ensure_ascii=False),
                encoding="utf-8")
            print(f"RESULT {cond} {task_name}: ok={ok} decodes={decodes} "
                  f"rule_steps={rule_steps} "
                  f"batches={batches} {secs:.1f}s plan={plan} "
                  f"history={hist}", flush=True)
    for cond in conditions:
        rows = [r for r in results if r["condition"] == cond]
        print(f"SUMMARY {cond}: ok {sum(r['ok'] for r in rows)}/{len(rows)} "
              f"time {sum(r['time'] for r in rows):.1f}s", flush=True)
        cats = sorted({r["category"] for r in rows if r["category"]})
        for cat in cats:
            cr = [r for r in rows if r["category"] == cat]
            print(f"  {cat}: {sum(r['ok'] for r in cr)}/{len(cr)}",
                  flush=True)
    out = ("orchestra_expanded_results.json" if expanded
           else "orchestra_results.json")
    Path(out).write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    traj_logs.print_summaries_and_close(conditions)
    print("FINAL orchestra done", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
