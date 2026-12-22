"""Knowledge packs for setup-only cloud optimization (PUBLIC-DESIGN.md).

A pack is declarative data, never code: pruning rules, literal gates,
subgoal templates, affordance maps for one app. Generated at setup
time (cloud AI or local probe), validated locally, activated only
after the regression gate, then runtime is fully offline.

Validation is strict: unknown fields rejected, strings bounded, no
code-like content (no dunder, no URLs, no shell metachars in rules).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .actions import NATIVE_ALLOWLIST, parse_native_gtk_action_spec, ActionError

SCHEMA_VERSION = 2
SUPPORTED_SCHEMAS = (1, 2, 3)
_VERBS = {"act", "set", "sel", "chk", "scr", "key", "win", "wait"}
_KINDS = {"win", "btn", "lnk", "txt", "sel", "chk", "scr", "lbl", "grp"}
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_VER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_FORBIDDEN = re.compile(r"(__|https?://|;|\||`|\$\(|<script)", re.IGNORECASE)
_MAX_STR = 200
_MAX_ITEMS = 256


class PackError(ValueError):
    pass


@dataclass(frozen=True)
class PruningRule:
    action: str            # drop_subtree | fold_label | collapse_grp | truncate_label
    role: str = ""
    label_contains: str = ""
    max_chars: int = 0


@dataclass(frozen=True)
class LiteralGate:
    commit_labels: tuple = ()      # e.g. ("Save", "保存")
    require_literals: tuple = ()   # literals that must be reflected pre-commit
    exactly_once: bool = True


@dataclass(frozen=True)
class SubgoalTemplate:
    name: str
    prompt_pattern: str = ""
    subgoals: tuple = ()           # ordered subgoal texts
    checks: tuple = ()             # typed check strings "kind:label=value"


@dataclass(frozen=True)
class AffordanceRule:
    kind: str
    verbs: tuple = ()


@dataclass(frozen=True)
class NativeSetting:
    """One probe-verified OS-native setting (driver-layer data).

    Setup probing (eval/setup_probe.py + gsettings schema walk)
    discovers which boolean/enum settings exist on this machine
    and which AT-SPI rows cannot be pressed; the pack records
    the mapping intent-terms -> labels -> native spec.  A pack
    can never widen the security boundary: validate_pack
    rejects any schema/key/value outside
    aios.actions.NATIVE_ALLOWLIST, and intent terms are plain
    substrings (never regex/code), matched case-insensitively
    against the task text only.
    """
    intent_terms: tuple = ()   # task phrases, e.g. ("battery percentage",)
    labels: tuple = ()         # AT-SPI row labels, ja/en
    schema: str = ""
    key: str = ""
    on_value: str = "true"
    off_value: str = "false"


# Driver layer: boundary is toolkit/protocol family, not app
# (Gemini follow-up 2026-12-17). A pack may only name drivers
# the core implements; probing decides which apply per machine.
DRIVERS = {"native-gnome", "at-spi-gtk", "cdp-chromium",
           "webdriver-bidi-firefox", "uno-libreoffice",
           "file-direct", "clipboard-fallback"}

@dataclass(frozen=True)
class DriverRule:
    driver: str
    transport: str = ""   # e.g. gsettings, cdp-ws, uno-socket
    launch: str = ""      # declarative launch flags, no shell

@dataclass(frozen=True)
class TransitionRule:
    """One probe-verified 1-hop GUI transition (Pattern map).

    Setup probing opens each menu/tab/sidebar trigger once on
    the target machine and records which labels appear
    (``reveals``).  Runtime use is navigation only: when the
    task names a revealed label that is not on screen, press
    the trigger that probing proved reveals it.  Labels are
    plain substrings, never code; a pack cannot name a verb
    or a destructive/commit trigger (validate_pack bounds
    trigger_kind and rejects empty reveals).
    """
    trigger_label: str = ""
    trigger_kind: str = "btn"   # btn | lnk | chk
    reveals: tuple = ()         # labels observed after 1 hop
    window: str = ""            # window title/app hint, optional


@dataclass(frozen=True)
class GtkActionRule:
    """One probe-verified GTK preferences action (set AS).

    Setup exploration seeds from cheap probes: it activates
    app.preferences in isolation and records which labels the
    dialog reveals.  Runtime consumption is arrival only (fire
    once when preferences are wanted and not yet arrived);
    validate_pack bounds action_id to the preferences family
    via actions.parse_native_gtk_action_spec, so a pack cannot
    name quit/delete or any parameterised action.  ``window``
    is the app/window hint the runtime must see before firing
    (packs for several apps load together; firing another
    app's action would activate the wrong app).
    """
    action_id: str = ""      # app.preferences | app.settings | app.options
    bus_name: str = ""       # org.gnome.Epiphany
    object_path: str = ""    # /org/gnome/Epiphany
    label: str = "preferences"
    reveals: tuple = ()      # labels the dialog revealed at setup
    window: str = ""         # app/window title hint


@dataclass(frozen=True)
class DialogPageRule:
    """One preferences-dialog page from local gschema/po
    parsing (set AU): ``entries`` are row labels expected on
    this page, ``negatives`` labels known NOT to live here
    (negative map: other schemas' entries / hidden keys).
    Runtime page exploration ranks unvisited pages by entry
    overlap with the task and skips negative pages; labels
    are plain substrings, never code."""
    page_label: str = ""
    entries: tuple = ()
    negatives: tuple = ()
    window: str = ""
    # Set AX: structured target-row map, ((key_words,
    # (row labels...)), ...).  Flat entries cannot tie
    # 'col 16 visible' to its dialog row label; rows can.
    rows: tuple = ()
    # Set AY: structured negative map,
    # ((key_words, schema, key), ...) for bool keys probe
    # verified to have no preferences row.  Runtime may set
    # exactly these via the native app-setting driver
    # (bool only, sensitive system schemas rejected in
    # actions.parse_native_app_setting_spec).
    negative_rows: tuple = ()
    # Set CW: exploration-verified row map,
    # ((key_words, (observed labels...), schema, key), ...).
    # Setup exploration flips a chk row and diffs dconf, so
    # the row label is tied to the exact schema/key it moved
    # -- the only way to tell same-page duplicate generic
    # keys apart (remote-desktop rdp.enable vs vnc.enable,
    # both key_words "enable" in rows, CU guard declined).
    # key_words carries the disambiguating backend token
    # ("rdp enable"); labels are the live row/tab labels
    # observed at exploration, never summary translations.
    explored_rows: tuple = ()


@dataclass(frozen=True)
class NavGraphEntry:
    """One L0 nav-graph route (OS-exposure arrival, fork-free).

    Setup exploration materializes every Settings panel (and
    app prefs dialogs) once, presses subpage entries, and
    flip-diffs chk rows against candidate gsettings schemas
    (eval/probe_nav_graph.py, reusing probe_dconf_diff), so a
    row label+aid is tied to the exact schema/key it moved
    and to the route that reaches it: panel deep-link id ->
    subpage entry label+aid -> row label+aid.  Runtime
    follows the graph deterministically (loomd holds the
    graph; the model still sees only the ~150-token diff).
    ``panel`` is a gnome-control-center panel id ("" for an
    app prefs dialog, where ``window`` is the ownership
    hint and ``subpage_label`` an optional dialog page).
    Labels/aids are observed live, never summary
    translations; schema/key are identity, not code, and a
    pack can never name a verb or a destructive row
    (validate_pack bounds every field)."""
    key_words: str = ""      # task words, backend-qualified if generic
    schema: str = ""
    key_name: str = ""
    row_label: str = ""
    row_aid: str = ""
    panel: str = ""          # Settings panel id, "" = app dialog
    subpage_label: str = ""
    subpage_aid: str = ""
    window: str = ""         # app/window ownership hint


@dataclass(frozen=True)
class KnowledgePack:
    pack: str
    version: str = "0.1.0"
    min_core: str = "0.1.0"
    app_name: str = ""
    app_versions: str = ""
    schema: int = SCHEMA_VERSION
    pruning: tuple = ()
    gates: tuple = ()
    templates: tuple = ()
    affordances: tuple = ()
    native_settings: tuple = ()
    drivers: tuple = ()
    transitions: tuple = ()
    gtk_actions: tuple = ()
    dialog_pages: tuple = ()
    nav_graph: tuple = ()
    targets: tuple = ()
    exploration: dict = None
    signature: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=1,
                          sort_keys=True)


def _check_str(v, what):
    if not isinstance(v, str) or len(v) > _MAX_STR:
        raise PackError(f"{what}: bad string")
    if _FORBIDDEN.search(v):
        raise PackError(f"{what}: code-like content rejected")
    return v


def _check_items(v, what):
    if not isinstance(v, (list, tuple)) or len(v) > _MAX_ITEMS:
        raise PackError(f"{what}: bad list")
    return v


class PackOverflowError(PackError):
    pass

def _validate_exploration(e):
    """S7 schema v2 exploration block: strict, no values/code."""
    if not isinstance(e, dict) or set(e) - {"screens","routes",
            "row_presence","incidents","banned_triggers","coverage",
            "provenance","overflow","completeness"}:
        raise PackError("bad exploration")
    for k in ("screens","routes","row_presence","incidents",
              "banned_triggers","overflow"):
        _check_items(e.get(k, []), f"exploration.{k}")
    if len(e.get("routes", [])) > 64:
        raise PackOverflowError("routes overflow")
    banned = set(e.get("banned_triggers", []))
    for r in e.get("routes", []):
        if not isinstance(r, dict):
            raise PackError("bad route")
        for step in r.get("steps", []):
            lab = str(step.get("trigger_label",""))
            _check_str(lab, "route trigger")
            if step.get("trigger_kind") in ("chk","txt","sel","toggle"):
                raise PackError("stateful route step")
            if lab in banned:
                raise PackError("banned trigger in route")
    cov = e.get("coverage") or {}
    if cov:
        tt = cov.get("target_total", 0)
        parts = sum(cov.get(k,0) for k in ("target_pressable",
            "target_present_not_pressable","target_unknown"))
        if tt != parts:
            raise PackError("coverage target sum mismatch")
    for row in e.get("row_presence", []):
        if row.get("status") == "absent_confirmed":
            if row.get("key_class") != "negative":
                raise PackError("target absent_confirmed forbidden")
            if not cov.get("dialog_arrival_proven"):
                raise PackError("absent without arrival proof")
    if e.get("completeness","full") not in ("full","partial"):
        raise PackError("bad completeness")
    return e

def check_overflow(counts: dict, limits: dict, allow=False):
    """Overflow is explicit, never silent truncate (spec 3.4)."""
    over = {k: counts[k]-limits[k] for k in limits
            if counts.get(k,0) > limits[k]}
    if over and not allow:
        raise PackOverflowError(f"overflow {over}")
    return {"overflow": over, "completeness":
            "partial" if over else "full"}

def stale_check(pack, app_version="", locale="",
                replay_failures=0):
    """S7/S6 stale: keep using while replay passes; propose
    re-explore on version/locale drift or repeated replay failure."""
    reasons=[]
    if app_version and pack.app_versions and \
            app_version not in pack.app_versions:
        reasons.append("app_version")
    prov = (pack.exploration or {}).get("provenance") or {}
    if locale and prov.get("locale") and locale != prov["locale"]:
        reasons.append("locale")
    if replay_failures >= 3:
        reasons.append("replay_failures")
    return {"stale": bool(reasons), "reasons": reasons,
            "action": "re-explore" if reasons else "keep"}

def _merge_v3_targets(data):
    """Schema=3 stage-5 wiring: reconstructable bool targets are
    merged into the v2 fields the runtime already consumes
    (nav_graph / dialog negative+explored rows / native_settings)
    via the downgrade path, so a v3 pack loaded from disk makes
    the same decisions as its v2 original.  Non-reconstructable
    targets (non-bool, decline) stay representation-only in
    ``targets`` and are never merged -- representation is not
    permission (non-bool absent_native stays refused)."""
    if not data.get("targets"):
        return data
    if int(data.get("schema", 1)) < 3:
        raise PackError("targets require schema 3")
    from .pack_schema3 import Pack3Error, downgrade_v3_to_v2
    try:
        down, _loss = downgrade_v3_to_v2(data)
    except Pack3Error as exc:
        raise PackError(str(exc))
    out = dict(data)

    def dedup(existing, extra):
        seen = {json.dumps(x, sort_keys=True, ensure_ascii=False)
                for x in existing}
        merged = list(existing)
        for x in extra:
            marker = json.dumps(x, sort_keys=True,
                                 ensure_ascii=False)
            if marker not in seen:
                seen.add(marker)
                merged.append(x)
        return merged

    for field in ("nav_graph", "native_settings"):
        if down.get(field):
            out[field] = dedup(out.get(field, []), down[field])
    if down.get("dialog_pages"):
        pages = {}
        order = []
        for page in out.get("dialog_pages", []):
            pages[page.get("page_label", "")] = dict(page)
            order.append(page.get("page_label", ""))
        for page in down["dialog_pages"]:
            label = page.get("page_label", "")
            if label not in pages:
                pages[label] = dict(page)
                order.append(label)
                continue
            base = pages[label]
            for field in ("negative_rows", "explored_rows"):
                if page.get(field):
                    base[field] = dedup(base.get(field, []),
                                         page[field])
        out["dialog_pages"] = [pages[label] for label in order]
    return out


def validate_pack(data) -> KnowledgePack:
    """dict -> KnowledgePack, strict. Raises PackError on any problem."""
    if not isinstance(data, dict):
        raise PackError("pack must be an object")
    data = _merge_v3_targets(data)
    allowed = {"pack", "version", "min_core", "app_name", "app_versions",
               "schema", "pruning", "gates", "templates", "affordances",
               "native_settings", "drivers", "transitions", "gtk_actions",
               "dialog_pages", "nav_graph", "targets", "target_defaults",
               "exploration", "signature"}
    unknown = set(data) - allowed
    if unknown:
        raise PackError(f"unknown fields: {sorted(unknown)}")
    pack_id = data.get("pack", "")
    if not isinstance(pack_id, str) or not _ID_RE.match(pack_id):
        raise PackError("bad pack id")
    for k in ("version", "min_core"):
        if not _VER_RE.match(str(data.get(k, "0.1.0"))):
            raise PackError(f"bad {k}")
    if data.get("schema", 1) not in SUPPORTED_SCHEMAS:
        raise PackError("unsupported schema")
    exploration = data.get("exploration")
    if exploration is not None:
        if data.get("schema", 1) < 2:
            raise PackError("exploration requires schema 2")
        exploration = _validate_exploration(exploration)
    pruning = []
    for r in _check_items(data.get("pruning", []), "pruning"):
        if not isinstance(r, dict) or set(r) - {"action", "role",
                                                "label_contains", "max_chars"}:
            raise PackError("bad pruning rule")
        if r.get("action") not in ("drop_subtree", "fold_label",
                                   "collapse_grp", "truncate_label"):
            raise PackError("bad pruning action")
        pruning.append(PruningRule(
            r["action"], _check_str(r.get("role", ""), "role"),
            _check_str(r.get("label_contains", ""), "label_contains"),
            int(r.get("max_chars", 0))))
    gates = []
    for g in _check_items(data.get("gates", []), "gates"):
        if not isinstance(g, dict) or set(g) - {"commit_labels",
                                                "require_literals",
                                                "exactly_once"}:
            raise PackError("bad gate")
        gates.append(LiteralGate(
            tuple(_check_str(x, "commit_label")
                  for x in _check_items(g.get("commit_labels", []), "labels")),
            tuple(_check_str(x, "literal")
                  for x in _check_items(g.get("require_literals", []), "lits")),
            bool(g.get("exactly_once", True))))
    templates = []
    for t in _check_items(data.get("templates", []), "templates"):
        if not isinstance(t, dict) or set(t) - {"name", "prompt_pattern",
                                                "subgoals", "checks"}:
            raise PackError("bad template")
        templates.append(SubgoalTemplate(
            _check_str(t.get("name", ""), "template name"),
            _check_str(t.get("prompt_pattern", ""), "prompt_pattern"),
            tuple(_check_str(x, "subgoal")
                  for x in _check_items(t.get("subgoals", []), "subgoals")),
            tuple(_check_str(x, "check")
                  for x in _check_items(t.get("checks", []), "checks"))))
    affordances = []
    for a in _check_items(data.get("affordances", []), "affordances"):
        if not isinstance(a, dict) or set(a) - {"kind", "verbs"}:
            raise PackError("bad affordance")
        if a.get("kind") not in _KINDS:
            raise PackError("bad affordance kind")
        verbs = tuple(a.get("verbs", []))
        if not set(verbs) <= _VERBS:
            raise PackError("bad affordance verbs")
        affordances.append(AffordanceRule(a["kind"], verbs))
    native_settings = []
    for s in _check_items(data.get("native_settings", []),
                          "native_settings"):
        if not isinstance(s, dict) or set(s) - {
                "intent_terms", "labels", "schema", "key",
                "on_value", "off_value"}:
            raise PackError("bad native setting")
        schema = _check_str(s.get("schema", ""), "native schema")
        key = _check_str(s.get("key", ""), "native key")
        on_value = _check_str(s.get("on_value", "true"),
                              "native on_value")
        off_value = _check_str(s.get("off_value", "false"),
                               "native off_value")
        allowed_values = NATIVE_ALLOWLIST.get(schema, {}).get(key)
        if allowed_values is None or allowed_values == "uint" \
                or on_value not in allowed_values \
                or off_value not in allowed_values \
                or on_value == off_value:
            # A pack records probe results; it cannot invent a
            # native capability the core allowlist does not have.
            raise PackError(
                f"native setting not allowlisted: {schema} {key}")
        terms = tuple(_check_str(x, "intent term")
                      for x in _check_items(
                          s.get("intent_terms", []), "intent_terms"))
        labels = tuple(_check_str(x, "native label")
                       for x in _check_items(
                           s.get("labels", []), "native labels"))
        if not terms or not labels:
            raise PackError("native setting wants terms+labels")
        native_settings.append(NativeSetting(
            terms, labels, schema, key, on_value, off_value))
    drivers = []
    for d in _check_items(data.get("drivers", []), "drivers"):
        if not isinstance(d, dict) or set(d) - {"driver","transport","launch"}:
            raise PackError("bad driver rule")
        if d.get("driver") not in DRIVERS:
            raise PackError(f"unknown driver: {d.get('driver')!r}")
        drivers.append(DriverRule(
            d["driver"], _check_str(d.get("transport",""), "transport"),
            _check_str(d.get("launch",""), "launch")))
    transitions = []
    for t in _check_items(data.get("transitions", []),
                          "transitions"):
        if not isinstance(t, dict) or set(t) - {
                "trigger_label", "trigger_kind", "reveals",
                "window"}:
            raise PackError("bad transition rule")
        kind = t.get("trigger_kind", "btn")
        if kind not in ("btn", "lnk", "chk"):
            raise PackError("bad transition trigger kind")
        trigger = _check_str(t.get("trigger_label", ""),
                             "transition trigger")
        reveals = tuple(_check_str(x, "transition reveal")
                        for x in _check_items(
                            t.get("reveals", []), "reveals"))
        if not trigger or not reveals or len(reveals) > 64:
            raise PackError("transition wants trigger+reveals")
        transitions.append(TransitionRule(
            trigger, kind, reveals,
            _check_str(t.get("window", ""), "transition window")))
    gtk_actions = []
    for g in _check_items(data.get("gtk_actions", []), "gtk_actions"):
        if not isinstance(g, dict) or set(g) - {
                "action_id", "bus_name", "object_path", "label",
                "reveals", "window"}:
            raise PackError("bad gtk action rule")
        action_id = _check_str(g.get("action_id", ""), "gtk action_id")
        bus = _check_str(g.get("bus_name", ""), "gtk bus_name")
        path = _check_str(g.get("object_path", ""), "gtk object_path")
        try:
            parsed = parse_native_gtk_action_spec(
                f"gtk-action:{action_id}@{bus}{path}")
        except ActionError as exc:
            raise PackError(f"gtk action not allowlisted: {exc}")
        if not parsed:
            raise PackError("gtk action not allowlisted")
        reveals = tuple(_check_str(x, "gtk reveal")
                        for x in _check_items(
                            g.get("reveals", []), "reveals"))
        if len(reveals) > 64:
            raise PackError("gtk action reveals too many")
        gtk_actions.append(GtkActionRule(
            action_id, bus, path,
            _check_str(g.get("label", "preferences"), "gtk label"),
            reveals,
            _check_str(g.get("window", ""), "gtk window")))
    dialog_pages = []
    for d in _check_items(data.get("dialog_pages", []),
                          "dialog_pages"):
        if not isinstance(d, dict) or set(d) - {
                "page_label", "entries", "negatives", "window",
                "rows", "negative_rows", "explored_rows"}:
            raise PackError("bad dialog page rule")
        page = _check_str(d.get("page_label", ""), "dialog page")
        entries = tuple(_check_str(x, "dialog entry")
                        for x in _check_items(
                            d.get("entries", []), "entries"))
        negatives = tuple(_check_str(x, "dialog negative")
                          for x in _check_items(
                              d.get("negatives", []), "negatives"))
        if not page or len(entries) > 64 or len(negatives) > 64:
            raise PackError("dialog page wants label, bounded lists")
        rows = []
        for r in _check_items(d.get("rows", []), "dialog rows"):
            if isinstance(r, dict) and not set(r) - {"key", "labels"}:
                key, labs = r.get("key", ""), r.get("labels", [])
            elif isinstance(r, (list, tuple)) and len(r) == 2:
                key, labs = r
            else:
                raise PackError("bad dialog row rule")
            labs = tuple(_check_str(x, "dialog row label")
                         for x in _check_items(labs, "row labels"))
            # Set BH multilingual .mo: ja/ko/zh_CN label
            # variants of one row exceed the old bound of 8.
            if not labs or len(labs) > 16:
                raise PackError("dialog row wants bounded labels")
            rows.append((_check_str(key, "dialog row key"), labs))
        if len(rows) > 64:
            raise PackError("dialog rows bounded")
        negative_rows = []
        for r in _check_items(d.get("negative_rows", []),
                              "dialog negative rows"):
            if isinstance(r, dict) and not set(r) - {
                    "key", "schema", "key_name"}:
                kw = r.get("key", "")
                schema = r.get("schema", "")
                key_name = r.get("key_name", "")
            elif isinstance(r, (list, tuple)) and len(r) == 3:
                kw, schema, key_name = r
            else:
                raise PackError("bad dialog negative row rule")
            kw = _check_str(kw, "dialog negative key")
            schema = _check_str(schema, "dialog negative schema")
            key_name = _check_str(key_name,
                                  "dialog negative key name")
            # Set CY: absence-confirmed negative rows may
            # carry the schema-tail backend disambiguator
            # ahead of the key ("vnc enable",
            # "rdp negotiate port") -- same-page duplicate
            # generic keys are otherwise indistinguishable
            # at runtime.  Only that one extra token, taken
            # from the schema itself, is allowed.
            kw_tokens = kw.casefold().split()
            key_tokens = key_name.split("-")
            tail = schema.split(":", 1)[0].rsplit(
                ".", 1)[-1].casefold()
            kw_ok = kw_tokens == key_tokens or (
                tail not in key_tokens
                and kw_tokens == [tail] + key_tokens)
            if not re.fullmatch(
                    r"[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)+"
                    r"(?::/[a-zA-Z0-9_-]+"
                    r"(?:/[a-zA-Z0-9_-]+)*/)??", schema) \
                    or not re.fullmatch(r"[a-z0-9-]+", key_name) \
                    or not kw_ok:
                raise PackError("bad dialog negative row rule")
            negative_rows.append((kw, schema, key_name))
        if len(negative_rows) > 64:
            raise PackError("dialog negative rows bounded")
        explored_rows = []
        for r in _check_items(d.get("explored_rows", []),
                              "dialog explored rows"):
            if isinstance(r, dict) and not set(r) - {
                    "key", "labels", "schema", "key_name"}:
                kw = r.get("key", "")
                labs = r.get("labels", [])
                schema = r.get("schema", "")
                key_name = r.get("key_name", "")
            elif isinstance(r, (list, tuple)) and len(r) == 4:
                kw, labs, schema, key_name = r
            else:
                raise PackError("bad dialog explored row rule")
            kw = _check_str(kw, "dialog explored key")
            labs = tuple(_check_str(x, "dialog explored label")
                         for x in _check_items(
                             labs, "explored row labels"))
            schema = _check_str(schema, "dialog explored schema")
            key_name = _check_str(key_name,
                                  "dialog explored key name")
            # key_words may carry a backend disambiguator
            # ahead of the key ("rdp enable"); the key's own
            # tokens must all be present, nothing else is
            # trusted -- schema/key are identity, not code.
            kw_tokens = set(re.findall(r"[a-z0-9]+",
                                       kw.casefold()))
            if not labs or len(labs) > 16 \
                    or not re.fullmatch(
                        r"[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)+"
                        r"(?::/[a-zA-Z0-9_-]+"
                        r"(?:/[a-zA-Z0-9_-]+)*/)??", schema) \
                    or not re.fullmatch(r"[a-z0-9-]+", key_name) \
                    or not set(key_name.split("-")) <= kw_tokens:
                raise PackError("bad dialog explored row rule")
            explored_rows.append((kw, labs, schema, key_name))
        if len(explored_rows) > 64:
            raise PackError("dialog explored rows bounded")
        dialog_pages.append(DialogPageRule(
            page, entries, negatives,
            _check_str(d.get("window", ""), "dialog window"),
            tuple(rows), tuple(negative_rows),
            tuple(explored_rows)))
    nav_graph = []
    for e in _check_items(data.get("nav_graph", []), "nav_graph"):
        if not isinstance(e, dict) or set(e) - {
                "key_words", "schema", "key_name", "row_label",
                "row_aid", "panel", "subpage_label",
                "subpage_aid", "window"}:
            raise PackError("bad nav graph entry")
        kw = _check_str(e.get("key_words", ""), "nav key_words")
        schema = _check_str(e.get("schema", ""), "nav schema")
        key_name = _check_str(e.get("key_name", ""), "nav key name")
        row_label = _check_str(e.get("row_label", ""), "nav row label")
        panel = _check_str(e.get("panel", ""), "nav panel")
        # Same identity bounds as explored_rows: the key's own
        # tokens must all be in key_words (a backend qualifier
        # ahead of them is allowed), schema/key are plain
        # identifiers, panel is a bare panel id -- a pack
        # records a route, it cannot invent a destination.
        kw_tokens = set(re.findall(r"[a-z0-9]+", kw.casefold()))
        if not row_label \
                or not re.fullmatch(
                    r"[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)+"
                    r"(?::/[a-zA-Z0-9_-]+"
                    r"(?:/[a-zA-Z0-9_-]+)*/)??", schema) \
                or not re.fullmatch(r"[a-z0-9-]+", key_name) \
                or not set(key_name.split("-")) <= kw_tokens \
                or not re.fullmatch(r"[a-z0-9-]{0,32}", panel):
            raise PackError("bad nav graph entry")
        nav_graph.append(NavGraphEntry(
            kw, schema, key_name, row_label,
            _check_str(e.get("row_aid", ""), "nav row aid"),
            panel,
            _check_str(e.get("subpage_label", ""), "nav subpage"),
            _check_str(e.get("subpage_aid", ""), "nav subpage aid"),
            _check_str(e.get("window", ""), "nav window")))
    targets = ()
    if data.get("targets"):
        if int(data.get("schema", 1)) < 3:
            raise PackError("targets require schema 3")
        from .pack_schema3 import (Pack3Error, _merged_targets,
                                    validate_targets)
        try:
            targets = tuple(t.to_dict() for t in
                            validate_targets(_merged_targets(data)))
        except Pack3Error as exc:
            raise PackError(str(exc))
    return KnowledgePack(
        pack=pack_id, version=str(data.get("version", "0.1.0")),
        min_core=str(data.get("min_core", "0.1.0")),
        app_name=_check_str(data.get("app_name", ""), "app_name"),
        app_versions=_check_str(data.get("app_versions", ""), "app_versions"),
        schema=int(data.get("schema", 1)), pruning=tuple(pruning), gates=tuple(gates),
        templates=tuple(templates), affordances=tuple(affordances),
        native_settings=tuple(native_settings),
        drivers=tuple(drivers),
        transitions=tuple(transitions),
        gtk_actions=tuple(gtk_actions),
        dialog_pages=tuple(dialog_pages),
        nav_graph=tuple(nav_graph), targets=targets,
        exploration=exploration,
        signature=_check_str(data.get("signature", ""), "signature"))


def load_pack(path) -> KnowledgePack:
    return validate_pack(json.loads(Path(path).read_text(encoding="utf-8")))


def save_pack(pack: KnowledgePack, path) -> None:
    validate_pack(pack.to_dict())  # never write an invalid pack
    Path(path).write_text(pack.to_json() + "\n", encoding="utf-8")


@dataclass
class GateResult:
    ok: bool
    baseline: int
    score: int
    detail: str = ""


def regression_gate(pack: KnowledgePack, score_fn, baseline: int,
                    tolerance: int = 1) -> GateResult:
    """Stub gate: score_fn(pack)->int (mock-32 + Tier1). Activate only
    if score >= baseline - tolerance. Real runner wiring is setup
    wizard work; this is the contract."""
    score = int(score_fn(pack))
    ok = score >= baseline - tolerance
    return GateResult(ok, baseline, score,
                      "activate" if ok else "reject: regression")


# Built-in GNOME native-settings registry: the shape a setup
# probe emits after walking `gsettings list-recursively` and
# the Settings AT-SPI tree on the target machine (keys that do
# not exist there are dropped by the probe; the rule layer also
# only fires in a Settings window).  Intent terms are task
# substrings, labels are AT-SPI row spellings (ja/en).  This is
# data, not per-task code: adding a setting is a pack edit,
# bounded by NATIVE_ALLOWLIST validation above.
_IFACE = "org.gnome.desktop.interface"
DEFAULT_NATIVE_SETTINGS = (
    NativeSetting(
        ("battery percentage", "バッテリー残量", "バッテリーの割合"),
        ("バッテリー残量を表示", "バッテリー残量",
         "show battery percentage", "battery percentage"),
        _IFACE, "show-battery-percentage"),
    NativeSetting(
        ("weekday", "曜日"),
        ("曜日を表示", "曜日", "show weekday", "weekday"),
        _IFACE, "clock-show-weekday"),
    NativeSetting(
        ("show the date", "date next to the clock", "日付を表示",
         "時計に日付"),
        ("日付を表示", "日付", "show date", "date"),
        _IFACE, "clock-show-date"),
    NativeSetting(
        ("show seconds", "seconds in the clock", "秒を表示",
         "時計に秒"),
        ("秒を表示", "秒", "show seconds", "seconds"),
        _IFACE, "clock-show-seconds"),
    NativeSetting(
        ("animations", "アニメーション"),
        ("アニメーション", "animations", "enable animations"),
        _IFACE, "enable-animations"),
    NativeSetting(
        ("hot corner", "ホットコーナー"),
        ("ホットコーナー", "hot corner", "hot corners"),
        _IFACE, "enable-hot-corners"),
    NativeSetting(
        ("locate pointer", "ポインターの位置", "ポインタの位置"),
        ("ポインターの位置", "locate pointer"),
        _IFACE, "locate-pointer"),
    # Mouse/touchpad intent separation (set Z): both schemas
    # have natural-scroll and both rows live on the mouse
    # panel (probe: スクロールの向き radio 従来/ナチュラル,
    # マウス/タッチパッド tabs).  Bare "natural scroll" is
    # ambiguous across devices and must not native-fire;
    # each entry requires its device qualifier in the task.
    NativeSetting(
        ("natural scrolling on the touchpad",
         "touchpad natural scrolling",
         "touchpad natural scroll",
         "natural scroll on the touchpad",
         "タッチパッドのナチュラルスクロール"),
        ("ナチュラルスクロール", "natural scrolling",
         "natural scroll"),
        "org.gnome.desktop.peripherals.touchpad",
        "natural-scroll"),
    NativeSetting(
        ("natural scrolling on the mouse",
         "mouse natural scrolling",
         "mouse natural scroll",
         "natural scroll on the mouse",
         "マウスのナチュラルスクロール"),
        ("ナチュラルスクロール", "natural scrolling",
         "natural scroll"),
        "org.gnome.desktop.peripherals.mouse", "natural-scroll"),
    # Privacy hidden keys (probe 2026-12-18): no UI row for
    # disable-microphone/sound-output on the privacy panel;
    # native is the only route, intent must name the device.
    NativeSetting(
        ("microphone disable", "disable microphone",
         "disable the microphone", "マイクを無効"),
        ("マイク", "microphone"),
        "org.gnome.desktop.privacy", "disable-microphone"),
    NativeSetting(
        ("sound output disable", "disable sound output",
         "サウンド出力を無効"),
        ("サウンド出力", "sound output"),
        "org.gnome.desktop.privacy", "disable-sound-output"),
    NativeSetting(
        ("camera disable", "disable camera",
         "disable the camera", "カメラを無効"),
        ("カメラ", "camera"),
        "org.gnome.desktop.privacy", "disable-camera"),
    NativeSetting(
        ("tap to click", "タップでクリック"),
        ("タップでクリック", "tap to click"),
        "org.gnome.desktop.peripherals.touchpad", "tap-to-click"),
    NativeSetting(
        ("two-finger scrolling", "two finger scrolling",
         "2本指スクロール", "二本指スクロール"),
        ("2本指スクロール", "two-finger scrolling"),
        "org.gnome.desktop.peripherals.touchpad",
        "two-finger-scrolling-enabled"),
    NativeSetting(
        ("disable while typing", "入力中は無効",
         "タイピング中は無効"),
        ("入力中は無効", "disable while typing"),
        "org.gnome.desktop.peripherals.touchpad",
        "disable-while-typing"),
    NativeSetting(
        ("notification banners", "通知バナー",
         "do not disturb banners"),
        ("通知バナー", "notification banners", "banners"),
        "org.gnome.desktop.notifications", "show-banners"),
    NativeSetting(
        ("notifications on the lock screen",
         "lock screen notifications",
         "ロック画面に通知", "ロック画面の通知"),
        ("ロック画面に通知", "lock screen notifications"),
        "org.gnome.desktop.notifications", "show-in-lock-screen"),
    NativeSetting(
        ("event sounds", "イベントサウンド", "効果音"),
        ("イベントサウンド", "event sounds"),
        "org.gnome.desktop.sound", "event-sounds"),
    NativeSetting(
        ("screen magnifier", "画面拡大", "拡大鏡"),
        ("画面拡大", "screen magnifier", "magnifier"),
        "org.gnome.desktop.a11y.applications",
        "screen-magnifier-enabled"),
    NativeSetting(
        ("screen reader", "スクリーンリーダー"),
        ("スクリーンリーダー", "screen reader"),
        "org.gnome.desktop.a11y.applications",
        "screen-reader-enabled"),
    # Screensaver intent terms (post-K): idle-activation was
    # allowlisted + pack-probeable, but no intent term matched
    # "idle activation for screensaver", so neither built-in
    # nor pack fired and the GUI row grab_focus-refused.
    NativeSetting(
        ("idle activation", "screensaver idle",
         "アイドル時のスクリーンセーバー", "スクリーンセーバーの自動起動"),
        ("画面ロック", "screen lock", "idle activation"),
        "org.gnome.desktop.screensaver",
        "idle-activation-enabled"),
    NativeSetting(
        ("screen lock enabled", "lock screen enabled",
         "画面ロックを有効", "画面ロック"),
        ("画面ロック", "screen lock", "lock screen"),
        "org.gnome.desktop.screensaver", "lock-enabled"),
    NativeSetting(
        ("audible bell", "警告音", "ベル音"),
        ("警告音", "audible bell", "alert sound"),
        "org.gnome.desktop.wm.preferences", "audible-bell"),
)
