"""Per-snapshot GBNF grammar generation (llama.cpp constrained decoding).

v2: only effectively-enabled nodes (ancestor propagation), destructive
nodes excluded unless allowed, chk/key/fail verbs, quoted sel options,
JSON-safe bounded strings, bounded wait/scroll numbers, and indexed
rule names (node ids may contain ``_``, which GBNF rule names may not).
The rev is baked in as a literal.

The rule-only ``native`` verb (native API bypass) is deliberately
absent from every grammar this module generates: the model must
never decode it.  Tests/preflight pin that absence.
"""
from __future__ import annotations

import json

from .actions import GRAMMAR_KEYS
from .model import ACTIONABLE, Snapshot


def _lit(text: str) -> str:
    """GBNF literal matching ``text`` exactly.

    Backslash/quote are escaped; raw control characters (DEL, C1
    controls -- json.dumps leaves those raw in sel options) become
    ``\\uXXXX`` GBNF escapes, since a raw control byte inside a
    literal is exactly the kind of thing llama.cpp's grammar
    parser rejects with HTTP 400 and no useful message.
    """
    out = []
    for ch in text:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _alts(alternatives: list[str]) -> str:
    return " | ".join(alternatives)


# 1-5 digits without {m,n} quantifiers (older llama.cpp GBNF builds).
_STRING_RULE = r'string ::= "\"" ([^"\\\n] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F]))* "\""'
_DIGITS = "[0-9] [0-9]? [0-9]? [0-9]? [0-9]?"


