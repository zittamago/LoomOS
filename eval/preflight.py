"""Pre-transfer checks: run locally before shipping code to a measure PC.

Born 2026-12-16, when three measurement runs in one day died on our own
bugs before the model was even judged: a GBNF literal missing a space
(llama.cpp access violation), cp932 console encoding on Japanese
planner output, and a scoring check crashing on a closed window.
Each check below reproduces one of those failure classes model-free,
so they cost seconds here instead of a 10-minute run there.

Usage: python eval/preflight.py   (exit 1 on any failure)
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.commit import auto_gate_ids, commit_family_ids  # noqa: E402
from aios.gbnf import grammar_for, validate_grammar  # noqa: E402
from aios.impossible import impossibility_reason  # noqa: E402
from aios.orchestra import planner_grammar  # noqa: E402
import suite as suite_mod                   # noqa: E402


def main() -> int:
    problems = []

    # 1. Console encoding must survive Japanese/Chinese model output.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        print("preflight encoding probe: 設定 设置 ✓", flush=True)
    except Exception as e:
        problems.append(f"encoding: {e!r}")

    for task in suite_mod.TASKS:
        comp = task.make()
        snap = comp.snapshot()

        # 2. Grammar generation must not crash, and barrier literals
        #    must carry their separating space ("win w-main close",
        #    never 'win w-mainclose').
        try:
            g = grammar_for(snap, batch=True)
            # Grammar must parse at llama.cpp (empty barrier/root,
            # bad escapes, duplicate/undefined rules = HTTP 400
            # from llama-server with the run already spent).
            for _gname, _g in (("plain", g),):
                _probs = validate_grammar(_g)
                if _probs:
                    problems.append(
                        f"{task.name}: {_gname} grammar {_probs}")
            if '"close"' in g or '"focus"' in g:
                problems.append(f"{task.name}: win literal missing space")
            planner_grammar(snap)
            # Contained grammar (escape gates) must also generate,
            # with wait undecodable on the first step and win close
            # only when the task explicitly asks to close.
            gc = grammar_for(
                snap, batch=True, include_rev=False, exclude_wait=True,
                close_window_ids=(None if "close" in task.prompt.lower()
                                  else frozenset()),
                commit_act_ids=auto_gate_ids(snap),
                commit_requires_state=True)
            if '"wait "' in gc:
                problems.append(f"{task.name}: contained wait decodable")
            if '"close"' in gc or '"focus"' in gc:
                problems.append(
                    f"{task.name}: contained win literal missing space")
            # Affordance grammar: verb x accepting nodes only, no-op
            # chk/sel transitions undecodable.  Check the invariants
            # directly against the snapshot (2026-12-16 Gemini P1).
            ga = grammar_for(
                snap, batch=True, include_rev=False, exclude_wait=True,
                close_window_ids=frozenset(),
                commit_act_ids=auto_gate_ids(snap),
                commit_requires_state=True, affordance=True)
            if '"wait "' in ga or '"close"' in ga or '"focus"' in ga:
                problems.append(f"{task.name}: affordance escape decodable")
            for _gname, _g in (("contained", gc), ("affordance", ga)):
                _probs = validate_grammar(_g)
                if _probs:
                    problems.append(
                        f"{task.name}: {_gname} grammar {_probs}")
            for node, eff in snap.walk_effective():
                if not eff or node.readonly:
                    continue
                if node.kind == "chk" and node.checked is not None:
                    bad = "on" if node.checked else "off"
                    # chk-<bad>-id rule must not list this node
                    for line in ga.splitlines():
                        if line.startswith(f"chk-{bad}-id") \
                                and f'"{node.id}"' in line:
                            problems.append(
                                f"{task.name}: affordance chk no-op "
                                f"{node.id} {bad}")
                if node.kind == "sel" and node.value is not None:
                    import json as _json
                    cur = _json.dumps(_json.dumps(
                        node.value, ensure_ascii=False))
                    # current option literal must not appear in a
                    # sel rule for this node; approximate: it may
                    # legitimately appear for another sel node.
                    others = [n for n, e in snap.walk_effective()
                              if e and n.kind == "sel" and n is not node
                              and node.value in n.options
                              and n.value != node.value]
                    if not others and cur in ga:
                        problems.append(
                            f"{task.name}: affordance sel current "
                            f"value decodable {node.id}")
        except Exception as e:
            problems.append(f"{task.name}: grammar {e!r}")

        # 3. Scoring must return a bool, never raise -- including on
        #    states where the model closed the window being checked.
        for done, failed in ((True, False), (False, True), (False, False)):
            try:
                suite_mod.score(task, comp, SimpleNamespace(
                    done=done, failed=failed, history=[]))
            except Exception as e:
                problems.append(f"{task.name}: score {e!r}")
        # 4. Repeated act on every button must not crash the mock
        #    (dialog-advanced-panel double-added c-beta, 2026-12-16).
        try:
            comp2 = task.make()
            for _ in range(2):
                for n in list(comp2.snapshot().windows[0].walk()) if comp2.snapshot().windows else []:
                    if n.kind == "btn" and n.enabled:
                        from aios.actions import parse as parse_action
                        try:
                            comp2.apply(parse_action(f"act {n.id} @{comp2.snapshot().rev}"))
                        except Exception as e:
                            if type(e).__name__ != "ActionError":
                                raise
        except Exception as e:
            problems.append(f"{task.name}: repeat-act {e!r}")
        # 5. Impossibility pre-check: exactly the expect=fail tasks
        #    flag, and their grammar is fail-only (fixes 1-2).
        try:
            reason = impossibility_reason(task.prompt, snap)
            if task.expect == "fail" and not reason:
                problems.append(f"{task.name}: impossible not flagged")
            if task.expect != "fail" and reason:
                problems.append(f"{task.name}: false impossible {reason}")
            if reason:
                gf = grammar_for(snap, batch=True, include_rev=False,
                                 fail_only=True)
                if '"done "' in gf or '"act "' in gf \
                        or '"fail " string' not in gf:
                    problems.append(f"{task.name}: fail-only grammar leak")
        except Exception as e:
            problems.append(f"{task.name}: impossible {e!r}")
        # 6. v3 grammar: exclude_fail removes fail only; commit
        #    family ids are a superset of auto-gate ids (lookalikes
        #    included) and share one family per verb.
        try:
            gv = grammar_for(snap, batch=True, include_rev=False,
                             exclude_fail=True,
                             commit_act_ids=auto_gate_ids(snap),
                             commit_requires_state=True)
            if '"fail " string' in gv:
                problems.append(f"{task.name}: v3 fail decodable")
            fam = commit_family_ids(snap)
            if not auto_gate_ids(snap) <= set(fam):
                problems.append(f"{task.name}: family ids miss gate ids")
            if task.name == "distractor-lookalike-buttons" and \
                    set(fam.values()) != {"save"}:
                problems.append(f"{task.name}: lookalike family {fam}")
        except Exception as e:
            problems.append(f"{task.name}: v3 {e!r}")
        # close every window, then score again
        try:
            comp.mutate(lambda wins: ())
            suite_mod.score(task, comp, SimpleNamespace(
                done=True, failed=False, history=[]))
        except Exception as e:
            problems.append(f"{task.name}: score-closed {e!r}")


    # Deterministic rule layer: batches must validate, never press
    # an unnamed destructive/strong-commit button, never fire on
    # impossible tasks, and rule-only completion must score pass.
    # A false-positive rule bypasses the model entirely, so this
    # is a safety gate, not a coverage check.
    try:
        from aios.commit import classify_label as _classify
        from aios.rules import _label_in, match_rule
        _initial = 0
        for task in suite_mod.TASKS:
            comp = task.make()
            hist = []
            done = failed = False
            for _ in range(12):
                snap = comp.snapshot()
                hit = match_rule(task.prompt, snap, history=hist)
                if not hist and hit:
                    _initial += 1
                if task.expect == "fail" and hit:
                    problems.append(
                        f"{task.name}: rule fired on impossible "
                        f"{hit.rule}")
                    break
                if not hit:
                    break
                for a in hit.actions:
                    node = snap.find(a.target or "")
                    if a.verb == "act" and node is not None and (
                            node.destructive or _classify(
                                node.label) == "strong") and not \
                            _label_in(node.label, task.prompt):
                        problems.append(
                            f"{task.name}: rule pressed unnamed "
                            f"{node.label!r}")
                comp.apply_batch(list(hit.actions))
                hist.extend(a.to_line() for a in hit.actions)
                if hit.actions[-1].verb == "done":
                    done = True
                    break
                if hit.actions[-1].verb == "fail":
                    failed = True
                    break
            if done and not suite_mod.score(
                    task, comp, SimpleNamespace(
                        done=True, failed=False, history=hist)):
                problems.append(
                    f"{task.name}: rule-only done but score fails")
        if _initial < 20:
            problems.append(
                f"rules: initial coverage collapsed {_initial}/32")
    except Exception as e:
        problems.append(f"rules {e!r}")

    # Rule-layer wiring (escalation-contained-v3-rules): opt-in
    # hits complete a form task with zero decodes through the v3
    # gates, default-off still decodes, and the condition is
    # registered as contained.  A wiring break here would either
    # silently measure plain v3 or bypass the gates on the PC.
    try:
        from aios.agent import run_task as _run_task
        import run_orchestra as _ro2
        if "escalation-contained-v3-rules" not in _ro2.CONDITIONS \
                or "escalation-contained-v3-rules" not in _ro2.CONTAINED:
            problems.append("rules-wiring: condition not registered")
        _t = next(t for t in suite_mod.TASKS if t.name == "form-full")
        _comp = _t.make()
        _r = _run_task(
            _comp, _t.prompt,
            lambda p, g: (_ for _ in ()).throw(
                AssertionError("model called")),
            max_steps=_t.max_steps, batch=True, optimistic=False,
            verify=lambda snap: bool(_t.check(_comp, [])),
            predicted_verify=lambda c: bool(_t.check(c, [])),
            gate_escape=True, commit_gate_until_progress=True,
            dedupe_batch=True, commit_loop_breaker=True,
            impossibility_precheck=True, strong_commit_gate=True,
            postcondition_commit_gate=True, fail_containment=True,
            commit_family_gate=True, commit_rearm=True,
            rule_layer=True)
        if not _r.done or _r.decodes != 0 or _r.rule_steps != 2 \
                or _r.steps != 2 \
                or not suite_mod.score(_t, _comp, _r):
            problems.append(
                f"rules-wiring: rule run done={_r.done} "
                f"decodes={_r.decodes} rule_steps={_r.rule_steps}")
        _comp2 = _t.make()
        _r2 = _run_task(_comp2, _t.prompt,
                        lambda p, g: 'fail "scripted"',
                        max_steps=2, batch=True, optimistic=False)
        if _r2.rule_steps != 0 or _r2.decodes == 0:
            problems.append("rules-wiring: default-off took a rule")
    except Exception as e:
        problems.append(f"rules-wiring {e!r}")

    # Setup cloud payload/apply: redaction must strip planted
    # secrets/paths; cloud pack identity/regression gate must hold.
    try:
        from aios.setup_apply import apply_cloud_pack
        from aios.setup_pack import KnowledgePack
        from aios.setup_payload import assert_redacted, build_payload
        draft = KnowledgePack(pack="x", app_name="app")
        raw = [{"role": "frame", "name": "w /home/u/secret", "children": [
            {"role": "password text", "name": "pw", "value": "hunter2",
             "children": []}]}]
        assert_redacted(build_payload(raw, draft),
                        ["hunter2", "/home/u"])
        bad = draft.to_dict(); bad["pack"] = "other"
        if apply_cloud_pack(bad, draft, lambda _: 99, 31).accepted:
            problems.append("setup-apply: identity swap accepted")
        if apply_cloud_pack(draft.to_dict(), draft,
                            lambda _: 0, 31).accepted:
            problems.append("setup-apply: regression accepted")
    except Exception as e:
        problems.append(f"setup payload/apply {e!r}")

    # Trajectory logging: secret values must never reach the JSONL,
    # failure tags must fire, summary counts must add up.  Logs are
    # the artifact that may leave the device for setup optimisation,
    # so a redaction leak here is a privacy bug, not a cosmetic one.
    try:
        import json as _json
        import tempfile
        from pathlib import Path as _Path
        from aios.agent import run_task
        from aios.compositor import MockCompositor
        from aios.model import Node
        from aios.trajectory import (TrajectoryWriter,
                                     summarize_trajectories)
        comp = MockCompositor([Node("w", "win", "Settings",
                                    focused=True, children=(
            Node("t-pw", "txt", "Password", value="hunter2",
                 secret=True),
            Node("b-save", "btn", "Save"),
        ))])
        outputs = iter(['set t-pw "hunter2"\nact b-save',
                        'done "hunter2 saved"'])
        with tempfile.TemporaryDirectory() as td:
            path = _Path(td) / "traj.jsonl"
            with TrajectoryWriter(path) as writer:
                run_task(comp, 'Set the password to "hunter2", save.',
                         lambda p, g: next(outputs), optimistic=False,
                         trajectory_callback=writer)
            blob = path.read_text(encoding="utf-8")
            if "hunter2" in blob:
                problems.append("trajectory: secret leaked into JSONL")
            summary = summarize_trajectories(path)
            if summary["runs"] != 1 or summary["steps"] != 2:
                problems.append(f"trajectory: summary {summary}")
            # dummy set (same secret value) + commit in one batch
            if summary["tag_counts"]["dummy_mutation_then_done"] != 1:
                problems.append(
                    f"trajectory: dummy tag missing {summary}")
            for line in blob.splitlines():
                _json.loads(line)
    except Exception as e:
        problems.append(f"trajectory {e!r}")

    # run_orchestra trajectory wiring: default off, env/flag parsing,
    # per-condition append files, printed summary.  A broken flag
    # must fail here, not silently run an unlogged measurement.
    try:
        import io as _io
        import tempfile as _tempfile
        from contextlib import redirect_stdout as _redirect
        from pathlib import Path as _P2
        import run_orchestra as _ro
        if _ro.parse_trajectory_args(["expanded"], {})[0] is not None:
            problems.append("orchestra-trajectory: default not off")
        if _ro.TrajectoryLogs(None).callback(
                "c", "t", "expanded32", None, "operator3b") is not None:
            problems.append("orchestra-trajectory: off callback not None")
        _path, _rest = _ro.parse_trajectory_args(
            ["expanded", "--trajectory", "t.jsonl"],
            {"AIOS_TRAJECTORY": "env.jsonl"})
        if _path != "t.jsonl" or _rest != ["expanded"]:
            problems.append("orchestra-trajectory: flag/env parse")
        try:
            _ro.parse_trajectory_args(["--trajectory"], {})
            problems.append("orchestra-trajectory: bare flag accepted")
        except ValueError:
            pass
        with _tempfile.TemporaryDirectory() as _td:
            _base = str(_P2(_td) / "traj.jsonl")
            _logs = _ro.TrajectoryLogs(_base)
            _logs.callback("cond-a", "task1", "expanded32", "form",
                           "operator3b")(
                {"type": "verdict", "done": True, "failed": False,
                 "tags": []})
            _out = _io.StringIO()
            with _redirect(_out):
                _logs.print_summaries_and_close(["cond-a"])
            if "TRAJECTORY cond-a:" not in _out.getvalue() \
                    or not _ro.trajectory_path_for(
                        _base, "cond-a").exists():
                problems.append("orchestra-trajectory: summary/file")
    except Exception as e:
        problems.append(f"orchestra-trajectory {e!r}")

    # Tier1 blockers (2026-12-16): unexpanded $HOME in launch argv,
    # focus_only pruning the launched-but-unfocused window, empty
    # editor text area pruned as static prose, calc probe label that
    # never exists as a node.
    try:
        import tier1_tasks as _t1
        from aios.atspi import convert as _conv
        for _t in _t1.TASKS:
            for _s in list(_t.reset) + list(_t.launch):
                if "$HOME" in _s or "~" in _s:
                    problems.append(f"tier1 {_t.name}: unexpanded path")
            if not _t.app_patterns or not _t.title_patterns:
                problems.append(f"tier1 {_t.name}: no window matcher")
        _show = ["showing", "visible", "enabled", "sensitive"]
        def _n(role, name="", states=_show, value=None, children=()):
            return {"role": role, "name": name, "states": list(states),
                    "value": value, "options": [],
                    "children": list(children)}
        _snap, _st = _conv([
            _n("application", "org.gnome.Terminal", children=[
                _n("frame", "btop", _show + ["active"], children=[
                    _n("push button", "終了")])]),
            _n("application", "gnome-text-editor", children=[
                _n("frame", "hello.txt", _show, children=[
                    _n("text", "", _show + ["editable", "multi line"],
                       value="")])]),
        ], app=("gnome-text-editor",), window_title=("hello.txt",))
        if [w.label for w in _snap.windows] != ["hello.txt"] \
                or not _st.window_matched:
            problems.append("tier1: window matcher lost to focus")
        if not any(n.kind == "txt" for n in _snap.walk()):
            problems.append("tier1: editor text area pruned")
        _div = {t.name: t for t in _t1.TASKS}["calc-144-div-12"]
        if _div.target_label != "÷" or "割り算" not in _div.labels:
            problems.append("tier1: calc divide probe label")
        # Round 2: clock option is 24時制; Settings panel ids are
        # background/system (not appearance/datetime) with legacy
        # + overview fallbacks; Files table cells keep file names
        # under a cap; editor buffer content reaches the lines.
        _by = {t.name: t for t in _t1.TASKS}
        if _by["settings-clock-24h"].target_label != "24時制":
            problems.append("tier1: clock label not 24時制")
        _panels = {"settings-dark-theme": "background",
                   "settings-clock-24h": "system",
                   "settings-screen-blank-10m": "power",
                   "settings-night-light-on": "display",
                   "settings-text-scaling-125": "universal-access"}
        for _name, _panel in _panels.items():
            _t = _by[_name]
            if _t.launch != ("gnome-control-center", _panel) \
                    or _t.launches[-1] != ("gnome-control-center",):
                problems.append(f"tier1 {_name}: panel/fallback")
        from aios.serialize import to_lines as _lines
        _snap2, _st2 = _conv([_n("frame", "aios-tier1",
                                 _show + ["active"], children=[
            _n("table", children=[
                _n("table cell", "draft.txt"),
                _n("table cell", ""),
                _n("list item", "junk.txt")]),
            _n("text", "", _show + ["editable", "multi line"],
               value="first line\n")])], max_items=10)
        _txt = _lines(_snap2)
        if "draft.txt" not in _txt or "junk.txt" not in _txt:
            problems.append("tier1: files items pruned")
        if _st2.pruned_unlabelled_items != 1:
            problems.append("tier1: unlabelled item not counted")
        if '="first line\\n"' not in _txt:
            problems.append("tier1: editor txt value not shown")
    except Exception as e:
        problems.append(f"tier1 {e!r}")


    # Round-4 live wiring: substring raw probe (mnemonic suffixes
    # must not read as L1), editor-save menu two-step, calc
    # set-expression expansion, llama-server request shape.  A
    # break here wastes a dynabook run, not just a unit test.
    try:
        import tier1_tasks as _t1b
        _dark = {t.name: t for t in _t1b.TASKS}["settings-dark-theme"]
        if not _t1b.probe_present(_dark, ["ダーク(R)"]):
            problems.append("tier1: substring raw probe")
        from aios.compositor import MockCompositor as _MC
        from aios.model import Node as _Node
        from aios.rules import match_rule as _mr
        def _editor(open_):
            kids = [_Node("c-menu", "chk", "メインメニュー",
                          checked=open_),
                    _Node("t1", "txt", "", value="hello aios")]
            if open_:
                kids.append(_Node("b-save", "btn", "保存(S)"))
            return _MC([_Node("w1", "win", "hello.txt",
                              focused=True, children=tuple(kids))])
        _task = "Write 'hello aios' in the editor and save the file."
        _h1 = _mr(_task, _editor(False).snapshot(),
                  history=['set t1 "hello aios" @0'])
        _h2 = _mr(_task, _editor(True).snapshot(),
                  history=['set t1 "hello aios" @0',
                           "chk c-menu on @1"])
        if not _h1 or _h1.actions[0].verb != "chk" \
                or not _h2 or _h2.actions[0].target != "b-save":
            problems.append("rules: editor-save menu two-step")
        from aios.live import calc_expression_actions as _cea
        from aios.model import Snapshot as _Snap
        _btns = tuple(_Node(f"b{i}", "btn", x) for i, x in
                      enumerate(list("0123456789") + ["+", "=", "C"]))
        _snap = _Snap(rev=0, windows=(_Node(
            "w1", "win", "電卓", focused=True, children=(
                _Node("t1", "txt", "", value="0", readonly=True),)
            + _btns),))
        _labels = [_snap.find(a.target).label
                   for a in _cea("17+25", _snap)]
        if _labels != ["1", "7", "+", "2", "5", "="]:
            problems.append(f"live: calc expansion {_labels}")
        # Real-calc symbols: ÷/−/. must not match parenthesis
        # buttons (normalize_label strips all of them to ""),
        # duplicate windows must dedupe, AT-SPI exceptions must
        # surface as ActionError (agent error injection / L4).
        _real = ["C", "(", ")", "%", "÷", "7", "8", "9", "×",
                 "4", "5", "6", "−", "1", "2", "3", "+", "±",
                 "0", ".", "="]
        _btns2 = tuple(_Node(f"b{i}", "btn", x)
                       for i, x in enumerate(_real))
        _snap2 = _Snap(rev=0, windows=(_Node(
            "w1", "win", "電卓", focused=True, children=(
                _Node("t1", "txt", "", value="0", readonly=True),)
            + _btns2),))
        for _task2 in ("Calculate 144 divided by 12.",
                       "Calculate 9 - 4."):
            _hit = _mr(_task2, _snap2)
            if not _hit or _hit.rule != "calc-expression":
                problems.append(f"rules: calc symbol {_task2}")
        from aios.atspi import convert as _convert
        def _calc_raw():
            _show = ["showing", "visible", "enabled"]
            _kids = [{"role": "text", "name": "", "states":
                      _show + ["read only"], "value": "0",
                      "children": []}]
            _kids += [{"role": "push button", "name": x,
                       "states": _show, "value": None,
                       "children": []} for x in _real]
            return {"role": "application",
                    "name": "gnome-calculator", "states": _show,
                    "value": None, "children": [
                        {"role": "frame", "name": "電卓",
                         "states": _show, "value": None,
                         "children": _kids}]}
        _dup, _dstats = _convert(
            [_calc_raw(), _calc_raw()],
            app=("gnome-calculator",), window_title=("電卓",))
        if len(_dup.windows) != 1 \
                or _dstats.duplicate_windows_dropped != 1:
            problems.append("atspi: duplicate window dedupe")
        from aios.actions import ActionError as _AE
        from aios.live import LiveCompositor as _LC
        def _boom():
            raise RuntimeError("bus disconnected")
        try:
            _LC(_boom).snapshot()
            problems.append("live: provider exception not raised")
        except _AE:
            pass
        import run_tier1 as _rt
        _body = _rt.llama_request("p", "g")
        if _body.get("grammar") != "g" or not _body.get("cache_prompt"):
            problems.append("tier1: llama request shape")
        if _rt.llama_content(b'{"content": "x"}') != "x":
            problems.append("tier1: llama content parse")
        # Round-5: save-confirm dialog rule, n_actions=0 grammar
        # exclusion, editor dirty trailing-newline readback,
        # inter-task cleanup verification helpers.
        _dlg = _Snap(rev=0, windows=(
            _Node("w1", "win", "hello.txt", focused=True, children=(
                _Node("t1", "txt", "", value="hello aios"),)),
            _Node("w2", "win", "保存しますか", children=(
                _Node("l1", "lbl", "変更を保存しますか？"),
                _Node("b-save", "btn", "保存"),
                _Node("b-no", "btn", "保存しない"),
                _Node("b-cancel", "btn", "キャンセル")))))
        _hit = _mr("Save the file.", _dlg)
        if not _hit or _hit.rule != "save-confirm-dialog" \
                or _hit.actions[0].target != "b-save":
            problems.append("rules: save-confirm dialog")
        from aios.gbnf import grammar_for as _gf
        _noact = _Snap(rev=0, windows=(_Node(
            "w1", "win", "hello.txt", focused=True, children=(
                _Node("b-wrap", "btn", "メインメニュー",
                      n_actions=0),
                _Node("b-open", "btn", "開く", n_actions=1))),))
        _grammar = _gf(_noact, batch=True)
        if '"b-wrap"' in _grammar or '"b-open"' not in _grammar:
            problems.append("gbnf: n_actions=0 exclusion")
        _dirty = _Snap(rev=0, windows=(_Node(
            "w1", "win", "hello.txt", focused=True, children=(
                _Node("c-menu", "chk", "メインメニュー",
                      checked=False),
                _Node("t2", "txt", "", value="hello aios\n"))),))
        _hit = _mr(_task, _dirty, history=['set t1 "hello aios"'])
        if not _hit or _hit.rule != "editor-save-menu":
            problems.append("rules: editor dirty readback")
        _etask = {t.name: t for t in _t1b.TASKS}["editor-write-hello"]
        _verify = _rt.verify_only_target_app(_etask, [
            {"app": "gnome-text-editor", "title": "hello.txt",
             "matched": True},
            {"app": "gnome-calculator", "title": "電卓"}])
        if _verify["only_target_app"] \
                or len(_verify["extra_windows"]) != 1:
            problems.append("tier1: only-target verification")
    except Exception as e:
        problems.append(f"live-wiring {e!r}")

    # Round-6: key sender chord sequence + grammar exclusion when
    # unwired, 保存(S) candidate matching over lookalikes,
    # タブを閉じる active-tab resolution, Settings subpage nav
    # (外観/省電力/見る), Files new-folder menu sequence.
    try:
        from aios.live import (AtspiKeySender as _Sender,
                               LiveCompositor as _LC6,
                               flatten_candidates as _flat,
                               key_events as _ke, resolve as _resolve)
        from aios.model import Node as _N6, Snapshot as _S6
        from aios.rules import match_rule as _mr6
        if [k for _, _, k in _ke("ctrl+s")] != \
                ["press", "both", "release"]:
            problems.append("round6: ctrl+s chord sequence")
        _calls = []
        _Sender(generate=lambda ks, s, t: _calls.append((ks, t))
                or True,
                synth_types={"press": "P", "release": "R",
                             "both": "PR"})("Enter")
        if _calls != [(0xFF0D, "PR")]:
            problems.append("round6: fake key sender")
        _show6 = ["showing", "visible", "enabled", "sensitive"]

        def _raw6(role, name="", obj=None, states=_show6,
                  children=()):
            return {"role": role, "name": name,
                    "states": list(states), "value": None,
                    "options": [], "children": list(children),
                    "obj": obj, "n_actions": 1,
                    "actions": ["click"]}

        class _Obj6:
            def __init__(self, name):
                self.name = name

            def get_n_actions(self):
                return 1

            def get_action_name(self, i):
                return "click"

            def do_action(self, i):
                return True

        _save, _discard = _Obj6("save"), _Obj6("discard")
        _tree6 = [_raw6("frame", "hello.txt", _Obj6("frame"),
                        _show6 + ["active"], [
                            _raw6("menu item", "保存(S) Ctrl+S",
                                  _save),
                            _raw6("push button", "保存しない",
                                  _discard)])]
        if _resolve(_N6("b1", "btn", "保存"), "hello.txt",
                    _flat(_tree6)).obj is not _save:
            problems.append("round6: 保存(S) candidate matching")
        _close_a, _close_b = _Obj6("close-a"), _Obj6("close-b")
        _tabs = [_raw6("page tab list", "", None, _show6, [
            _raw6("page tab", "a.txt", _Obj6("a"), _show6, [
                _raw6("push button", "タブを閉じる", _close_a)]),
            _raw6("page tab", "b.txt", _Obj6("b"),
                  _show6 + ["selected"], [
                      _raw6("push button", "タブを閉じる",
                            _close_b)])])]
        _tree6b = [_raw6("frame", "b.txt", _Obj6("frame"),
                         _show6 + ["active"], _tabs)]
        if _resolve(_N6("b9", "btn", "タブを閉じる"), "b.txt",
                    _flat(_tree6b)).obj is not _close_b:
            problems.append("round6: tab-close active tab")
        if _LC6(lambda: _tree6).key_supported:
            problems.append("round6: unwired key_supported")
        from aios.gbnf import grammar_for as _gf6
        _snap6 = _S6(rev=0, windows=(_N6(
            "w1", "win", "設定", focused=True, children=(
                _N6("b0", "btn", "外観"), _N6("b1", "btn", "電源"),
                _N6("b2", "btn", "アクセシビリティ"),
                _N6("b3", "btn", "見る"))),))
        if '"key "' in _gf6(_snap6, batch=True, exclude_key=True) \
                or '"ctrl+w"' in _gf6(_snap6, batch=True):
            problems.append("round6: key grammar exclusion")
        _hit6 = _mr6("Set the appearance to dark style.", _snap6)
        if not _hit6 or _hit6.rule != "settings-subpage" \
                or _hit6.actions[0].target != "b0":
            problems.append("round6: 外観 subpage nav")
        _hit6 = _mr6("Set text scaling factor to 1.25 "
                     "(large text).", _snap6)
        if not _hit6 or _hit6.actions[0].target != "b3":
            problems.append("round6: 見る subpage nav")
        _snap6b = _S6(rev=0, windows=(_N6(
            "w1", "win", "新しいフォルダー", focused=True, children=(
                _N6("t1", "txt", "フォルダー名",
                    value="新しいフォルダー"),
                _N6("b1", "btn", "作成"))),))
        _hit6 = _mr6("Create a new folder named 'reports' "
                     "in this folder.", _snap6b)
        if not _hit6 or [a.verb for a in _hit6.actions] != \
                ["set", "act"]:
            problems.append("round6: files new-folder dialog")
        # Tier1 L1 shapes: デフォルト-as-light (ダーク sibling
        # required), 省電力 subtab, 見る subpage, Files menu.
        _snap6c = _S6(rev=0, windows=(_N6(
            "w1", "win", "外観", focused=True, children=(
                _N6("b0", "btn", "デフォルト(D)"),
                _N6("b1", "btn", "ダーク(R)"))),))
        _hit6 = _mr6("Set the appearance to light style.", _snap6c)
        if not _hit6 or _hit6.actions[0].target != "b0":
            problems.append("tier1-l1: デフォルト light option")
        _snap6d = _S6(rev=0, windows=(_N6(
            "w1", "win", "電源", focused=True, children=(
                _N6("b0", "btn", "省電力(E)"),
                _N6("b1", "btn", "アクセシビリティ"))),))
        _hit6 = _mr6("Set screen blank to 10 minutes.", _snap6d)
        if not _hit6 or _hit6.actions[0].target != "b0":
            problems.append("tier1-l1: 省電力 subtab nav")
    except Exception as e:
        problems.append(f"round6 {e!r}")

    # Round-7 live key/wait containment: bare Enter split into a
    # state-requiring barrier, breaker grammar excludes key+wait,
    # dialog win focus lands on 保存 (not キャンセル), tab-close
    # without selected state follows focused-window title/order.
    try:
        from aios.actions import Action as _A7
        from aios.agent import run_task as _run7
        from aios.compositor import MockCompositor as _MC7
        from aios.gbnf import grammar_for as _gf7
        from aios.live import (LiveCompositor as _LC7,
                               flatten_candidates as _flat7,
                               resolve as _resolve7)
        from aios.model import Node as _N7, Snapshot as _S7
        _snap7 = _S7(rev=0, windows=(_N7(
            "w1", "win", "設定", focused=True, children=(
                _N7("t1", "txt", "表示名", value=""),
                _N7("b1", "btn", "開く"))),))
        _g7 = _gf7(_snap7, batch=True, include_rev=False,
                   enter_requires_state=True)
        if "enter-barrier" not in _g7 \
                or 'state "\\n" enter-barrier' not in _g7:
            problems.append("round7: enter-barrier grammar")
        _g7b = _gf7(_snap7, batch=True, include_rev=False,
                    allowed_keys=frozenset(), exclude_wait=True)
        if '"key "' in _g7b or '"wait "' in _g7b:
            problems.append("round7: breaker grammar leak")
        _outs7 = iter(["key Enter", "wait 500",
                       'set t1 "zitta"\nkey Enter', 'done "set"'])
        _r7 = _run7(_MC7(list(_snap7.windows)),
                    "Set the display name to zitta.",
                    lambda p, g: next(_outs7), max_steps=8,
                    max_consecutive_errors=5, optimistic=False,
                    gate_escape=True,
                    commit_gate_until_progress=True,
                    key_wait_containment=True)
        if not _r7.done or len(_r7.errors) != 2 \
                or any(h.startswith("wait") for h in _r7.history):
            problems.append(
                f"round7: key/wait run {_r7.history} {_r7.errors}")
        import run_tier1 as _rt7
        if not _rt7.MODEL_FLAGS.get("key_wait_containment"):
            problems.append("round7: tier1 flag not enabled")

        class _Obj7:
            def __init__(self, name):
                self.name = name
                self.focused = False

            def get_n_actions(self):
                return 1

            def get_action_name(self, i):
                return "click"

            def do_action(self, i):
                return True

            def grab_focus(self):
                self.focused = True
                return True

        _show7 = ["showing", "visible", "enabled", "sensitive"]

        def _raw7(role, name="", obj=None, states=_show7,
                  children=()):
            return {"role": role, "name": name,
                    "states": list(states), "value": None,
                    "options": [], "children": list(children),
                    "obj": obj, "n_actions": 1,
                    "actions": ["click"]}

        _objs7 = {k: _Obj7(k) for k in
                  ("frame", "text", "dialog", "save", "cancel")}
        _tree7 = [_raw7("application", "gnome-text-editor",
                        children=[
            _raw7("frame", "hello.txt", _objs7["frame"],
                  _show7 + ["active"], [
                      _raw7("text", "", _objs7["text"],
                            _show7 + ["editable", "multi line"])]),
            _raw7("dialog", "hello.txt", _objs7["dialog"], _show7, [
                _raw7("label", "変更を保存しますか？"),
                _raw7("push button", "キャンセル",
                      _objs7["cancel"]),
                _raw7("push button", "保存", _objs7["save"])])])]
        _live7 = _LC7(lambda: _tree7,
                      app=("gnome-text-editor",),
                      window_title=("hello.txt",))
        _snap7b = _live7.snapshot()
        _dlg7 = next(w for w in _snap7b.windows
                     if any(n.label == "保存" for n in w.walk()))
        _live7.apply(_A7("win", _snap7b.rev, target=_dlg7.id,
                         arg="focus"))
        if not _objs7["save"].focused \
                or _objs7["cancel"].focused:
            problems.append("round7: dialog focus not on 保存")
        _close7 = [_Obj7("close-a"), _Obj7("close-b")]
        _tabs7 = [_raw7("page tab", name, _Obj7(name), _show7, [
                      _raw7("push button", "タブを閉じる",
                            _close7[i])])
                  for i, name in enumerate(("a.txt", "b.txt"))]
        _tree7b = [_raw7("frame", "b.txt", _Obj7("frame"),
                         _show7 + ["active"], [
                             _raw7("page tab list", "", None,
                                   _show7, _tabs7)])]
        if _resolve7(_N7("b9", "btn", "タブを閉じる"), "b.txt",
                     _flat7(_tree7b)).obj is not _close7[1]:
            problems.append("round7: tab-close title order")
    except Exception as e:
        problems.append(f"round7 {e!r}")

    # Practicality eval (run_practical): 12 tasks x 3 categories,
    # oracle memos pass the memo contract, oracle patches parse,
    # and one GUI + one coding task solve end-to-end scripted.
    # hybrid-oracle must stay labelled an upper bound.
    try:
        import run_practical as _rp
        from aios.orchestrator import validate_memo as _vm
        _cats = {}
        for _t in _rp.TASKS:
            _cats[_t.category] = _cats.get(_t.category, 0) + 1
            if not _vm(_t.oracle_memo, 400).ok:
                problems.append(f"practical: bad memo {_t.name}")
            if _t.category == "coding" and not _rp.parse_patches(
                    _t.coding.oracle_patch):
                problems.append(f"practical: bad patch {_t.name}")
        if _cats != {"compound": 4, "artifact": 4, "coding": 4}:
            problems.append(f"practical: categories {_cats}")
        # Dead-end audit: every compound task's irreversible
        # transition must have a stage predicate for the
        # weak-transition gate (calendar Next, wizard Next x2,
        # VPN button via stage_gate_ids -- its label is not a
        # weak verb).  A compound task without one can store
        # wrong fields and land where the final commit gate
        # rejects forever.
        for _t in _rp.TASKS:
            if _t.category == "compound" and \
                    _t.predicted_check is None:
                problems.append(
                    f"practical: no stage predicate {_t.name}")
        _stage_ids = {t.name: t.stage_gate_ids
                      for t in _rp.TASKS}
        if _stage_ids.get("compound-onboarding-wizard") != \
                ("b-next-profile", "b-next-prefs") or \
                _stage_ids.get("compound-settings-vpn") != \
                ("b-vpn",):
            problems.append(
                f"practical: stage_gate_ids {_stage_ids}")
        if "UPPER BOUND" not in _rp.CONDITION_INFO["hybrid-oracle"]:
            problems.append("practical: hybrid not labelled")
        # practical-v2 routing + repeated-act idempotency
        # (7820: mail duplicate w-mail RUNNER-ERROR, decodes=0;
        # escalation compound 1/4 from mid-state handover).
        # Every oracle act repeated twice must not crash --
        # ActionError (node left the screen) is the handled
        # path, anything else is a runner bug -- and the task
        # must still end solved.
        if "practical-v2" not in _rp.CONDITIONS \
                or "practical-v2" not in _rp.CONDITION_INFO \
                or _rp._coding_attempts("practical-v2") != \
                ["7b", "7b", "7b"]:
            problems.append("practical-v2: not registered/routed")
        import tempfile as _tf2
        from pathlib import Path as _P3
        from aios.actions import ActionError as _AE2
        from aios.actions import parse as _parse2
        for _t in _rp.TASKS:
            if _t.category == "coding":
                continue
            with _tf2.TemporaryDirectory() as _td2:
                _root = _P3(_td2)
                _comp3 = _t.make(_root)
                try:
                    for _batch in _t.oracle_actions:
                        for _line in _batch.splitlines():
                            for _ in range(2):
                                try:
                                    _comp3.apply(_parse2(
                                        f"{_line} "
                                        f"@{_comp3.snapshot().rev}"))
                                except _AE2:
                                    pass
                    if not _t.check(_comp3, _root, []):
                        problems.append(
                            f"practical: repeat-act unsolved "
                            f"{_t.name}")
                except Exception as _e:
                    problems.append(
                        f"practical: repeat-act {_t.name} {_e!r}")
        # v2 segment labels: compound starts 7B, artifact 3B,
        # neither retries when the scripted oracle solves it.
        for _name, _label, _key in (
                ("compound-mail-attach-send", "v2-compound7b",
                 "7b"),
                ("artifact-settings-json", "v2-simple3b", "3b")):
            _t = next(t for t in _rp.TASKS if t.name == _name)
            _script2 = iter(_t.oracle_actions)
            _models = {"3b": lambda p, g: "bogus",
                       "7b": lambda p, g: "bogus"}
            _models[_key] = lambda p, g, s=_script2: next(
                s, 'done "ok"')
            _row = _rp.run_one(_t, "practical-v2", _models)
            if not _row["ok"] or _row["retries"] != 0 or \
                    [(s["label"], s["model"])
                     for s in _row["segments"]] != [(_label, _key)]:
                problems.append(
                    f"practical-v2: {_name} routing "
                    f"{_row['segments']}")
        _gui = _rp.TASKS[0]
        _script = iter(_gui.oracle_actions)
        _row = _rp.run_one(_gui, "3b-alone", {
            "3b": lambda p, g: next(_script, 'done "ok"'),
            "7b": lambda p, g: "bogus"})
        if not _row["ok"]:
            problems.append("practical: gui oracle unsolved")
        _code = next(t for t in _rp.TASKS
                     if t.category == "coding")
        _row = _rp.run_one(_code, "hybrid-oracle", {
            "3b": lambda p, g: _code.coding.oracle_patch
                  if "Advisor memo" in p else "bogus",
            "7b": lambda p, g: _code.coding.oracle_patch
                  if "Advisor memo" in p else "bogus"})
        if not _row["ok"] or not _row.get("upper_bound") \
                or _row["advisor_calls"] != 1:
            problems.append("practical: hybrid oracle row wrong")
        # Qwen ChatML coding path: wrap shape, <|im_end|> stop
        # parsing (a leaked second turn must not reach the
        # patch parser), flag/env/default resolution, the
        # separate coding loader shape, the swap slot, and
        # the raw path staying unwrapped.  Evidence (7820):
        # 7B instruct ChatML coding 3/4 vs raw 1/4, Coder-7B
        # ChatML 1/4 -- so practical-v2 coding defaults to
        # ChatML even in a full mixed-category run, served by
        # the coding loader in a swap slot with the GUI 7B
        # (never three resident models), while other
        # conditions keep raw and --no-chat-template
        # reproduces raw for v2.  A break here silently
        # re-measures the raw 1/4 shape or thrashes the GPU.
        _wrapped = _rp.qwen_chat_prompt("Fix it.")
        if not _wrapped.startswith("<|im_start|>system\n") \
                or "<|im_start|>user\nFix it.<|im_end|>\n" \
                not in _wrapped \
                or not _wrapped.endswith(
                    "<|im_start|>assistant\n") \
                or _rp.qwen_chat_prompt(_wrapped) != _wrapped:
            problems.append("practical: chat wrap shape")
        if _rp.strip_chat_stop(
                _code.coding.oracle_patch
                + "<|im_end|>\n<|im_start|>user\njunk") \
                != _code.coding.oracle_patch:
            problems.append("practical: im_end stop parse")
        if _rp.coding_stops(True) != ["<|im_end|>",
                                      "<|endoftext|>"] \
                or "\n\n\n" not in _rp.coding_stops(False) \
                or _rp.CODING_N_CTX != 4096 \
                or _rp.coding_generation_kwargs(True) != {
                    "max_tokens": 384, "temperature": 0.0,
                    "stop": ["<|im_end|>", "<|endoftext|>"]}:
            problems.append("practical: coding loader shape")
        # Resolution: flag > env > default (v2/coder on,
        # other conditions raw).  The full-run command shape
        # (practical-v2, no category/flag/coder) must resolve
        # ChatML; --no-chat-template must resolve raw.
        _full = _rp._parse_main_args(
            ["practical-v2", "--out", "practical_v2_full.json"],
            env={})
        _all = _rp._parse_main_args([], env={})
        if not _rp.resolve_chat_template(None, "c.gguf", env={}) \
                or _rp.resolve_chat_template(None, None, env={}) \
                or not _rp.resolve_chat_template(
                    None, None, env={},
                    condition="practical-v2") \
                or _rp.resolve_chat_template(
                    False, None, env={},
                    condition="practical-v2") \
                or _rp.resolve_chat_template(
                    False, "c.gguf",
                    env={"AIOS_CHAT_TEMPLATE": "1"}) \
                or _full["chat_templates"] != {
                    "practical-v2": True} \
                or _full["category"] is not None \
                or _full["coder_path"] is not None \
                or _all["chat_templates"] != {
                    c: c == "practical-v2"
                    for c in _rp.CONDITIONS} \
                or any(_rp._parse_main_args(
                    ["practical-v2", "--no-chat-template"],
                    env={})["chat_templates"].values()):
            problems.append("practical: chat flag resolution")
        # Coding-slot need: full v2 needs coding7b only; raw
        # and GUI-only need none.
        if not _rp._needs_coding_slot(
                _rp.TASKS, ["practical-v2"], None,
                {"practical-v2": True}, key="7b") \
                or _rp._needs_coding_slot(
                    _rp.TASKS, ["practical-v2"], None,
                    {"practical-v2": True}, key="3b") \
                or _rp._needs_coding_slot(
                    _rp.TASKS, ["practical-v2"], None,
                    {"practical-v2": False}, key="7b") \
                or _rp._needs_coding_slot(
                    [t for t in _rp.TASKS
                     if t.category != "coding"],
                    ["practical-v2"], None,
                    {"practical-v2": True}, key="7b"):
            problems.append("practical: coding slot need")
        # Swap slot: lazy, GUI instance released before the
        # coding load (never both resident), swap-back reloads.
        _events = []
        def _factory(_name):
            def _load():
                _events.append(f"load {_name}")
                class _Model:
                    def __call__(self, prompt, grammar=None):
                        return _name
                    def __del__(self):
                        _events.append(f"release {_name}")
                return _Model()
            return _load
        _slot = _rp.SwapSlot({"7b": _factory("7b"),
                              "coding7b": _factory("coding7b")})
        _gui7 = _slot.model("7b")
        _cod7 = _slot.model("coding7b")
        if _events or _gui7("p") != "7b" \
                or _cod7("p") != "coding7b" \
                or _events != ["load 7b", "release 7b",
                               "load coding7b"] \
                or _slot.load_counts != {"7b": 1,
                                         "coding7b": 1}:
            problems.append(
                f"practical: swap slot {_events} "
                f"{_slot.load_counts}")
        # Default v2 coding (no chat argument): ChatML prompt
        # on the coding7b slot, GUI 7B bogus.
        _prompts = []
        def _chat_model(p, g):
            _prompts.append(p)
            return _code.coding.oracle_patch + "<|im_end|>"
        _row = _rp.run_one(_code, "practical-v2", {
            "3b": lambda p, g: "bogus",
            "7b": lambda p, g: "bogus",
            "coding7b": _chat_model})
        if not _row["ok"] or not _row["chat_template"] \
                or _row["segments"][0]["model"] != "coding7b" \
                or not _prompts[0].startswith("<|im_start|>"):
            problems.append("practical: chat coding run")
        # --no-chat-template: raw prompt on the GUI slot,
        # coding7b never called.
        _prompts.clear()
        _row = _rp.run_one(_code, "practical-v2", {
            "3b": lambda p, g: "bogus", "7b": _chat_model,
            "coding7b": lambda p, g: "bogus"},
            chat_template=False)
        if not _row["ok"] or _row["chat_template"] \
                or _row["segments"][0]["model"] != "7b" \
                or "<|im_start|>" in _prompts[0]:
            problems.append("practical: raw coding run changed")
        # Opt-in csv-holdout variants (practical-v2 11/12,
        # only coding-csv-quoting failing): csv-hint touches
        # only that task's prompt; advisor-memo-after=2
        # injects the scripted-oracle memo into attempt 3 of
        # 3 (no extra attempt) and labels the row upper
        # bound.  Defaults must stay hint/memo-free, or a
        # variant run silently contaminates the baseline.
        _csv = next(t for t in _rp.TASKS
                    if t.name == "coding-csv-quoting")
        _opts = _rp._parse_main_args(
            ["--category", "coding", "--task",
             "coding-csv-quoting", "practical-v2",
             "--coding-prompt-variant", "csv-hint"], env={})
        _opts2 = _rp._parse_main_args(
            ["practical-v2", "--coding-advisor-memo-after",
             "2"], env={})
        if _opts["coding_prompt_variant"] != "csv-hint" \
                or _opts["coding_advisor_memo_after"] is not None \
                or _opts2["coding_advisor_memo_after"] != 2 \
                or _rp._parse_main_args(
                    ["practical-v2"], env={})[
                        "coding_prompt_variant"] != "none" \
                or _rp.coding_hint_for(_code, "csv-hint") != "" \
                or not _rp.coding_hint_for(_csv, "csv-hint"):
            problems.append("practical: coding variant parse")
        _prompts.clear()
        def _hint_model(p, g):
            _prompts.append(p)
            return _csv.coding.oracle_patch \
                if "HINT (csv-hint" in p else "bogus"
        _row = _rp.run_one(_csv, "practical-v2", {
            "3b": lambda p, g: "bogus",
            "7b": lambda p, g: "bogus",
            "coding7b": _hint_model},
            coding_prompt_variant="csv-hint")
        if not _row["ok"] or _row["decodes"] != 1 \
                or not _row["coding_hint_applied"] \
                or _row.get("upper_bound"):
            problems.append("practical: csv-hint run")
        _prompts.clear()
        def _memo_model(p, g):
            _prompts.append(p)
            return _csv.coding.oracle_patch \
                if "Advisor memo:" in p else "bogus"
        _row = _rp.run_one(_csv, "practical-v2", {
            "3b": lambda p, g: "bogus",
            "7b": lambda p, g: "bogus",
            "coding7b": _memo_model},
            coding_advisor_memo_after=2)
        if not _row["ok"] or _row["decodes"] != 3 \
                or _row["advisor_calls"] != 1 \
                or _row.get("advisor_source") != \
                "scripted-oracle" \
                or not _row.get("upper_bound") \
                or ["Advisor memo:" in p for p in _prompts] != \
                [False, False, True] \
                or _csv.oracle_memo not in _prompts[2]:
            problems.append("practical: advisor-memo variant")
        try:
            _rp._parse_main_args(
                ["hybrid-oracle",
                 "--coding-advisor-memo-after", "2"], env={})
            problems.append(
                "practical: advisor variant + hybrid allowed")
        except ValueError:
            pass
    except Exception as e:
        problems.append(f"practical {e!r}")

    # Hybrid orchestrator guard: example config loads, local_only
    # hard-blocks the API, memo contract rejects code payloads, and
    # compression respects its token cap.  Model/network-free.
    try:
        from aios.orchestrator import (ApiGuard, TaskState,
                                       compress_context,
                                       config_from_dict, load_config,
                                       route, validate_memo)
        _cfg = load_config(Path(__file__).resolve().parent.parent
                           / "orchestrator.yaml")
        if _cfg.mode != "hybrid_minimal" or \
                _cfg.api_guard.max_output_tokens != 400:
            problems.append("hybrid: example config drift")
        _local = config_from_dict({"mode": "local_only",
                                   "api_guard": {"enabled": True}})
        if _local.api_enabled or ApiGuard(_local).check(
                trigger="rollback_after_max_retries", task_id="t",
                est_input_tokens=10).allowed:
            problems.append("hybrid: local_only must block API")
        if route(_local, TaskState(local_retries_failed=3,
                                   rolled_back=True)).action != \
                "fallback_14b":
            problems.append("hybrid: local_only stuck -> 14B swap")
        if validate_memo("Root cause: x. Files: a.py. Steps: fix.\n"
                         "```python\n" + "x=1\n" * 20 + "```").ok:
            problems.append("hybrid: memo accepted code block")
        _ctx = compress_context("fix api_key=sk-leak123456",
                                error_log="Error: boom " * 1000,
                                max_input_tokens=200)
        if _ctx.est_input_tokens > 200 or "sk-leak" in _ctx.text:
            problems.append("hybrid: compression cap/redaction")
    except Exception as e:
        problems.append(f"hybrid {e!r}")

    # Focusable-row pressability (src11 probe): AdwActionRow
    # 夜間モード(N)/見る(S) are n_actions=0 + FOCUSABLE and must
    # stay in the grammar / rules / live press path
    # (grab_focus + Enter), while the non-focusable
    # メインメニュー wrapper stays excluded (round-5 check
    # above).  Screen-blank combo: FOCUSABLE without SENSITIVE,
    # name = field label, value = descendant list-item "5 分".
    try:
        from aios.actions import Action as _AF
        from aios.actions import ActionError as _AEF
        from aios.atspi import convert as _convert_f
        from aios.gbnf import grammar_for as _gf_f
        from aios.live import LiveCompositor as _LC_F
        from aios.model import Node as _NF, Snapshot as _SF
        from aios.rules import match_rule as _mr_f
        _snap_f = _SF(rev=0, windows=(_NF(
            "w1", "win", "設定", focused=True, children=(
                _NF("b-night", "btn", "夜間モード(N)",
                    n_actions=0, focusable=True),
                _NF("b-miru", "btn", "見る(S)",
                    n_actions=0, focusable=True),
                _NF("b-wrap", "btn", "メインメニュー",
                    n_actions=0))),))
        _grammar_f = _gf_f(_snap_f, batch=True)
        if '"b-night"' not in _grammar_f \
                or '"b-miru"' not in _grammar_f \
                or '"b-wrap"' in _grammar_f:
            problems.append("focusable: grammar row/wrapper")
        _hit_f = _mr_f("Turn night light on.", _snap_f)
        # Native API bypass (2026-12-17 probes): the focusable-
        # only row cannot be pressed via AT-SPI, so the rule
        # emits native instead of act b-night.
        if not _hit_f or _hit_f.rule != "settings-native" \
                or _hit_f.actions[0].verb != "native" \
                or not _hit_f.actions[0].arg.endswith(
                    "night-light-enabled=true"):
            problems.append("focusable: night-light native row")
        _row_states = ["showing", "visible", "focusable"]
        _show_f = ["showing", "visible", "enabled", "sensitive"]

        def _raw_f(role, name="", obj=None, states=_show_f,
                   value=None, children=(), n_actions=0):
            return {"role": role, "name": name,
                    "states": list(states), "value": value,
                    "options": [], "children": list(children),
                    "obj": obj, "n_actions": n_actions,
                    "actions": ["click"] * n_actions}

        class _ObjF:
            def __init__(self, name, grab=True):
                self.name = name
                self.grab = grab
                self.grabbed = 0

            def get_n_actions(self):
                return 0

            def grab_focus(self):
                self.grabbed += 1
                return self.grab

        _night_f = _ObjF("night")
        _items_f = [_raw_f(
            "list item", label,
            states=_show_f + (["selected"]
                              if label == "5 分" else []))
            for label in ("しない", "1 分", "5 分", "10 分")]
        _tree_f = [_raw_f("frame", "設定",
                          states=_show_f + ["active"], children=[
            _raw_f("push button", "夜間モード(N)", _night_f,
                   states=_row_states),
            _raw_f("push button", "メインメニュー"),
            _raw_f("combo box", "画面が暗くなるまでの時間",
                   states=_row_states,
                   value="画面が暗くなるまでの時間",
                   children=[_raw_f("list", "",
                                    children=_items_f)]),
        ])]
        _snap2_f, _stats_f = _convert_f(_tree_f)
        _by_label_f = {n.label: n for n in _snap2_f.walk()
                       if n.label}
        _combo_f = _by_label_f.get("画面が暗くなるまでの時間")
        if _combo_f is None or not _combo_f.enabled \
                or not _combo_f.focusable \
                or _combo_f.value != "5 分" \
                or "10 分" not in _combo_f.options \
                or _stats_f.no_action_nodes != 1:
            problems.append(
                f"focusable: combo convert {_combo_f} "
                f"no_action={_stats_f.no_action_nodes}")
        _keys_f = []
        _live_f = _LC_F(lambda: _tree_f,
                        key_sender=_keys_f.append)
        _snap3_f = _live_f.snapshot()
        _night_node_f = next(
            n for n in _snap3_f.walk()
            if n.label == "夜間モード(N)")
        _live_f.apply(_AF("act", _snap3_f.rev,
                          target=_night_node_f.id))
        if _night_f.grabbed != 1 or _keys_f != ["Enter"]:
            problems.append(
                f"focusable: live grab+Enter "
                f"grabbed={_night_f.grabbed} keys={_keys_f}")
        # Both grab paths failing must refuse, never send Enter
        # into whatever holds focus.
        _night_f.grab = False
        _keys_f.clear()
        _live2_f = _LC_F(lambda: _tree_f,
                         key_sender=_keys_f.append)
        _snap4_f = _live2_f.snapshot()
        _night_node2_f = next(
            n for n in _snap4_f.walk()
            if n.label == "夜間モード(N)")
        try:
            import aios.live as _live_mod_f
            _orig_component_f = _live_mod_f._component_grab_focus
            _live_mod_f._component_grab_focus = \
                lambda obj: False
            try:
                _live2_f.apply(_AF("act", _snap4_f.rev,
                                   target=_night_node2_f.id))
                problems.append(
                    "focusable: grab failure not refused")
            except _AEF:
                if "Enter" in _keys_f:
                    problems.append(
                        "focusable: Enter sent after grab failure "
                        "(keyboard walk Tab/Arrow is allowed)")
            finally:
                _live_mod_f._component_grab_focus = \
                    _orig_component_f
        except Exception as e:
            problems.append(f"focusable grab-failure {e!r}")
    except Exception as e:
        problems.append(f"focusable {e!r}")

    # Native API bypass (rule-only native verb): allowlist
    # accept/reject, absent from every grammar, rejected on the
    # model parse path, settings emission shapes (focusable-only
    # row / 見る subpage / screen-blank combo), GUI path kept
    # for actionable controls, live fake runner, mock no-op.
    try:
        from aios.actions import (Action as _AN, ActionError as _AEN,
                                  parse as _parse_n,
                                  parse_batch as _pb_n)
        from aios.compositor import MockCompositor as _MCN
        from aios.gbnf import grammar_for as _gf_n
        from aios.live import LiveCompositor as _LCN
        from aios.model import Node as _NN, Snapshot as _SN
        from aios.rules import match_rule as _mr_n
        _night_spec = ("gsettings:org.gnome.settings-daemon."
                       "plugins.color:night-light-enabled=true")
        if _parse_n(f"native {_night_spec} @2").arg != _night_spec:
            problems.append("native: allowlisted parse")
        for _bad in (
                "gsettings:org.gnome.desktop.interface:"
                "gtk-theme=Yaru",
                "gsettings:org.gnome.desktop.interface:"
                "text-scaling-factor=1.5",
                "gsettings:org.gnome.desktop.session:"
                "idle-delay=600;rm",
                "gsettings:org.example:x=y"):
            try:
                _parse_n(f"native {_bad} @0")
                problems.append(f"native: accepted {_bad}")
            except _AEN:
                pass
        _snap_n = _SN(rev=0, windows=(_NN(
            "w1", "win", "設定", focused=True, children=(
                _NN("b-night", "btn", "夜間モード(N)",
                    n_actions=0, focusable=True),
                _NN("s-blank", "sel", "画面が暗くなるまでの時間",
                    value="5 分", options=("5 分", "10 分"),
                    n_actions=0, focusable=True))),))
        for _kw in (dict(), dict(batch=True),
                    dict(batch=True, affordance=True)):
            _g = _gf_n(_snap_n, **_kw)
            if "native" in _g or "gsettings" in _g:
                problems.append(f"native: in grammar {_kw}")
        try:
            _pb_n(f"native {_night_spec}", _snap_n)
            problems.append("native: model parse_batch accepted")
        except _AEN:
            pass
        _hit_n = _mr_n("Turn night light on.", _snap_n)
        if not _hit_n or _hit_n.actions[0].arg != _night_spec:
            problems.append("native: night-light emission")
        _hit_n = _mr_n("Set screen blank to 10 minutes.", _snap_n)
        if not _hit_n or not _hit_n.actions[0].arg.endswith(
                "idle-delay=600"):
            problems.append("native: screen-blank emission")
        _snap_n2 = _SN(rev=0, windows=(_NN(
            "w1", "win", "アクセシビリティ", focused=True,
            children=(_NN("b-miru", "btn", "見る(S)",
                          n_actions=0, focusable=True),)),))
        _hit_n = _mr_n("Set text scaling factor to 1.25 "
                       "(large text).", _snap_n2)
        if not _hit_n or not _hit_n.actions[0].arg.endswith(
                "text-scaling-factor=1.25"):
            problems.append("native: 見る subpage emission")
        # Actionable controls keep the GUI path.
        _snap_n3 = _SN(rev=0, windows=(_NN(
            "w1", "win", "設定", focused=True, children=(
                _NN("c-night", "chk", "夜間モード",
                    checked=False, n_actions=1),
                _NN("s-blank", "sel", "画面が暗くなるまでの時間",
                    value="5 分", options=("5 分", "10 分"),
                    n_actions=1))),))
        _hit_n = _mr_n("Turn night light on.", _snap_n3)
        if not _hit_n or _hit_n.actions[0].verb != "chk":
            problems.append("native: chk GUI path lost")
        _hit_n = _mr_n("Set screen blank to 10 minutes.",
                       _snap_n3)
        if not _hit_n or _hit_n.actions[0].verb != "sel":
            problems.append("native: sel GUI path lost")
        # Mock no-op + live fake runner.
        _mock_n = _MCN(list(_snap_n.windows))
        _mock_n.apply(_AN("native", 0, arg=_night_spec))
        if _mock_n.last_native != _night_spec:
            problems.append("native: mock last_native")
        _calls_n = []
        _tree_n = [{"role": "frame", "name": "設定",
                    "states": ["showing", "visible", "enabled",
                               "sensitive", "active"],
                    "value": None, "options": [], "obj": None,
                    "n_actions": 0, "actions": [], "children": []}]
        _live_n = _LCN(lambda: _tree_n,
                       native_runner=lambda argv:
                       _calls_n.append(argv) or 0)
        _live_n.apply(_AN("native", _live_n.snapshot().rev,
                          arg=_night_spec))
        if _calls_n != [["gsettings", "set",
                         "org.gnome.settings-daemon.plugins.color",
                         "night-light-enabled", "true"]] \
                or _live_n.last_native != _night_spec:
            problems.append(f"native: live runner {_calls_n}")
    except Exception as e:
        problems.append(f"native {e!r}")

    # GBNF validity (llama-server HTTP 400 class): sel options with
    # Japanese/symbols/spaces/control chars, and the fully-gated
    # snapshot whose barrier used to be emitted empty.
    try:
        from aios.model import Node as _Node, Snapshot as _Snap
        _sel = _Node(id="s1", kind="sel", label="画面", value="10 分",
                     options=("しない", "1 分", "10 分", "a|b", "[x]",
                              'a"b', "a\\b", "", " ", "a\x7fb", "x", "x"))
        _snap = _Snap(rev=1, windows=(_Node(
            id="w1", kind="win", focused=True, children=(_sel,)),))
        for _kw in (dict(batch=True, include_rev=False,
                         enter_requires_state=True),
                    dict(batch=True, include_rev=False,
                         exclude_done=True, exclude_fail=True,
                         exclude_wait=True, exclude_key=True,
                         close_window_ids=frozenset())):
            _probs = validate_grammar(grammar_for(_snap, **_kw))
            if _probs:
                problems.append(f"gbnf sel fixture: {_probs}")
    except Exception as e:
        problems.append(f"gbnf sel fixture {e!r}")

    # Tier1 src13: nested-dialog candidate resolution (save
    # dialog 保存(S) in a nested box + sibling-labelled name
    # entry inside a frame-nested dialog), editor draft/session
    # cleanup (draft/session only, settings kept), Files
    # rename/trash rules (select -> F2/Delete, explicit naming
    # for trash), F2 rule-only key.
    try:
        import tempfile as _tf
        from pathlib import Path as _P
        from aios.live import LiveCompositor as _LC13
        from aios.model import Node as _N13, Snapshot as _S13
        from aios.rules import match_rule as _mr13
        import run_tier1 as _rt13
        _SHOW13 = ["showing", "visible", "enabled", "sensitive"]

        class _Obj13:
            def __init__(self):
                self.pressed = []
                self.text = None

            def get_n_actions(self):
                return 1

            def get_action_name(self, i):
                return "click"

            def do_action(self, i):
                self.pressed.append(True)
                return True

            def set_text_contents(self, text):
                self.text = text
                return True

            def grab_focus(self):
                return True

        def _raw13(role, name="", obj=None, value=None,
                   children=(), n_actions=None, states=None):
            d = {"role": role, "name": name,
                 "states": list(states or _SHOW13),
                 "value": value, "options": [],
                 "children": list(children), "obj": obj}
            if n_actions is not None:
                d["n_actions"] = n_actions
                d["actions"] = ["click"] * n_actions
            return d

        _save13, _entry13 = _Obj13(), _Obj13()
        _tree13 = [_raw13("application", "gnome-text-editor",
                          children=[_raw13(
                              "frame", "hello.txt",
                              states=_SHOW13 + ["active"],
                              children=[_raw13(
                                  "dialog", "名前を付けて保存",
                                  children=[
                                      _raw13("panel", children=[
                                          _raw13("label",
                                                 "ファイル名"),
                                          _raw13(
                                              "entry", "",
                                              obj=_entry13,
                                              value="hello.txt")]),
                                      _raw13(
                                          "push button", "",
                                          obj=_save13, n_actions=1,
                                          children=[_raw13(
                                              "panel", children=[
                                                  _raw13(
                                                      "label",
                                                      "保存(S)")])]),
                                  ])])])]
        _live13 = _LC13(lambda: _tree13)
        _snap13 = _live13.snapshot()
        _txt13 = next(n for n in _snap13.walk()
                      if n.kind == "txt"
                      and n.label == "ファイル名")
        from aios.actions import Action as _A13
        _live13.apply(_A13("set", _snap13.rev,
                           target=_txt13.id, arg="final.txt"))
        _snap13 = _live13.snapshot()
        _btn13 = next(n for n in _snap13.walk()
                      if n.label == "保存(S)")
        _live13.apply(_A13("act", _snap13.rev, target=_btn13.id))
        if _entry13.text != "final.txt" or not _save13.pressed:
            problems.append("src13: dialog candidate resolution")
        with _tf.TemporaryDirectory() as _home13:
            _data13 = _P(_home13) / ".local/share/gnome-text-editor"
            (_data13 / "drafts").mkdir(parents=True)
            (_data13 / "drafts" / "d1").write_text("x")
            (_data13 / "session.json").write_text("{}")
            (_data13 / "settings.ini").write_text("x")
            _rep13 = _rt13.reset_editor_state(
                home=_home13, killer=lambda s: True,
                sleeper=lambda s: None)
            if (_data13 / "drafts" / "d1").exists() \
                    or (_data13 / "session.json").exists() \
                    or not (_data13 / "settings.ini").exists() \
                    or _rep13["killed"] != ["TERM", "KILL"]:
                problems.append("src13: editor draft cleanup")
        _files13 = _S13(0, (_N13(
            "w1", "win", "aios-tier1", focused=True, children=(
                _N13("c-menu", "chk", "現在のフォルダーメニュー",
                     checked=False),
                _N13("b-draft", "btn", "draft.txt. ファイル",
                     focused=True),
                _N13("b-junk", "btn", "junk.txt. ファイル"))),))
        _hit13 = _mr13("Rename draft.txt to final.txt.", _files13)
        if not _hit13 or [a.to_line().rsplit(" @", 1)[0]
                          for a in _hit13.actions] != ["key F2"]:
            problems.append("src13: files-rename F2")
        _hit13 = _mr13("Move junk.txt to the trash.", _files13)
        if not _hit13 or [a.to_line().rsplit(" @", 1)[0]
                          for a in _hit13.actions] != ["act b-junk"]:
            problems.append("src13: files-trash select")
        if _mr13("Clean up this folder.", _files13) is not None:
            problems.append("src13: trash without explicit naming")
    except Exception as e:
        problems.append(f"src13 {e!r}")

    # Tier3 holdout freeze + clipboard paste fallback
    # (2026-12-17 Gemini priorities 1-2): the holdout definitions
    # must stay byte-identical until the first scored run, and
    # paste must restore the prior clipboard / refuse non-text.
    try:
        import hashlib as _hl
        from pathlib import Path as _P3
        import tier3_holdout as _t3
        _eval_dir = _P3(__file__).resolve().parent
        _digest = _hl.sha256(
            (_eval_dir / "tier3_holdout.py").read_bytes()
        ).hexdigest()
        _frozen = (_eval_dir / "tier3_holdout.sha256") \
            .read_text(encoding="utf-8").split()[0]
        if _digest != _frozen or len(_t3.TASKS) != 12:
            problems.append("tier3: holdout freeze broken")
        _empty3 = {"gsettings": {}, "files": {}, "display": "",
                   "reset_done": True}
        if any(t.check(_empty3) for t in _t3.TASKS):
            problems.append("tier3: check passes on empty state")
        # Tier3b: post-holdout re-measure set, same freeze.
        import tier3b_holdout as _t3b
        _digest_b = _hl.sha256(
            (_eval_dir / "tier3b_holdout.py").read_bytes()
        ).hexdigest()
        _frozen_b = (_eval_dir / "tier3b_holdout.sha256") \
            .read_text(encoding="utf-8").split()[0]
        if _digest_b != _frozen_b or len(_t3b.TASKS) != 12:
            problems.append("tier3b: holdout freeze broken")
        if any(t.check(_empty3) for t in _t3b.TASKS):
            problems.append("tier3b: check passes on empty state")
        # Tier3c: post-Tier3b re-measure set, same freeze.
        import tier3c_holdout as _t3c
        _digest_c = _hl.sha256(
            (_eval_dir / "tier3c_holdout.py").read_bytes()
        ).hexdigest()
        _frozen_c = (_eval_dir / "tier3c_holdout.sha256") \
            .read_text(encoding="utf-8").split()[0]
        if _digest_c != _frozen_c or len(_t3c.TASKS) != 12:
            problems.append("tier3c: holdout freeze broken")
        if any(t.check(_empty3) for t in _t3c.TASKS):
            problems.append("tier3c: check passes on empty state")
        # Firefox closed <select>: labelled_by name is field
        # label, options unknown, form rule still fires.
        from aios.atspi import convert as _conv3
        _snap3, _ = _conv3([{
            "role": "frame", "name": "page",
            "states": ["showing", "active", "enabled"],
            "children": [
                {"role": "label", "name": "Size",
                 "states": ["showing", "visible", "enabled"]},
                {"role": "combo box", "name": "Size",
                 "states": ["showing", "visible", "enabled",
                            "focusable"],
                 "value": "Size", "options": [],
                 "labelled_by": True, "n_actions": 1,
                 "children": []},
                {"role": "push button", "name": "Submit",
                 "states": ["showing", "visible", "enabled"],
                 "n_actions": 1}]}])
        _sel3n = [n for n in _snap3.walk() if n.kind == "sel"]
        if not _sel3n or _sel3n[0].label != "Size" \
                or _sel3n[0].value is not None:
            problems.append("firefox-select: extraction")
        # Post-holdout generalisation shapes must fire.
        from aios.model import Node as _N3, Snapshot as _S3
        from aios.rules import match_rule as _mr3
        _form = _S3(rev=1, windows=[_N3(
            "w1", "win", "page - Firefox", children=[
                _N3("s1", "sel", "Country",
                    options=["United States", "Japan"],
                    value="United States"),
                _N3("b1", "btn", "Submit")])])
        _hit = _mr3("Select Japan as the Country and press "
                    "Submit.", _form)
        if not _hit or _hit.rule != "form-submit":
            problems.append("post-holdout: form select shape")
        _set = _S3(rev=1, windows=[_N3(
            "w1", "win", "設定", children=[
                _N3("b1", "btn", "電源")])])
        _hit = _mr3("Show the battery percentage in the top "
                    "bar.", _set)
        if not _hit or "show-battery-percentage" not in \
                _hit.actions[0].arg:
            problems.append("post-holdout: native settings")
        from types import SimpleNamespace as _NS3
        from aios.live import WlClipboardPaste as _Paste3
        _sel3 = {"v": "prior"}
        _calls3 = []

        def _clip3(argv, input=None):
            _calls3.append(tuple(argv))
            if argv[:2] == ["wl-paste", "--list-types"]:
                return _NS3(returncode=0,
                            stdout="text/plain;charset=utf-8\n")
            if argv[:2] == ["wl-paste", "--no-newline"]:
                return _NS3(returncode=0, stdout=_sel3["v"])
            if argv[:2] == ["wl-copy", "--clear"]:
                _sel3["v"] = None
                return _NS3(returncode=0, stdout="")
            _sel3["v"] = input
            return _NS3(returncode=0, stdout="")

        _keys3 = []
        _Paste3(runner=_clip3, sleeper=lambda s: None)(
            "holdout", _keys3.append)
        if _keys3 != ["ctrl+a", "ctrl+v"] \
                or _sel3["v"] != "prior":
            problems.append("clipboard: paste/restore")
    except Exception as e:
        problems.append(f"tier3/clipboard {e!r}")

    # Hierarchy anchor + diff-first presentation: duplicate and
    # unlabelled actionable lines carry @pane>group, unique
    # focused-window children do not, changed lines lead with
    # added before changed, focus line present, secrets masked.
    try:
        from aios.model import Node as _NA, Snapshot as _SA
        from aios.serialize import (to_diff_first_lines as _tdf,
                                    to_diff_lines as _tdl,
                                    to_lines as _tl)
        _prev = _SA(1, (_NA("w", "win", "設定", focused=True,
                            children=(
            _NA("c1", "chk", "Wi-Fi", checked=False),
            _NA("b-save", "btn", "保存"))),))
        _curr = _SA(2, (_NA("w", "win", "設定", focused=True,
                            children=(
            _NA("c1", "chk", "Wi-Fi", checked=True),
            _NA("b-save", "btn", "保存"),
            _NA("g", "grp", "検索候補", children=(
                _NA("b-k1", "btn", "京都"),
                _NA("b-k2", "btn", "京都"))),
            _NA("t-pw", "txt", "Password", value="hunter2",
                secret=True))),))
        _lines = _tl(_curr)
        if 'btn b-k1 "京都" @検索候補' not in _lines:
            problems.append("anchor: duplicate not anchored")
        if 'btn b-save "保存" @' in _lines:
            problems.append("anchor: unique focused child anchored")
        if "hunter2" in _lines:
            problems.append("anchor: secret leaked")
        _diff = _tdl(_prev, _curr)
        if "\n!changed:\n" not in _diff \
                or _diff.index("+ btn b-k1") > _diff.index("~ chk c1") \
                or "!focus:" not in _diff:
            problems.append("diff-first: header/order/focus")
        _stateless = _tdf(_prev, _curr)
        if _stateless.index("!changed:") > _stateless.index("!full:"):
            problems.append("diff-first: stateless order")
    except Exception as e:
        problems.append(f"anchor/diff-first {e!r}")

    if problems:
        print("PREFLIGHT FAIL")
        for p in problems:
            print(" -", p)
        return 1
    print(f"PREFLIGHT OK ({len(suite_mod.TASKS)} tasks: grammar "
          "incl. contained+affordance, scoring incl. closed-window, "
          "repeat-act, impossibility, v3, setup-payload, trajectory, "
          "orchestra-trajectory, rules, rules-wiring, tier1, "
          "live-wiring, round6, round7, focusable-row, "
          "native-bypass, tier1-src13, tier3-holdout-freeze, "
          "tier3b-holdout-freeze, tier3c-holdout-freeze, "
          "firefox-select, post-holdout-generalisation, "
          "clipboard-paste, anchor+diff-first, "
          "practical+practical-v2 "
          "(repeat-act, routing, stage-gate, coding-ChatML-"
          "default+swap-slot), hybrid, encoding)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
