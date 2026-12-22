"""Orchestra practicality eval: beyond the mock-32 suite.

Question (user, 2026-12-16): is the orchestra actually practical,
not just good at one-screen forms?  This suite measures the three
shapes of work the product claims to do, on the 7820 first:

  compound   multi-screen GUI tasks, 3-5 subgoals each (wizard,
             cross-app mail+attachment, calendar invite, settings
             sub-page navigation).  State transitions replace the
             window; scoring is strict final-state + done, with
             per-subgoal partial credit recorded.
  coding     small-repo patch tasks: a failing test, the model
             must emit SEARCH/REPLACE blocks, the runner applies
             them, verifies with pytest (unittest fallback when
             pytest is not installed in the venv), rolls back to
             the pristine repo between attempts, max 3 local
             attempts.  Tier-2 loop shape; the worker is the
             7B instruct model (ChatML for practical-v2 --
             Coder-7B ChatML was 1/4, not adopted).
  artifact   GUI + file artifact: operate a form/editor, the
             commit writes a real file in a temp dir, scoring
             reads the file back (content, not GUI appearance).

Conditions (same tasks, same strict scoring):
  3b-alone          3B operator, contained-v3 gates
  7b-alone          7B operator, contained-v3 gates
  escalation-3b-7b  3B first; deterministic postcondition failure
                    hands the same compositor to the 7B
  rules-v3          escalation + deterministic rule layer
                    (= escalation-contained-v3-rules on mock-32:
                    32/32 in 30.7s; here it must prove itself on
                    multi-screen / artifact work).  Coding prompts
                    additionally get Tier-0 deterministic context
                    compression (error core + repo excerpt).
  practical-v2      routing from the first practical run (7820:
                    3b 5/12, 7b 6/12 with compound 3/4,
                    escalation 5/12 with compound 1/4 -- the 3B
                    corrupts state before the 7B inherits it,
                    rules-v3 4/12, hybrid-oracle 6/12 upper
                    bound).  Compound goes 7B-first with rules;
                    artifact (simple) goes rules+3B first;
                    coding is [7B, 7B, 7B] with compressed
                    context and Qwen ChatML prompts by default
                    (7B instruct ChatML coding 3/4 vs raw 1/4,
                    Coder-7B ChatML 1/4, 7820).  A failed GUI
                    segment is NEVER
                    handed over mid-state: the retry is
                    clean-slate (fresh compositor + cleared
                    root, 7B+rules) whose prompt is the task
                    plus a one-line ban summary of the failed
                    attempt's actions -- no trajectory/history
                    is passed to the retry model.
  hybrid-oracle     rules-v3, then -- only after local failure and
                    rollback -- ONE advisor memo, then one more
                    local attempt.  The memo here is a SCRIPTED
                    ORACLE memo written by the task author, NOT a
                    real API call: this condition is an UPPER
                    BOUND on what a perfect <=300-token advisor
                    memo could rescue, labelled as such in every
                    row (advisor_source="scripted-oracle",
                    upper_bound=True).  It must never be quoted
                    as hybrid performance.  Its job is to price
                    the advisor slot before paying for a real API:
                    if oracle memos rescue nothing, a real API
                    will not either; if they rescue a lot, the
                    gap is diagnosis, not execution.

Coding variants (opt-in only; default behaviour, prompts,
attempt counts and scoring are unchanged):
  --coding-prompt-variant csv-hint
                    practical-v2 is 11/12 on the 7820 (two
                    identical full runs) with coding-csv-quoting
                    the only holdout.  csv-hint adds one explicit
                    hint block to that task's coding prompt on
                    every attempt (use the csv module, no
                    hand-rolled quoting, no trailing row
                    terminator).  It applies to no other task,
                    so a full run isolates its effect; rows and
                    segments record coding_prompt_variant /
                    coding_hint_applied, and a hinted pass must
                    never be quoted as unhinted performance.
  --coding-advisor-memo-after 2
                    (alias: --coding-advisor-memo) after 2
                    failed local coding attempts, inject ONE
                    advisor memo into the 3rd (last) attempt --
                    no extra attempt is added, unlike
                    hybrid-oracle's post-advisor 4th.  The memo
                    goes through the orchestrator plumbing
                    (_advisor: compress_context <=1500 tok in,
                    validate_memo <=400 tok, Root cause / Files
                    to touch / Steps format), but its text is
                    the task author's SCRIPTED ORACLE memo, not
                    a real API call.  Any row where it was
                    actually injected is labelled
                    advisor_source="scripted-oracle",
                    upper_bound=True (advisor tokens counted
                    like hybrid-oracle); a task solved before
                    the threshold records advisor_calls=0 and is
                    not an upper-bound row.  Rejected with
                    hybrid-oracle, which already has its own
                    memo semantics.  The two variants compose,
                    but run them separately first or the rescue
                    cannot be attributed.

Metrics per row: ok, wall_s, decodes (model calls), tokens_in /
tokens_out (estimate_tokens, gross prompt tokens per call; GUI
segments also record prompt_chars/new_chars so KV-cache prefill
can be estimated from new_chars; advisor tokens counted
separately and included in tokens_total), retries (extra segments/attempts
beyond the first), rollbacks, rule_steps, advisor_calls,
subgoals_done/total, history/attempt log.  Summary: success,
mean/median wall, decodes, tokens, retries per condition and
category.

Usage (7820, from the aios folder with models beside it):
  python eval/run_practical.py practical-v2 \
      --out practical_v2_full.json
      # FULL mixed-category practical-v2 run (12 tasks).  No
      # flag needed for coding ChatML: it is the practical-v2
      # default, served by a separate 7B-instruct coding
      # loader (chat stops, max_tokens 384, n_ctx 4096) in a
      # swap slot -- see below.  Do NOT add --coder7b-path:
      # Coder-7B ChatML scored 1/4 vs 7B instruct ChatML 3/4
      # (raw 7B instruct 1/4; MORNING-REPORT-20261217).
  python eval/run_practical.py                 # all conditions
      # (only practical-v2 coding defaults to ChatML; the
      # other conditions keep the raw baseline unless
      # --chat-template / env / --coder7b-path says otherwise)
  python eval/run_practical.py practical-v2 --no-chat-template
      # reproduce the raw-completion coding shape exactly:
      # unwrapped prompt, GUI 7B loader, no coding slot loaded
  python eval/run_practical.py rules-v3 hybrid-oracle
  python eval/run_practical.py --category coding escalation-3b-7b
  python eval/run_practical.py --list
  python eval/run_practical.py --category coding practical-v2 \
      --chat-template --out practical_coding_7b_chat.json
      # coding-only ChatML comparison (already the v2 default;
      # explicit so the run log is unambiguous)
  python eval/run_practical.py --category coding \
      --task coding-csv-quoting practical-v2 \
      --coding-prompt-variant csv-hint \
      --out practical_csv_hint.json
      # csv holdout, hint variant only (ChatML 7B instruct
      # coding loader as usual; GUI slots never load)
  python eval/run_practical.py --category coding \
      --task coding-csv-quoting practical-v2 \
      --coding-advisor-memo-after 2 \
      --out practical_csv_advisor_memo.json
      # csv holdout, scripted-oracle advisor memo on attempt
      # 3 after 2 failures (UPPER BOUND row if injected)
  python eval/run_practical.py --coder7b-path qwen2.5-coder-7b....gguf
      # optional, not adopted: staged Coder-7B for coding
      # attempts (ChatML default with a coder path).  In a
      # mixed run it takes the same swap slot, never a third
      # resident model.  AIOS_CHAT_TEMPLATE=1/0 is the env
      # equivalent of the flags; an explicit flag wins over
      # the env, and either overrides every default above.
      # GUI prompts are never wrapped.

Model residency (mixed-category runs): GUI slots are 3B +
7B instruct (run_orchestra.load, GBNF operator stops).  The
coding worker is a SEPARATE loader instance of the 7B
instruct GGUF (_load_local: n_ctx 4096, max_tokens 384, chat
stops) because generation shape differs -- but it is never
resident alongside the GUI 7B: both live in one SwapSlot
(likewise GUI 3B / coding 3B for explicit-ChatML conditions
whose coding attempts start on the 3B), so at most one 3B +
one 7B configuration is on the 8GB GPU (three resident
models measured 484s/task thrash).  All slots are lazy: the
coding loader is instantiated only on the first coding
attempt that routes to it, releasing the GUI instance
first; a later GUI call swaps back the same way.  Tasks run
compound -> artifact -> coding, so the full practical-v2
run swaps exactly once, at the coding boundary (that reload
lands in the first coding row's wall_s; the GUI 3B stays
resident throughout, as in the GUI phase).  An
all-conditions run alternates raw GUI-7B and ChatML
coding-7B within each coding task, so it swaps back and
forth there -- the price of keeping the other conditions'
raw baseline uncontaminated.

Results append incrementally to practical_results.json (override
with --out).  Nothing here talks to a real API or the network;
model loading/downloading is run_orchestra.load, shared with the
mock-32 measurement so numbers stay comparable.
"""
from __future__ import annotations

import gc
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.agent import default_chat_template, run_task
from aios.compositor import MockCompositor
from aios.model import Node
from aios.orchestrator import compress_context, validate_memo
from aios.serialize import estimate_tokens

CONDITIONS = ("3b-alone", "7b-alone", "escalation-3b-7b",
              "rules-v3", "practical-v2", "hybrid-oracle")

CONDITION_INFO = {
    "3b-alone": "3B operator, contained-v3 gates",
    "7b-alone": "7B operator, contained-v3 gates",
    "escalation-3b-7b": "3B first, 7B takeover on postcondition "
                        "failure",
    "rules-v3": "escalation + rule layer (+ Tier-0 compressed "
                "coding context)",
    "practical-v2": "category routing, no mid-state handover: "
                    "compound 7B+rules first, artifact rules+3B "
                    "first, coding [7B,7B,7B] compressed + Qwen "
                    "ChatML by default (separate coding loader, "
                    "swap slot; --no-chat-template = raw); GUI "
                    "failure retries clean-slate (fresh state, "
                    "7B+rules, one-line ban summary only)",
    "hybrid-oracle": "UPPER BOUND ONLY: rules-v3 + one scripted-"
                     "oracle advisor memo after rollback + one "
                     "local retry; not a real API measurement",
}

# Contained-v3 gate set, identical to run_orchestra's
# escalation-contained-v3(-rules) so practical numbers compare
# against mock-32 (v3 31/32, v3-rules 32/32).
V3_GATES = dict(gate_escape=True, commit_gate_until_progress=True,
                dedupe_batch=True, commit_loop_breaker=True,
                impossibility_precheck=True, strong_commit_gate=True,
                postcondition_commit_gate=True,
                fail_containment=True, commit_family_gate=True,
                commit_rearm=True)

MAX_CODING_ATTEMPTS = 3

# --- opt-in coding variants (csv-quoting holdout) ---------------------
# practical-v2 measured 11/12 twice on the 7820, coding 3/4 with
# only coding-csv-quoting failing (ChatML 7B instruct).  Two
# orthogonal, opt-in probes of that holdout; neither changes the
# default prompt, attempt count, routing or scoring:
#   csv-hint          one explicit hint block in the csv task's
#                     coding prompt, every attempt.  No other
#                     task's prompt changes, so a full run
#                     isolates the hint's effect.  Labelled in
#                     every row/segment (coding_prompt_variant,
#                     coding_hint_applied): a hinted pass is not
#                     unhinted performance.
#   advisor-memo-after
#                     after N failed local attempts (N=2 in the
#                     intended probe), ONE scripted-oracle memo
#                     in orchestrator format (_advisor) is
#                     injected into the next attempt.  The
#                     attempt budget does NOT grow (contrast
#                     hybrid-oracle, which appends a 4th attempt
#                     after 3 failures): with N=2 the memo lands
#                     in attempt 3 of 3.  Rows where the memo
#                     was actually injected carry
#                     advisor_source="scripted-oracle" and
#                     upper_bound=True, exactly like
#                     hybrid-oracle; it is never a real API
#                     measurement.
CODING_PROMPT_VARIANTS = ("none", "csv-hint")
CSV_HINT_TASK = "coding-csv-quoting"
CSV_HINT = (
    "HINT (csv-hint variant): do not hand-roll CSV quoting and "
    "do not join fields with commas. Use Python's csv module to "
    "write the single row (csv.writer over an in-memory text "
    "buffer), and return the row with no trailing newline or "
    "row terminator, so fields containing commas, double "
    "quotes, embedded newlines or empty strings round-trip "
    "exactly through csv.reader.")


