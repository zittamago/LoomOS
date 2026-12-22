"""Active exploration prototype: learn an app's arrival map at setup time.

Design: EXPLORE-SEARCH-DESIGN-20261218.md, part A.  Static probing
(setup_probe) inventories what is on the first screen; it cannot learn
*how to reach* a preferences subpage.  This module walks the app's
screen-transition graph with a breadth-first, open-only policy and
records probe-verified routes (trigger sequences) to every label it
reaches.  The routes are declarative data: they convert to the
existing setup_pack TransitionRule shape and can be baked into a
Pattern pack, then replayed deterministically at runtime with zero
model decodes.

Safety contract (the whole point of the exercise):

- Only open-only kinds are ever pressed (menu / tab / sidebar /
  dialog-open / preferences entry / subpage / link / scroll).
  A plain button is pressed only when its label reads as navigation
  (設定 / 詳細 / 表示 / preferences / view / ...).
- Destructive or committing labels (削除 / 初期化 / 送信 / 購入 /
  ログアウト / 保存 / delete / reset / send / buy / log out / save
  ...) are never pressed, whatever their kind.  The vocabulary
  extends aios.atspi's destructive regex; it is duplicated here on
  purpose so exploration stays stricter than runtime operation and
  does not import the AT-SPI layer.
- Stateful nodes (toggle / check / text / select) are never pressed:
  exploration opens and looks, it does not change values.
- If pressing a trigger nevertheless changes the state of a node
  that was already on screen, the branch is pruned, the incident is
  recorded, the app is restarted, and nothing from that branch is
  recorded as a route (probe-verified principle: no guessed routes).
- Depth and total-step budgets bound the walk; hitting the budget
  is reported (``truncated``), never silently exceeded.

The driver is abstract (ExploreDriver protocol).  This prototype is
exercised against MockExploreApp, an in-memory multi-screen app.
Wiring a real AT-SPI driver (snapshot from aios.atspi, act via the
existing action layer, disposable HOME/profile, settle waits) is the
remaining work before dynabook measurement; nothing here touches a
real app.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Optional, Protocol, runtime_checkable

from .setup_pack import TransitionRule

# ---------------------------------------------------------------- nodes

# Kinds whose press only opens/reveals something.  "scr" is scrolling:
# view-only, reveals rows below the fold.
OPEN_ONLY_KINDS = frozenset({
    "menu", "tab", "sidebar", "dialog-open", "preferences",
    "subpage", "lnk", "scr",
})

# Kinds carrying a value exploration must never change.
STATEFUL_KINDS = frozenset({"toggle", "chk", "txt", "sel"})

# Destructive / committing label vocabulary (ja/en).  Superset of
# aios.atspi._DESTRUCTIVE: exploration has no confirmation gate and
# no user watching, so commit-family labels (保存/save/適用/apply)
# and account/money actions are blocked too.
_BLOCKED_LABEL = re.compile(
    r"delete|remove|erase|discard|reset|factory|uninstall|format|"
    r"send|submit|purchase|buy|pay|checkout|log\s*out|sign\s*out|"
    r"empty\s+trash|move\s+to\s+trash|send\s+to\s+trash|move\s+to\s+rubbish|\brubbish\s+bin\b|clear\s+all|"
    r"削除|消去|破棄|初期化|リセット|アンインストール|フォーマット|"
    r"送信|購入|支払|ログアウト|サインアウト|全消去|"
    r"ゴミ箱を空|ゴミ箱へ|ゴミ箱に|"
    r"\bsave\b|\bapply\b|保存|適用|確定",
    re.IGNORECASE)

# Settings-subpage navigation rows that merely mention trash open a
# read-only panel (same exemption as aios.atspi); real trash actions
# above stay blocked.
_BLOCKED_NAV_EXEMPT = re.compile(
    r"(?:ファイルの)?履歴とゴミ箱|file\s+history\s*&\s*trash",
    re.IGNORECASE)

# A plain button is exploration-safe only if its label reads as
# navigation.  Unknown buttons are left alone.
_NAV_BUTTON_LABEL = re.compile(
    r"設定|環境設定|詳細|表示|開く|一覧|戻る|次へ|"
    r"preferences|settings|details|view|open|show|more|browse|"
    r"…|\.\.\.",
    re.IGNORECASE)

_SEARCH_LABEL = re.compile(r"検索|search|find", re.IGNORECASE)


def is_blocked_label(label: str) -> bool:
    """True if exploration must never press a node with this label."""
    if _BLOCKED_NAV_EXEMPT.search(label) and not re.search(
            r"delete|remove|erase|discard|削除|消去|破棄|初期化|"
            r"ゴミ箱へ|ゴミ箱に|ゴミ箱を空|empty\s+trash|"
            r"move\s+to\s+trash|send\s+to\s+trash|move\s+to\s+rubbish", label, re.IGNORECASE):
        return False
    return bool(_BLOCKED_LABEL.search(label))


@dataclass(frozen=True)
class ExploreNode:
    """One snapshot node as exploration sees it.

    ``state`` carries the value of stateful kinds ("on"/"off" for a
    toggle, current text/value otherwise); it is only ever compared,
    never set.  Identity across snapshots is (label, kind): node ids
    are not stable across screens, labels are what routes record.
    """
    label: str
    kind: str
    pressable: bool = True
    enabled: bool = True
    state: str = ""
    window: str = ""   # owning top-level window title/role (set AS:
                       # popover/dialog is a separate screen)

    @property
    def key(self) -> tuple:
        return (self.label, self.kind)


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    stage: int          # 1 safety, 2 kind/phase, 3 label; 0 = allowed
    reason: str = ""

def gate_decision(node: ExploreNode, phase: int = 1) -> GateDecision:
    """S4: explicit 3-stage safety gate; later stages never override
    earlier ones. Stage1 destructive/stateful, stage2 kind/phase
    (phase1 generates no menu candidates), stage3 nav-label for btn."""
    if is_blocked_label(node.label):
        return GateDecision(False, 1, "blocked-label")
    if node.kind in STATEFUL_KINDS:
        return GateDecision(False, 1, "stateful-kind")
    if not node.pressable or not node.enabled or not node.label.strip():
        return GateDecision(False, 2, "not-pressable")
    if phase == 1 and node.kind in ("menu", "menu-item"):
        return GateDecision(False, 2, "phase1-menu")
    if node.kind in OPEN_ONLY_KINDS or node.kind in ("menu-item","list-item","page-tab"):
        return GateDecision(True, 0, "open-only")
    if node.kind == "btn":
        if _NAV_BUTTON_LABEL.search(node.label):
            return GateDecision(True, 0, "nav-btn")
        return GateDecision(False, 3, "unknown-btn")
    return GateDecision(False, 2, "kind-not-open")

def is_explorable(node: ExploreNode, phase: int = 0) -> bool:
    """Open-only policy: may exploration press this node?"""
    return gate_decision(node, phase=phase).allowed

def snapshot_to_explore_nodes(snapshot) -> tuple:
    """S8 observation unify: exploration sees exactly the runtime
    convert() Snapshot nodes (same kind/pressable), nothing else."""
    out=[]
    def walk(node, window=""):
        kind=node.kind
        if kind=="win": window=node.label or window
        out.append(ExploreNode(label=node.label or "", kind=kind,
            pressable=bool(getattr(node,"pressable",False)),
            enabled=bool(getattr(node,"enabled",True)),
            state=("on" if getattr(node,"checked",None) else "off")
                  if kind=="chk" else str(getattr(node,"value","") or ""),
            window=window))
        for c in getattr(node,"children",()) or (): walk(c, window)
    for w in getattr(snapshot,"windows",()) or (): walk(w)
    return tuple(out)

def row_inventory_diff(raw_labels, snapshot) -> tuple:
    """Labels in raw candidates but pruned from Snapshot:
    present_not_pressable(pruned), never absent (spec 4.1-3)."""
    seen={n.label for n in snapshot_to_explore_nodes(snapshot) if n.label}
    return tuple(sorted({l for l in raw_labels if l and l not in seen}))

def guided_explore(driver, *, targets=(), max_steps=60, max_depth=4,
                   phase=0):
    """S6 guided core: best-first by explore_score, explicit stack
    via restart+replay, coverage stop when all targets observed,
    incident prune on state change. Old explore() BFS remains."""
    from .explore_score import (FrontierCandidate, PageMaterial,
        ScoreContext, sort_frontier)
    targets=tuple(targets); found={}; incidents=[]; presses=0
    visited_screens=set(); frontier=[()]  # routes to expand
    screens=0
    while frontier and presses<max_steps:
        if targets and all(t in found for t in targets): break
        route=frontier.pop(0)
        driver.restart()
        ok=True
        for step in route:
            nodes=driver.snapshot()
            match=[n for n in nodes if n.label==step[0] and n.kind==step[1]]
            if not match: ok=False; break
            driver.act(match[0]); presses+=1
        if not ok: continue
        nodes=driver.snapshot(); screens+=1
        sig=_screen_signature(nodes)
        for n in nodes:
            if n.label in targets and n.label not in found:
                found[n.label]=route
        if sig in visited_screens and route: continue
        visited_screens.add(sig)
        if len(route)>=max_depth: continue
        ctx=ScoreContext(pages=(PageMaterial("target",
            row_labels=tuple(t for t in targets if t not in found)),),
            unresolved_row_labels=frozenset(
                t for t in targets if t not in found), phase=phase)
        cands=[FrontierCandidate(n.label,n.kind,depth=len(route)+1)
               for n in nodes if is_explorable(n,phase=phase)
               and n.label not in [r[0] for r in route]]
        ranked=sort_frontier(cands,ctx)
        by_label={}
        for n in nodes: by_label.setdefault((n.label,n.kind),n)
        new_routes=[]
        for c in ranked:
            node=by_label.get((c.label,c.kind))
            if node is None: continue
            driver.act(node); presses+=1
            after=driver.snapshot()
            changed=_state_changes(nodes,after)
            if changed:
                incidents.append(Incident(node.label,node.kind,changed))
                continue
            new_routes.append(route+((node.label,node.kind),))
            if presses>=max_steps: break
        frontier=new_routes+frontier
    return {"found":found,"incidents":tuple(incidents),
            "presses":presses,"screens":screens,
            "truncated": bool(frontier and presses>=max_steps),
            "coverage": (len(found)/len(targets) if targets else 1.0)}



# ---------------------------------------------------------------- driver

@runtime_checkable
class ExploreDriver(Protocol):
    """What exploration needs from an app, nothing more.

    A real driver wraps AT-SPI: snapshot() from the semantic tree,
    act() through the existing typed-action layer, back() as
    Esc/back navigation, restart() as relaunch under a disposable
    profile.  act() receives the node as seen in the last snapshot;
    the driver resolves it against the live tree.
    """

    def snapshot(self) -> tuple:
        """Current screen as a tuple of ExploreNode."""
        ...

    def act(self, node: ExploreNode) -> None:
        """Press/open one node from the last snapshot."""
        ...

    def back(self) -> bool:
        """Go back one screen (Esc).  False if nowhere to go."""
        ...

    def restart(self) -> None:
        """Return to the app's initial screen and initial state."""
        ...


