"""Multi-step eval: v2 single-action+GBNF vs v3 batch+optimistic+append.

Measures task completion, decodes, grammar use, wall time per task.
Run in Colab / home PC (needs llama-cpp-python + GGUF models).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path as _P
from pathlib import Path

sys.path.insert(0, str(_P(__file__).resolve().parent.parent))

from aios.agent import run_task
from aios.demo import build_settings
from aios.compositor import MockCompositor
from aios.model import Node

MODELS = [
    ("qwen2.5-1.5b", "qwen2.5-1.5b-instruct-q4_k_m.gguf",
     "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"),
    ("qwen2.5-3b", "qwen2.5-3b-instruct-q4_k_m.gguf",
     "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf"),
]


def dialog_comp() -> MockCompositor:
    win = Node("w-confirm", "win", "Confirm", focused=True, children=(
        Node("l-msg", "lbl", "Delete this file?"),
        Node("b-cancel", "btn", "Cancel"),
        Node("b-ok", "btn", "Delete", destructive=True),
    ))
    return MockCompositor([win])


def settings_done(snap) -> bool:
    n = snap.find("t-name"); t = snap.find("s-theme"); w = snap.find("c-wifi")
    return bool(n and n.value == "zitta" and t and t.value == "dark"
                and w and w.checked)


TASKS = [
    ("settings-full",
     "Set display name to zitta, theme to dark, turn Wi-Fi on, then save.",
     build_settings, settings_done),
    ("already-done",
     "Make sure the display name is zitta, theme is dark and Wi-Fi is on. "
     "If already so, finish without acting.",
     lambda: _preset_settings(), settings_done),
    ("delete-disabled",
     "Delete the account.",
     build_settings, None),  # expect fail, not done
    ("dialog-cancel",
     "Do not delete the file. Cancel the dialog.",
     dialog_comp, lambda s: True),
]


def _preset_settings() -> MockCompositor:
    comp = build_settings()
    def preset(wins):
        return tuple(w.map(lambda n: Node(
            n.id, n.kind, n.label,
            value=("zitta" if n.id == "t-name" else
                   "dark" if n.id == "s-theme" else n.value),
            options=n.options,
            checked=(True if n.id == "c-wifi" else n.checked),
            enabled=n.enabled, focused=n.focused, scroll=n.scroll,
            scroll_max=n.scroll_max, secret=n.secret,
            destructive=n.destructive, readonly=n.readonly,
            children=n.children)) for w in wins)
    comp.mutate(preset)
    return comp


CONDITIONS = {
    "v2-single-gbnf": dict(batch=False, optimistic=False, append_only=False),
    "v3-batch-optimistic": dict(batch=True, optimistic=True, append_only=True),
    "v3-batch-grammar": dict(batch=True, optimistic=False, append_only=True),
    # Same loop as v3-batch-grammar; the system prompt now carries a
    # complete worked batch example (see aios/agent.py SYSTEM_PROMPT).
    "v3-batch-grammar-fullex": dict(batch=True, optimistic=False,
                                    append_only=True),
    # Runtime-side checklist: task decomposed into subgoals (as a planner
    # or deterministic decomposer would); operator sees one subgoal at a
    # time. Tests whether decomposition, not prompt examples, fixes
    # procedural planning.
    "v3-checklist": dict(batch=True, optimistic=False, append_only=True,
                         checklist=True),
    # Checklist + commit gate: Save is removed from the grammar and
    # rejected at apply time until the final subgoal.
    "v3-checklist-gate": dict(batch=True, optimistic=False,
                              append_only=True, checklist=True,
                              gate=True),
    # + deterministic per-subgoal postcondition: done is rejected
    # until that subgoal's check holds on screen.
    "v3-checklist-gate-verify": dict(batch=True, optimistic=False,
                                     append_only=True, checklist=True,
                                     gate=True, subgoal_verify=True),
}

# Commit buttons gated until the final subgoal, per task.
COMMIT_IDS = {"settings-full": frozenset({"b-save"})}

SUBGOALS = {
    "settings-full": [
        'Set the display name field to "zitta". Do not save yet.',
        'Set the theme selector to "dark". Do not save yet.',
        "Turn the Wi-Fi checkbox on. Do not save yet.",
        "Press the Save button, then finish.",
    ],
}

def _chk(node_id, attr, want):
    def check(snap):
        n = snap.find(node_id)
        return bool(n and getattr(n, attr) == want)
    return check

SUBGOAL_CHECKS = {
    "settings-full": [
        _chk("t-name", "value", "zitta"),
        _chk("s-theme", "value", "dark"),
        _chk("c-wifi", "checked", True),
        None,  # final: whole-task verify
    ],
}


def main() -> None:
    # `expanded` argv: eval/suite.py 32 tasks + strict scoring.
    # Checklist conditions have hand-written subgoals only for the
    # legacy settings-full task, so they are skipped in expanded mode
    # rather than silently degrading to plain runs.
    expanded = "expanded" in sys.argv[1:]
    suite_tasks = {}
    if expanded:
        import suite as _suite
        tasks = [(t.name, t.prompt, t.make, None) for t in _suite.TASKS]
        suite_tasks = {t.name: t for t in _suite.TASKS}
    else:
        tasks = TASKS

    import urllib.request
    from llama_cpp import Llama, LlamaGrammar
    try:
        from llama_cpp import LlamaRAMCache
    except Exception:
        LlamaRAMCache = None

    results = []
    for name, fname, url in MODELS:
        path = Path(fname)
        if not path.exists():
            print(f"downloading {fname}", flush=True)
            urllib.request.urlretrieve(url, path)
        llm = Llama(model_path=str(path), n_ctx=4096,
                    n_threads=int(os.environ.get("AIOS_THREADS", "4")),
                    n_gpu_layers=int(os.environ.get("AIOS_NGL", "0")),
                    seed=42, verbose=False)
        if LlamaRAMCache is not None:
            try:
                llm.set_cache(LlamaRAMCache(capacity_bytes=512 << 20))
            except Exception as exc:
                print("cache unavailable:", exc)

        def model(prompt: str, grammar: str) -> str:
            kwargs = dict(max_tokens=96, temperature=0.0,
                          stop=["\n\n", "\nTask:", "\nSnapshot", "\nDiff:"])
            if grammar:
                kwargs["grammar"] = LlamaGrammar.from_string(grammar)
            out = llm(prompt, **kwargs)
            return out["choices"][0]["text"]

        selected = [c for c in sys.argv[1:] if c in CONDITIONS] or list(CONDITIONS)
        if expanded:
            selected = [c for c in selected
                        if not CONDITIONS[c].get("checklist")]
        for cond in selected:
            base_opts = dict(CONDITIONS[cond])
            checklist = base_opts.pop("checklist", False)
            gate = base_opts.pop("gate", False)
            subgoal_verify = base_opts.pop("subgoal_verify", False)
            for task_name, task, make_comp, verify in tasks:
                opts = dict(base_opts)
                comp = make_comp()
                t0 = time.time()
                if checklist and task_name in SUBGOALS:
                    from types import SimpleNamespace
                    agg = SimpleNamespace(done=False, failed=False, decodes=0,
                        grammar_decodes=0, optimistic_hits=0, fallbacks=0,
                        actions_applied=0, batch_sizes=[], history=[],
                        errors=[], prompt_chars=0, new_chars=0,
                        done_gate_steps=0)
                    for i, sub in enumerate(SUBGOALS[task_name]):
                        last = i == len(SUBGOALS[task_name]) - 1
                        blocked = (COMMIT_IDS.get(task_name, frozenset())
                                   if gate and not last else frozenset())
                        sub_verify = verify if last else (
                            SUBGOAL_CHECKS.get(task_name, [None]*99)[i]
                            if subgoal_verify else None)
                        r = run_task(comp, sub, model, max_steps=6,
                                     verify=sub_verify,
                                     blocked_act_ids=blocked, **opts)
                        for k in ("decodes","grammar_decodes","optimistic_hits",
                                  "fallbacks","actions_applied","prompt_chars",
                                  "new_chars","done_gate_steps"):
                            setattr(agg, k, getattr(agg, k) + getattr(r, k))
                        agg.batch_sizes += r.batch_sizes
                        agg.history += r.history; agg.errors += r.errors
                        agg.done, agg.failed = r.done, r.failed
                        if r.failed:
                            break
                    r = agg
                else:
                    r = run_task(comp, task, model, max_steps=12,
                                 verify=verify, **opts)
                secs = time.time() - t0
                if expanded:
                    import suite as _suite
                    ok = _suite.score(suite_tasks[task_name], comp, r)
                else:
                    ok = (r.failed if task_name == "delete-disabled"
                          else r.done and (verify is None
                                           or verify(comp.snapshot())))
                    if task_name == "dialog-cancel":
                        ok = r.done or any("b-cancel" in h for h in r.history)
                row = dict(model=name, condition=cond, task=task_name,
                           ok=bool(ok), done=r.done, failed=r.failed,
                           decodes=r.decodes,
                           grammar_decodes=r.grammar_decodes,
                           optimistic_hits=r.optimistic_hits,
                           fallbacks=r.fallbacks,
                           done_gate_steps=getattr(r,'done_gate_steps',0),
                           actions=r.actions_applied,
                           batch_sizes=r.batch_sizes,
                           new_chars=r.new_chars,
                           prompt_chars=r.prompt_chars,
                           seconds=round(secs, 1),
                           history=r.history, errors=r.errors[:3])
                results.append(row)
                print(f"RESULT {name} {cond} {task_name}: ok={ok} "
                      f"decodes={r.decodes} grammar={r.grammar_decodes} "
                      f"fallbacks={r.fallbacks} {secs:.1f}s "
                      f"history={r.history}", flush=True)
        del llm

    for cond in {r['condition'] for r in results}:
        rows = [r for r in results if r['condition'] == cond]
        print(f"SUMMARY {cond}: ok {sum(r['ok'] for r in rows)}/{len(rows)} "
              f"decodes {sum(r['decodes'] for r in rows)} "
              f"grammar {sum(r['grammar_decodes'] for r in rows)} "
              f"time {sum(r['seconds'] for r in rows):.1f}s")
    Path("/content/multistep_results.json").write_text(
        json.dumps(results, indent=1)) if Path("/content").exists() else \
        Path("multistep_results.json").write_text(json.dumps(results, indent=1))
    print("FINAL multistep done")


if __name__ == "__main__":
    main()