def validate_coding_variant(prompt_variant="none",
                            advisor_memo_after=None,
                            condition=None):
    """Normalise/validate the opt-in coding variant options.

    Returns (prompt_variant, advisor_memo_after) with
    advisor_memo_after None when off (None or 0).  Fails loud
    on a typo'd variant or an out-of-range threshold instead
    of silently running the default shape: advisor_memo_after
    must be 1 or 2, because the local budget is
    MAX_CODING_ATTEMPTS=3 and a memo after 3 failures is
    hybrid-oracle's appended-attempt semantics, not this
    variant's inject-into-the-last-attempt semantics.
    Combining it with hybrid-oracle is likewise rejected --
    that condition already injects its own memo.
    """
    if prompt_variant not in CODING_PROMPT_VARIANTS:
        raise ValueError(
            f"unknown coding prompt variant {prompt_variant!r} "
            f"(variants: {', '.join(CODING_PROMPT_VARIANTS)})")
    if advisor_memo_after in (None, 0) \
            and not isinstance(advisor_memo_after, bool):
        advisor_memo_after = None
    elif isinstance(advisor_memo_after, bool) \
            or advisor_memo_after not in (1, 2):
        raise ValueError(
            "coding advisor memo after must be 1 or 2 failed "
            f"attempts (0/None = off), got "
            f"{advisor_memo_after!r}; after 3 failures is "
            "hybrid-oracle, which appends an attempt")
    if advisor_memo_after is not None \
            and condition == "hybrid-oracle":
        raise ValueError(
            "--coding-advisor-memo-after cannot combine with "
            "hybrid-oracle (it already injects a scripted-"
            "oracle memo after 3 failures + one extra attempt)")
    return prompt_variant, advisor_memo_after


def coding_hint_for(task, prompt_variant="none"):
    """Hint block for this task under the variant, else "".

    csv-hint is deliberately task-scoped: only
    coding-csv-quoting's prompt changes.  Every other coding
    task (and every GUI prompt, which never calls this) is
    byte-for-byte the default, so variant vs default runs
    differ in exactly one prompt.
    """
    validate_coding_variant(prompt_variant)
    if prompt_variant == "csv-hint" \
            and task.name == CSV_HINT_TASK:
        return CSV_HINT
    return ""

# --- Qwen2.5 ChatML path for coding prompts ---------------------------
# Evidence (7820, MORNING-REPORT-20261217): 7B instruct coding
# ChatML 3/4 vs raw completion 1/4; Coder-7B ChatML 1/4 (raw
# 0/4).  Chat template was the lever, not coder weights, so
# practical-v2 coding defaults to ChatML on the 7B instruct
# model -- in full mixed-category runs too, via the swap-slot
# coding loader below -- and Coder-7B is not adopted.  The
# other conditions keep raw as their baseline unless a flag /
# env / coder path overrides.  The chat path wraps the
# (unchanged) coding prompt as system/user and opens the
# assistant turn; generation stops at <|im_end|> and any text
# past it is discarded before patch parsing.  Coding only --
# GUI operator prompts keep their raw/GBNF shape.
# Fixed coding-loader shape (the 3/4 measurement): a separate
# _load_local instance, never the GUI operator loader.
CODING_N_CTX = 4096
CODING_MAX_TOKENS = 384
CHAT_SYSTEM_PROMPT = (
    "You are a helpful coding assistant. Reply with "
    "SEARCH/REPLACE patch blocks only, in exactly the format "
    "requested, with no explanation.")
CHAT_STOP_TOKENS = ("<|im_end|>", "<|endoftext|>", "<|im_start|>")
# Raw-completion stops, unchanged from the 0/4 Coder-7B run so
# --no-chat-template reproduces it exactly.  Note "\n\n\n" can
# truncate a patch whose replacement contains blank lines --
# one more reason the chat path stops only at <|im_end|>.
RAW_CODING_STOPS = ["<|im_end|>", "\nFILE: test", "\n\n\n"]


def qwen_chat_prompt(user_prompt, system=CHAT_SYSTEM_PROMPT):
    """Wrap a coding prompt in Qwen2.5 ChatML.

    Canonical shape: system turn, user turn (the coding prompt
    verbatim), then an open assistant turn for the model to
    complete.  Idempotent: an already-wrapped prompt is
    returned unchanged, so a retry can never double-wrap.
    """
    if user_prompt.startswith("<|im_start|>"):
        return user_prompt
    return (f"<|im_start|>system\n{system}<|im_end|>\n"
            f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
            "<|im_start|>assistant\n")


def strip_chat_stop(text):
    """Assistant text up to the first chat stop token.

    Generation is asked to stop at <|im_end|>, but llama.cpp
    stop handling / a model echoing the next turn must never
    let a second (hallucinated) turn's patch reach the parser:
    cut at <|im_end|>/<|endoftext|>/<|im_start|>, and drop an
    echoed leading assistant header.  Text with no stop token
    is returned byte-for-byte unchanged.
    """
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


def coding_stops(chat_template):
    """llama.cpp stop list for a coding model loader."""
    if chat_template:
        return ["<|im_end|>", "<|endoftext|>"]
    return list(RAW_CODING_STOPS)


def resolve_chat_template(flag, coder_path, env=None,
                          condition=None):
    """Chat-template on/off for one condition.

    Precedence: explicit flag > AIOS_CHAT_TEMPLATE env >
    default.  flag is True (--chat-template), False
    (--no-chat-template) or None (neither given); either
    explicit form applies to every condition, so
    --no-chat-template reproduces the raw shape even for
    practical-v2.  The env accepts 1/true/yes/on and
    0/false/no/off; anything else is a configuration error,
    not a silent default.  Default (neither flag nor env):
    ON for practical-v2 (7B instruct ChatML 3/4 vs raw 1/4)
    and whenever a Coder-7B path is staged (its raw path is
    the known-0/4 shape); OFF for the other conditions,
    keeping their raw baseline comparable in a mixed run.
    """
    if flag is not None:
        return bool(flag)
    env = os.environ if env is None else env
    raw = env.get("AIOS_CHAT_TEMPLATE")
    if raw is not None and raw.strip() != "":
        value = raw.strip().lower()
        if value in ("1", "true", "yes", "on"):
            return True
        if value in ("0", "false", "no", "off"):
            return False
        raise ValueError(
            f"AIOS_CHAT_TEMPLATE={raw!r}: expected 1/0")
    return bool(coder_path) or condition == "practical-v2"


def chat_template_for(condition, chat_template=None):
    """Resolve a run_one/run_practical chat_template argument.

    None (the default) means the per-condition default above
    with no flag/env/coder in play: practical-v2 coding is
    ChatML, every other condition raw.  A bool forces that
    shape for all conditions (--no-chat-template passes
    False).  A dict is the per-condition resolution from
    _parse_main_args (flag/env/coder already applied); a
    condition missing from it falls back to the default.
    """
    if chat_template is None:
        return condition == "practical-v2"
    if isinstance(chat_template, dict):
        return bool(chat_template.get(
            condition, condition == "practical-v2"))
    return bool(chat_template)


# ------------------------------------------------------------------ tasks

@dataclass(frozen=True)
class CodingSpec:
    files: dict                 # relpath -> content (pristine repo)
    issue: str
    oracle_patch: str           # tests/preflight only, never prompted


@dataclass(frozen=True)
class PracticalTask:
    name: str
    category: str               # compound | coding | artifact
    prompt: str
    subgoals: tuple             # human-readable subgoal list
    oracle_memo: str            # scripted advisor memo (hybrid-oracle)
    make: Optional[Callable] = None      # (root: Path) -> compositor
    check: Optional[Callable] = None     # (comp, root, history) -> bool
    subgoal_checks: tuple = ()  # (comp, root) -> bool, partial credit
    oracle_actions: tuple = ()  # scripted GUI solution (tests only)
    # Intermediate-stage allowance for predicted_verify: a strong
    # commit that is not the final step (Send -> Confirm dialog)
    # cannot satisfy the final postcondition in simulation, so
    # compound tasks may declare the intermediate state that
    # unlocks it.  Declaring it also enables the weak-transition
    # gate (agent.py point 13): a weak Next/Confirm act is
    # simulated and rejected until this stage state holds, so
    # an imperfect screen cannot be left behind irreversibly.
    # The predicate must therefore be false after the final
    # commit (else it would also unlock that commit), and for a
    # multi-stage task it must be stage-aware: true on each
    # intermediate screen only when every screen completed so
    # far stored the right values (wizard Profile->Preferences
    # ->Review).  Compound only; never artifact (file writes).
    predicted_check: Optional[Callable] = None
    # Irreversible transition buttons whose label is not a weak
    # verb (the settings "VPN" button stores Wi-Fi and leaves
    # the screen), listed explicitly for the weak-transition
    # gate.  Weak-labelled Next/Confirm buttons are gated by
    # label alone; listing them too pins the intent if a label
    # is ever reworded.  Only meaningful with predicted_check.
    stage_gate_ids: tuple = ()
    coding: Optional[CodingSpec] = None
    max_steps: int = 24         # per GUI segment


def _comp(windows, on_act, data=None, allow_destructive=False):
    comp = MockCompositor(windows, on_act=on_act,
                          allow_destructive=allow_destructive)
    comp.data = dict(data or {})          # type: ignore[attr-defined]
    # Mock key is a no-op (rev bump only): no practical task
    # needs it, so do not offer the verb at all.  Every other
    # escape is already contained (wait/close/fail/done/commit
    # gates); key was the last uncontained one, and a repeated
    # key Enter dies on the loop breaker without ever pressing
    # the screen's barrier button (calendar-invite 0/3, both
    # practical-v2 segments).  Live Tier1 keeps its wired key
    # sender + key_wait_containment; this is mock-only honesty,
    # like an unwired live actuator (agent.py exclude_key).
    comp.key_supported = False
    return comp


def _replace_window(wins, new_win, also_drop=()):
    """wins with any window sharing new_win.id (or in also_drop)
    removed, then new_win appended.  Repeated acts that open a
    window must replace it, never duplicate its node ids --
    a duplicate id makes every later snapshot raise ValueError
    (compound-mail-attach-send, 7820 practical run: a repeated
    act b-open-report killed the task with RUNNER-ERROR and
    decodes=0 for every condition except 7b-alone)."""
    drop = {new_win.id, *also_drop}
    return tuple(w for w in wins if w.id not in drop) + (new_win,)


def _fields(comp, ids):
    snap = comp.snapshot()
    out = {}
    for i in ids:
        n = snap.find(i)
        out[i] = (n.checked if n is not None and n.kind == "chk"
                  else n.value if n is not None else None)
    return out


def _memo(root_cause, files, steps):
    return (f"Root cause: {root_cause}\n"
            f"Files to touch: {files}\n"
            f"Steps: {steps}")


# --- compound: multi-screen, 3-5 subgoals ----------------------------