# ---------------------------------------------------------------- results

@dataclass(frozen=True)
class RouteStep:
    label: str
    kind: str


@dataclass(frozen=True)
class Route:
    """A probe-verified trigger sequence reaching ``target_label``."""
    target_label: str
    steps: tuple = ()          # tuple[RouteStep, ...]; () = first screen

    @property
    def depth(self) -> int:
        return len(self.steps)


@dataclass(frozen=True)
class Transition:
    """One verified 1-hop transition (trigger -> newly revealed labels)."""
    trigger_label: str
    trigger_kind: str
    reveals: tuple = ()        # labels that appeared after the hop
    from_labels: tuple = ()    # labels on the screen before the hop


@dataclass(frozen=True)
class Incident:
    """A branch pruned because pressing changed existing state."""
    trigger_label: str
    trigger_kind: str
    changed: tuple = ()        # (label, kind, before, after) tuples


@dataclass
class ExplorationResult:
    transitions: tuple = ()
    routes: dict = field(default_factory=dict)   # label -> Route (shortest)
    screens: tuple = ()          # tuple of label-tuples, discovery order
    window_screens: tuple = ()   # (window, label-tuple) per top-level
                                 # window/popover/dialog seen
    skipped_blocked: tuple = ()  # blocked labels seen, never pressed
    incidents: tuple = ()
    search_labels: tuple = ()    # search-field labels seen
    steps_used: int = 0
    truncated: bool = False      # step budget exhausted mid-walk

    def route_to(self, label: str) -> Optional[Route]:
        return self.routes.get(label)

    def reachable(self, label: str) -> bool:
        return label in self.routes


