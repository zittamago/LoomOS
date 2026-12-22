"""Cheap arrival probes + isolated lightweight exploration.

Gemini explore review (2026-12-18) ordering: before any full BFS,
(1) fix actionability (live.py), (2) add cheap arrival probes --
static org.gtk.Actions / org.gtk.Menus fetch, Ctrl+, / hamburger /
search-bar detection, AT-SPI offscreen scan -- and only then
(3) depth 2-3 lightweight exploration in isolation
(dbus-run-session + network namespace + disposable HOME), because
a disposable profile alone does not stop single-instance apps from
reaching the main window over the existing session bus, and does
not stop network side effects (update checks, OAuth, sync).

Everything here is pure / declarative: parsers take already-fetched
D-Bus payloads (plain Python structures as Gio returns them),
candidate detection takes snapshot-like nodes, and the isolation
builder returns argv + env without executing anything.  The live
fetch/launch wiring lives in eval/probe_arrival.py (dynabook).

Safety: candidates whose label is destructive/committing (explore
vocabulary) or whose action id reads as destructive are marked
unsafe and never recommended; shortcut candidates are recorded as
knowledge, not blindly pressed (Gemini: unverified shortcut
keystrokes are dangerous -- Ctrl+, is the one standard exception
already measured in the preferences-arrival rule).
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

from .explore import RouteStep, explore, is_blocked_label
from .setup_pack import GtkActionRule

# ------------------------------------------------------------ candidates

@dataclass(frozen=True)
class ArrivalCandidate:
    """One cheap way to reach more of an app, probe-verified or not."""
    label: str
    kind: str          # preferences|menu|search|shortcut|offscreen|action
    source: str        # gtk-actions|gtk-menus|snapshot|offscreen|standard
    action_id: str = ""   # e.g. "app.preferences" when known
    safe: bool = True     # False = destructive/commit, never press
    detail: str = ""


_DESTRUCTIVE_ACTION = re.compile(
    r"delete|remove|trash|reset|quit|logout|sign-out|send|submit|"
    r"purchase|buy|pay|uninstall|format|clear-all|empty",
    re.IGNORECASE)

_PREFS_LABEL = re.compile(
    r"^(preferences|settings|環境設定|設定|オプション|options|"
    r"プロファイルを編集|edit profile|プロファイル設定|"
    r"profile settings)"
    r"(\.\.\.|…)?$",
    re.IGNORECASE)
_HAMBURGER_LABEL = re.compile(
    r"main menu|メインメニュー|primary menu|application menu|"
    r"アプリケーションメニュー|^\s*[☰≡]\s*$",
    re.IGNORECASE)
_SEARCH_LABEL = re.compile(r"search|検索|find|絞り込み", re.IGNORECASE)


def _candidate(label, kind, source, action_id="", detail=""):
    label = " ".join(str(label or "").split())
    safe = bool(label) and not is_blocked_label(label) and \
        not _DESTRUCTIVE_ACTION.search(action_id or "")
    return ArrivalCandidate(label, kind, source, action_id, safe, detail)


# ------------------------------------------------- org.gtk.Actions parse
# Gio: org.gtk.Actions.DescribeAll -> a{s(bgav)} :
#   {action_name: (enabled, parameter_type_signature, [state...])}
# Describe(name) -> (bgav).  Action names are unprefixed on the
# object ("preferences"); the full id adds the scope prefix the
# caller knows ("app." / "win.").

def parse_gtk_actions(describe_all, scope="app"):
    """DescribeAll payload -> ArrivalCandidate tuple.

    Only enabled actions become candidates; preferences/settings
    actions are kind=preferences, the rest kind=action.  Disabled
    or destructive actions are returned marked unsafe/absent:
    disabled ones are dropped (context-dependent UI the empty
    profile cannot see -- recorded by omission), destructive ones
    are kept with safe=False so callers can audit what was skipped.
    """
    out = []
    if not isinstance(describe_all, dict):
        return ()
    for name in sorted(describe_all):
        desc = describe_all[name]
        enabled = True
        if isinstance(desc, (tuple, list)) and desc:
            enabled = bool(desc[0])
        if not enabled:
            continue
        full = f"{scope}.{name}" if scope else str(name)
        kind = "preferences" if re.search(
            r"preferences|settings|options", str(name), re.I) else "action"
        out.append(_candidate(str(name), kind, "gtk-actions", full))
    return tuple(out)


# --------------------------------------------------- org.gtk.Menus parse
# Gio: org.gtk.Menus.Start([ids]) -> (a{uaa{sv}}, ...) where each
# menu is a list of sections, each section a list of items, each
# item a dict of attributes: label / action / target / submenu /
# section.  Labels carry mnemonics ("_Preferences", "設定(_P)").

def _clean_menu_label(label):
    label = str(label or "")
    label = re.sub(r"\(_[A-Za-z0-9]\)", "", label)   # ja mnemonic suffix
    label = label.replace("_", "")                    # en mnemonic mark
    return " ".join(label.split()).strip()


def parse_gtk_menus(menus):
    """Menus payload -> ArrivalCandidate tuple (flattened, deduped).

    Accepts the Start() dict {menu_id: [section, ...]} or a bare
    list of sections.  Items with a submenu/section link and no
    action are kind=menu (open-only); labelled action items keep
    their action id.  This is the static map: it reveals the
    preferences entry and menu structure without pressing anything.
    """
    sections = []
    if isinstance(menus, dict):
        for menu in menus.values():
            if isinstance(menu, (list, tuple)):
                sections.extend(menu)
    elif isinstance(menus, (list, tuple)):
        sections = list(menus)
    out, seen = [], set()
    for section in sections:
        if not isinstance(section, (list, tuple)):
            continue
        for item in section:
            if not isinstance(item, dict):
                continue
            label = _clean_menu_label(item.get("label", ""))
            if not label:
                continue
            action = str(item.get("action", "") or "")
            if "submenu" in item or "section" in item:
                kind = "menu"
            elif _PREFS_LABEL.match(label):
                kind = "preferences"
            elif _SEARCH_LABEL.search(label):
                kind = "search"
            else:
                kind = "action"
            cand = _candidate(label, kind, "gtk-menus", action)
            key = (cand.label, cand.kind, cand.action_id)
            if key not in seen:
                seen.add(key)
                out.append(cand)
    return tuple(out)


# ---------------------------------------------- snapshot cheap detection

def cheap_snapshot_candidates(nodes):
    """Hamburger / preferences / search entries visible right now.

    ``nodes`` are snapshot-like objects/dicts with label/name, kind
    or role, and optionally states.  Also emits the one standard
    shortcut candidate (Ctrl+,) when a window is present: it is
    recorded knowledge with detail, and the existing measured
    preferences-arrival rule decides whether to press it.
    """
    out, seen = [], set()

    def add(cand):
        key = (cand.label, cand.kind, cand.source)
        if cand.label and key not in seen:
            seen.add(key)
            out.append(cand)

    has_window = False
    for n in nodes or ():
        if isinstance(n, dict):
            label = n.get("label") or n.get("name") or ""
            kind = n.get("kind") or n.get("role") or ""
        else:
            label = getattr(n, "label", "") or getattr(n, "name", "")
            kind = getattr(n, "kind", "") or getattr(n, "role", "")
        label = " ".join(str(label).split())
        if kind in ("win", "window", "frame", "dialog"):
            has_window = True
        if not label:
            continue
        if _HAMBURGER_LABEL.search(label):
            add(_candidate(label, "menu", "snapshot",
                           detail="hamburger"))
        elif _PREFS_LABEL.match(label):
            add(_candidate(label, "preferences", "snapshot"))
        elif _SEARCH_LABEL.search(label) and kind in (
                "txt", "entry", "search entry", "btn", "button",
                "toggle button"):
            add(_candidate(label, "search", "snapshot"))
    if has_window:
        add(ArrivalCandidate(
            "Preferences shortcut", "shortcut", "standard",
            action_id="ctrl+comma", safe=True,
            detail="Ctrl+, (standard GTK preferences shortcut; "
                   "press only via measured arrival rule)"))
    return tuple(out)


def offscreen_candidates(raw_nodes):
    """AT-SPI offscreen scan: labelled nodes present but not SHOWING.

    Reveals scroll-below-fold rows and hidden panels without
    scrolling.  ``raw_nodes`` are dump dicts with name/role/states.
    Returns candidates (kind=offscreen) for stateful-looking rows
    only -- toggles/checks/entries the runtime could target after
    a scroll/reveal -- never a press recommendation by itself.
    """
    out, seen = [], set()
    for n in raw_nodes or ():
        if not isinstance(n, dict):
            continue
        label = " ".join(str(n.get("name") or "").split())
        role = str(n.get("role") or "").lower()
        states = {str(s).lower() for s in n.get("states") or ()}
        if not label or "showing" in states:
            continue
        if role not in ("check box", "toggle button", "switch",
                        "entry", "combo box", "radio button",
                        "list item", "table cell"):
            continue
        if label in seen:
            continue
        seen.add(label)
        out.append(_candidate(label, "offscreen", "offscreen",
                              detail=f"role={role} not-showing"))
    return tuple(out)


def merge_candidates(*groups):
    """Dedupe candidates across sources, safe ones first."""
    seen, out = set(), []
    for group in groups:
        for c in group or ():
            key = (c.label.casefold(), c.kind)
            if key in seen:
                continue
            seen.add(key)
            out.append(c)
    return tuple(sorted(out, key=lambda c: (not c.safe, c.kind,
                                             c.label.casefold())))


# ------------------------------------------------------------ isolation

def isolation_command(argv, home, *, network=True, session=True):
    """Wrap an app argv for isolated exploration.

    Returns (argv_list, env_dict).  Disposable HOME alone is not
    isolation (Gemini): dbus-run-session gives a private session
    bus so single-instance apps cannot reach the main window, and
    bwrap --unshare-net drops the network (update checks / OAuth / sync).
    Wayland/AT-SPI still work: the display socket is reached via
    XDG_RUNTIME_DIR, which is preserved, and the AT-SPI registry
    lives on the private bus where the probe also runs.

    Refuses shell strings: argv must be a list of plain strings.
    """
    if isinstance(argv, (str, bytes)) or not argv or \
            not all(isinstance(a, str) and a for a in argv):
        raise ValueError("argv must be a non-empty list of strings")
    if not home or not os.path.isabs(home):
        raise ValueError("home must be an absolute disposable path")
    env = {
        "HOME": home,
        "XDG_CONFIG_HOME": os.path.join(home, ".config"),
        "XDG_DATA_HOME": os.path.join(home, ".local", "share"),
        "XDG_CACHE_HOME": os.path.join(home, ".cache"),
        # Keep the compositor + runtime dir of the real session;
        # only the bus and network are cut.
        "GTK_A11Y": "atspi",
    }
    cmd = list(argv)
    if network:
        # bwrap --unshare-net, not unshare -n: dynabook probe
        # 2026-12-18 showed plain unshare -n is not permitted
        # (no CAP_SYS_ADMIN), while bwrap and unshare -rn work.
        # bwrap keeps the real uid, so the disposable HOME and
        # Wayland socket stay accessible.
        cmd = ["bwrap", "--unshare-net", "--bind", "/", "/",
               "--dev-bind", "/dev", "/dev", "--"] + cmd
    if session:
        cmd = ["dbus-run-session", "--"] + cmd
    return cmd, env


# ------------------------------------------------- lightweight exploration

@dataclass(frozen=True)
class LightweightResult:
    result: object          # explore.ExplorationResult
    depth: int
    elapsed_s: float
    budget_s: float
    over_budget: bool


def explore_lightweight(driver, *, max_depth=3, max_steps=60,
                        budget_s=60.0, clock=time.monotonic,
                        seeds=()):
    """Depth 2-3 open-only exploration with a wall-clock budget.

    Gemini: full BFS is the expensive last resort; lightweight
    depth 2-3 with structural visited-dedupe (explore.py) and a
    30-60s/app budget is the measured shape.  Depth is clamped to
    [2, 3] -- deeper walks belong to a later, separately measured
    step.  Elapsed time is reported, never hidden; the step budget
    is the hard stop inside explore().
    """
    depth = max(2, min(3, int(max_depth)))
    start = clock()
    result = explore(driver, max_depth=depth, max_steps=max_steps,
                     seeds=seeds)
    elapsed = clock() - start
    return LightweightResult(result, depth, elapsed, budget_s,
                             elapsed > budget_s)


# ------------------------------------------------------------ seed steps

def seed_steps(candidates):
    """Cheap-probe candidates -> exploration seed RouteSteps.

    Set AS: AR main-window BFS learned ~nothing because the
    pressable nodes that open preferences are absent/hidden
    behind the hamburger.  The cheap static fetch already
    knows app.preferences exists; seed exploration by
    activating it (driver.seed_act) and walking the dialog it
    reveals.  Only safe preferences-family gtk-actions seed;
    hamburger/menu candidates stay ordinary explorable nodes
    (focus-press in the live driver), shortcuts are never
    seeded blind.
    """
    out, seen = [], set()
    for c in candidates or ():
        if not c.safe or c.kind != "preferences":
            continue
        if c.action_id not in ("app.preferences", "app.settings",
                               "app.options"):
            continue
        if c.action_id in seen:
            continue
        seen.add(c.action_id)
        out.append(RouteStep(c.action_id, "gtk-action"))
    return tuple(out)


def gtk_action_rules(candidates, result, bus_name, object_path,
                     window=""):
    """Seed transitions -> pack GtkActionRule tuple.

    Reveals come from the probe-verified seed transition
    (activation actually opened a screen with those labels);
    a candidate whose seed revealed nothing is still recorded
    with empty reveals -- runtime arrival only needs the
    action, reveals are navigation knowledge.
    """
    reveals_by_action = {}
    for t in getattr(result, "transitions", ()):
        if t.trigger_kind == "gtk-action":
            reveals_by_action[t.trigger_label] = tuple(t.reveals)[:64]
    out = []
    for step in seed_steps(candidates):
        if not bus_name or not object_path:
            continue
        out.append(GtkActionRule(
            action_id=step.label, bus_name=bus_name,
            object_path=object_path, label="preferences",
            reveals=reveals_by_action.get(step.label, ()),
            window=window))
    return tuple(out)