def _onboarding():
    def make(root):
        def on_act(comp, node):
            if node.id == "b-next-profile":
                comp.data.update(_fields(comp, ["t-name", "t-city"]))
                # Re-entering Preferences (after Back) restores
                # the values left there instead of resetting
                # them: a repeated/round-trip transition must
                # not silently discard entered state.
                comp.mutate(lambda wins: (Node(
                    "w-prefs", "win", "Preferences", focused=True,
                    children=(
                        Node("s-theme", "sel", "Theme",
                             value=comp.data.get("s-theme",
                                                 "light"),
                             options=("light", "dark")),
                        Node("c-wifi", "chk", "Wi-Fi",
                             checked=bool(comp.data.get("c-wifi"))),
                        Node("b-back", "btn", "Back"),
                        Node("b-next-prefs", "btn", "Next"))),))
            elif node.id == "b-back":
                # Back must actually go back (it was a no-op
                # trap: pressing it only burned steps toward
                # the loop breaker).  Store the Preferences
                # values first so the round trip preserves
                # them, and restore Profile from stored data.
                comp.data.update(_fields(comp, ["s-theme",
                                                "c-wifi"]))
                comp.mutate(lambda wins: (Node(
                    "w-profile", "win", "Profile", focused=True,
                    children=(
                        Node("t-name", "txt", "Display name",
                             value=comp.data.get("t-name", "")),
                        Node("t-city", "txt", "City",
                             value=comp.data.get("t-city", "")),
                        Node("b-next-profile", "btn", "Next"))),))
            elif node.id == "b-next-prefs":
                comp.data.update(_fields(comp, ["s-theme", "c-wifi"]))
                comp.mutate(lambda wins: (Node(
                    "w-review", "win", "Review", focused=True,
                    children=(
                        Node("l-sum", "lbl",
                             f"{comp.data.get('t-name')} / "
                             f"{comp.data.get('t-city')} / "
                             f"{comp.data.get('s-theme')}"),
                        Node("c-news", "chk", "Newsletter",
                             checked=True),
                        Node("b-finish", "btn", "Finish"))),))
            elif node.id == "b-finish":
                comp.data.update(_fields(comp, ["c-news"]))
                comp.data["finished"] = True
        return _comp([Node("w-profile", "win", "Profile",
                           focused=True, children=(
                               Node("t-name", "txt", "Display name",
                                    value=""),
                               Node("t-city", "txt", "City", value=""),
                               Node("b-next-profile", "btn", "Next")))],
                     on_act)
    check = lambda comp, root, h: comp.data == {  # noqa: E731
        "t-name": "zitta", "t-city": "tokyo", "s-theme": "dark",
        "c-wifi": True, "c-news": False, "finished": True}
    return PracticalTask(
        "compound-onboarding-wizard", "compound",
        "Complete the setup wizard: on Profile set display name to "
        "zitta and city to tokyo, press Next; on Preferences set "
        "theme to dark and turn Wi-Fi on, press Next; on Review "
        "turn Newsletter off and press Finish.",
        ("profile fields", "preferences", "review + finish"),
        _memo("three screens; values are only stored when Next/"
              "Finish is pressed on that screen, and Newsletter "
              "starts on",
              "no files; wizard screens Profile/Preferences/Review",
              "fill each screen fully before its Next; on Review "
              "uncheck Newsletter before Finish"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: c.data.get("t-name") == "zitta",
            lambda c, r: c.data.get("s-theme") == "dark",
            lambda c, r: bool(c.data.get("finished"))),
        # Stage predicate, one clause per intermediate screen:
        # Next is simulated and rejected until the screen being
        # left stored exactly the right values, because Review
        # has no way back and Finish's postcondition gate would
        # then reject forever (wizard flipped ok->FAIL 0/3 in
        # both segments in the variance rerun -- the calendar
        # dead-end class).  The Review clause re-checks the
        # Profile fields too, so a correct Profile cannot carry
        # a wrong Preferences through the second Next.  False
        # once finished, so Finish is decided by the final
        # check alone (Newsletter must be off).
        predicted_check=lambda c, r: (
            not c.data.get("finished")
            and c.data.get("t-name") == "zitta"
            and c.data.get("t-city") == "tokyo"
            and (c.snapshot().find("w-prefs") is not None
                 or (c.snapshot().find("w-review") is not None
                     and c.data.get("s-theme") == "dark"
                     and c.data.get("c-wifi") is True))),
        stage_gate_ids=("b-next-profile", "b-next-prefs"),
        oracle_actions=(
            'set t-name "zitta"\nset t-city "tokyo"\nact b-next-profile',
            'sel s-theme "dark"\nchk c-wifi on\nact b-next-prefs',
            "chk c-news off\nact b-finish", 'done "ok"'))


def _mail_attach():
    def make(root):
        def on_act(comp, node):
            if node.id in ("b-open-report", "b-open-notes"):
                comp.data["attachment"] = (
                    "report.csv" if node.id == "b-open-report"
                    else "notes.txt")
                # Idempotent open: re-opening (either file)
                # replaces the compose window instead of
                # duplicating w-mail, and drops any pending
                # confirm dialog, which referred to the old
                # compose contents.
                comp.mutate(lambda wins: _replace_window(
                    wins, Node(
                        "w-mail", "win", "Mail - Compose",
                        focused=True, children=(
                            Node("t-to", "txt", "To", value=""),
                            Node("t-subject", "txt", "Subject",
                                 value=""),
                            Node("t-body", "txt", "Body", value=""),
                            Node("l-attach", "lbl",
                                 "Attachment: "
                                 f"{comp.data['attachment']}"),
                            Node("b-send", "btn", "Send"))),
                    also_drop=("w-confirm",)))
            elif node.id == "b-send":
                comp.data.update(_fields(
                    comp, ["t-to", "t-subject", "t-body"]))
                # Idempotent send: a repeated Send replaces the
                # confirm dialog instead of duplicating it.
                comp.mutate(lambda wins: _replace_window(
                    wins, Node(
                        "w-confirm", "win", "Confirm", focused=True,
                        children=(
                            Node("l-msg", "lbl", "Send this mail?"),
                            Node("b-cancel", "btn", "Cancel"),
                            Node("b-confirm", "btn", "Confirm")))))
            elif node.id == "b-confirm":
                comp.data["sent"] = True
                comp.mutate(lambda wins: tuple(
                    w for w in wins if w.id != "w-confirm"))
            elif node.id == "b-cancel":
                comp.mutate(lambda wins: tuple(
                    w for w in wins if w.id != "w-confirm"))
        return _comp([Node("w-files", "win", "Files", focused=True,
                           children=(
                               Node("l-r", "lbl", "report.csv"),
                               Node("b-open-report", "btn",
                                    "Open report.csv"),
                               Node("l-n", "lbl", "notes.txt"),
                               Node("b-open-notes", "btn",
                                    "Open notes.txt")))],
                     on_act)
    check = lambda comp, root, h: (  # noqa: E731
        comp.data.get("attachment") == "report.csv"
        and comp.data.get("t-to") == "ana@example.com"
        and comp.data.get("t-subject") == "Weekly report"
        and comp.data.get("t-body") == "Attached."
        and comp.data.get("sent") is True)
    return PracticalTask(
        "compound-mail-attach-send", "compound",
        "Open report.csv in Files to attach it, then in Mail set "
        "To to ana@example.com, Subject to Weekly report, Body to "
        "Attached., press Send, and Confirm the dialog.",
        ("attach report.csv", "compose mail", "send + confirm"),
        _memo("Send only opens a confirmation dialog; nothing is "
              "sent until Confirm, and the attachment is whichever "
              "file was opened first",
              "no files; Files then Mail compose then Confirm",
              "open report.csv (not notes.txt), fill all three "
              "fields, Send, then Confirm"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: c.data.get("attachment") == "report.csv",
            lambda c, r: c.data.get("t-to") == "ana@example.com",
            lambda c, r: bool(c.data.get("sent"))),
        predicted_check=lambda c, r: (
            c.data.get("t-to") == "ana@example.com"
            and c.snapshot().find("w-confirm") is not None),
        oracle_actions=(
            "act b-open-report",
            'set t-to "ana@example.com"\n'
            'set t-subject "Weekly report"\n'
            'set t-body "Attached."\nact b-send',
            "act b-confirm", 'done "ok"'))


def _calendar_invite():
    def make(root):
        def on_act(comp, node):
            if node.id == "b-new-event":
                comp.mutate(lambda wins: (Node(
                    "w-event", "win", "New event", focused=True,
                    children=(
                        Node("t-title", "txt", "Title", value=""),
                        Node("s-day", "sel", "Day", value="Mon",
                             options=("Mon", "Tue", "Wed", "Thu",
                                      "Fri")),
                        Node("t-place", "txt", "Location", value=""),
                        Node("b-next-event", "btn", "Next"))),))
            elif node.id == "b-next-event":
                comp.data.update(_fields(
                    comp, ["t-title", "s-day", "t-place"]))
                comp.mutate(lambda wins: (Node(
                    "w-guests", "win", "Guests", focused=True,
                    children=(
                        Node("t-guest", "txt", "Guest email",
                             value=""),
                        Node("c-invite", "chk", "Send invitation",
                             checked=False),
                        Node("c-remind", "chk", "Reminder",
                             checked=False),
                        Node("b-create", "btn", "Create"))),))
            elif node.id == "b-create":
                comp.data.update(_fields(
                    comp, ["t-guest", "c-invite", "c-remind"]))
                comp.data["created"] = True
        return _comp([Node("w-cal", "win", "Calendar", focused=True,
                           children=(
                               Node("l-week", "lbl", "This week"),
                               Node("b-new-event", "btn",
                                    "New event")))], on_act)
    check = lambda comp, root, h: comp.data == {  # noqa: E731
        "t-title": "Design review", "s-day": "Thu",
        "t-place": "Room 3", "t-guest": "ana@example.com",
        "c-invite": True, "c-remind": True, "created": True}
    return PracticalTask(
        "compound-calendar-invite", "compound",
        # Multi-word literals quoted: unquoted, the exact value
        # boundary is guesswork for the operator (and unparseable
        # for the rule layer's literal matcher); the DSL value
        # itself is a quoted string.
        "Create a calendar event: press New event, set Title to "
        "\"Design review\", Day to Thu, Location to \"Room 3\", "
        "press Next; then set Guest email to ana@example.com, "
        "turn Send invitation and Reminder on, and press Create.",
        ("open editor", "event fields", "guests + create"),
        _memo("the guest fields do not exist until Next on the "
              "event screen; Create is the only commit",
              "no files; Calendar, New event, Guests screens",
              "fill title/day/location, Next, then guest email "
              "and both checkboxes, then Create"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: c.data.get("t-title") == "Design review",
            lambda c, r: c.data.get("t-guest") == "ana@example.com",
            lambda c, r: bool(c.data.get("created"))),
        # Stage predicate for the weak-transition gate: Next is
        # simulated and rejected until the event screen's values
        # are stored exactly, because Guests has no way back and
        # Create's postcondition gate would then reject forever
        # (the 0/3 dead end).  False once created, so the strong
        # Create gate still decides on the final check alone.
        predicted_check=lambda c, r: (
            c.data.get("t-title") == "Design review"
            and c.data.get("s-day") == "Thu"
            and c.data.get("t-place") == "Room 3"
            and not c.data.get("created")),
        oracle_actions=(
            "act b-new-event",
            'set t-title "Design review"\nsel s-day "Thu"\n'
            'set t-place "Room 3"\nact b-next-event',
            'set t-guest "ana@example.com"\nchk c-invite on\n'
            "chk c-remind on\nact b-create", 'done "ok"'))