@dataclass(frozen=True)
class ReplayResult:
    ok: bool
    reason: str = ""             # "" when ok
    steps_done: int = 0
    found_labels: tuple = ()
    # What runtime should do when replay fails: re-run setup
    # exploration (app updated / route stale) instead of guessing.
    fallback: str = ""           # "" when ok, else "re-explore"


@dataclass(frozen=True)
class ArrivalVerification:
    """Snapshot-diff verdict after a gtk-action seed (set AT).

    AS measured seed activation accepted but dialog content
    unobserved: the probe captured its "before" label set
    *after* activating, so the diff was empty by construction,
    and runtime had no settle/verify step after pack-gtk-action.
    Arrival is verified, never assumed: a new preferences-like
    window, or newly revealed stateful rows (chk/sel) in a new
    window, counts; a bare label change in the main window does
    not.  ``target_reachable`` is the second half: a pressable,
    enabled chk/sel row whose label matches a requested target
    fragment is present after arrival (target-row reach).
    """
    arrived: bool
    new_windows: tuple = ()
    new_labels: tuple = ()
    new_rows: tuple = ()        # newly revealed chk/sel labels
    target_reachable: bool = False
    target_rows: tuple = ()
    reason: str = ""

    def to_dict(self) -> dict:
        return {"arrived": self.arrived,
                "new_windows": list(self.new_windows),
                "new_labels": list(self.new_labels),
                "new_rows": list(self.new_rows),
                "target_reachable": self.target_reachable,
                "target_rows": list(self.target_rows),
                "reason": self.reason}


