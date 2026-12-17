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

from .actions import NATIVE_ALLOWLIST

SCHEMA_VERSION = 1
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


def validate_pack(data) -> KnowledgePack:
    """dict -> KnowledgePack, strict. Raises PackError on any problem."""
    if not isinstance(data, dict):
        raise PackError("pack must be an object")
    allowed = {"pack", "version", "min_core", "app_name", "app_versions",
               "schema", "pruning", "gates", "templates", "affordances",
               "native_settings", "drivers", "signature"}
    unknown = set(data) - allowed
    if unknown:
        raise PackError(f"unknown fields: {sorted(unknown)}")
    pack_id = data.get("pack", "")
    if not isinstance(pack_id, str) or not _ID_RE.match(pack_id):
        raise PackError("bad pack id")
    for k in ("version", "min_core"):
        if not _VER_RE.match(str(data.get(k, "0.1.0"))):
            raise PackError(f"bad {k}")
    if data.get("schema", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise PackError("unsupported schema")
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
    return KnowledgePack(
        pack=pack_id, version=str(data.get("version", "0.1.0")),
        min_core=str(data.get("min_core", "0.1.0")),
        app_name=_check_str(data.get("app_name", ""), "app_name"),
        app_versions=_check_str(data.get("app_versions", ""), "app_versions"),
        schema=SCHEMA_VERSION, pruning=tuple(pruning), gates=tuple(gates),
        templates=tuple(templates), affordances=tuple(affordances),
        native_settings=tuple(native_settings),
        drivers=tuple(drivers),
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
    NativeSetting(
        ("natural scrolling on the touchpad",
         "touchpad natural scrolling",
         "タッチパッドのナチュラルスクロール"),
        ("ナチュラルスクロール", "natural scrolling",
         "natural scroll"),
        "org.gnome.desktop.peripherals.touchpad",
        "natural-scroll"),
    NativeSetting(
        ("natural scrolling", "natural scroll",
         "ナチュラルスクロール"),
        ("ナチュラルスクロール", "natural scrolling",
         "natural scroll"),
        "org.gnome.desktop.peripherals.mouse", "natural-scroll"),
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
