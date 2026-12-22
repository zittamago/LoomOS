#!/usr/bin/env python3
"""Tier 1 runner (dynabook, Fedora GNOME).

Per task: inter-task cleanup (close every known Tier1 app left
by the previous task, dialogs included, TERM then KILL, verified
against the raw window list) + editor draft/session reset
(kill editor, clear only draft/session files under its XDG
dirs, so a previous task's tab cannot restore into the next)
-> deterministic reset -> launch
app -> verify the snapshot carries only the target app (its
dialogs allowed) -> dump AT-SPI (raw + pruned, L1/L2 labels) ->
[model loop] -> collect backend state (gsettings + test-dir
files) -> score postcondition -> L1-L4 tag -> cleanup again, so
a dirty editor / save-confirm dialog cannot poison the next
task.  This is a dedicated benchmark desktop: cleanup terminates
the four Tier1 apps, never anything else.

Dry-run (default) only verifies reset, launch, dump, and scoring
plumbing; never claim task success from dry-run.

Model mode (--model) is the round-3 E2E concept brought in-tree:
aios.live.LiveCompositor over the live AT-SPI tree (do_action /
set_text_contents, n_actions>0 candidate preference, calc
set-expression expansion), the contained v3 gates + deterministic
rule layer (editor-save menu pattern, menu-open, calc sequence),
and a llama-server /completion callable as the operator model
(grammar passed through, cache_prompt for KV prefix reuse).
Verify is the task postcondition over backend state collected
live (gsettings / files / calc display from the snapshot), so a
premature done is rejected against reality, not the GUI claim.
Scaffold status: wiring is unit-tested with fakes; the live GI
provider still needs a dynabook run to call it verified.

Usage (graphical session env as in atspi_dump):
    python3 eval/run_tier1.py --dry-run [task-name ...]
    python3 eval/run_tier1.py --model \
        --llama-url http://127.0.0.1:8080 [task-name ...]
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import tier1_tasks as T  # noqa: E402
from toggle_funnel import ToggleFunnel, funnel_route  # noqa: E402
from aios.agent import default_chat_template  # noqa: E402
from aios.serialize import to_lines  # noqa: E402
from aios.verifier import verify_predicate  # noqa: E402

TESTDIR = T.TESTDIR  # absolute, expanded in tier1_tasks

# Contained v3 gates + rule layer, minus postcondition_commit_gate:
# its predicted simulation cannot run against a live desktop
# (deepcopy yields a mock clone, backend checks would read the
# real files pre-save).  Strong/family gates + backend verify
# carry the commit safety here.
MODEL_FLAGS = dict(
    batch=True, optimistic=False,
    gate_escape=True, commit_gate_until_progress=True,
    dedupe_batch=True, commit_loop_breaker=True,
    impossibility_precheck=True, strong_commit_gate=True,
    fail_containment=True, commit_family_gate=True,
    commit_rearm=True, rule_layer=True,
    # Live only: Enter after act/set/menu-open or in a
    # dialog/name field, one wait after act/key, alternating
    # key/wait breaker excludes both from the grammar.
    key_wait_containment=True,
    # MT-ChatML default; AIOS_CHAT_TEMPLATE=none for raw A/B.
    chat_template=default_chat_template())


def _load_packs():
    # AIOS_PACKS=<dir>: setup-probed knowledge packs (with-pack
    # condition).  Invalid packs are refused loudly by
    # validate_pack inside load_pack; absent env = no packs.
    d = os.environ.get("AIOS_PACKS", "")
    if not d or not os.path.isdir(d):
        return ()
    from aios.setup_pack import load_pack
    return tuple(load_pack(os.path.join(d, f))
                 for f in sorted(os.listdir(d))
                 if f.endswith(".json"))


def sh(cmd):
    # wl-copy forks a daemon inheriting captured pipes; capture
    # waits for EOF and hangs (unknown-C fonts reset).  A
    # timeout in a reset/collect command must not kill the run.
    try:
        if "wl-copy" in cmd:
            return subprocess.run(cmd, shell=True,
                                  stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL,
                                  text=True, timeout=10)
        return subprocess.run(cmd, shell=True, capture_output=True,
                              text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", "timeout")


def collect_state(app=None, display=""):
    """Backend state for scoring; app narrows the subprocess work
    (verify calls this per step in model mode)."""
    gs = {}
    if app in (None, "settings"):
        for schema, key in T.GSETTINGS_KEYS:
            r = sh(f"gsettings get {schema} {key}")
            gs[(schema, key)] = r.stdout.strip()
    files = {}
    if app in (None, "editor", "files"):
        for rel in T.FILES:
            p = os.path.join(TESTDIR, rel)
            if rel.endswith("/"):
                files[rel] = "" if os.path.isdir(p) else None
            else:
                try:
                    files[rel] = open(p, encoding="utf-8").read()
                except OSError:
                    files[rel] = None
    return {"gsettings": gs, "files": files, "display": display,
            "reset_done": True}


def display_from_snapshot(snapshot) -> str:
    """Calculator display value from a snapshot (numeric txt)."""
    values = [(n.value or "").strip() for n in snapshot.walk()
              if n.kind == "txt" and (n.value or "").strip()]
    numeric = [v for v in values
               if v.replace(".", "", 1).replace("-", "", 1).isdigit()]
    return numeric[-1] if numeric else (values[-1] if values else "")


def dump_labels(task):
    """(raw_labels, pruned_lines, stats) via atspi_dump machinery.

    Selects the task's window by app/title matcher (the launched
    app often does not take focus) and asks the dump to attempt
    AT-SPI grab_focus first.
    """
    import shlex
    out = "/tmp/tier1-atspi"
    cmd = (f"python3 {os.path.join(os.path.dirname(__file__), 'atspi_dump.py')}"
           f" --out {out}")
    if task.app_patterns:
        cmd += " --app " + shlex.quote(",".join(task.app_patterns))
    if task.title_patterns:
        cmd += " --window-title " + shlex.quote(
            ",".join(task.title_patterns))
    r = sh(cmd)
    lines = ""
    try:
        lines = open(out + ".lines.txt", encoding="utf-8").read()
    except OSError:
        pass
    raw = []
    try:
        raw = [n.get("name", "") for n in _walk(json.load(
            open(out + ".raw.json", encoding="utf-8")))]
    except Exception:
        pass
    return raw, lines, r.stdout.strip()


def _walk(node):
    if isinstance(node, dict):
        yield node
        for c in node.get("children") or ():
            yield from _walk(c)
    elif isinstance(node, list):
        for c in node:
            yield from _walk(c)


# ------------------------------------------------------- llama-server

def llama_request(prompt: str, grammar: str = "",
                  n_predict: int = 128) -> dict:
    """llama-server /completion body (pure, unit-tested).

    cache_prompt keeps the append-only transcript's KV prefix;
    temperature 0 for reproducible operator behaviour.
    """
    body = {"prompt": prompt, "n_predict": n_predict,
            "temperature": 0.0, "cache_prompt": True,
            "stop": ["<|im_end|>", "<|end|>"]}
    if grammar:
        body["grammar"] = grammar
    return body


def llama_content(payload) -> str:
    if isinstance(payload, (bytes, str)):
        payload = json.loads(payload)
    if isinstance(payload, dict):
        if payload.get("content") is not None:
            return str(payload["content"])
        choices = payload.get("choices") or []
        if choices:
            first = choices[0]
            return str(first.get("text")
                       or (first.get("message") or {}).get("content")
                       or "")
    raise ValueError(f"llama-server: no content in {payload!r:.200}")


def make_llama_model(base_url: str = "http://127.0.0.1:8080",
                     timeout: float = 120.0, opener=None):
    """model(prompt, grammar) -> str via llama-server /completion."""
    url = base_url.rstrip("/") + "/completion"

    def model(prompt: str, grammar: str = "") -> str:
        data = json.dumps(
            llama_request(prompt, grammar)).encode("utf-8")
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"})
        open_fn = opener or urllib.request.urlopen
        try:
            with open_fn(req, timeout=timeout) as resp:
                return llama_content(resp.read())
        except urllib.error.HTTPError as exc:
            # llama-server puts the actual reason (grammar parse
            # error, prompt too long, ...) in the response body;
            # a bare "HTTP Error 400" cost a full dynabook run
            # with no root cause.  Log body + grammar, then raise
            # with both so the result JSON carries the reason.
            try:
                body = exc.read().decode("utf-8", "replace")
            except Exception:
                body = "<unreadable body>"
            print(f"llama-server HTTP {exc.code} from {url}: "
                  f"{body.strip()}", file=sys.stderr)
            if grammar:
                print(f"grammar ({len(grammar)} chars):\n{grammar}",
                      file=sys.stderr)
            raise RuntimeError(
                f"llama-server HTTP {exc.code}: "
                f"{body.strip()[:500]}") from exc

    return model


# ------------------------------------------------------------ running

# Process to terminate so a task starts from exactly one window.
# Duplicate instances (live calc: two windows, kept=74, every
# label ambiguous, calc rule declining) poison the whole run.
#
# Residual audit 2026-12-19: this registry held only the four
# Tier1 apps and each unknown set added only its own apps, so
# windows from earlier sets (loupe/yelp ~23h, simple-scan,
# snapshot/showtime, Maps, tecla...) were never classified,
# never killed, and accumulated across sets -- cleanup only
# ever saw the current set's apps.  The registry therefore
# lists every benchmark app used by any set; runners may add
# more, never remove.  This is a dedicated benchmark desktop:
# periodic/no-window-info cleanup terminates all of these.
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "editor": "gnome-text-editor",
    "files": "nautilus",
    "calculator": "gnome-calculator",
    "zenity": "zenity",
    "epiphany": "epiphany",
    "sysmon": "gnome-system-monitor",
    "ptyxis": "ptyxis",
    "software": "gnome-software",
    "calendar": "gnome-calendar",
    "maps": "gnome-maps",
    "maps-service": "org.gnome.Maps",
    "snapshot": "snapshot",
    "showtime": "showtime",
    "boxes": "gnome-boxes",
    "contacts": "gnome-contacts",
    "papers": "papers",
    "loupe": "loupe",
    "clocks": "gnome-clocks",
    "weather": "gnome-weather",
    "characters": "gnome-characters",
    "baobab": "baobab",
    "yelp": "yelp",
    "tecla": "tecla",
    "simple-scan": "simple-scan",
    "seahorse": "seahorse",
    "fonts": "gnome-font-viewer",
    "libreoffice": "soffice.bin",
    "firefox": "firefox",
    "vivaldi": "vivaldi",
}


def _count_windows(window_counter):
    if window_counter is None:
        return None
    try:
        return int(window_counter())
    except Exception:
        return None


def close_duplicate_app_windows(task, window_counter=None,
                                attempts=2):
    """Terminate existing app instances; verify window count.

    Returns {before, after, terminated}.  ``window_counter``
    counts raw matching windows (LiveCompositor.
    matching_window_count); None means terminate unverified
    (dry-run has no live tree before launch).  pkill -f with an
    anchored pattern: comm is truncated at 15 chars, so
    pkill -x cannot match gnome-calculator/-control-center.
    """
    proc_name = APP_PROCESSES.get(task.app)
    before = _count_windows(window_counter)
    info = {"before": before, "after": before, "terminated": False}
    if not proc_name or before == 0:
        return info
    pattern = rf"(^|/){proc_name}( |$)"   # known-safe names
    for _ in range(max(1, attempts)):
        sh(f"pkill -f {shlex.quote(pattern)} || true")
        info["terminated"] = True
        time.sleep(0.5)
        info["after"] = _count_windows(window_counter)
        if info["after"] in (0, None):
            break
    return info


def _pkill_app(app_key, signal="TERM"):
    proc_name = APP_PROCESSES.get(app_key)
    if not proc_name:
        return False
    pattern = rf"(^|/){proc_name}( |$)"   # known-safe names
    sh(f"pkill -{signal} -f {shlex.quote(pattern)} || true")
    return True


# ------------------------------------------------ editor draft state
#
# src12: editor tasks contaminated each other through draft/
# session restore -- a previous task's unsaved tab came back in
# the next editor window, so the snapshot carried the wrong
# buffer (find-replace regressed ok->fail).  Killing the editor
# (cleanup_inter_task) is not enough: GNOME Text Editor
# restores drafts/session on next launch.  Reset therefore
# kills the editor and clears ONLY draft/session state files
# under its XDG data/config dirs, between tasks and before the
# fixture reset/launch.  Conservative by construction: paths
# must resolve inside ~/.local/share/gnome-text-editor or
# ~/.config/gnome-text-editor (or the XDG equivalents), only
# entries whose name starts with draft/session are touched,
# symlinks are never followed into a directory, and anything
# else in those dirs (settings, keybindings, ...) is left
# alone and reported as skipped if it looked draft-like.

EDITOR_APP_DIRS = ("gnome-text-editor",)
_DRAFT_SESSION_PREFIXES = ("draft", "session")


def editor_state_dirs(home=None, environ=None):
    """Candidate gnome-text-editor data/config dirs (existing
    or not), XDG-aware.  ``home`` overrides for tests."""
    env = os.environ if environ is None else environ
    if home is not None:
        data = os.path.join(home, ".local", "share")
        config = os.path.join(home, ".config")
    else:
        data = env.get("XDG_DATA_HOME") or os.path.expanduser(
            "~/.local/share")
        config = env.get("XDG_CONFIG_HOME") or os.path.expanduser(
            "~/.config")
    return [os.path.join(base, app)
            for base in (data, config)
            for app in EDITOR_APP_DIRS]


def clear_editor_draft_state(home=None, environ=None):
    """Remove draft/session files only; return a report dict.

    Files named draft*/session* directly in the app dir, and
    regular files directly inside a draft*/session* directory
    (one level, no recursion into subdirectories), are removed.
    Symlinked directories are skipped, never followed.
    """
    removed, skipped, errors = [], [], []
    for app_dir in editor_state_dirs(home=home, environ=environ):
        if os.path.islink(app_dir) or not os.path.isdir(app_dir):
            continue
        real_app = os.path.realpath(app_dir)
        try:
            entries = sorted(os.listdir(app_dir))
        except OSError as exc:
            errors.append(f"{app_dir}: {exc}")
            continue
        for entry in entries:
            if not entry.casefold().startswith(
                    _DRAFT_SESSION_PREFIXES):
                continue
            path = os.path.join(app_dir, entry)
            if os.path.islink(path):
                skipped.append(path)   # never follow links
                continue
            if os.path.isfile(path):
                targets = [path]
            elif os.path.isdir(path):
                try:
                    targets = [
                        os.path.join(path, child)
                        for child in sorted(os.listdir(path))]
                except OSError as exc:
                    errors.append(f"{path}: {exc}")
                    continue
            else:
                skipped.append(path)
                continue
            for target in targets:
                if os.path.islink(target) \
                        or not os.path.isfile(target):
                    skipped.append(target)
                    continue
                # Containment: the resolved file must stay
                # inside the app dir it was found in.
                if os.path.commonpath(
                        [real_app, os.path.realpath(target)]) \
                        != real_app:
                    skipped.append(target)
                    continue
                try:
                    os.remove(target)
                    removed.append(target)
                except OSError as exc:
                    errors.append(f"{target}: {exc}")
    return {"removed": removed, "skipped": skipped,
            "errors": errors}


def reset_editor_state(home=None, environ=None, killer=None,
                       sleeper=None):
    """Kill the editor, then clear its draft/session state.

    Kill first (TERM, then KILL): a live editor rewrites its
    session/draft files on exit, so clearing under a running
    editor does not stick.  ``killer(signal)``/``sleeper`` are
    injectable for tests; the default is the same anchored
    pkill cleanup_inter_task uses, editor only.
    """
    kill = killer or (lambda signal: _pkill_app("editor", signal))
    sleep = sleeper or time.sleep
    killed = []
    for signal in ("TERM", "KILL"):
        if kill(signal):
            killed.append(signal)
        sleep(0.3)
    report = clear_editor_draft_state(home=home, environ=environ)
    report["killed"] = killed
    return report


def known_app(info):
    """Tier1 app key for a raw window info dict, or None.

    Unknown windows (terminal, shell) are not contamination;
    only a previous Tier1 app left open is.
    """
    app = str(info.get("app") or "").casefold()
    title = str(info.get("title") or "").casefold()
    for key, patterns in T.APP_PATTERNS.items():
        for pat in patterns:
            pat = pat.casefold()
            if pat and (pat in app or pat in title):
                return key
    return None


def _same_process_keys(task):
    """App keys sharing the target's process (unknown-F:
    wellbeing/system/users are gnome-control-center, whose
    window classifies as "settings"; cleanup killed the
    target window as contamination)."""
    proc = APP_PROCESSES.get(getattr(task, "app", None))
    if not proc:
        return {getattr(task, "app", None)}
    return {k for k, v in APP_PROCESSES.items() if v == proc}


def verify_only_target_app(task, infos):
    """Snapshot/raw windows carry only the target app (+dialogs)."""
    infos = list(infos or ())
    same = _same_process_keys(task)
    extra = [i for i in infos
             if known_app(i) not in (None,) and known_app(i) not in same]
    target = [i for i in infos
              if known_app(i) == task.app or i.get("matched")
              or (i.get("save_confirm")
                  and known_app(i) in (None, task.app))]
    return {"only_target_app": bool(target) and not extra,
            "target_windows": len(target),
            "extra_windows": extra,
            "windows": infos}


def _safe_window_info(window_info):
    if window_info is None:
        return None
    try:
        return list(window_info())
    except Exception:
        return None


def _process_running(app_key):
    """True/False/None(unknown): anchored pgrep for the app."""
    proc_name = APP_PROCESSES.get(app_key)
    if not proc_name:
        return None
    pattern = rf"(^|/){proc_name}( |$)"
    r = sh(f"pgrep -f {shlex.quote(pattern)}")
    out = (getattr(r, "stdout", "") or "").strip()
    if out:
        return True
    return False if getattr(r, "returncode", 1) in (0, 1) else None


def window_cleanup_audit(window_info=None, apps=None):
    """Audit leftover known windows/processes (set CD).

    BZ/CA audit finding: cleanup trusted window_info
    classification alone -- a Settings window left on a
    sub-panel (title 共有), or a snapshot momentarily
    returning no candidates, read as verified_clean while
    the single-instance process (and its panel state)
    survived into the next task, and callers never checked
    verified_clean anyway.  The audit therefore cross-checks
    the process table for every known app (or ``apps``).
    """
    infos = _safe_window_info(window_info)
    keys = list(apps) if apps is not None else list(APP_PROCESSES)
    leftover_windows = [i for i in (infos or ())
                        if known_app(i) in keys]
    leftover_processes = [k for k in keys
                          if _process_running(k) is True]
    return {"windows": infos,
            "leftover_windows": leftover_windows,
            "leftover_processes": leftover_processes,
            "clean": not leftover_windows
            and not leftover_processes}


def cleanup_inter_task(task=None, window_counter=None,
                       window_info=None, include_target=True,
                       rounds=3):
    """Close previous Tier1 app windows/dialogs; verify clean.

    TERM first (apps may raise a save-confirm dialog and stay),
    then KILL whatever remains, retrying until the audit
    (windows + process table) is clean or ``rounds`` run out.
    With no live window list (dry-run before launch) all known
    Tier1 apps are terminated unverified.  With one, present
    apps plus -- when include_target -- the target app itself:
    a single-instance app (gnome-control-center) left on a
    sub-panel must die before relaunch even if window_info
    momentarily classifies nothing (set BZ leftover 共有
    panel started the next task).
    """
    infos_before = _safe_window_info(window_info)
    before = _count_windows(window_counter)
    if before is None and infos_before is not None:
        before = len(infos_before)
    if infos_before is None:
        apps = list(APP_PROCESSES)
    else:
        apps = sorted({known_app(i) for i in infos_before} - {None})
    if task is not None:
        same = _same_process_keys(task)
        if include_target:
            apps = sorted(set(apps) | (same & set(APP_PROCESSES)))
        else:
            apps = [a for a in apps if a not in same]
    info = {"before": before, "after": before,
            "terminated": [], "killed": [], "rounds": 0,
            "windows_before": infos_before,
            "windows_after": infos_before,
            "verified_clean": None, "audit": None}
    if not apps:
        info["verified_clean"] = infos_before is not None
        return info
    infos = infos_before
    for round_no in range(max(1, rounds)):
        info["rounds"] = round_no + 1
        signal = "TERM" if round_no == 0 else "KILL"
        for app_key in apps:
            if _pkill_app(app_key, signal):
                bucket = ("terminated" if signal == "TERM"
                          else "killed")
                if app_key not in info[bucket]:
                    info[bucket].append(app_key)
        time.sleep(0.5)
        infos = _safe_window_info(window_info)
        audit = window_cleanup_audit(
            window_info=(lambda: infos) if infos is not None
            else None, apps=apps)
        info["audit"] = audit
        if audit["clean"]:
            break
        # Narrow to what actually remains for the next round.
        remaining = sorted(
            {known_app(i) for i in audit["leftover_windows"]}
            | set(audit["leftover_processes"]))
        if remaining:
            apps = [a for a in remaining if a in APP_PROCESSES]
    info["windows_after"] = infos
    after = _count_windows(window_counter)
    if after is None and infos is not None:
        after = len(infos)
    info["after"] = after
    if info["audit"] is not None:
        info["verified_clean"] = bool(info["audit"]["clean"])
    elif after is not None:
        info["verified_clean"] = after == 0
    return info


def cleanup_until_clean(task=None, window_counter=None,
                        window_info=None, include_target=True,
                        attempts=2):
    """cleanup_inter_task, retried while not verified clean.

    Residual audit 2026-12-19: verified_clean was recorded but
    never checked, so a cleanup that failed to kill a leftover
    window silently poisoned the next task.  Retry the whole
    TERM/KILL cycle; the returned report carries ``attempts``
    and the final ``verified_clean`` for the result record.
    """
    info = cleanup_inter_task(
        task, window_counter=window_counter,
        window_info=window_info,
        include_target=include_target)
    done = 1
    while info.get("verified_clean") is False \
            and done < max(1, attempts):
        info = cleanup_inter_task(
            task, window_counter=window_counter,
            window_info=window_info,
            include_target=include_target)
        done += 1
    info["attempts"] = done
    return info


def periodic_cleanup(tasks_done, every=4, task=None,
                     window_info=None, force=False):
    """Periodic window cleanup between tasks (set CD).

    Per-task cleanup runs inside run_task; this is the belt
    over it for long sets: every ``every`` completed tasks
    (and when forced, e.g. set start/end) audit all known
    apps and clean whatever leaked, returning the audit +
    cleanup report, else None.  A leftover single-instance
    window otherwise compounds across a whole set.
    """
    if not force and (every <= 0 or tasks_done <= 0
                      or tasks_done % every):
        return None
    audit = window_cleanup_audit(window_info=window_info)
    cleanup = None
    if not audit["clean"]:
        cleanup = cleanup_inter_task(task, window_info=window_info)
    return {"tasks_done": tasks_done, "audit": audit,
            "cleanup": cleanup}


def _is_execution_error(exc_or_text) -> bool:
    """AT-SPI/live failure (L4), not a model outage."""
    from aios.actions import ActionError
    if isinstance(exc_or_text, ActionError):
        return True
    text = str(exc_or_text)
    return "live:" in text or "AT-SPI" in text


def _launch(task, probe):
    """Launch attempts until probe(raw_labels, lines) or exhausted.

    Deep-link first; if the target label never appears in the raw
    tree (renamed Settings panel id, app opened at overview),
    re-invoke with each fallback argv.  gnome-control-center is
    single-instance, so re-invoking navigates the existing window
    rather than stacking a second one; do not terminate between
    attempts or the window we need may close.
    """
    proc = None
    attempts = []
    raw_labels, lines, dump_stats = [], "", ""
    launch_used = None
    for argv in task.launches:
        proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        launch_used = argv
        attempts.append(list(argv))
        time.sleep(2.0)
        raw_labels, lines, dump_stats = probe()
        if T.probe_present(task, raw_labels):
            break
    return proc, launch_used, attempts, raw_labels, lines, dump_stats


def run_task(task, dry_run=True, model=None, live_factory=None,
             trajectory_callback=None):
    # Cleanup + editor draft/session reset BEFORE the fixture
    # reset: resetting files/gsettings under a still-open app
    # (or launching an editor that restores the previous
    # task's draft tab) is exactly the src12 contamination.
    live = None
    execution_error = False
    cleanup = {}
    only_target = None
    # Toggle arrival funnel over the whole run (set U):
    # raw -> pruned -> on_screen -> flip, observed on every
    # snapshot, not just launch.
    funnel = ToggleFunnel(
        getattr(task, "toggle_labels", ()) or task.labels)
    if dry_run:
        cleanup["before_launch"] = cleanup_until_clean(task)
        cleanup["editor_state_before"] = reset_editor_state()
        for cmd in task.reset:
            sh(cmd)
        duplicates = cleanup["before_launch"]
        proc, launch_used, attempts, raw_labels, lines, dump_stats = \
            _launch(task, lambda: dump_labels(task))
        window_count = sum(
            1 for line in lines.splitlines()
            if line.startswith("win ")
            and "保存しますか" not in line
            and "save changes" not in line.casefold())
        if window_count > 1:
            # Still duplicated after cleanup: terminate and
            # relaunch once, then re-verify the count.
            if proc is not None:
                proc.terminate()
            cleanup["before_launch"] = cleanup_until_clean(task)
            cleanup["editor_state_before"] = reset_editor_state()
            duplicates = cleanup["before_launch"]
            proc, launch_used, attempts2, raw_labels, lines, \
                dump_stats = _launch(task, lambda: dump_labels(task))
            attempts += attempts2
            window_count = sum(
                1 for line in lines.splitlines()
                if line.startswith("win ")
                and "保存しますか" not in line
                and "save changes" not in line.casefold())
        duplicates["window_count"] = window_count
        funnel.observe_raw_labels(raw_labels)
        funnel.observe_snapshot(lines)
        result = None
        acted_ok = reflected = False
        state = collect_state()
    else:
        if model is None:
            model = make_llama_model()
        if live_factory is None:
            from aios.live import AtspiProvider, LiveCompositor
            provider = AtspiProvider()
            # Destructive actuation only for the task that
            # explicitly names a file to trash (files-trash
            # rule); every other task keeps the gate closed.
            live_factory = lambda: LiveCompositor(  # noqa: E731
                provider, app=task.app_patterns,
                window_title=task.title_patterns,
                native_file_root=TESTDIR,
                allow_destructive=(
                    task.name == "files-trash-file"))
        live = live_factory()
        try:
            _orig_snapshot = live.snapshot

            def _funnel_snapshot(_orig=_orig_snapshot):
                snap = _orig()
                try:
                    funnel.observe(
                        snap, getattr(live, "_candidates", None))
                except Exception:
                    pass  # measurement must never break a run
                return snap

            live.snapshot = _funnel_snapshot
        except Exception:
            pass
        cleanup["before_launch"] = cleanup_until_clean(
            task, window_counter=live.matching_window_count,
            window_info=live.window_info)
        cleanup["editor_state_before"] = reset_editor_state()
        for cmd in task.reset:
            sh(cmd)
        duplicates = cleanup["before_launch"]

        def probe():
            try:
                snap = live.refresh()
            except Exception as exc:
                # AT-SPI read failure is L4 material for the
                # agent's error injection, not a runner crash.
                return [], "", f"live probe failed: {exc}"
            return live.raw_labels(), to_lines(snap), \
                f"live kept={sum(1 for _ in snap.walk())}"

        proc, launch_used, attempts, raw_labels, lines, dump_stats = \
            _launch(task, probe)
        window_count = _count_windows(live.matching_window_count)
        if window_count is not None and window_count > 1:
            if proc is not None:
                proc.terminate()
            cleanup["before_launch"] = cleanup_until_clean(
                task, window_counter=live.matching_window_count,
                window_info=live.window_info)
            cleanup["editor_state_before"] = reset_editor_state()
            duplicates = cleanup["before_launch"]
            proc, launch_used, attempts2, raw_labels, lines, \
                dump_stats = _launch(task, probe)
            attempts += attempts2
            window_count = _count_windows(
                live.matching_window_count)
        duplicates["window_count"] = window_count
        # Verify the snapshot carries only the target app (its
        # dialogs allowed); a previous app still open is cleaned
        # and re-verified before the model ever sees the screen.
        only_target = verify_only_target_app(
            task, _safe_window_info(live.window_info))
        if only_target["extra_windows"]:
            cleanup["post_launch"] = cleanup_until_clean(
                task, window_info=live.window_info,
                include_target=False)
            raw_labels, lines, dump_stats = probe()
            only_target = verify_only_target_app(
                task, _safe_window_info(live.window_info))
        cleanup["only_target_app"] = only_target
        from aios.agent import run_task as agent_run
        try:
            result = agent_run(
                live, task.prompt, model,
                max_steps=task.max_steps,
                verify=lambda snap: task.check(collect_state(
                    app=task.app,
                    display=display_from_snapshot(snap))),
                trajectory_callback=trajectory_callback,
                packs=_load_packs(), **MODEL_FLAGS)
        except Exception as exc:
            # AT-SPI/live failures are execution (L4); only a
            # model transport failure is model-unavailable.
            if proc is not None:
                proc.terminate()
            cleanup["after_task"] = cleanup_until_clean(
                task, window_counter=live.matching_window_count,
                window_info=live.window_info)
            cleanup["editor_state_after"] = reset_editor_state()
            return {"task": task.name, "app": task.app, "ok": False,
                    "tag": "L4-execution" if _is_execution_error(exc)
                    else "model-unavailable",
                    "error": f"{type(exc).__name__}: {exc}",
                    "launch_used": list(launch_used)
                    if launch_used else None,
                    "launch_attempts": attempts, "dry_run": False,
                    "dump": dump_stats,
                    "duplicate_windows": duplicates,
                    "inter_task_cleanup": cleanup,
                    "only_target_app": bool(
                        only_target
                        and only_target["only_target_app"]),
                    "target_in_raw": T.probe_present(task, raw_labels),
                    "target_in_pruned": T.probe_present(task, lines),
                    "toggle_funnel": funnel.result(False, "gui")}
        # acted_ok proxy: the operator claimed done.  A loop/fail
        # ending is a decision failure (L3) even if it pressed
        # buttons; done-but-not-reflected is execution (L4).
        acted_ok = bool(result.done)
        execution_error = any(_is_execution_error(e)
                              for e in result.errors)
        try:
            display = display_from_snapshot(live.snapshot())
        except Exception:
            display = ""
            execution_error = True
        state = collect_state(app=task.app, display=display)
        reflected = bool(task.check(state))
    verdict = verify_predicate(lambda: task.check(state),
                               f"tier1:{task.name}",
                               "postcondition not met")
    ok = verdict.ok
    if ok:
        tag = "ok"
    elif execution_error and T.probe_present(task, raw_labels) \
            and T.probe_present(task, lines):
        # Target was observable and actionable; the actuator /
        # AT-SPI layer failed.  That is L4, not L3/model-down.
        tag = "L4-execution"
    else:
        tag = T.attribute(task, raw_labels, lines,
                          acted_ok, reflected)
    if proc is not None:
        proc.terminate()
    if live is not None:
        cleanup["after_task"] = cleanup_until_clean(
            task, window_counter=live.matching_window_count,
            window_info=live.window_info)
    else:
        cleanup["after_task"] = cleanup_until_clean(task)
    # Between tasks: no draft/session survives into the next
    # editor launch, whichever app runs next.
    cleanup["editor_state_after"] = reset_editor_state()
    out = {"task": task.name, "app": task.app, "ok": ok, "tag": tag,
           "verdict": verdict.to_dict(),
           "launch_used": list(launch_used) if launch_used else None,
           "launch_attempts": attempts,
           "dry_run": dry_run, "dump": dump_stats,
           "duplicate_windows": duplicates,
           "inter_task_cleanup": cleanup,
           "only_target_app": bool(
               only_target and only_target["only_target_app"]),
           "target_in_raw": T.probe_present(task, raw_labels),
           "target_in_pruned": T.probe_present(task, lines),
           "toggle_funnel": funnel.result(
               ok,
               funnel_route(
                   getattr(result, "rule_names", None),
                   getattr(result, "history", None))
               if result is not None else "")}
    if result is not None:
        out.update({
            "done": result.done, "failed": result.failed,
            "summary": result.summary, "steps": result.steps,
            "decodes": result.decodes,
            "rule_steps": result.rule_steps,
            "rule_names": result.rule_names,
            "history": result.history, "errors": result.errors,
            "model_ms": round(result.model_ms, 1)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="plumbing only (default without --model)")
    ap.add_argument("--model", action="store_true",
                    help="contained operator + live AT-SPI loop")
    ap.add_argument("--llama-url", default="http://127.0.0.1:8080")
    ap.add_argument("--trajectory", default=None,
                    help="append trajectory JSONL to this path")
    ap.add_argument("tasks", nargs="*")
    args = ap.parse_args()
    tasks = [t for t in T.TASKS if not args.tasks or t.name in args.tasks]
    model = make_llama_model(args.llama_url) if args.model else None
    writer = None
    if args.trajectory:
        from aios.trajectory import TrajectoryWriter
        writer = TrajectoryWriter(args.trajectory, append=True)
    try:
        for t in tasks:
            print(json.dumps(
                run_task(t, dry_run=not args.model, model=model,
                         trajectory_callback=writer),
                ensure_ascii=False), flush=True)
    finally:
        if writer is not None:
            writer.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