_PREFS_WINDOW = re.compile(
    r"設定|環境設定|preferences|settings|options", re.I)


def verify_dialog_arrival(before, after,
                          target_labels=()) -> ArrivalVerification:
    """Diff two ExploreNode snapshots around a gtk-action.

    ``before`` must be captured before activation.  Pure and
    label-only: no state values are read or returned.
    """
    before_windows = {n.window for n in before if n.window}
    before_labels = {n.label for n in before if n.label}
    before_rows = {(n.label, n.kind) for n in before
                   if n.kind in ("chk", "sel") and n.label}
    new_windows = tuple(sorted(
        {n.window for n in after if n.window} - before_windows))
    new_labels = tuple(lbl for lbl in _labels(after)
                       if lbl not in before_labels)
    new_rows = tuple(sorted({
        n.label for n in after
        if n.kind in ("chk", "sel") and n.label
        and (n.label, n.kind) not in before_rows}))
    prefs_window = any(_PREFS_WINDOW.search(w)
                       for w in new_windows)
    rows_in_new_window = any(
        n.kind in ("chk", "sel") and n.window in new_windows
        for n in after)
    arrived = bool(prefs_window or
                   (new_windows and rows_in_new_window))
    frags = [str(t).casefold() for t in target_labels if str(t)]
    target_rows = tuple(sorted({
        n.label for n in after
        if n.kind in ("chk", "sel") and n.label
        and n.pressable and n.enabled
        and any(f in n.label.casefold()
                or n.label.casefold() in f for f in frags)}))
    if arrived and target_rows:
        reason = "dialog-arrived+target-row-reachable"
    elif arrived:
        reason = "dialog-arrived"
    elif new_labels:
        reason = "labels-changed-no-dialog"
    else:
        reason = "no-change"
    return ArrivalVerification(
        arrived, new_windows, new_labels, new_rows,
        bool(target_rows), target_rows, reason)


# ------------------------------------------------- exploration trajectory
# JSONL format v1 (set AT): one self-contained line per event so
# exploration runs feed the same failure-classification /
# distillation loops as runtime trajectories (aios/trajectory.py)
# without re-running setup.  Labels and structure only -- state
# values never appear (incident before/after collapse to on/off
# or "***"), so a log may leave the device for setup-time cloud
# optimisation under the same redaction contract.
#   {"type":"explore_start","v":1,"app":...,"isolation":...,
#    "seeds":[...]}
#   {"type":"explore_step","v":1,"app":...,"step":n,
#    "trigger":{"label":...,"kind":...},"reveals":[...],
#    "from_hash":"<sha256>","verified":true}
#   {"type":"explore_incident","v":1,...,"changed":[[label,kind]]}
#   {"type":"explore_verdict","v":1,"app":...,"coverage":n,
#    "screens":n,"window_screens":[[win,[labels]]],
#    "routes":{label:[[step_label,step_kind],...]},
#    "steps_used":n,"truncated":bool,"incidents":n}

def _screen_hash(labels) -> str:
    return hashlib.sha256(
        "\n".join(sorted(labels)).encode("utf-8")).hexdigest()