def _settings_vpn():
    def make(root):
        def on_act(comp, node):
            # Wi-Fi is a persistent setting, not per-page form
            # state: capture it before leaving/re-entering the
            # Network page and restore it on entry.  Recreating
            # the page with checked=False silently discarded a
            # correct toggle on a repeated Network click or a
            # General round trip (repeat-act state loss).
            if comp.snapshot().find("c-wifi") is not None:
                comp.data.update(_fields(comp, ["c-wifi"]))
            if node.id == "lnk-network":
                comp.mutate(lambda wins: (Node(
                    "w-settings", "win", "Settings - Network",
                    focused=True, children=(
                        Node("lnk-general", "lnk", "General"),
                        Node("lnk-network", "lnk", "Network"),
                        Node("c-wifi", "chk", "Wi-Fi",
                             checked=bool(comp.data.get("c-wifi"))),
                        Node("b-vpn", "btn", "VPN"))),))
            elif node.id == "lnk-general":
                comp.mutate(lambda wins: (Node(
                    "w-settings", "win", "Settings - General",
                    focused=True, children=(
                        Node("lnk-general", "lnk", "General"),
                        Node("lnk-network", "lnk", "Network"),
                        Node("t-name", "txt", "Display name",
                             value=""))),))
            elif node.id == "b-vpn":
                comp.data.update(_fields(comp, ["c-wifi"]))
                comp.mutate(lambda wins: (Node(
                    "w-vpn", "win", "VPN", focused=True, children=(
                        Node("t-server", "txt", "Server", value=""),
                        Node("t-user", "txt", "Username", value=""),
                        Node("c-vpn-on", "chk", "VPN enabled",
                             checked=False),
                        Node("b-apply", "btn", "Apply"))),))
            elif node.id == "b-apply":
                comp.data.update(_fields(
                    comp, ["t-server", "t-user", "c-vpn-on"]))
                comp.data["applied"] = True
        return _comp([Node("w-settings", "win", "Settings - General",
                           focused=True, children=(
                               Node("lnk-general", "lnk", "General"),
                               Node("lnk-network", "lnk", "Network"),
                               Node("t-name", "txt", "Display name",
                                    value="")))], on_act)
    check = lambda comp, root, h: comp.data == {  # noqa: E731
        "c-wifi": True, "t-server": "vpn.example.com",
        "t-user": "zitta", "c-vpn-on": True, "applied": True}
    return PracticalTask(
        "compound-settings-vpn", "compound",
        "In Settings go to Network, turn Wi-Fi on, open VPN, set "
        "Server to vpn.example.com, Username to zitta, turn VPN "
        "enabled on, then Apply.",
        ("network page + wi-fi on", "vpn fields", "apply"),
        _memo("Wi-Fi lives on the Network page and is stored when "
              "VPN opens; the VPN fields are a separate screen "
              "with its own Apply commit",
              "no files; Settings General/Network/VPN screens",
              "Network link, Wi-Fi on, VPN button, fill server/"
              "username, enable VPN, Apply"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: c.data.get("c-wifi") is True,
            lambda c, r: c.data.get("t-server") == "vpn.example.com",
            lambda c, r: bool(c.data.get("applied"))),
        # Stage predicate: the VPN button stores Wi-Fi and
        # leaves the Network page for a screen with no way
        # back, so it is gated (via stage_gate_ids -- "VPN" is
        # a destination label, not a weak verb, and label
        # classification alone would never gate it) until
        # Wi-Fi is on.  Otherwise Apply's postcondition gate
        # rejects forever: the calendar/wizard dead-end class.
        # False once applied, so Apply is decided by the final
        # check alone (server/username/enabled must be right;
        # those stay fixable on the VPN screen itself).
        predicted_check=lambda c, r: (
            c.data.get("c-wifi") is True
            and c.snapshot().find("w-vpn") is not None
            and not c.data.get("applied")),
        stage_gate_ids=("b-vpn",),
        oracle_actions=(
            "act lnk-network", "chk c-wifi on\nact b-vpn",
            'set t-server "vpn.example.com"\nset t-user "zitta"\n'
            "chk c-vpn-on on\nact b-apply", 'done "ok"'))


# --- artifact: GUI commit writes a real file -------------------------

def _artifact_editor():
    def make(root):
        def on_act(comp, node):
            if node.id == "b-save":
                vals = _fields(comp, ["t-file", "t-body"])
                (root / (vals["t-file"] or "untitled.md")).write_text(
                    (vals["t-body"] or "") + "\n", encoding="utf-8")
                comp.data["saved"] = vals
        return _comp([Node("w-editor", "win", "Editor", focused=True,
                           children=(
                               Node("t-file", "txt", "File name",
                                    value=""),
                               Node("t-body", "txt", "Body", value=""),
                               Node("b-save", "btn", "Save")))],
                     on_act)
    def check(comp, root, h):
        p = root / "report.md"
        return p.exists() and p.read_text(encoding="utf-8") == \
            "Weekly report. Status: green.\n"
    return PracticalTask(
        "artifact-editor-report", "artifact",
        "In the editor set File name to report.md and Body to "
        "Weekly report. Status: green. then Save.",
        ("file name + body", "save artifact"),
        _memo("the file is only written by Save, under exactly "
              "the File name field value",
              "report.md (written by the editor Save button)",
              "set both fields first, then Save once"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: bool(c.data.get("saved")),
            lambda c, r: (r / "report.md").exists()),
        oracle_actions=(
            'set t-file "report.md"\n'
            'set t-body "Weekly report. Status: green."\n'
            "act b-save", 'done "ok"'))


def _artifact_settings_json():
    def make(root):
        def on_act(comp, node):
            if node.id == "b-export":
                vals = _fields(comp, ["t-name", "s-theme", "c-wifi"])
                (root / "settings.json").write_text(json.dumps({
                    "name": vals["t-name"], "theme": vals["s-theme"],
                    "wifi": bool(vals["c-wifi"])}, indent=1),
                    encoding="utf-8")
                comp.data["exported"] = vals
        return _comp([Node("w-settings", "win", "Settings",
                           focused=True, children=(
                               Node("t-name", "txt", "Display name",
                                    value=""),
                               Node("s-theme", "sel", "Theme",
                                    value="light",
                                    options=("light", "dark")),
                               Node("c-wifi", "chk", "Wi-Fi",
                                    checked=False),
                               Node("b-export", "btn", "Export")))],
                     on_act)
    def check(comp, root, h):
        p = root / "settings.json"
        if not p.exists():
            return False
        try:
            return json.loads(p.read_text(encoding="utf-8")) == {
                "name": "zitta", "theme": "dark", "wifi": True}
        except Exception:
            return False
    return PracticalTask(
        "artifact-settings-json", "artifact",
        "Set display name to zitta, theme to dark, turn Wi-Fi on, "
        "then Export the settings.",
        ("settings fields", "export json artifact"),
        _memo("Export snapshots the current field values into "
              "settings.json; exporting before editing writes the "
              "defaults",
              "settings.json (written by Export)",
              "set name/theme/Wi-Fi first, Export last, once"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: bool(c.data.get("exported")),
            lambda c, r: (r / "settings.json").exists()),
        oracle_actions=(
            'set t-name "zitta"\nsel s-theme "dark"\n'
            "chk c-wifi on\nact b-export", 'done "ok"'))


def _artifact_invoice_csv():
    def make(root):
        def on_act(comp, node):
            if node.id == "b-export":
                vals = _fields(comp, ["t-customer", "t-amount",
                                      "s-currency", "c-paid"])
                (root / "invoice.csv").write_text(
                    "customer,amount,currency,paid\n"
                    f"{vals['t-customer']},{vals['t-amount']},"
                    f"{vals['s-currency']},"
                    f"{'yes' if vals['c-paid'] else 'no'}\n",
                    encoding="utf-8")
                comp.data["exported"] = vals
        return _comp([Node("w-billing", "win", "Billing",
                           focused=True, children=(
                               Node("t-customer", "txt", "Customer",
                                    value=""),
                               Node("t-amount", "txt", "Amount",
                                    value=""),
                               Node("s-currency", "sel", "Currency",
                                    value="USD",
                                    options=("USD", "JPY", "EUR")),
                               Node("c-paid", "chk", "Paid",
                                    checked=False),
                               Node("b-export", "btn", "Export")))],
                     on_act)
    check = lambda comp, root, h: (  # noqa: E731
        (root / "invoice.csv").exists()
        and (root / "invoice.csv").read_text(encoding="utf-8") ==
        "customer,amount,currency,paid\nana,12000,JPY,yes\n")
    return PracticalTask(
        "artifact-invoice-csv", "artifact",
        "Create the invoice: Customer ana, Amount 12000, "
        "Currency JPY, Paid on, then Export.",
        ("invoice fields", "export csv artifact"),
        _memo("the CSV row is written verbatim from the fields at "
              "Export time, paid as yes/no",
              "invoice.csv (written by Export)",
              "fill customer/amount, select JPY, check Paid, "
              "Export once"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: bool(c.data.get("exported")),
            lambda c, r: (r / "invoice.csv").exists()),
        oracle_actions=(
            'set t-customer "ana"\nset t-amount "12000"\n'
            'sel s-currency "JPY"\nchk c-paid on\nact b-export',
            'done "ok"'))


def _artifact_rename_archive():
    def make(root):
        (root / "draft.txt").write_text("hello aios\n",
                                        encoding="utf-8")
        def on_act(comp, node):
            if node.id == "b-rename":
                new = _fields(comp, ["t-new-name"])["t-new-name"]
                src = root / "draft.txt"
                if new and src.exists():
                    src.rename(root / new)
                    comp.data["renamed"] = new
                    comp.mutate(lambda wins: (Node(
                        "w-files", "win", "Files", focused=True,
                        children=(
                            Node("l-file", "lbl", new),
                            Node("c-archive", "chk",
                                 "Move to archive", checked=False),
                            Node("b-apply", "btn", "Apply"))),))
            elif node.id == "b-apply":
                if _fields(comp, ["c-archive"])["c-archive"] and \
                        comp.data.get("renamed"):
                    # Idempotent apply: a repeated Apply after
                    # the move must not raise FileNotFoundError
                    # (same repeated-act crash class as the
                    # mail duplicate-window bug).
                    src = root / comp.data["renamed"]
                    dst = root / "archive" / comp.data["renamed"]
                    if src.exists():
                        (root / "archive").mkdir(exist_ok=True)
                        src.rename(dst)
                    if dst.exists():
                        comp.data["archived"] = True
        return _comp([Node("w-files", "win", "Files", focused=True,
                           children=(
                               Node("l-file", "lbl", "draft.txt"),
                               Node("t-new-name", "txt", "New name",
                                    value=""),
                               Node("b-rename", "btn", "Rename")))],
                     on_act)
    def check(comp, root, h):
        p = root / "archive" / "final.txt"
        return (p.exists()
                and p.read_text(encoding="utf-8") == "hello aios\n"
                and not (root / "draft.txt").exists()
                and not (root / "final.txt").exists())
    return PracticalTask(
        "artifact-rename-archive", "artifact",
        "Rename draft.txt to final.txt, then turn Move to archive "
        "on and Apply.",
        ("rename file", "archive it"),
        _memo("Rename replaces the screen; the archive checkbox "
              "only exists after renaming, and Apply performs "
              "the move",
              "draft.txt -> final.txt -> archive/final.txt",
              "set New name, Rename, then check Move to archive "
              "and Apply"),
        make=make, check=check,
        subgoal_checks=(
            lambda c, r: bool(c.data.get("renamed")),
            lambda c, r: bool(c.data.get("archived"))),
        oracle_actions=(
            'set t-new-name "final.txt"\nact b-rename',
            "chk c-archive on\nact b-apply", 'done "ok"'))


# --- coding: small repo, failing test, SEARCH/REPLACE ----------------

def _patch(file, search, replace):
    return (f"FILE: {file}\n<<<<<<< SEARCH\n{search}\n=======\n"
            f"{replace}\n>>>>>>> REPLACE\n")