def grammar_for(snapshot: Snapshot, allow_destructive: bool = False,
                batch: bool = False, include_rev: bool = True,
                exclude_act_ids: frozenset = frozenset(),
                exclude_done: bool = False,
                exclude_wait: bool = False,
                close_window_ids=None,
                commit_act_ids: frozenset = frozenset(),
                commit_requires_state: bool = False,
                affordance: bool = False,
                fail_only: bool = False,
                exclude_fail: bool = False,
                exclude_key: bool = False,
                allowed_keys=None,
                enter_requires_state: bool = False,
                exclude_win_focus: bool = False,
                exclude_node_ids: frozenset = frozenset(),
                allow_free_sel: bool = False,
                think_line: bool = False) -> str:
    """GBNF for one action, or (batch=True) state actions + one barrier.

    include_rev=False drops the baked-in `` @<rev>`` literal: the
    runtime binds rev, decode is shorter, and the grammar depends only
    on tree structure, so it can be cached across revs.
    exclude_act_ids removes commit buttons (Save/Apply/...) from the
    grammar entirely: the commit gate for checklist subgoals, so the
    model cannot even decode an early Save (observed failure mode:
    1.5B pressed Save 3x before changing any value).
    exclude_done removes ``done`` (adaptive done gate: after verify
    rejected a premature done, done stays undecodable until the
    postcondition actually holds, instead of the model repeating
    done until the error budget kills the subgoal -- observed
    2026-12-16, theme subgoal).  ``win <id> focus`` is only offered
    for windows that are not already focused: refocusing is a no-op
    the model looped on in dialog-cancel.

    Escape containment (2026-12-16 failure classification: all 24
    escalation failures applied zero state changes; wait was 60% of
    history, win close appeared in 21/24):
    exclude_wait removes ``wait``; close_window_ids restricts
    ``win <id> close`` to those windows (None = all, empty = none --
    closing is irreversible, so the runtime only offers it when the
    task explicitly asks); commit_act_ids + commit_requires_state
    makes a strong-commit act decodable in a batch only after at
    least one state action in the same reply (and not at all in
    single-action mode), so "Save before changing anything" cannot
    be decoded while the measured-good ``set.../chk.../act b-save``
    batch stays one decode.

    exclude_key removes ``key`` entirely: a live compositor
    without a wired key sender (no AT-SPI generate_keyboard_event
    path) must not offer the model a verb that always errors --
    round 6, the operator burned decodes on key Enter/Escape
    against an unwired actuator.  Only GRAMMAR_KEYS decode in
    any case (no ctrl+w/q close/quit chords).  allowed_keys
    narrows that set adaptively (live key/wait containment:
    Enter only in a qualifying context, no keys at all while
    the alternating key/wait breaker is armed); None = all
    GRAMMAR_KEYS, empty = no key verb.  enter_requires_state
    keeps Enter decodable only after a state line in the same
    batch (set name + Enter, menu-open chk + Enter), never as
    a bare first action.

    affordance=True (Gemini review 2026-12-16, priority 1): the
    grammar is the strict product verb x nodes-that-accept-it, and
    no-op transitions are undecodable -- chk only toward the
    opposite state (toggle-oscillation / dummy-mutation guard),
    sel only to options other than the current value, scr only on
    nodes that can actually scroll (scroll_max > 0).  set/act were
    already kind-restricted (editable txt / btn+lnk, readonly and
    effectively-disabled excluded); affordance keeps that and
    removes the remaining semantically-empty choices.  A node
    already at its target value cannot be identified runtime-side
    (the target lives in the task text), so set stays offered.
    """
    rev = _lit(f" @{snapshot.rev}") if include_rev else ""
    if fail_only:
        # Deterministic impossibility pre-check: honest exit only.
        return ('root ::= "fail " string'
                + (" " + rev if rev else "") + "\n"
                + _STRING_RULE + "\n")
    state_alts: list[str] = []
    barrier_alts: list[str] = []
    rules: list[str] = []

    def usable(kind_filter) -> list[str]:
        # n_actions=0 non-focusable btn/lnk/chk are dead wrappers
        # (live probe): offering them lets the model spend decodes
        # pressing a control whose do_action does nothing.
        # Focusable n_actions=0 rows (AdwActionRow) press via
        # grab_focus + Enter, so they stay decodable.  txt/sel/scr use
        # other interfaces (EditableText/Value), so their action
        # count does not gate set/sel/scr.
        return [n.id for n, eff in snapshot.walk_effective()
                if eff and kind_filter(n)
                and (allow_destructive or not n.destructive)
                and not n.readonly
                and (n.kind not in ("btn", "lnk", "chk")
                     or n.pressable)]

    actionable = [i for i in usable(lambda n: n.kind in ACTIONABLE)
                  if i not in exclude_act_ids
                  and i not in exclude_node_ids]
    commit_alts: list[str] = []
    if commit_requires_state and commit_act_ids:
        plain = [i for i in actionable if i not in commit_act_ids]
        commit = [i for i in actionable if i in commit_act_ids]
    else:
        plain, commit = actionable, []
    if plain:
        barrier_alts.append('"act " act-id' + rev)
        rules.append("act-id ::= " + _alts([_lit(i) for i in plain]))
    # commit alt/rule are emitted after state_alts is known: they are
    # only reachable in batch mode with a state action available.

    text_inputs = usable(lambda n: n.kind == "txt")
    if text_inputs:
        state_alts.append('"set " txt-id " " string' + rev)
        rules.append("txt-id ::= " + _alts([_lit(i) for i in text_inputs]))

    sel_idx = 0
    free_sel_ids: list[str] = []
    for node, eff in snapshot.walk_effective():
        if node.kind == "sel" and eff and not node.readonly \
                and node.id not in exclude_node_ids:
            if not node.options:
                if allow_free_sel:
                    free_sel_ids.append(node.id)
                continue
            # Dedupe (AT-SPI comboboxes repeat labels) and drop
            # options that cannot round-trip: lone surrogates from
            # a broken UTF-8 decode would crash the request encode
            # client-side and can never match a model emission.
            options = list(dict.fromkeys(
                o for o in node.options
                if (not affordance or o != node.value)
                and not any(0xD800 <= ord(c) <= 0xDFFF for c in o)))
            if not options:
                continue
            rule = f"sel-{sel_idx}"
            sel_idx += 1
            state_alts.append(f'"sel " {_lit(node.id)} " " {rule}' + rev)
            rules.append(f"{rule} ::= " + _alts(
                [_lit(json.dumps(o, ensure_ascii=False)) for o in options]))
    if free_sel_ids:
        state_alts.append('"sel " sel-free-id " " string' + rev)
        rules.append("sel-free-id ::= " + _alts(
            [_lit(i) for i in free_sel_ids]))

    if affordance:
        # Only the transition that changes state decodes: chk X on
        # for currently-off boxes, chk X off for currently-on ones.
        for want, cur in (("on", False), ("off", True)):
            ids = [i for i in usable(
                lambda n, c=cur: n.kind == "chk"
                and (n.checked is c or n.checked is None))
                if i not in exclude_node_ids]
            if ids:
                state_alts.append(
                    f'"chk " chk-{want}-id " {want}"' + rev)
                rules.append(f"chk-{want}-id ::= "
                             + _alts([_lit(i) for i in ids]))
    else:
        checks = [i for i in usable(lambda n: n.kind == "chk")
                  if i not in exclude_node_ids]
        if checks:
            state_alts.append('"chk " chk-id " " ("on" | "off")' + rev)
            rules.append("chk-id ::= " + _alts([_lit(i) for i in checks]))

    scroll_ids: list[str] = []
    pos_slider_ids: list[str] = []
    signed_slider_ids: list[str] = []
    for node, eff in snapshot.walk_effective():
        if not eff or node.kind != "scr" or node.readonly \
                or node.id in exclude_node_ids:
            continue
        if node.val_min is not None and node.val_max is not None:
            if node.val_min < 0:
                signed_slider_ids.append(node.id)
            else:
                pos_slider_ids.append(node.id)
        elif not affordance or node.scroll_max > 0:
            scroll_ids.append(node.id)
    if scroll_ids:
        state_alts.append('"scr " scr-id " " scr-amount' + rev)
        rules.append("scr-id ::= " + _alts([_lit(i) for i in scroll_ids]))
        rules.append(f'scr-amount ::= ("+" | "-" | "=") {_DIGITS}')
    if pos_slider_ids:
        state_alts.append('"scr " slider-pos-id " " slider-pos-amount' + rev)
        rules.append("slider-pos-id ::= "
                     + _alts([_lit(i) for i in pos_slider_ids]))
        rules.append(
            f'slider-pos-amount ::= "=" {_DIGITS} ("." [0-9] [0-9]?)?'
        )
    if signed_slider_ids:
        state_alts.append('"scr " slider-sgn-id " " slider-sgn-amount' + rev)
        rules.append("slider-sgn-id ::= "
                     + _alts([_lit(i) for i in signed_slider_ids]))
        rules.append(
            f'slider-sgn-amount ::= "=" "-"? {_DIGITS} ("." [0-9] [0-9]?)?'
        )

    if commit and batch and state_alts:
        commit_alts.append('"act " commit-id' + rev)
        rules.append("commit-id ::= " + _alts([_lit(i) for i in commit]))

    windows = [n for n, eff in snapshot.walk_effective()
               if eff and n.kind == "win"]
    # exclude_win_focus: grab_focus already refused live
    # (Tier1 find-replace); AT-SPI act/set do not need window
    # focus, so the verb leaves the grammar instead of looping.
    unfocused = [n.id for n in windows if not n.focused]
    if unfocused and not exclude_win_focus:
        barrier_alts.append('"win " win-focus-id " focus"' + rev)
        rules.append("win-focus-id ::= "
                     + _alts([_lit(i) for i in unfocused]))
    closable = [n.id for n in windows
                if close_window_ids is None or n.id in close_window_ids]
    if closable:
        barrier_alts.append('"win " win-id " close"' + rev)
        rules.append("win-id ::= " + _alts([_lit(i) for i in closable]))

    key_names = [k for k in GRAMMAR_KEYS
                 if allowed_keys is None or k in allowed_keys]
    enter_alts: list[str] = []
    if enter_requires_state and not exclude_key \
            and "Enter" in key_names:
        # Bare Enter is the escape; set/menu-open + Enter in one
        # reply is the legitimate name-field confirm.  Split it
        # into a state-requiring barrier like commit.
        key_names.remove("Enter")
        enter_alts.append('"key " "Enter"' + rev)
    if not exclude_key and key_names:
        barrier_alts.append('"key " key-name' + rev)
        rules.append("key-name ::= "
                     + _alts([_lit(k) for k in key_names]))
    if not exclude_wait:
        barrier_alts.append(
            '"wait " ("10000" | [0-9] [0-9]? [0-9]? [0-9]?)' + rev)
    if not exclude_done:
        barrier_alts.append('"done " string' + rev)
    if not exclude_fail:
        barrier_alts.append('"fail " string' + rev)

    # JSON-safe string: no raw newline/control, only valid JSON escapes.
    rules.append(_STRING_RULE)
    if batch and state_alts:
        rules.append("state ::= " + _alts(state_alts))
        # Barrier may be empty when every escape is gated at once
        # (done+fail+wait+key excluded, no plain act/win): emitting
        # ``barrier ::=`` with no alternative is a grammar parse
        # error at llama-server (HTTP 400), so omit the rule and
        # its root alternatives entirely in that case.
        alts = []
        if barrier_alts:
            rules.append("barrier ::= " + _alts(barrier_alts))
            # Up to 5 state lines + barrier, or up to 6 state lines
            # (parse_batch enforces the cap and distinct targets).
            for k in range(6):
                alts.append(' "\\n" '.join(["state"] * k + ["barrier"])
                            if k else "barrier")
        if commit_alts:
            # Commit barrier only after >=1 state line in this reply.
            rules.append("commit-barrier ::= " + _alts(commit_alts))
            for k in range(1, 6):
                alts.append(' "\\n" '.join(
                    ["state"] * k + ["commit-barrier"]))
        if enter_alts:
            rules.append("enter-barrier ::= " + _alts(enter_alts))
            for k in range(1, 6):
                alts.append(' "\\n" '.join(
                    ["state"] * k + ["enter-barrier"]))
        for k in range(1, 7):
            alts.append(' "\\n" '.join(["state"] * k))
        root = _alts(alts)
    elif batch and commit_alts:
        # No state action exists on this screen, so a commit that
        # requires one can never decode; other barriers still can.
        root = _alts(barrier_alts)
    else:
        # Single-action mode: commit_requires_state cannot be met
        # within one line, so commit acts stay undecodable here.
        root = _alts(state_alts + barrier_alts)
    if not root:
        # Every verb gated/excluded (or an empty snapshot): an
        # empty root is a llama-server grammar parse error
        # (HTTP 400).  Fall back to the honest exit only.
        root = '"fail " string' + rev
    if think_line:
        rules.append('plan-line ::= "# " [^\\n]+ "\\n"')
        rules.append("action-body ::= " + root)
        return "root ::= plan-line? action-body\n" + "\n".join(rules) + "\n"
    return "root ::= " + root + "\n" + "\n".join(rules) + "\n"