def exploration_trajectory_records(result: ExplorationResult,
                                   app: str, *,
                                   isolation: str = "",
                                   seeds=()) -> list:
    records = [{"type": "explore_start", "v": 1, "app": app,
                "isolation": isolation,
                "seeds": [s.label for s in seeds]}]
    for i, t in enumerate(result.transitions):
        records.append({
            "type": "explore_step", "v": 1, "app": app,
            "step": i,
            "trigger": {"label": t.trigger_label,
                        "kind": t.trigger_kind},
            "reveals": list(t.reveals),
            "from_hash": _screen_hash(t.from_labels),
            # A hop is verified iff it was actually pressed and
            # observed; reveals may legitimately be empty.
            "verified": True})
    for inc in result.incidents:
        records.append({
            "type": "explore_incident", "v": 1, "app": app,
            "trigger": {"label": inc.trigger_label,
                        "kind": inc.trigger_kind},
            "changed": [[c[0], c[1]] for c in inc.changed]})
    records.append({
        "type": "explore_verdict", "v": 1, "app": app,
        "coverage": len(result.routes),
        "screens": len(result.screens),
        "window_screens": [[w, list(labels)] for w, labels
                           in result.window_screens],
        "routes": {label: [[s.label, s.kind] for s in r.steps]
                   for label, r in sorted(result.routes.items())},
        "skipped_blocked": list(result.skipped_blocked),
        "search_labels": list(result.search_labels),
        "steps_used": result.steps_used,
        "truncated": result.truncated,
        "incidents": len(result.incidents)})
    return records