def _coding_tasks():
    T = []
    T.append(PracticalTask(
        "coding-pagination-offbyone", "coding",
        "Fix paginate() so page 1 returns the first items and "
        "pages do not overlap or skip items.",
        ("diagnose slice bounds", "patch", "tests pass"),
        _memo("page is 1-based but the slice start uses page "
              "directly, skipping the first page and shifting "
              "every boundary by one page",
              "paging.py (paginate only; do not touch tests)",
              "start = (page - 1) * per_page; keep the page<1 "
              "guard; rerun tests"),
        coding=CodingSpec(
            files={
                "paging.py":
                    "def paginate(items, page, per_page):\n"
                    "    if page < 1:\n"
                    "        raise ValueError('page is 1-based')\n"
                    "    start = page * per_page\n"
                    "    return items[start:start + per_page]\n",
                "test_paging.py":
                    "import unittest\n"
                    "from paging import paginate\n\n\n"
                    "class PaginateTest(unittest.TestCase):\n"
                    "    def test_pages(self):\n"
                    "        items = list(range(10))\n"
                    "        self.assertEqual(paginate(items, 1, 3),"
                    " [0, 1, 2])\n"
                    "        self.assertEqual(paginate(items, 2, 3),"
                    " [3, 4, 5])\n"
                    "        self.assertEqual(paginate(items, 4, 3),"
                    " [9])\n"
                    "        self.assertEqual(paginate(items, 5, 3),"
                    " [])\n",
            },
            issue="paginate(items, 1, 3) returns [3, 4, 5] instead "
                  "of [0, 1, 2]; every page is shifted.",
            oracle_patch=_patch(
                "paging.py", "    start = page * per_page",
                "    start = (page - 1) * per_page"))))
    T.append(PracticalTask(
        "coding-mutable-default-cache", "coding",
        "Fix remember() so separate calls do not leak values "
        "into each other, while an explicitly passed cache is "
        "still used and returned.",
        ("diagnose shared state", "patch", "tests pass"),
        _memo("the default argument is one dict created at "
              "function definition time and shared by every call "
              "that omits cache",
              "cache.py (remember signature/body only)",
              "default cache=None and create a fresh dict inside "
              "when None; keep returning the cache"),
        coding=CodingSpec(
            files={
                "cache.py":
                    "def remember(key, value, cache={}):\n"
                    "    cache[key] = value\n"
                    "    return cache\n",
                "test_cache.py":
                    "import unittest\n"
                    "from cache import remember\n\n\n"
                    "class RememberTest(unittest.TestCase):\n"
                    "    def test_isolated(self):\n"
                    "        self.assertEqual("
                    "remember('a', 1), {'a': 1})\n"
                    "        self.assertEqual("
                    "remember('b', 2), {'b': 2})\n\n"
                    "    def test_explicit_cache(self):\n"
                    "        c = {}\n"
                    "        self.assertIs(remember('x', 9, c), c)\n"
                    "        self.assertEqual(c, {'x': 9})\n",
            },
            issue="remember('b', 2) after remember('a', 1) returns "
                  "{'a': 1, 'b': 2}; calls leak into each other.",
            oracle_patch=_patch(
                "cache.py",
                "def remember(key, value, cache={}):\n"
                "    cache[key] = value",
                "def remember(key, value, cache=None):\n"
                "    if cache is None:\n"
                "        cache = {}\n"
                "    cache[key] = value"))))
    T.append(PracticalTask(
        "coding-money-rounding", "coding",
        "Fix total_with_tax() so money rounds half-up to whole "
        "yen instead of banker's rounding / float error.",
        ("diagnose rounding mode", "patch", "tests pass"),
        _memo("round() is banker's rounding and binary floats "
              "make x.5 cases land below the half; money needs "
              "Decimal quantize with ROUND_HALF_UP",
              "money.py (total_with_tax only)",
              "compute with Decimal(str(price)) * (1 + "
              "Decimal(str(rate))), quantize to 1 yen "
              "ROUND_HALF_UP, return int"),
        coding=CodingSpec(
            files={
                "money.py":
                    "def total_with_tax(price, rate=0.10):\n"
                    "    return round(price * (1 + rate))\n",
                "test_money.py":
                    "import unittest\n"
                    "from money import total_with_tax\n\n\n"
                    "class MoneyTest(unittest.TestCase):\n"
                    "    def test_half_up(self):\n"
                    "        self.assertEqual("
                    "total_with_tax(15), 17)\n"
                    "        self.assertEqual("
                    "total_with_tax(35), 39)\n"
                    "        self.assertEqual("
                    "total_with_tax(100), 110)\n"
                    "        self.assertEqual("
                    "total_with_tax(75), 83)\n",
            },
            issue="total_with_tax(15) returns 16 (16.5 rounded "
                  "to even) instead of 17; receipts are 1 yen "
                  "short on half-yen cases.",
            oracle_patch=_patch(
                "money.py",
                "def total_with_tax(price, rate=0.10):\n"
                "    return round(price * (1 + rate))",
                "from decimal import Decimal, ROUND_HALF_UP\n\n\n"
                "def total_with_tax(price, rate=0.10):\n"
                "    total = Decimal(str(price)) * "
                "(1 + Decimal(str(rate)))\n"
                "    return int(total.quantize(Decimal('1'), "
                "rounding=ROUND_HALF_UP))"))))
    T.append(PracticalTask(
        "coding-csv-quoting", "coding",
        "Fix to_csv_row() so fields containing commas, quotes or "
        "newlines are quoted per RFC 4180 and round-trip through "
        "the csv module.",
        ("diagnose quoting", "patch", "tests pass"),
        _memo("joining with commas cannot represent commas or "
              "quotes inside fields; hand-rolled quoting keeps "
              "missing the quote-doubling rule",
              "csvrow.py (to_csv_row only)",
              "use csv.writer over io.StringIO with lineterminator"
              "='' and return the buffer value"),
        coding=CodingSpec(
            files={
                "csvrow.py":
                    "def to_csv_row(fields):\n"
                    "    return ','.join(str(f) for f in fields)\n",
                "test_csvrow.py":
                    "import csv\n"
                    "import io\n"
                    "import unittest\n"
                    "from csvrow import to_csv_row\n\n\n"
                    "class CsvRowTest(unittest.TestCase):\n"
                    "    def test_round_trip(self):\n"
                    "        fields = ['ana', 'tokyo, japan', "
                    "'say \"hi\"', 'a\\nb', '']\n"
                    "        row = to_csv_row(fields)\n"
                    "        parsed = next(csv.reader("
                    "io.StringIO(row)))\n"
                    "        self.assertEqual(parsed, fields)\n\n"
                    "    def test_plain(self):\n"
                    "        self.assertEqual("
                    "to_csv_row(['a', 'b']), 'a,b')\n",
            },
            issue="to_csv_row(['tokyo, japan', 'say \"hi\"']) "
                  "produces a row that parses back as 3 fields "
                  "instead of 2.",
            oracle_patch=_patch(
                "csvrow.py",
                "def to_csv_row(fields):\n"
                "    return ','.join(str(f) for f in fields)",
                "import csv\n"
                "import io\n\n\n"
                "def to_csv_row(fields):\n"
                "    buf = io.StringIO()\n"
                "    csv.writer(buf, lineterminator='')"
                ".writerow(fields)\n"
                "    return buf.getvalue()"))))
    return T


TASKS: list[PracticalTask] = [
    _onboarding(), _mail_attach(), _calendar_invite(),
    _settings_vpn(),
    _artifact_editor(), _artifact_settings_json(),
    _artifact_invoice_csv(), _artifact_rename_archive(),
] + _coding_tasks()


# ------------------------------------------------------------------ models

class CountingModel:
    """Wrap model(prompt, grammar) with decode/token accounting."""

    def __init__(self, fn):
        self.fn = fn
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0

    def __call__(self, prompt, grammar=None):
        self.calls += 1
        self.tokens_in += estimate_tokens(prompt or "")
        out = self.fn(prompt, grammar) or ""
        self.tokens_out += estimate_tokens(out)
        return out


class SwapSlot:
    """One resident model configuration at a time, swapped
    on demand; proxies load lazily on first call.

    The GUI 7B (run_orchestra.load, operator stops) and the
    coding 7B (separate _load_local loader: chat stops,
    max_tokens 384, n_ctx 4096 -- same instruct weights, or
    Coder-7B when explicitly staged) are different loader
    instances, but keeping both resident beside the 3B is
    the three-model 8GB-GPU thrash measured at 484s/task.
    So they share one slot (likewise GUI 3B / coding 3B for
    explicit-ChatML conditions whose attempts start on the
    3B): model(name) returns a proxy; calling a proxy whose
    configuration is not active first releases the active
    instance (drop the only reference + gc, so llama.cpp
    frees the GPU allocation) and only then loads the
    requested one.  Peak residency is one 3B configuration
    + one 7B configuration, exactly the GUI-phase footprint,
    and a slot no segment calls is never loaded at all.

    The coding loader therefore loads only when a coding
    attempt actually calls it (first coding task in a mixed
    run, after the GUI categories), and a later GUI call
    swaps back.  load_counts/active are exposed for tests
    and run logs; every swap is logged so wall_s can be
    attributed (the reload lands in that row's wall time).
    """

    def __init__(self, loaders, log=None):
        # loaders: name -> zero-arg factory returning a
        # model(prompt, grammar) callable.
        self._loaders = dict(loaders)
        self._log = log
        self.active = None
        self._model = None
        self.load_counts = {name: 0 for name in loaders}

    def model(self, name):
        if name not in self._loaders:
            raise KeyError(f"swap slot has no loader {name!r}")
        slot = self

        def proxy(prompt, grammar=None, _name=name):
            return slot._activate(_name)(prompt, grammar)
        return proxy

    def _activate(self, name):
        if self.active == name and self._model is not None:
            return self._model
        if self._model is not None:
            if self._log:
                self._log(
                    f"model slot: releasing {self.active} "
                    f"before loading {name} (swap slot)",
                    flush=True)
            self._model = None
            self.active = None
            gc.collect()
        elif self._log:
            self._log(f"model slot: loading {name}", flush=True)
        self._model = self._loaders[name]()
        self.active = name
        self.load_counts[name] += 1
        return self._model


@dataclass
class _Metrics:
    decodes: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    retries: int = 0
    rollbacks: int = 0
    rule_steps: int = 0
    advisor_calls: int = 0
    advisor_tokens_in: int = 0
    advisor_tokens_out: int = 0
    segments: list = field(default_factory=list)

    def absorb(self, counters):
        for c in counters:
            self.decodes += c.calls
            self.tokens_in += c.tokens_in
            self.tokens_out += c.tokens_out

    def row(self):
        return dict(
            decodes=self.decodes, tokens_in=self.tokens_in,
            tokens_out=self.tokens_out,
            tokens_total=(self.tokens_in + self.tokens_out
                          + self.advisor_tokens_in
                          + self.advisor_tokens_out),
            retries=self.retries, rollbacks=self.rollbacks,
            rule_steps=self.rule_steps,
            advisor_calls=self.advisor_calls,
            advisor_tokens_in=self.advisor_tokens_in,
            advisor_tokens_out=self.advisor_tokens_out,
            segments=self.segments)


def _advisor(task, error_log, failed):
    """Scripted-oracle advisor round-trip (UPPER BOUND).

    Goes through the real hybrid plumbing -- compress_context
    (<=1500 tok in) and validate_memo (<=400 tok, memo only) --
    but the memo text is the task author's oracle memo, not an
    API response.  Returns (memo_text, in_tokens, out_tokens).
    """
    ctx = compress_context(task.prompt, error_log=error_log,
                           failed_attempts=failed,
                           max_input_tokens=1500)
    memo = validate_memo(task.oracle_memo, 400)
    if not memo.ok:                       # authoring bug, fail loud
        raise ValueError(f"{task.name}: oracle memo invalid: "
                         f"{memo.reason}")
    return memo.text, ctx.est_input_tokens, memo.est_output_tokens


def _ban_line(history, cap=16):
    """One-line ban summary of a failed segment's actions.

    Lossy on purpose: verb+target signatures only (no values,
    no screen state, no errors), consecutive duplicates folded,
    capped -- this is a nudge away from the exact failed
    sequence, NOT the trajectory.  The clean-slate retry model
    sees the task plus this line and nothing else from the
    failed attempt; correct values must be re-derived from the
    task text (where they are stated anyway).  Banning the
    exact sequence, not the individual controls, keeps
    necessary steps (open the attachment, press Send) legal
    when done in the right order with the right values.
    """
    sigs = []
    for line in history:
        parts = line.split()
        if not parts or parts[0] == "wait":
            continue
        sig = " ".join(parts[:2]) if len(parts) > 1 \
            and not parts[1].startswith('"') else parts[0]
        if not sigs or sigs[-1] != sig:
            sigs.append(sig)
    if not sigs:
        return ("Note: a previous attempt from scratch failed "
                "without applying any action; start fresh and "
                "complete every subgoal.")
    shown = sigs[:cap]
    more = f" (+{len(sigs) - cap} more)" if len(sigs) > cap else ""
    return ("Note: a previous attempt from scratch failed; do "
            "not repeat its exact action sequence: "
            + " -> ".join(shown) + more
            + ". Its state and values are discarded; re-derive "
              "values from the task and complete every subgoal.")


def _clear_root(root):
    """Remove every file/dir under root (clean-slate rollback)."""
    for p in sorted(root.rglob("*"), reverse=True):
        if p.is_file():
            p.unlink()
        elif p.is_dir():
            p.rmdir()


# ------------------------------------------------------------------ GUI run