# ------------------------------------------------------------ validation

import re as _re

_GBNF_NAME = _re.compile(r"[A-Za-z0-9-]+")
_GBNF_ESCAPES = set('nrt\\"[]')


def validate_grammar(grammar: str) -> list[str]:
    """Problems llama.cpp's GBNF parser would reject, [] if valid.

    Mirrors llama-grammar.cpp: rule syntax, literal/char-class
    escapes (unknown escape = parse error), duplicate rules,
    undefined references, and empty rules/alternatives (an empty
    ``barrier ::=`` from fully-gated snapshots was a live
    HTTP 400 from llama-server).  Used by preflight/tests so a
    bad grammar is caught before it costs a measurement run;
    the server error body is logged in eval/run_tier1.py.
    """
    pos, n = 0, len(grammar)
    rules: dict[str, list] = {}

    class _Bad(Exception):
        pass

    def err(msg):
        raise _Bad(f"{msg} at {pos}: "
                   f"{grammar[max(0, pos - 30):pos + 30]!r}")

    def skip_space():
        nonlocal pos
        while pos < n and grammar[pos] in " \t":
            pos += 1

    def parse_escape():
        nonlocal pos
        pos += 1
        if pos >= n:
            err("unterminated escape")
        c = grammar[pos]
        if c in _GBNF_ESCAPES:
            pos += 1
        elif c == "x" and _re.match(r"[0-9a-fA-F]{2}",
                                    grammar[pos + 1:pos + 3]):
            pos += 3
        elif c == "u" and _re.match(r"[0-9a-fA-F]{4}",
                                    grammar[pos + 1:pos + 5]):
            pos += 5
        elif c == "U" and _re.match(r"[0-9a-fA-F]{8}",
                                    grammar[pos + 1:pos + 9]):
            pos += 9
        else:
            err(f"unknown escape \\{c}")

    def parse_sequence():
        nonlocal pos
        elems = []
        while True:
            skip_space()
            if pos >= n or grammar[pos] in "|\n)":
                return elems
            c = grammar[pos]
            if c == '"':
                pos += 1
                while pos < n and grammar[pos] != '"':
                    if grammar[pos] == "\n":
                        err("newline in literal")
                    if grammar[pos] == "\\":
                        parse_escape()
                    else:
                        if ord(grammar[pos]) < 0x20 or \
                                0x7F <= ord(grammar[pos]) <= 0x9F:
                            err("raw control char in literal")
                        pos += 1
                if pos >= n:
                    err("unterminated literal")
                pos += 1
                elems.append(("lit",))
            elif c == "[":
                pos += 1
                if pos < n and grammar[pos] == "^":
                    pos += 1
                first = True
                while pos < n and (grammar[pos] != "]" or first):
                    if grammar[pos] == "\n":
                        err("newline in char class")
                    if grammar[pos] == "\\":
                        parse_escape()
                    else:
                        pos += 1
                    first = False
                if pos >= n:
                    err("unterminated char class")
                pos += 1
                elems.append(("class",))
            elif c == "(":
                pos += 1
                inner = parse_alternates()
                skip_space()
                if pos >= n or grammar[pos] != ")":
                    err("expected )")
                pos += 1
                elems.append(("group", inner))
            elif c == "#":
                while pos < n and grammar[pos] != "\n":
                    pos += 1
                return elems
            else:
                m = _GBNF_NAME.match(grammar, pos)
                if not m:
                    err("expected rule name")
                pos = m.end()
                elems.append(("ref", m.group(0)))
            skip_space()
            if pos < n and grammar[pos] in "*+?":
                pos += 1
            elif pos < n and grammar[pos] == "{":
                m = _re.match(r"\{\d+(,\d*)?\}", grammar[pos:])
                if not m:
                    err("bad quantifier")
                pos += m.end()

    def parse_alternates():
        nonlocal pos
        alts = [parse_sequence()]
        while True:
            skip_space()
            if pos < n and grammar[pos] == "|":
                pos += 1
                alts.append(parse_sequence())
            else:
                return alts

    try:
        while True:
            while pos < n and grammar[pos] in " \t\n":
                pos += 1
            if pos >= n:
                break
            if grammar[pos] == "#":
                while pos < n and grammar[pos] != "\n":
                    pos += 1
                continue
            m = _GBNF_NAME.match(grammar, pos)
            if not m:
                err("expected rule name")
            name, pos = m.group(0), m.end()
            skip_space()
            if grammar[pos:pos + 3] != "::=":
                err(f"expected ::= after {name}")
            pos += 3
            alts = parse_alternates()
            if name in rules:
                return [f"duplicate rule {name}"]
            rules[name] = alts
            skip_space()
            if pos < n and grammar[pos] != "\n":
                err("trailing junk after rule")
    except _Bad as exc:
        return [f"parse: {exc}"]

    problems = []
    if "root" not in rules:
        problems.append("no root rule")

    def refs(alts):
        for seq in alts:
            for elem in seq:
                if elem[0] == "ref":
                    yield elem[1]
                elif elem[0] == "group":
                    yield from refs(elem[1])

    for name, alts in rules.items():
        for i, seq in enumerate(alts):
            if not seq:
                problems.append(
                    f"empty alternative {i} in rule {name}")
        for ref in refs(alts):
            if ref not in rules:
                problems.append(
                    f"undefined rule {ref} referenced by {name}")
    return problems