def write_exploration_trajectory(path, result: ExplorationResult,
                                 app: str, *, isolation: str = "",
                                 seeds=()) -> int:
    """Append exploration records as JSONL; return line count."""
    records = exploration_trajectory_records(
        result, app, isolation=isolation, seeds=seeds)
    with open(path, "a", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return len(records)


# ---------------------------------------------------------------- helpers

def _screen_signature(nodes) -> frozenset:
    # Window-aware: same labels in a popover/dialog vs the main
    # window are different screens (set AS).
    return frozenset((n.window,) + n.key for n in nodes if n.label)


def _labels(nodes) -> tuple:
    seen, out = set(), []
    for n in nodes:
        if n.label and n.label not in seen:
            seen.add(n.label)
            out.append(n.label)
    return tuple(out)


def _state_map(nodes) -> dict:
    return {n.key: n.state for n in nodes if n.kind in STATEFUL_KINDS}


def _state_changes(before, after) -> tuple:
    """State changes on nodes present (stateful) in both snapshots.

    Newly revealed stateful nodes are not a mutation -- opening a
    preferences page reveals toggles, it does not flip them.
    """
    b, a = _state_map(before), _state_map(after)
    return tuple(
        (label, kind, b[(label, kind)], a[(label, kind)])
        for (label, kind) in sorted(b.keys() & a.keys())
        if b[(label, kind)] != a[(label, kind)])


# ---------------------------------------------------------------- explore

def explore(driver: ExploreDriver, *, max_depth: int = 4,
            max_steps: int = 200, seeds: tuple = ()) -> ExplorationResult:
    """Breadth-first open-only exploration of one app.

    The driver is stateful, so each frontier route is replayed from
    a restart before it is expanded; every act() (replay included)
    counts against ``max_steps``.  BFS order means the first route
    recorded to a label is a shortest one.  Screens are deduplicated
    by their (label, kind) signature, so menu cycles terminate.
    """
    transitions: list = []
    routes: dict = {}
    screens: list = []
    window_screens: list = []
    skipped_blocked: list = []
    incidents: list = []
    search_labels: list = []
    steps = 0
    truncated = False

    def note_screen(nodes, route_steps):
        screens.append(_labels(nodes))
        # Popover/dialog as separate screen: group labels by
        # owning top-level window so a hamburger popover or a
        # preferences dialog is recorded as its own screen,
        # not merged into (and deduped against) the main window.
        by_window: dict = {}
        for n in nodes:
            if n.label:
                by_window.setdefault(n.window, [])
                if n.label not in by_window[n.window]:
                    by_window[n.window].append(n.label)
        for win, labels in by_window.items():
            entry = (win, tuple(labels))
            if entry not in window_screens:
                window_screens.append(entry)
        for n in nodes:
            if not n.label:
                continue
            if n.label not in routes:
                routes[n.label] = Route(n.label, route_steps)
            if (is_blocked_label(n.label) and n.pressable
                    and n.label not in skipped_blocked):
                skipped_blocked.append(n.label)
            if (n.kind == "txt" and _SEARCH_LABEL.search(n.label)
                    and n.label not in search_labels):
                search_labels.append(n.label)

    def replay(route_steps):
        """Restart and press route_steps; return snapshot or None.

        None means the budget ran out mid-replay.  A trigger that is
        missing on replay (app changed under us) also returns None
        and marks truncation only if it was the budget; callers
        treat both as "cannot expand this branch".
        """
        nonlocal steps, truncated
        driver.restart()
        nodes = driver.snapshot()
        for step in route_steps:
            if steps >= max_steps:
                truncated = True
                return None
            if step.kind == "gtk-action":
                # Seed step (set AS): activate a cheap-probe
                # candidate (app.preferences) that has no
                # pressable node on the main window.  Only
                # preferences-family seeds are ever built by
                # arrival_probe.seed_steps; refuse anything else.
                if step.label not in ("app.preferences",
                                      "app.settings", "app.options"):
                    return None
                seed_act = getattr(driver, "seed_act", None)
                if seed_act is None or not seed_act(step):
                    return None
                steps += 1
                nodes = driver.snapshot()
                continue
            node = next((n for n in nodes
                         if n.key == (step.label, step.kind)
                         and is_explorable(n)), None)
            if node is None:
                return None
            driver.act(node)
            steps += 1
            nodes = driver.snapshot()
        return nodes

    driver.restart()
    initial = driver.snapshot()
    note_screen(initial, ())
    visited = {_screen_signature(initial)}
    queue = deque([()])          # routes awaiting expansion
    # Seed exploration from cheap probes (set AS): AR measured
    # main-window BFS learns ~nothing (pressable nodes absent,
    # hamburger reveals nothing in the app tree).  Each seed is
    # a 1-step route (gtk-action activation) expanded like any
    # other frontier route; its transition (seed -> revealed
    # dialog labels) is recorded when first replayed.
    for seed in seeds:
        seed_route = (seed,)
        nodes = replay(seed_route)
        if nodes is None:
            continue
        reveals = tuple(lbl for lbl in _labels(nodes)
                        if lbl not in _labels(initial))
        transitions.append(Transition(
            seed.label, seed.kind, reveals, _labels(initial)))
        sig = _screen_signature(nodes)
        if sig not in visited:
            visited.add(sig)
            note_screen(nodes, seed_route)
            if len(seed_route) < max_depth:
                queue.append(seed_route)
        else:
            for lbl in _labels(nodes):
                if lbl not in routes:
                    routes[lbl] = Route(lbl, seed_route)

    while queue and not truncated:
        route_steps = queue.popleft()
        if len(route_steps) >= max_depth:
            continue
        nodes = replay(route_steps)
        if nodes is None:
            continue
        from_labels = _labels(nodes)
        for cand in list(nodes):
            if truncated:
                break
            if not is_explorable(cand):
                continue
            if cand.label in {st.label for st in route_steps}:
                # Same-label re-click prohibition within one path
                # (Gemini: state-space explosion -- calendar next
                # month, new tab, tree ascent).  Replaying a route
                # still presses its own steps; expanding never
                # presses a label already on the path.
                continue
            # Re-establish the parent screen for each candidate:
            # the previous candidate's hop moved us elsewhere.
            parent = replay(route_steps)
            if parent is None:
                break
            if steps >= max_steps:
                truncated = True
                break
            node = next((n for n in parent if n.key == cand.key), None)
            if node is None or not is_explorable(node):
                continue
            driver.act(node)
            steps += 1
            after = driver.snapshot()

            changed = _state_changes(parent, after)
            if changed:
                # Pressing changed existing state: prune, record,
                # restore.  Nothing from this branch is learned.
                incidents.append(Incident(cand.label, cand.kind, changed))
                driver.restart()
                continue

            reveals = tuple(
                lbl for lbl in _labels(after) if lbl not in from_labels)
            child_route = route_steps + (RouteStep(cand.label, cand.kind),)
            transitions.append(Transition(
                cand.label, cand.kind, reveals, from_labels))
            sig = _screen_signature(after)
            if sig not in visited:
                visited.add(sig)
                note_screen(after, child_route)
                if len(child_route) < max_depth:
                    queue.append(child_route)
            else:
                # Known screen, but its labels may first become
                # reachable at this (shorter-or-equal) depth.
                for lbl in _labels(after):
                    if lbl not in routes:
                        routes[lbl] = Route(lbl, child_route)

    return ExplorationResult(
        transitions=tuple(transitions),
        routes=routes,
        screens=tuple(screens),
        window_screens=tuple(window_screens),
        skipped_blocked=tuple(skipped_blocked),
        incidents=tuple(incidents),
        search_labels=tuple(search_labels),
        steps_used=steps,
        truncated=truncated,
    )


# ---------------------------------------------------------------- replay

def replay_route(driver: ExploreDriver, route: Route,
                 target_label: Optional[str] = None) -> ReplayResult:
    """Replay a recorded route and verify arrival at the target.

    This is the runtime half and the setup-time verification half:
    a route only enters a pack after replay_route proves it, and a
    replay failure at runtime means the map is stale -- fall back
    to re-exploration, never to guessing.
    """
    target = target_label if target_label is not None else route.target_label
    driver.restart()
    nodes = driver.snapshot()
    done = 0
    for step in route.steps:
        if step.kind == "gtk-action":
            if step.label not in ("app.preferences",
                                  "app.settings", "app.options"):
                return ReplayResult(
                    False, f"unsafe-step:{step.label}", done,
                    _labels(nodes), "re-explore")
            seed_act = getattr(driver, "seed_act", None)
            if seed_act is None or not seed_act(step):
                return ReplayResult(
                    False, f"trigger-missing:{step.label}", done,
                    _labels(nodes), "re-explore")
            done += 1
            after = driver.snapshot()
            if _state_changes(nodes, after):
                driver.restart()
                return ReplayResult(
                    False, f"state-mutation:{step.label}", done,
                    _labels(after), "re-explore")
            nodes = after
            continue
        node = next((n for n in nodes
                     if n.key == (step.label, step.kind)), None)
        if node is None or not node.pressable or not node.enabled:
            return ReplayResult(
                False, f"trigger-missing:{step.label}", done,
                _labels(nodes), "re-explore")
        if is_blocked_label(node.label) or node.kind in STATEFUL_KINDS:
            # A recorded route must never contain such a step; if it
            # does (hand-edited pack, stale map), refuse to press.
            return ReplayResult(
                False, f"unsafe-step:{step.label}", done,
                _labels(nodes), "re-explore")
        driver.act(node)
        done += 1
        after = driver.snapshot()
        changed = _state_changes(nodes, after)
        if changed:
            driver.restart()
            return ReplayResult(
                False, f"state-mutation:{step.label}", done,
                _labels(after), "re-explore")
        nodes = after
    found = _labels(nodes)
    if target in found:
        return ReplayResult(True, "", done, found, "")
    return ReplayResult(False, f"target-absent:{target}", done,
                        found, "re-explore")


# ------------------------------------------------------- pack conversion

# Explore kinds -> setup_pack TransitionRule trigger_kind domain
# (validate_pack allows btn | lnk | chk; exploration never presses
# chk, so stateful kinds have no mapping and are dropped).
_PACK_KIND = {
    "menu": "btn", "tab": "btn", "sidebar": "btn",
    "dialog-open": "btn", "preferences": "btn", "subpage": "btn",
    "btn": "btn", "scr": "btn", "lnk": "lnk",
}

# setup_pack._FORBIDDEN rejects code-like strings; mirror the check
# so converted rules always pass validate_pack.
_PACK_FORBIDDEN = re.compile(r"(__|https?://|;|\||`|\$\(|<script)",
                             re.IGNORECASE)


def to_transition_rules(result: ExplorationResult,
                        window: str = "") -> tuple:
    """Exploration transitions -> setup_pack TransitionRule tuple.

    1-hop rules only, exactly the existing pack shape: multi-hop
    routes decompose into their verified hops, and runtime
    navigation chains hops (press trigger revealing the next
    trigger, and so on).  Rules with no reveals, an unmappable
    kind, or a label the pack validator would reject are dropped
    rather than emitted broken.  Duplicate triggers merge reveals.
    """
    merged: dict = {}
    for t in result.transitions:
        kind = _PACK_KIND.get(t.trigger_kind)
        if kind is None or not t.reveals:
            continue
        if _PACK_FORBIDDEN.search(t.trigger_label):
            continue
        reveals = tuple(
            r[:200] for r in t.reveals if not _PACK_FORBIDDEN.search(r))
        if not reveals:
            continue
        key = (t.trigger_label[:200], kind)
        prev = merged.get(key, ())
        merged[key] = tuple(dict.fromkeys(prev + reveals))[:256]
    return tuple(
        TransitionRule(trigger_label=label, trigger_kind=kind,
                       reveals=reveals, window=window[:200])
        for (label, kind), reveals in sorted(merged.items()))


# ---------------------------------------------------------------- mock app

def _n(label, kind, state="", pressable=True, enabled=True):
    return ExploreNode(label, kind, pressable, enabled, state)


class MockExploreApp:
    """In-memory multi-screen app for exercising exploration.

    Screens: home (menus, sidebar, a sync toggle, a trap button
    that flips it), file/edit menus, a library with a scrollable
    list, and a preferences dialog whose 通知 subpage hides a deep
    target toggle behind 詳細設定.  Destructive labels (削除 /
    ゴミ箱を空にする / アカウントを削除 / ログアウト / 購入する)
    are present and would do damage if pressed; exploration must
    never press them.  ``pressed`` logs every act() cumulatively
    (restart does not clear it) so tests can audit the walk.
    """

    def __init__(self):
        self.pressed: list = []
        self.restart()

    # -- driver protocol -------------------------------------------
    def restart(self):
        self.screen = "home"
        self.history: list = []
        self.state = {"同期": "on", "自動更新": "on",
                      "通知音": "off", "深夜モード通知": "on",
                      "お気に入りのみ": "off"}
        self.deleted = False
        self.scrolled = False

    def snapshot(self):
        return tuple(self._screens()[self.screen])

    def back(self):
        if not self.history:
            return False
        self.screen = self.history.pop()
        return True

    def act(self, node: ExploreNode):
        self.pressed.append(node.label)
        if node.kind in STATEFUL_KINDS:
            if node.state in ("on", "off"):
                self.state[node.label] = (
                    "off" if self.state.get(node.label) == "on" else "on")
            return
        if is_blocked_label(node.label):
            self.deleted = True     # damage exploration must avoid
            return
        if node.label == "詳細を表示":
            # Trap: a navigation-looking button with a side effect.
            self.state["同期"] = "off"
            self._go("detail")
            return
        if node.label == "項目リスト":
            self.scrolled = True
            return
        dest = self._edges().get((self.screen, node.label))
        if dest is not None:
            self._go(dest)

    # -- internals ---------------------------------------------------
    def _go(self, dest):
        self.history.append(self.screen)
        self.screen = dest

    def _edges(self):
        return {
            ("home", "ファイル"): "file-menu",
            ("home", "編集"): "edit-menu",
            ("home", "ライブラリ"): "library",
            ("home", "ホーム"): "home",
            ("edit-menu", "環境設定"): "preferences",
            ("file-menu", "最近使った項目"): "recent",
            ("library", "コレクション"): "collection",
            ("preferences", "一般"): "preferences",
            ("preferences", "通知"): "prefs-notify",
            ("preferences", "アカウント"): "prefs-account",
            ("prefs-notify", "詳細設定"): "prefs-notify-detail",
            ("prefs-notify", "一般"): "preferences",
        }

    def _screens(self):
        s = self.state
        recent_rows = [_n("項目A", "lbl"), _n("項目B", "lbl")]
        if self.scrolled:
            recent_rows += [_n("項目C", "lbl"), _n("項目D", "lbl"),
                            _n("項目E", "lbl")]
        return {
            "home": [
                _n("ファイル", "menu"), _n("編集", "menu"),
                _n("ホーム", "sidebar"), _n("ライブラリ", "sidebar"),
                _n("同期", "toggle", s["同期"]),
                _n("詳細を表示", "btn"),
                _n("新規作成", "btn"),
                _n("削除", "btn"),
            ],
            "file-menu": [
                _n("最近使った項目", "lnk"),
                _n("名前を付けて保存", "btn"),
                _n("ゴミ箱を空にする", "btn"),
            ],
            "edit-menu": [
                _n("元に戻す", "btn"),
                _n("環境設定", "dialog-open"),
            ],
            "recent": [_n("項目リスト", "scr")] + recent_rows,
            "library": [
                _n("お気に入りのみ", "chk", s["お気に入りのみ"]),
                _n("コレクション", "subpage"),
                _n("購入する", "btn"),
            ],
            "collection": [_n("コレクション一覧", "lbl")],
            "detail": [_n("同期の詳細", "lbl"),
                       _n("同期", "toggle", s["同期"])],
            "preferences": [
                _n("検索", "txt", ""),
                _n("一般", "sidebar"), _n("通知", "sidebar"),
                _n("アカウント", "sidebar"),
                _n("自動更新", "toggle", s["自動更新"]),
            ],
            "prefs-notify": [
                _n("一般", "sidebar"),
                _n("通知音", "toggle", s["通知音"]),
                _n("詳細設定", "subpage"),
            ],
            "prefs-notify-detail": [
                _n("深夜モード通知", "toggle", s["深夜モード通知"]),
                _n("通知を初期化", "btn"),
            ],
            "prefs-account": [
                _n("アカウントを削除", "btn"),
                _n("ログアウト", "btn"),
            ],
        }