def _gui_segment(task, comp, root, model, prompt, *, rule_layer,
                 initial_history=()):
    verify = lambda snap: bool(task.check(comp, root, []))  # noqa: E731
    # Predicted-verify simulation deep-copies the compositor and
    # applies the commit on the clone.  Safe for compound tasks
    # (on_act writes only comp attributes); NOT safe for artifact
    # tasks, whose on_act writes real files -- a simulated Export
    # would create the artifact before the gate decides.  Those
    # keep predicted_verify=None (v2 strong-gate behaviour).
    # NOTE: parentheses matter -- a conditional inside the lambda
    # body would still be a callable and the simulation would run
    # (and write artifact files) before returning None.
    if task.category == "compound":
        predicted = lambda clone: bool(  # noqa: E731
            task.check(clone, root, [])
            or (task.predicted_check is not None
                and task.predicted_check(clone, root)))
    else:
        predicted = None
    return run_task(
        comp, prompt, model, max_steps=task.max_steps,
        verify=verify, batch=True, optimistic=False,
        append_only=True, rule_layer=rule_layer,
        initial_history=tuple(initial_history),
        # Weak Next/Confirm transitions are gated only where
        # the task declared a stage predicate to simulate
        # against (calendar Next, mail Confirm, wizard Next x2,
        # VPN button via stage_gate_ids -- its label is the
        # destination, not a weak verb).
        weak_transition_gate=task.predicted_check is not None,
        weak_transition_ids=frozenset(task.stage_gate_ids),
        predicted_verify=predicted,
        chat_template=default_chat_template(), **V3_GATES)


def _run_gui(task, condition, models, root):
    counters = {k: CountingModel(v) for k, v in models.items()}
    m = _Metrics()
    comp = task.make(root)
    history: list[str] = []
    done = failed = False

    def segment(label, model_key, prompt, rule_layer,
                initial=()):
        nonlocal done, failed, history
        r = _gui_segment(task, comp, root, counters[model_key],
                         prompt, rule_layer=rule_layer,
                         initial_history=initial)
        history = history + list(r.history)
        done, failed = r.done, r.failed
        m.rule_steps += r.rule_steps
        m.segments.append(dict(label=label, model=model_key,
                               done=r.done, failed=r.failed,
                               decodes=r.decodes,
                               prompt_chars=r.prompt_chars,
                               new_chars=r.new_chars,
                               rule_steps=r.rule_steps,
                               history=list(r.history)))
        return r

    def ok_now():
        return bool(done and not failed
                    and task.check(comp, root, history))

    if condition == "3b-alone":
        segment("operator", "3b", task.prompt, False)
    elif condition == "7b-alone":
        segment("operator", "7b", task.prompt, False)
    elif condition == "practical-v2":
        # Category routing, no mid-state handover (escalation
        # compound 1/4 vs 7b-alone 3/4: the 3B corrupts state
        # the 7B then inherits).  Compound is 7B-first;
        # artifact is simple enough for rules+3B first.
        if task.category == "compound":
            segment("v2-compound7b", "7b", task.prompt, True)
        else:
            segment("v2-simple3b", "3b", task.prompt, True)
        if not ok_now():
            # Clean-slate retry: fresh compositor + cleared
            # root, 7B+rules, prompt = task + one-line ban
            # summary.  initial_history stays empty -- the
            # failed trajectory is recorded in the row/segments
            # for analysis but never passed to the retry model.
            ban = _ban_line(history)
            m.retries += 1
            m.rollbacks += 1
            _clear_root(root)
            comp = task.make(root)
            segment("v2-clean-slate7b", "7b",
                    task.prompt + "\n" + ban, True)
    else:
        rules = condition in ("rules-v3", "hybrid-oracle")
        segment("operator3b", "3b", task.prompt, rules)
        if not ok_now():
            m.retries += 1
            segment("escalation7b", "7b", task.prompt, rules,
                    initial=tuple(history))
        if condition == "hybrid-oracle" and not ok_now():
            # Rollback = fresh compositor + clean artifact dir,
            # then one local retry with the advisor memo in the
            # task text.  Oracle memo: UPPER BOUND, see docstring.
            memo, tin, tout = _advisor(
                task, error_log="; ".join(history[-6:]),
                failed=[f"segment {s['label']}: "
                        f"{' '.join(s['history'][-3:])}"
                        for s in m.segments])
            m.advisor_calls += 1
            m.advisor_tokens_in += tin
            m.advisor_tokens_out += tout
            m.rollbacks += 1
            m.retries += 1
            _clear_root(root)
            comp = task.make(root)
            history = []
            segment("post-advisor7b", "7b",
                    task.prompt + "\n\nAdvisor memo:\n" + memo,
                    rules)
    m.absorb(counters.values())
    sub_done = sum(1 for c in task.subgoal_checks
                   if _safe(c, comp, root))
    return ok_now(), m, history, sub_done


def _safe(fn, *args):
    try:
        return bool(fn(*args))
    except Exception:
        return False


# --------------------------------------------------------------- coding run

_PATCH_RE = re.compile(
    r"FILE:\s*(\S+)\s*\n<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n"
    r">>>>>>> REPLACE", re.S)


def parse_patches(text):
    """[(file, search, replace)] from model output; [] if none."""
    return [(f, s, r) for f, s, r in _PATCH_RE.findall(text or "")]


def apply_patches(root: Path, patches, allowed_files):
    """Apply SEARCH/REPLACE blocks; raise ValueError on any miss.

    Search text must occur exactly once in the target file --
    ambiguous or absent anchors reject the whole attempt, which
    is then rolled back by the caller.
    """
    for fname, search, replace in patches:
        if fname not in allowed_files:
            raise ValueError(f"patch touches unknown file {fname!r}")
        path = root / fname
        text = path.read_text(encoding="utf-8")
        count = text.count(search)
        if count != 1:
            raise ValueError(
                f"{fname}: SEARCH anchor occurs {count} times "
                f"(need exactly 1)")
        path.write_text(text.replace(search, replace),
                        encoding="utf-8")


def _write_repo(root: Path, files: dict):
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


def verify_repo(root: Path, timeout=60):
    """(ok, output, runner).  pytest when available (the 7820
    venv should have it; see module docstring), else unittest --
    task tests are unittest.TestCase so both runners execute
    exactly the same assertions."""
    try:
        import pytest  # noqa: F401
        cmd = [sys.executable, "-m", "pytest", "-q", "-p",
               "no:cacheprovider"]
        runner = "pytest"
    except ImportError:
        cmd = [sys.executable, "-m", "unittest", "discover",
               "-q"]
        runner = "unittest-fallback"
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True,
                              text=True, timeout=timeout)
        return proc.returncode == 0, \
            (proc.stdout + proc.stderr)[-4000:], runner
    except subprocess.TimeoutExpired:
        return False, f"verify timed out after {timeout}s", runner


def _coding_prompt(task, root, error_log, failed, *,
                   compressed=False, memo="",
                   prompt_variant="none"):
    spec = task.coding
    files = "\n\n".join(
        f"--- {name} ---\n{(root / name).read_text(encoding='utf-8')}"
        for name in sorted(spec.files) if not name.startswith("test_"))
    tests = "\n\n".join(
        f"--- {name} ---\n{spec.files[name]}"
        for name in sorted(spec.files) if name.startswith("test_"))
    if compressed:
        # Tier 0: deterministic compression of the failure, the
        # same plumbing the advisor input uses.
        ctx = compress_context(task.prompt + " " + spec.issue,
                               error_log=error_log,
                               failed_attempts=failed,
                               max_input_tokens=1500)
        failure = ctx.text
    else:
        failure = ("FAILING TEST OUTPUT:\n" + error_log[-2000:]
                   + ("\nALREADY TRIED AND FAILED:\n"
                      + "\n".join(failed) if failed else ""))
    # Variant blocks go after the failure context, memo last
    # (strongest signal closest to generation).  Both empty by
    # default, so the default prompt is byte-for-byte unchanged.
    # The hint lives in the user prompt, not the ChatML system
    # prompt, so raw and ChatML shapes get the identical hint
    # and the variant isolates the hint, not the template.
    hint = coding_hint_for(task, prompt_variant)
    hint_block = f"\n\n{hint}\n" if hint else ""
    memo_block = f"\n\nAdvisor memo:\n{memo}\n" if memo else ""
    return (
        "You are fixing a small Python repo. Reply with "
        "SEARCH/REPLACE patch blocks ONLY, in exactly this "
        "format, no explanation:\n"
        "FILE: <path>\n<<<<<<< SEARCH\n<exact existing lines>\n"
        "=======\n<replacement lines>\n>>>>>>> REPLACE\n"
        "The SEARCH text must occur exactly once. Do not edit "
        "test files.\n\n"
        f"ISSUE: {spec.issue}\nTASK: {task.prompt}\n\n"
        f"SOURCE:\n{files}\n\nTESTS (read-only):\n{tests}\n\n"
        f"{failure}{hint_block}{memo_block}")


def _coding_attempts(condition):
    """Model keys per local attempt (max 3), before any advisor."""
    return {
        "3b-alone": ["3b"] * MAX_CODING_ATTEMPTS,
        "7b-alone": ["7b"] * MAX_CODING_ATTEMPTS,
        "escalation-3b-7b": ["3b", "7b", "7b"],
        "rules-v3": ["3b", "7b", "7b"],
        # practical-v2 coding: 7B from the first attempt
        # (coding was 1/4 even for 7B; a 3B first attempt only
        # spends a rollback), compressed context, rollback
        # before every retry -- the existing mechanics below.
        "practical-v2": ["7b"] * MAX_CODING_ATTEMPTS,
        "hybrid-oracle": ["3b", "7b", "7b"],
    }[condition]


def _run_coding(task, condition, models, root,
                chat_template=False, prompt_variant="none",
                advisor_memo_after=None):
    prompt_variant, advisor_memo_after = validate_coding_variant(
        prompt_variant, advisor_memo_after, condition=condition)
    # Which slot serves "7b" coding attempts, in precedence
    # order: an explicitly staged Coder-7B ("coder7b", Tier-2
    # shape, not adopted -- ChatML 1/4); else the separate
    # coding loader ("coding7b": 7B instruct, chat stops,
    # max_tokens 384, n_ctx 4096) when ChatML is on for this
    # condition -- the practical-v2 default, swap-slot
    # resident only during coding; else the GUI 7B loader,
    # which is the exact raw-completion shape
    # --no-chat-template must reproduce (a coding7b slot in
    # the dict is then never called, hence never loaded).
    # The segment records the actual slot name as its model,
    # so chat/raw and loader provenance are never ambiguous.
    counters = {k: CountingModel(v) for k, v in models.items()}
    if "coder7b" in counters:
        coding_slot = "coder7b"
    elif chat_template and "coding7b" in counters:
        coding_slot = "coding7b"
    else:
        coding_slot = "7b"
    # Same for 3b attempts under explicit ChatML: a coding3b
    # slot (separate loader, swap-shared with GUI 3B) when
    # present, else the GUI 3B callable.  practical-v2 coding
    # never calls it ([7B,7B,7B]).
    slot_for = {
        "3b": "coding3b" if chat_template
              and "coding3b" in counters else "3b",
        "7b": coding_slot}
    m = _Metrics()
    spec = task.coding
    _write_repo(root, spec.files)
    ok0, error_log, runner = verify_repo(root)
    if ok0:
        raise ValueError(f"{task.name}: repo passes before any "
                         "patch; task is broken")
    failed: list[str] = []
    history: list[str] = []
    compressed = condition in ("rules-v3", "practical-v2",
                               "hybrid-oracle")
    attempts = [(k, "") for k in _coding_attempts(condition)]
    hint_applied = bool(coding_hint_for(task, prompt_variant))
    advisor_injected = False
    ok = False
    idx = 0
    while idx < len(attempts):
        model_key, memo = attempts[idx]
        if (advisor_memo_after is not None
                and idx == advisor_memo_after and not memo
                and not advisor_injected):
            # Advisor-memo variant: idx counts prior failures
            # (the loop only continues on failure), so with
            # after=2 this is attempt 3 of 3 -- the memo is
            # injected INTO the last local attempt, no extra
            # attempt is appended.  Same scripted-oracle
            # plumbing/labelling as hybrid-oracle (_advisor:
            # compress_context + validate_memo, orchestrator
            # Root cause / Files / Steps format); the caller
            # labels the row upper_bound when a segment records
            # advisor_memo.  Rollback below still restores the
            # pristine repo before this attempt runs.
            memo, tin, tout = _advisor(task, error_log, failed)
            m.advisor_calls += 1
            m.advisor_tokens_in += tin
            m.advisor_tokens_out += tout
            advisor_injected = True
        if idx > 0:
            # Rollback to the pristine repo before every retry:
            # a failed patch never compounds into the next one.
            _write_repo(root, spec.files)
            m.rollbacks += 1
            m.retries += 1
        prompt = _coding_prompt(task, root, error_log, failed,
                                compressed=compressed, memo=memo,
                                prompt_variant=prompt_variant)
        if chat_template:
            # Wrap before CountingModel so tokens_in honestly
            # includes the ChatML overhead.
            prompt = qwen_chat_prompt(prompt)
        raw = counters[slot_for[model_key]](prompt, None)
        if chat_template:
            raw = strip_chat_stop(raw)
        patches = parse_patches(raw)
        # Hybrid's appended attempt keeps its historical
        # "post-advisor" label; the advisor-memo variant keeps
        # the attempt number (it is attempt 3 of 3, not an
        # extra attempt) and marks the memo in the label.
        if memo and condition == "hybrid-oracle":
            label = "post-advisor"
        elif condition == "practical-v2":
            label = f"v2-coding7b-{idx + 1}" + (
                "-advisor-memo" if memo else "")
        else:
            label = f"attempt{idx + 1}-{model_key}" + (
                "-advisor-memo" if memo else "")
        try:
            if not patches:
                raise ValueError("no SEARCH/REPLACE block in reply")
            apply_patches(root, patches,
                          {n for n in spec.files
                           if not n.startswith("test_")})
            ok, error_log, runner = verify_repo(root)
            note = "tests pass" if ok else "tests still fail"
        except Exception as e:
            ok, note = False, f"patch rejected: {e}"
            error_log = f"{note}\n{error_log}"
        history.append(f"{label}: {note}")
        segment = dict(label=label,
                       model=slot_for[model_key],
                       done=ok, failed=not ok,
                       chat_template=bool(chat_template),
                       coding_prompt_variant=prompt_variant,
                       coding_hint_applied=hint_applied,
                       advisor_memo=bool(memo),
                       patches=len(patches), note=note)
        if memo:
            # Scripted oracle, never a real API measurement.
            segment["advisor_source"] = "scripted-oracle"
            segment["upper_bound"] = True
        m.segments.append(segment)
        if ok:
            break
        failed.append(f"{label}: {note}; patch files "
                      f"{[p[0] for p in patches]}")
        idx += 1
        if (condition == "hybrid-oracle"
                and idx == len(attempts) and not memo):
            # 3 local failures + rollback point: one advisor
            # memo (scripted oracle = UPPER BOUND), then exactly
            # one more local attempt with the memo in context.
            memo_text, tin, tout = _advisor(task, error_log,
                                            failed)
            m.advisor_calls += 1
            m.advisor_tokens_in += tin
            m.advisor_tokens_out += tout
            attempts.append(("7b", memo_text))
    if not ok:
        _write_repo(root, spec.files)     # leave repo pristine
        m.rollbacks += 1
    m.absorb(counters.values())
    sub_done = (len(task.subgoals) if ok else
                1 if m.segments and
                any(s["patches"] for s in m.segments) else 0)
    return ok, m, history, sub_done


# ------------------------------------------------------------------ runner

def run_one(task, condition, models, work_root=None,
            chat_template=None, coding_prompt_variant="none",
            coding_advisor_memo_after=None):
    """One task x condition -> result row (JSON-serialisable).

    chat_template wraps coding prompts in Qwen ChatML (see
    qwen_chat_prompt); GUI tasks ignore it, and the row records
    False for them so a mixed run never claims a GUI prompt was
    chat-wrapped.  Default None = per-condition default
    (chat_template_for): practical-v2 coding is ChatML, other
    conditions raw.  Pass False to reproduce the raw path, or
    the _parse_main_args dict when flag/env/coder resolution
    has already happened.  When ChatML is on and models has a
    "coding7b" slot, coding attempts use that separate
    loader; without one they fall back to the "7b" callable
    (scripted models, coding-only runs that already loaded
    the 7B through the coding loader).

    coding_prompt_variant / coding_advisor_memo_after are the
    opt-in csv-holdout probes (validate_coding_variant);
    defaults "none"/None reproduce the default run exactly.
    GUI tasks ignore both (validated anyway, so a typo fails
    loud) and record coding_hint_applied=False.  A coding row
    where the advisor memo was actually injected is labelled
    advisor_source="scripted-oracle", upper_bound=True.
    """
    if condition not in CONDITIONS:
        raise ValueError(f"unknown condition {condition!r}")
    coding_prompt_variant, coding_advisor_memo_after = \
        validate_coding_variant(coding_prompt_variant,
                                coding_advisor_memo_after,
                                condition=condition)
    chat_template = chat_template_for(condition, chat_template)
    t0 = time.time()
    with tempfile.TemporaryDirectory(
            dir=work_root, prefix=f"practical-{task.name}-") as td:
        root = Path(td)
        if task.category == "coding":
            ok, m, history, sub_done = _run_coding(
                task, condition, models, root,
                chat_template=chat_template,
                prompt_variant=coding_prompt_variant,
                advisor_memo_after=coding_advisor_memo_after)
        else:
            ok, m, history, sub_done = _run_gui(
                task, condition, models, root)
    row = dict(condition=condition, task=task.name,
               category=task.category, ok=bool(ok),
               chat_template=bool(chat_template
                                  and task.category == "coding"),
               coding_prompt_variant=coding_prompt_variant,
               coding_hint_applied=any(
                   s.get("coding_hint_applied")
                   for s in m.segments),
               coding_advisor_memo_after=(
                   coding_advisor_memo_after),
               wall_s=round(time.time() - t0, 2),
               subgoals_done=sub_done,
               subgoals_total=len(task.subgoals),
               history=history)
    row.update(m.row())
    if condition == "hybrid-oracle" or any(
            s.get("advisor_memo") for s in m.segments):
        # Never let this row be quoted as hybrid performance
        # (or, for the advisor-memo variant, as unassisted
        # local performance): the memo is scripted-oracle.
        # A variant row solved before the memo threshold has
        # no advisor_memo segment and stays unlabelled.
        row["advisor_source"] = "scripted-oracle"
        row["upper_bound"] = True
    return row


def run_practical(tasks, conditions, models, *, out_path=None,
                  work_root=None, log=print, chat_template=None,
                  coding_prompt_variant="none",
                  coding_advisor_memo_after=None):
    """All tasks x conditions, task-major, incremental JSON.

    chat_template is resolved per condition (chat_template_for):
    None = practical-v2 coding ChatML by default, others raw;
    False = raw everywhere; a dict = _parse_main_args'
    flag/env/coder-aware resolution.  Task order is the
    caller's (TASKS is compound -> artifact -> coding), which
    is what makes the full practical-v2 run swap the 7B slot
    exactly once, at the coding boundary.
    coding_prompt_variant / coding_advisor_memo_after are the
    opt-in csv-holdout probes, passed to every run_one;
    defaults reproduce the default run exactly.  Validated
    up front (per condition) so a bad combination fails
    before any task runs, not mid-run as RUNNER-ERROR rows.
    """
    for cond in conditions:
        coding_prompt_variant, coding_advisor_memo_after = \
            validate_coding_variant(coding_prompt_variant,
                                    coding_advisor_memo_after,
                                    condition=cond)
    rows = []
    for task in tasks:
        for cond in conditions:
            try:
                row = run_one(
                    task, cond, models, work_root,
                    chat_template=chat_template,
                    coding_prompt_variant=coding_prompt_variant,
                    coding_advisor_memo_after=(
                        coding_advisor_memo_after))
            except Exception as e:      # one crash != lost run
                row = dict(condition=cond, task=task.name,
                           category=task.category, ok=False,
                           chat_template=bool(
                               chat_template_for(cond,
                                                 chat_template)
                               and task.category == "coding"),
                           coding_prompt_variant=(
                               coding_prompt_variant),
                           coding_hint_applied=False,
                           coding_advisor_memo_after=(
                               coding_advisor_memo_after),
                           wall_s=0.0, decodes=0, tokens_in=0,
                           tokens_out=0, tokens_total=0, retries=0,
                           rollbacks=0, rule_steps=0,
                           advisor_calls=0, advisor_tokens_in=0,
                           advisor_tokens_out=0, segments=[],
                           subgoals_done=0,
                           subgoals_total=len(task.subgoals),
                           history=[f"RUNNER-ERROR {e!r}"])
                if cond == "hybrid-oracle":
                    row["advisor_source"] = "scripted-oracle"
                    row["upper_bound"] = True
            rows.append(row)
            if out_path:
                Path(out_path).write_text(
                    json.dumps(rows, indent=1, ensure_ascii=False),
                    encoding="utf-8")
            variant_tag = ""
            if row.get("coding_hint_applied"):
                variant_tag += " hint=csv-hint"
            if row.get("upper_bound") \
                    and cond != "hybrid-oracle":
                variant_tag += \
                    " [UPPER BOUND: scripted-oracle memo]"
            log(f"RESULT {cond} {task.name}: ok={row['ok']} "
                f"decodes={row['decodes']} "
                f"tokens={row['tokens_total']} "
                f"retries={row['retries']} "
                f"rule_steps={row['rule_steps']} "
                f"advisor={row['advisor_calls']} "
                f"subgoals={row['subgoals_done']}/"
                f"{row['subgoals_total']} {row['wall_s']}s"
                f"{variant_tag}",
                flush=True)
    return rows


def summarize(rows):
    """Per-condition (and per-category) aggregates."""
    out = {}
    for cond in CONDITIONS:
        cr = [r for r in rows if r["condition"] == cond]
        if not cr:
            continue
        def agg(rs):
            walls = [r["wall_s"] for r in rs]
            return dict(
                ok=sum(r["ok"] for r in rs), n=len(rs),
                wall_mean_s=round(statistics.mean(walls), 1),
                wall_median_s=round(statistics.median(walls), 1),
                decodes=sum(r["decodes"] for r in rs),
                tokens_total=sum(r["tokens_total"] for r in rs),
                retries=sum(r["retries"] for r in rs),
                rule_steps=sum(r["rule_steps"] for r in rs),
                advisor_calls=sum(r["advisor_calls"] for r in rs),
                subgoals=f"{sum(r['subgoals_done'] for r in rs)}/"
                         f"{sum(r['subgoals_total'] for r in rs)}")
        entry = agg(cr)
        entry["by_category"] = {
            cat: agg([r for r in cr if r["category"] == cat])
            for cat in sorted({r["category"] for r in cr})}
        # Variant provenance: which opt-in coding probes these
        # rows ran under (defaults: ["none"] / [None]).
        entry["coding_prompt_variants"] = sorted(
            {r.get("coding_prompt_variant", "none") for r in cr})
        entry["coding_advisor_memo_after"] = sorted(
            {r.get("coding_advisor_memo_after") for r in cr},
            key=lambda v: (v is not None, v))
        if cond == "hybrid-oracle" or any(
                r.get("upper_bound") for r in cr):
            # hybrid-oracle always; any other condition only
            # when a scripted-oracle memo was actually
            # injected into some row (advisor-memo variant).
            entry["upper_bound"] = True
            entry["advisor_source"] = "scripted-oracle"
        out[cond] = entry
    return out


def print_summary(rows, log=print):
    for cond, s in summarize(rows).items():
        tag = " [UPPER BOUND: scripted-oracle memo]" \
            if s.get("upper_bound") else ""
        variants = [v for v in s.get("coding_prompt_variants",
                                     []) if v != "none"]
        if variants:
            tag += f" [coding_prompt_variant={','.join(variants)}]"
        after = [v for v in s.get("coding_advisor_memo_after",
                                  []) if v is not None]
        if after:
            tag += (" [coding_advisor_memo_after="
                    f"{','.join(str(v) for v in after)}]")
        log(f"SUMMARY {cond}: ok {s['ok']}/{s['n']} "
            f"wall mean {s['wall_mean_s']}s median "
            f"{s['wall_median_s']}s decodes {s['decodes']} "
            f"tokens {s['tokens_total']} retries {s['retries']} "
            f"rule_steps {s['rule_steps']} "
            f"advisor_calls {s['advisor_calls']} "
            f"subgoals {s['subgoals']}{tag}", flush=True)
        for cat, c in s["by_category"].items():
            log(f"  {cat}: {c['ok']}/{c['n']} "
                f"wall_mean {c['wall_mean_s']}s "
                f"decodes {c['decodes']} tokens "
                f"{c['tokens_total']}", flush=True)


def coding_generation_kwargs(chat_template, grammar=None):
    """Generation kwargs for the coding loader (no llama.cpp
    objects, so the shape is unit-testable model-free).

    ChatML coding: max_tokens 384, stop only at the chat
    turn markers.  Raw coding-loader mode keeps the exact
    stop list of the Coder-7B raw run (coding_stops).  A
    grammar (never passed for coding attempts; only if this
    loader is aliased into a GUI slot) caps at 256 like the
    GUI operator loader.
    """
    kwargs = dict(max_tokens=CODING_MAX_TOKENS, temperature=0.0,
                  stop=coding_stops(chat_template))
    if grammar:
        kwargs["max_tokens"] = 256
    return kwargs


def _load_local(path, chat_template=False):
    """The separate coding loader: llama-cpp callable for a
    staged GGUF (7B instruct by default; Coder-7B only when
    explicitly staged via --coder7b-path).

    n_ctx 4096 / max_tokens 384 are the fixed coding shape
    (CODING_N_CTX / CODING_MAX_TOKENS; 1024/no-stop was
    312-625s/task on the 7820).  This instance is distinct
    from the GUI 7B loader (run_orchestra.load: operator
    stops, max_tokens 96-256) even when the weights file is
    the same -- which is exactly why mixed runs put the two
    in one SwapSlot instead of keeping both resident.
    """
    from llama_cpp import Llama, LlamaGrammar
    llm = Llama(model_path=path, n_ctx=CODING_N_CTX,
                n_threads=int(os.environ.get("AIOS_THREADS", "8")),
                n_gpu_layers=int(os.environ.get("AIOS_NGL", "99")),
                seed=42, verbose=False)

    def model(prompt, grammar=None):
        kwargs = coding_generation_kwargs(chat_template, grammar)
        if grammar:
            kwargs["grammar"] = LlamaGrammar.from_string(grammar)
        return llm(prompt, **kwargs)["choices"][0]["text"]
    return model


def _needs_coding_slot(tasks, conditions, coder_path,
                       chat_templates, key="7b"):
    """Does the run need a swap-slot coding loader for `key`?

    Only when a coding task is selected AND some condition
    will actually route an attempt of that size to it: for
    7b, a staged coder (any prompt shape) or ChatML on for
    a condition whose coding attempts include 7b
    (practical-v2 by default); for 3b, ChatML on for a
    condition whose attempts include 3b (explicit
    --chat-template escalation/rules/hybrid/3b-alone --
    practical-v2 coding is [7B,7B,7B] and never needs it).
    With --no-chat-template and no coder both are False, no
    coding slot is created, and coding runs on the GUI
    loaders -- the exact raw shape.
    """
    if not any(t.category == "coding" for t in tasks):
        return False
    if coder_path and key == "7b":
        return True
    return any(chat_templates.get(cond, False)
               and key in _coding_attempts(cond)
               for cond in conditions)


def _parse_main_args(args, env=None):
    """Parse CLI args -> dict, or raise ValueError(message).

    Split out of main() so flag/env/default resolution is
    unit-testable without loading a model.  chat_templates
    in the result is the per-condition resolution
    (resolve_chat_template: flag > env > practical-v2/coder
    default); chat_flag is the raw flag (None = neither);
    chat_template is kept as "ChatML on for at least one
    selected condition" for coarse checks -- main and
    run_practical use the per-condition dict.
    coding_prompt_variant / coding_advisor_memo_after are the
    opt-in csv-holdout probes (defaults "none"/None =
    unchanged default run), validated here so a typo or the
    hybrid-oracle combination fails before any model loads.
    """
    category = task_name = coder_path = None
    out_path = "practical_results.json"
    conditions = []
    chat_flag = None
    coding_prompt_variant = "none"
    coding_advisor_memo_after = None
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--category", "--task", "--out",
                 "--coder7b-path", "--coding-prompt-variant",
                 "--coding-advisor-memo-after"):
            if i + 1 >= len(args):
                raise ValueError(f"{a} needs a value")
            value = args[i + 1]
            if a == "--category":
                category = value
            elif a == "--task":
                task_name = value
            elif a == "--coding-prompt-variant":
                coding_prompt_variant = value
            elif a == "--coding-advisor-memo-after":
                try:
                    coding_advisor_memo_after = int(value)
                except ValueError:
                    raise ValueError(
                        "--coding-advisor-memo-after needs an "
                        f"integer (1 or 2), got {value!r}")
            elif a == "--out":
                out_path = value
            else:
                coder_path = value
            i += 2
        elif a == "--coding-advisor-memo":
            # Alias for the intended probe: memo into the
            # 3rd attempt after 2 local failures.
            coding_advisor_memo_after = 2
            i += 1
        elif a == "--chat-template":
            chat_flag = True
            i += 1
        elif a == "--no-chat-template":
            chat_flag = False
            i += 1
        elif a in CONDITIONS:
            conditions.append(a)
            i += 1
        else:
            raise ValueError(
                f"unknown argument {a!r} "
                f"(conditions: {', '.join(CONDITIONS)})")
    conditions = conditions or list(CONDITIONS)
    for cond in conditions:
        coding_prompt_variant, coding_advisor_memo_after = \
            validate_coding_variant(coding_prompt_variant,
                                    coding_advisor_memo_after,
                                    condition=cond)
    chat_templates = {
        cond: resolve_chat_template(chat_flag, coder_path,
                                    env=env, condition=cond)
        for cond in conditions}
    return dict(
        category=category, task_name=task_name,
        coder_path=coder_path, out_path=out_path,
        conditions=conditions, chat_flag=chat_flag,
        coding_prompt_variant=coding_prompt_variant,
        coding_advisor_memo_after=coding_advisor_memo_after,
        chat_templates=chat_templates,
        chat_template=any(chat_templates.values()))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = list(sys.argv[1:] if argv is None else argv)
    if "--list" in args:
        for t in TASKS:
            print(f"{t.category:9s} {t.name} "
                  f"({len(t.subgoals)} subgoals)")
        for c in CONDITIONS:
            print(f"condition {c}: {CONDITION_INFO[c]}")
        print("coding prompt: Qwen ChatML by default for "
              "practical-v2 (and with --coder7b-path); raw for "
              "other conditions.  --chat-template / "
              "AIOS_CHAT_TEMPLATE=1 forces ChatML for all, "
              "--no-chat-template / =0 reproduces raw for all. "
              "Full run: python eval/run_practical.py "
              "practical-v2 --out practical_v2_full.json")
        print("coding variants (opt-in, default off): "
              "--coding-prompt-variant csv-hint (hint block "
              "in coding-csv-quoting prompt only); "
              "--coding-advisor-memo-after 2 / "
              "--coding-advisor-memo (scripted-oracle advisor "
              "memo into attempt 3 after 2 failures, "
              "upper-bound labelled, no extra attempt)")
        return 0
    try:
        opts = _parse_main_args(args)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    category = opts["category"]
    coder_path = opts["coder_path"]
    chat_templates = opts["chat_templates"]
    conditions = opts["conditions"]
    tasks = [t for t in TASKS
             if (category is None or t.category == category)
             and (opts["task_name"] is None
                  or t.name == opts["task_name"])]
    if not tasks:
        print("error: no tasks selected", file=sys.stderr)
        return 2
    from run_orchestra import MODELS, load
    coding_tasks = any(t.category == "coding" for t in tasks)
    if coder_path and category == "coding":
        # Coding-only run: Coder-7B fills every slot so the
        # 8GB GPU is not thrashing three resident models
        # (measured 484s/task with 3b+7b+coder at ngl=99).
        # Prompt shape is uniform here: with a coder path
        # every condition resolves the same way.
        coder = _load_local(
            coder_path,
            chat_template=chat_templates[conditions[0]])
        models = {"3b": coder, "7b": coder, "coder7b": coder}
    else:
        # Every other shape -- full mixed-category, GUI-only,
        # coding-only -- shares this wiring.  GUI slots are
        # swap-slot proxies (lazy: loaded on first call, so
        # coding-only practical-v2 never loads the GUI 3B/7B
        # at all).  The separate coding loader(s) join the
        # same-size SwapSlot when needed (_needs_coding_slot):
        # instantiated only on the first coding attempt that
        # routes to them, after releasing the GUI instance,
        # so residency never exceeds one 3B + one 7B
        # configuration.  With --no-chat-template and no
        # coder there is no coding slot and coding uses the
        # GUI loaders -- the exact raw shape.
        def load_coding(key):
            if coder_path and key == "7b":
                # Uniform shape with a coder path (see above);
                # raw coder keeps the raw stop list.
                return _load_local(
                    coder_path,
                    chat_template=chat_templates[conditions[0]])
            fname = MODELS[key][0]
            if not Path(fname).exists():
                # Only reachable when no GUI segment of this
                # size ran before coding (the full run stages/
                # downloads the GGUFs during the GUI
                # categories).  Fall back loudly rather than
                # crash; the prompt is still ChatML-wrapped
                # and stop-stripped, but generation keeps GUI
                # stops/max_tokens.
                print(f"warning: {fname} not staged; coding "
                      f"slot falls back to run_orchestra GUI "
                      f"loader (raw GUI stops)", flush=True)
                return load(key)
            # Instruct coding slot is only called when ChatML
            # is on for that condition: chat stops always.
            return _load_local(fname, chat_template=True)

        swaps = {}
        models = {}
        for key in ("3b", "7b"):
            swaps[key] = SwapSlot(
                {key: (lambda k=key: load(k)),
                 f"coding{key}": (lambda k=key: load_coding(k))},
                log=print)
            models[key] = swaps[key].model(key)
            if _needs_coding_slot(tasks, conditions, coder_path,
                                  chat_templates, key=key):
                models[f"coding{key}"] = swaps[key].model(
                    f"coding{key}")
    if coder_path:
        print(f"coding worker: Coder-7B from {coder_path} "
              "(explicit --coder7b-path; ChatML 1/4 vs 7B "
              "instruct ChatML 3/4 -- not the default)",
              flush=True)
    elif coding_tasks and any(chat_templates.values()):
        print("coding worker: 7B instruct via separate coding "
              "loader (chat stops, max_tokens 384, n_ctx "
              "4096; swap slot with GUI 7B, loaded only for "
              "coding)", flush=True)
    elif coding_tasks:
        print("coding worker: 7B instruct via GUI loader "
              "(raw completion shape)", flush=True)
    if coding_tasks:
        shapes = ", ".join(
            f"{cond}={'ChatML' if chat_templates[cond] else 'raw'}"
            for cond in conditions)
        print(f"coding prompt per condition: {shapes}",
              flush=True)
    if opts["coding_prompt_variant"] != "none":
        print("coding prompt variant: "
              f"{opts['coding_prompt_variant']} (hint block in "
              f"{CSV_HINT_TASK} prompt only; other tasks "
              "unchanged)", flush=True)
    if opts["coding_advisor_memo_after"] is not None:
        print("coding advisor memo: scripted-oracle memo "
              "injected after "
              f"{opts['coding_advisor_memo_after']} failed "
              "attempt(s), into the next attempt (no extra "
              "attempt; UPPER BOUND if injected)", flush=True)
    rows = run_practical(
        tasks, conditions, models,
        out_path=opts["out_path"],
        chat_template=chat_templates,
        coding_prompt_variant=opts["coding_prompt_variant"],
        coding_advisor_memo_after=(
            opts["coding_advisor_memo_after"]))
    print_summary(rows)
    print(f"FINAL practical done -> {opts['out_path']}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
