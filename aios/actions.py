"""Typed action API (v2).

One action per line, citing the snapshot rev it was planned against
(the rev may be omitted when the runtime binds it)::

    act  <id> @<rev>                  press btn/lnk
    set  <id> "<text>" @<rev>         set txt value
    sel  <id> "<option>" @<rev>       choose a sel option (quoted)
    chk  <id> on|off @<rev>           set checkbox state (idempotent)
    scr  <id> (+|-|=)<n> @<rev>       scroll
    win  <id> focus|close @<rev>      window operation
    key  Enter|Escape|Tab|... @<rev>  keyboard
    wait <ms> @<rev>                  wait, then re-snapshot
    done "<summary>" @<rev>           task complete
    fail "<reason>" @<rev>            cannot / must not proceed
    native gsettings:<schema>:<key>=<value> @<rev>
                                      OS native-API bypass (rule-only)

``native`` is the native-API bypass layer (dynabook probes
2026-12-17: GNOME Settings AdwActionRow buttons 夜間モード(N) /
見る(S) report n_actions=0, grab_focus raises, and Tab /
Alt+mnemonic / do_action(0) / Selection / mouse extents all
fail, while do_action works for genuinely actionable controls).
Where AT-SPI cannot press the control but the OS exposes the
same setting through a native API, the deterministic rule layer
-- never the model -- may emit ``native`` with an allowlisted
gsettings spec (see ``NATIVE_ALLOWLIST``; anything else is
rejected at parse and at validate).  The model grammar (gbnf)
never contains ``native`` and ``parse_batch`` rejects it by
default, so an optimistic grammar-free decode cannot smuggle
it in either.  It is a barrier verb: it changes system state
outside the snapshot tree, so it must be last in a batch.

Parsing is strict; validation is against the snapshot (rev match,
effective-enabled incl. ancestors, kind, option, readonly, and the
destructive-action policy).  Every parse failure is an ActionError.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass, replace
from typing import Optional

from .model import ACTIONABLE, NodeFingerprint, Snapshot

VERBS = ("act", "set", "sel", "chk", "scr", "win", "key", "wait",
         "done", "fail", "native")
WIN_OPS = ("focus", "close")
# Canonical key names.  Chords are lowercase modifiers + key
# (ctrl+s, ctrl+shift+z, shift+Tab); parse() canonicalises
# Control+S / CTRL+S spellings to these.  KEYS is what validate()
# accepts (rules/internal callers may use the full set);
# GRAMMAR_KEYS is the subset the model may decode -- ctrl+w/q
# (close/quit), clipboard chords and F2 (Files rename, rule-only:
# the deterministic files-rename rule sends it only for a named,
# selected file) stay out of the grammar so key cannot become
# a new escape hatch (round-6 containment).
KEYS = ("Enter", "Escape", "Tab", "shift+Tab", "Space",
        "Backspace", "Delete", "F2", "Home", "End", "PageUp", "PageDown",
        "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
        "ctrl+s", "ctrl+shift+s", "ctrl+o", "ctrl+n", "ctrl+w",
        "ctrl+q", "ctrl+t", "ctrl+z", "ctrl+shift+z", "ctrl+y",
        "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+f", "ctrl+h",
        "ctrl+shift+c", "ctrl+shift+v",  # terminal copy/paste, live only
        "ctrl+d",   # bookmark-page, rule-only (not in grammar)
        "ctrl+,",   # preferences shortcut, rule-only
        "ctrl+u",   # terminal line-clear, rule/live only
        "ctrl+Enter", "ctrl+Tab", "ctrl+shift+Tab",
        # Wayland window-activation cycle (live actuator only; never in grammar)
        "alt+Escape", "alt+Tab")
GRAMMAR_KEYS = ("Enter", "Escape", "Tab", "shift+Tab", "Space",
                "Backspace", "Delete", "Home", "End", "PageUp",
                "PageDown", "ArrowUp", "ArrowDown", "ArrowLeft",
                "ArrowRight", "ctrl+s", "ctrl+f", "ctrl+h",
                "ctrl+z", "ctrl+shift+z")
_KEY_MODIFIERS = {"ctrl": "ctrl", "control": "ctrl",
                  "shift": "shift", "alt": "alt", "super": "super",
                  "meta": "super", "cmd": "super",
                  "command": "super"}
_KEY_NAMES = {k.casefold(): k for k in KEYS if "+" not in k}


def canonical_key(raw: str) -> Optional[str]:
    """Canonical KEYS spelling for raw, or None if not a known key."""
    parts = [p.strip() for p in str(raw or "").split("+") if p.strip()]
    if not parts:
        return None
    mods, key = parts[:-1], parts[-1]
    canon_mods = []
    for mod in mods:
        canon = _KEY_MODIFIERS.get(mod.casefold())
        if canon is None or canon in canon_mods:
            return None
        canon_mods.append(canon)
    # Modifier order is fixed ctrl<alt<shift<super in KEYS, except
    # shift+Tab / ctrl+shift+* where shift follows ctrl.
    order = {"ctrl": 0, "alt": 1, "shift": 2, "super": 3}
    canon_mods.sort(key=lambda m: order[m])
    if len(key) == 1:
        key = key.casefold()
    else:
        key = _KEY_NAMES.get(key.casefold(), key)
    canon = "+".join(canon_mods + [key])
    if canon in KEYS:
        return canon
    # Set DG: alt+<letter/digit> is the GTK mnemonic chord.
    # Live/rule only -- GRAMMAR_KEYS excludes it, so the model
    # can never decode it; the actuator sends it only for a
    # resolved candidate whose label carries that mnemonic
    # and whose mnemonic is unique in its window
    # (aios.live._focus_press).  AdwActionRow subpage entries
    # (タイピング(T)) refuse grab_focus and expose no AT-SPI
    # action, but Alt+T activates the row (dynabook probe
    # 2026-12-19, DF slowkeys entry seam).
    if canon_mods == ["alt"] and len(key) == 1 \
            and key.isascii() and key.isalnum():
        return canon
    return None
MAX_WAIT_MS = 10_000


class ActionError(ValueError):
    pass


# ------------------------------------------------- native API bypass
#
# The complete allowlist for the rule-only ``native`` verb:
# schema -> key -> allowed values (canonical spellings), or the
# "uint" sentinel for idle-delay (seconds, bounded).  This is a
# security boundary, not a convenience list: a native spec that
# is not exactly one of these is rejected, so neither a rule bug
# nor a smuggled model line can turn ``native`` into arbitrary
# gsettings (let alone shell) execution.  Values are passed to
# the live runner as an argv list, never through a shell.
_BOOL = ("true", "false")
# Boolean/enum GNOME settings family (post-holdout generalisation,
# 2026-12-17): Tier3 showed the allowlist covered only the exact
# keys Tier1 had needed, so any other Settings toggle died on
# grab_focus refusal.  The expansion is by *family* -- top-bar /
# interface booleans, pointer booleans, notification/sound/a11y
# booleans -- never free-form strings.  Which intent phrase maps
# to which key is setup-pack data (aios.setup_pack
# DEFAULT_NATIVE_SETTINGS, probe-generated at setup time); this
# table stays the hard security boundary a pack cannot widen:
# validate_pack rejects any native setting not listed here.
NATIVE_ALLOWLIST: dict[str, dict[str, object]] = {
    "org.gnome.settings-daemon.plugins.color": {
        "night-light-enabled": _BOOL,
    },
    "org.gnome.desktop.interface": {
        "text-scaling-factor": ("1.0", "1.25"),
        "color-scheme": ("prefer-dark", "prefer-light", "default"),
        "clock-format": ("24h", "12h"),
        "show-battery-percentage": _BOOL,
        "clock-show-weekday": _BOOL,
        "clock-show-date": _BOOL,
        "clock-show-seconds": _BOOL,
        "enable-animations": _BOOL,
        "enable-hot-corners": _BOOL,
        "locate-pointer": _BOOL,
        "cursor-blink": _BOOL,
    },
    "org.gnome.desktop.session": {
        # Screen-blank idle delay in seconds (uint32 in
        # gsettings; 0 = never).  Bounded to a day: the rule
        # layer only ever emits whole minutes from the task.
        "idle-delay": "uint",
    },
    "org.gnome.desktop.peripherals.mouse": {
        "natural-scroll": _BOOL,
        "left-handed": _BOOL,
    },
    "org.gnome.desktop.peripherals.touchpad": {
        "natural-scroll": _BOOL,
        "tap-to-click": _BOOL,
        "two-finger-scrolling-enabled": _BOOL,
        "disable-while-typing": _BOOL,
        "tap-and-drag": _BOOL,
        "tap-and-drag-lock": _BOOL,
        "edge-scrolling-enabled": _BOOL,
        # touchpad left-handed is an enum ('mouse'/'left'/
        # 'right') on Fedora 45 -- probe-verified, not bool.
    },
    "org.gnome.desktop.notifications": {
        "show-banners": _BOOL,
        "show-in-lock-screen": _BOOL,
    },
    "org.gnome.desktop.sound": {
        "event-sounds": _BOOL,
        "input-feedback-sounds": _BOOL,
        "allow-volume-above-100-percent": _BOOL,
    },
    "org.gnome.desktop.a11y.applications": {
        "screen-magnifier-enabled": _BOOL,
        "screen-reader-enabled": _BOOL,
        "screen-keyboard-enabled": _BOOL,
    },
    # Break-reminder booleans + shell log-out visibility:
    # setup-pack probe family (unknown-F pack measurement).
    # Intent->key mapping is pack data; this table only bounds
    # which bool keys a pack may ever name.
    "org.gnome.desktop.break-reminders.eyesight": {
        "notify": _BOOL, "play-sound": _BOOL,
        "fade-screen": _BOOL, "lock-screen": _BOOL,
        "countdown": _BOOL, "notify-upcoming": _BOOL,
        "notify-overdue": _BOOL,
    },
    "org.gnome.desktop.break-reminders.movement": {
        "notify": _BOOL, "play-sound": _BOOL,
        "fade-screen": _BOOL, "lock-screen": _BOOL,
        "countdown": _BOOL, "notify-upcoming": _BOOL,
        "notify-overdue": _BOOL,
    },
    "org.gnome.shell": {
        "always-show-log-out": _BOOL,
    },
    # Settings subpage family (post-H): privacy/multitasking/
    # search/keyboard rows are focusable-only AdwActionRows;
    # pack probe may map these bool keys, nothing else.
    "org.gnome.desktop.screensaver": {
        "lock-enabled": _BOOL,
        "idle-activation-enabled": _BOOL,
    },
    "org.gnome.mutter": {
        "edge-tiling": _BOOL,
        "dynamic-workspaces": _BOOL,
        "workspaces-only-on-primary": _BOOL,
        "attach-modal-dialogs": _BOOL,
        "auto-maximize": _BOOL,
    },
    "org.gnome.desktop.search-providers": {
        "disable-external": _BOOL,
    },
    "org.gnome.desktop.peripherals.keyboard": {
        "repeat": _BOOL,
    },
    "org.gnome.desktop.wm.preferences": {
        "audible-bell": _BOOL,
        "visual-bell": _BOOL,
        "auto-raise": _BOOL,
        "focus-new-windows": ("smart", "strict"),
    },
    # Post-M allowlist families (pack-probeable bool only):
    # power / sound / mutter / a11y-interface rows that died
    # L4 in M; intent mapping remains pack data.
    "org.gnome.settings-daemon.plugins.power": {
        "idle-dim": _BOOL,
        "ambient-enabled": _BOOL,
        "power-button-action": ("interactive", "suspend",
                                "hibernate", "poweroff",
                                "nothing"),
    },
    "org.gnome.desktop.a11y": {
        "always-show-universal-access-status": _BOOL,
        "always-show-text-caret": _BOOL,
    },
    # Post-N families (set O): privacy / calendar / datetime /
    # location / media-handling bool rows, pack-probeable only.
    "org.gnome.desktop.privacy": {
        # Probe 2026-12-18: privacy panel subpages are only
        # 画面ロック/位置情報/ファイル履歴/カメラ/Thunderbolt/
        # デバイスセキュリティ; disable-microphone/sound-output
        # have no UI row at all (hidden keys, native only).
        "disable-microphone": _BOOL,
        "disable-sound-output": _BOOL,
        "disable-camera": _BOOL,
        "remember-recent-files": _BOOL,
        "remove-old-trash-files": _BOOL,
        "remove-old-temp-files": _BOOL,
        "report-technical-problems": _BOOL,
        "send-software-usage-stats": _BOOL,
    },
    "org.gnome.desktop.calendar": {
        "show-weekdate": _BOOL,
    },
    "org.gnome.desktop.datetime": {
        "automatic-timezone": _BOOL,
    },
    "org.gnome.system.location": {
        "enabled": _BOOL,
    },
    "org.gnome.desktop.media-handling": {
        "automount": _BOOL,
        "automount-open": _BOOL,
        "autorun-never": _BOOL,
    },
    # Post-V families (set W): a11y subpanel rows are nested
    # switch rows / subpage-only; pack-probeable bool only.
    "org.gnome.desktop.a11y.interface": {
        "show-status-shapes": _BOOL,
        "high-contrast": _BOOL,
    },
    "org.gnome.desktop.a11y.magnifier": {
        "show-cross-hairs": _BOOL,
        "cross-hairs-clip": _BOOL,
        "invert-lightness": _BOOL,
        "lens-mode": _BOOL,
        "scroll-at-edges": _BOOL,
    },
    "org.gnome.desktop.a11y.mouse": {
        "dwell-click-enabled": _BOOL,
        "secondary-click-enabled": _BOOL,
    },
}
NATIVE_IDLE_DELAY_MAX = 86_400
_NATIVE_SPEC_RE = re.compile(
    r"^gsettings:([a-z0-9]+(?:[.-][a-z0-9]+)*):([a-z0-9-]+)=(\S+)$")


def parse_native_spec(spec: str) -> tuple[str, str, str]:
    """Allowlisted gsettings spec -> (schema, key, canonical value).

    Raises ActionError for anything outside NATIVE_ALLOWLIST:
    unknown schema/key, a value the key does not allow, shell
    metacharacters, quoting, whitespace -- all of it.  Numeric
    spellings canonicalise (``0600`` -> ``600``, ``1.250`` is
    still rejected: text-scaling values are exact spellings).
    """
    m = _NATIVE_SPEC_RE.match(spec or "")
    if not m:
        raise ActionError(
            f"bad native spec {spec!r}; want "
            "gsettings:<schema>:<key>=<value> from the allowlist")
    schema, key, value = m.groups()
    allowed = NATIVE_ALLOWLIST.get(schema, {}).get(key)
    if allowed is None:
        raise ActionError(
            f"native spec not allowlisted: {schema} {key}")
    if allowed == "uint":
        if not re.fullmatch(r"\d+", value):
            raise ActionError(
                f"native {key} wants a uint, got {value!r}")
        amount = int(value)
        if amount > NATIVE_IDLE_DELAY_MAX:
            raise ActionError(
                f"native {key} out of range: {amount} > "
                f"{NATIVE_IDLE_DELAY_MAX}")
        value = str(amount)
    elif value not in allowed:  # type: ignore[operator]
        raise ActionError(
            f"native {key} value {value!r} not in {allowed}")
    return schema, key, value


# Native settings-panel spec (probe 2026-12-17 night):
# sidebar AdwActionRows cannot be pressed via AT-SPI
# (do_action absent, select_child/grab_focus do not switch),
# but re-invoking the CLI deep link / GAction launch-panel
# switches panels deterministically.  Spec shape:
#   settings-panel:<panel-id>
# Panel ids are a closed allowlist (gnome-control-center
# panel/subpanel ids observed in eval launches + probe);
# anything else is rejected, so this can never become
# arbitrary command execution.  Route must be labelled
# native, never GUI success.
SETTINGS_PANEL_ALLOWLIST = frozenset({
    "about", "appearance", "applications", "background",
    "bluetooth", "calendar", "children", "color", "datetime",
    "display", "keyboard", "mouse", "multitasking", "network",
    "notifications", "online-accounts", "power", "printers",
    "privacy", "removable-media", "search", "sharing",
    "sound", "system", "universal-access", "wellbeing",
})
_NATIVE_PANEL_RE = re.compile(r"^settings-panel:([a-z][a-z-]*)$")


# Native app-setting spec (set AY): a bool gsettings key the
# setup probe verified has NO preferences row (negative map:
# lockdown/disable/no-summary keys).  The GUI route does not
# exist, so the driver layer sets it natively, labelled
# native, never GUI success.  Boundary: bool values only,
# reverse-DNS schema + bare key, and sensitive system
# schemas are rejected outright -- a pack cannot turn this
# into arbitrary system configuration.  The model grammar
# never contains native; only the rule layer emits this,
# and only for a key named in the pack negative_rows.
#   app-setting:<schema>:<key>=true|false
# Set BV: a relocatable schema is addressed
# <schema>:/<instance/path>/ (plain id fails in gsettings:
# BU Epiphany.state).  Path segments are plain dconf path
# components, trailing slash required, no dot segments.
_NATIVE_APP_SETTING_RE = re.compile(
    r"^app-setting:([a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)+"
    r"(?::/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*/)??)"
    r":([a-z0-9-]+)=(true|false)$")
# Set CG: narrow benign exceptions inside broad denied
# families -- housekeeping donation reminder and Tracker
# indexing keys are GUI-less (negative map) and setting
# them is ordinary app configuration, unlike the rest of
# settings-daemon / freedesktop system schemas.
_APP_SETTING_ALLOW_PREFIXES = (
    "org.gnome.settings-daemon.plugins.housekeeping",
    "org.freedesktop.Tracker3",
)
_APP_SETTING_DENY_PREFIXES = (
    "org.gnome.desktop.lockdown",
    "org.gnome.desktop.remote-access",
    "org.gnome.desktop.sharing",
    "org.gnome.settings-daemon",
    "org.gnome.system",
    "org.freedesktop",
)


def app_setting_denied(base: str) -> bool:
    """True when a native app-setting schema is denied
    (sensitive system family, minus CG benign exceptions).
    Setup probe uses the same predicate so pack
    negative_rows never record an unclosable key."""
    if any(base == a or base.startswith(a + ".")
           for a in _APP_SETTING_ALLOW_PREFIXES):
        return False
    return any(base == d or base.startswith(d + ".")
               for d in _APP_SETTING_DENY_PREFIXES)


def parse_native_app_setting_spec(spec: str):
    """app-setting spec -> (schema, key, value) or None.

    Raises ActionError for an app-setting-shaped spec with a
    denied schema."""
    m = _NATIVE_APP_SETTING_RE.match(spec or "")
    if not m:
        if (spec or "").startswith("app-setting"):
            raise ActionError(f"bad native app-setting spec {spec!r}")
        return None
    schema, key, value = m.groups()
    base = schema.split(":", 1)[0]
    if app_setting_denied(base):
        raise ActionError(
            f"native app-setting schema denied: {schema!r}")
    return schema, key, value


def parse_native_panel_spec(spec: str):
    """settings-panel:<id> -> panel id, or None if not that shape.

    Raises ActionError for a panel-shaped spec whose id is
    outside SETTINGS_PANEL_ALLOWLIST.
    """
    m = _NATIVE_PANEL_RE.match(spec or "")
    if not m:
        if (spec or "").startswith("settings-panel"):
            raise ActionError(f"bad native panel spec {spec!r}")
        return None
    panel = m.group(1)
    if panel not in SETTINGS_PANEL_ALLOWLIST:
        raise ActionError(
            f"native panel not allowlisted: {panel!r}")
    return panel


_NATIVE_FILE_RE = re.compile(
    r"^file-(rename|trash|copy):([\w.\-]+)(?:=([\w.\-]+))?$")


# Native GTK-action spec (set AS): setup probing records a
# probe-verified app.preferences-family action (org.gtk.Actions
# DescribeAll in isolation); runtime arrival may activate it
# once instead of hunting the hamburger menu.  Boundary: only
# parameterless preferences/settings/options actions, reverse-DNS
# bus name + object path, no other action name can be named --
# a pack cannot turn this into arbitrary D-Bus activation.
#   gtk-action:app.preferences@org.gnome.Epiphany/org/gnome/Epiphany
_NATIVE_GTK_ACTION_RE = re.compile(
    r"^gtk-action:(app\.(?:preferences|settings|options))"
    r"@([a-zA-Z][a-zA-Z0-9_-]*(?:\.[a-zA-Z0-9_-]+)+)"
    r"(/[a-zA-Z0-9_/.-]+)$")


def parse_native_gtk_action_spec(spec: str):
    """gtk-action spec -> (action_id, bus_name, object_path) or None."""
    m = _NATIVE_GTK_ACTION_RE.match(spec or "")
    if not m:
        if (spec or "").startswith("gtk-action"):
            raise ActionError(f"bad native gtk-action spec {spec!r}")
        return None
    action_id, bus, path = m.groups()
    if ".." in path or path.endswith("/"):
        raise ActionError(f"bad native gtk-action path {path!r}")
    return action_id, bus, path


def parse_native_file_spec(spec: str):
    """file-rename/copy:<old>=<new> / file-trash:<name> or None.

    Bare names only: no slash, no dot-dot, no shell syntax.
    The live executor confines them to its configured root;
    a spec alone never names a path.  Copy is --no-clobber:
    an existing destination is an error, never an overwrite.
    """
    m = _NATIVE_FILE_RE.match(spec or "")
    if not m:
        return None
    op, old, new = m.groups()
    if old in (".", "..") or (new in (".", "..")):
        raise ActionError(f"bad native file spec {spec!r}")
    if op in ("rename", "copy") and (not new or new == old):
        raise ActionError(f"bad native file spec {spec!r}")
    if op == "trash" and new:
        raise ActionError(f"bad native file spec {spec!r}")
    return op, old, new


# --- native text insertion (Tier2 probe 2026-12-17) ---
# Synthetic typing inserts nothing into LibreOffice/Vivaldi
# from an ssh-launched session, but UNO (pyuno, socket accept)
# edits+stores Writer/Calc documents and CDP Input.insertText
# (browser-level WS + Target.attachToTarget flatten; direct
# page WS hangs in Vivaldi) fills Chromium fields.  Specs carry
# base64url payloads so arbitrary text stays one token:
#   uno-writer-set:<file>:<b64>
#   uno-writer-append:<file>:<b64>          (paragraph append)
#   uno-writer-replace:<file>:<b64old>=<b64new>
#   uno-calc-replace:<file>:<b64old>=<b64new>  (unique cell)
#   uno-calc-cell:<file>:<A1addr>=<b64new>     (named cell)
#   uno-calc-row:<file>:<b64row>:<b64old>=<b64new>
#       (row whose first cell is <row>, its unique <old> cell)
#   cdp-insert:<b64field>=<b64text>
# Append/row/cell are the post-holdout generalisation: Tier3
# append-paragraph and stock-count phrasing matched no rule,
# while set/replace/unique-value did.  <file> is a bare
# basename (executor matches the open UNO component by URL
# basename); payloads are capped and NUL-free.
NATIVE_TEXT_MAX = 2000
_B64 = r"[A-Za-z0-9_-]+"
_NATIVE_TEXT_RE = re.compile(
    r"^(uno-writer-set|uno-writer-append|uno-writer-replace"
    r"|uno-calc-replace)"
    r":([\w.\-]+):(" + _B64 + r")(?:=(" + _B64 + r"))?$")
_NATIVE_CALC_CELL_RE = re.compile(
    r"^uno-calc-cell:([\w.\-]+):([A-Za-z]{1,2}[1-9]\d*)"
    r"=(" + _B64 + r")$")
_NATIVE_CALC_ROW_RE = re.compile(
    r"^uno-calc-row:([\w.\-]+):(" + _B64 + r"):(" + _B64 + r")"
    r"=(" + _B64 + r")$")
_NATIVE_CDP_RE = re.compile(
    r"^cdp-insert:(" + _B64 + r")=(" + _B64 + r")$")
_NATIVE_CLIPBOARD_RE = re.compile(
    r"^clipboard-set:(" + _B64 + r")$")


def _b64_encode(text: str) -> str:
    return base64.urlsafe_b64encode(
        text.encode("utf-8")).decode().rstrip("=")


def _b64_decode(token: str, what: str) -> str:
    try:
        raw = base64.urlsafe_b64decode(
            token + "=" * (-len(token) % 4))
        text = raw.decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise ActionError(f"bad native {what} payload")
    if len(text) > NATIVE_TEXT_MAX or "\x00" in text:
        raise ActionError(f"native {what} payload out of bounds")
    if _b64_encode(text) != token:
        raise ActionError(f"non-canonical native {what} payload")
    return text


def parse_native_text_spec(spec: str):
    """UNO/CDP text spec -> tuple, or None if not that shape.

    Raises ActionError for a text-shaped spec that is invalid
    (bad basename, bad/oversized payload, missing operand).
    """
    m = _NATIVE_CALC_CELL_RE.match(spec or "")
    if m:
        filename, addr, payload = m.groups()
        if filename in (".", "..") or ".." in filename:
            raise ActionError(f"bad native file {filename!r}")
        return ("uno-calc-cell", filename, addr.upper(),
                _b64_decode(payload, "uno-calc-cell"))
    m = _NATIVE_CALC_ROW_RE.match(spec or "")
    if m:
        filename, row_b, old_b, new_b = m.groups()
        if filename in (".", "..") or ".." in filename:
            raise ActionError(f"bad native file {filename!r}")
        row = _b64_decode(row_b, "uno-calc-row")
        old = _b64_decode(old_b, "uno-calc-row")
        new = _b64_decode(new_b, "uno-calc-row")
        if not row or not old or old == new:
            raise ActionError("uno-calc-row wants row/old/new")
        return "uno-calc-row", filename, row, (old, new)
    m = _NATIVE_TEXT_RE.match(spec or "")
    if m:
        op, filename, first, second = m.groups()
        if filename in (".", "..") or ".." in filename:
            raise ActionError(f"bad native file {filename!r}")
        if op in ("uno-writer-set", "uno-writer-append"):
            if second is not None:
                raise ActionError(f"{op} takes one payload")
            text = _b64_decode(first, op)
            if op == "uno-writer-append" and not text.strip():
                raise ActionError("uno-writer-append wants text")
            return op, filename, text, None
        if second is None:
            raise ActionError(f"{op} wants <old>=<new>")
        old = _b64_decode(first, op)
        new = _b64_decode(second, op)
        if not old or old == new:
            raise ActionError(f"{op} old/new must differ")
        return op, filename, old, new
    m = _NATIVE_CLIPBOARD_RE.match(spec or "")
    if m:
        text = _b64_decode(m.group(1), "clipboard-set")
        if not text.strip():
            raise ActionError("clipboard-set wants text")
        return "clipboard-set", None, text, None
    m = _NATIVE_CDP_RE.match(spec or "")
    if m:
        field = _b64_decode(m.group(1), "cdp-insert field")
        text = _b64_decode(m.group(2), "cdp-insert")
        if not field or not text:
            raise ActionError("cdp-insert wants field and text")
        return "cdp-insert", None, field, text
    if (spec or "").startswith(("uno-", "cdp-", "clipboard-")):
        raise ActionError(f"bad native text spec {spec!r}")
    return None


def canonical_native_spec(spec: str) -> str:
    text_spec = parse_native_text_spec(spec)
    if text_spec:
        op, filename, first, second = text_spec
        if op == "cdp-insert":
            return (f"cdp-insert:{_b64_encode(first)}"
                    f"={_b64_encode(second)}")
        if op == "clipboard-set":
            return f"clipboard-set:{_b64_encode(first)}"
        if op == "uno-calc-cell":
            return (f"uno-calc-cell:{filename}:{first}"
                    f"={_b64_encode(second)}")
        if op == "uno-calc-row":
            old, new = second
            return (f"uno-calc-row:{filename}:"
                    f"{_b64_encode(first)}:{_b64_encode(old)}"
                    f"={_b64_encode(new)}")
        if second is None:
            return f"{op}:{filename}:{_b64_encode(first)}"
        return (f"{op}:{filename}:{_b64_encode(first)}"
                f"={_b64_encode(second)}")
    file_spec = parse_native_file_spec(spec)
    if file_spec:
        op, old, new = file_spec
        return f"file-{op}:{old}" + (f"={new}" if new else "")
    app_setting = parse_native_app_setting_spec(spec)
    if app_setting:
        return (f"app-setting:{app_setting[0]}:"
                f"{app_setting[1]}={app_setting[2]}")
    panel = parse_native_panel_spec(spec)
    if panel:
        return f"settings-panel:{panel}"
    gtk = parse_native_gtk_action_spec(spec)
    if gtk:
        return f"gtk-action:{gtk[0]}@{gtk[1]}{gtk[2]}"
    schema, key, value = parse_native_spec(spec)
    return f"gsettings:{schema}:{key}={value}"


def native_argv(spec: str, root: str = None) -> list[str]:
    """argv for the live runner (no shell, allowlist-checked).

    File ops require the executor's configured root; without
    one they refuse rather than guessing a directory.  UNO/CDP
    text specs have no argv (the live executor dispatches them
    to its UNO/CDP clients); [] signals that path.
    """
    if parse_native_text_spec(spec):
        return []
    app_setting = parse_native_app_setting_spec(spec)
    if app_setting:
        return ["gsettings", "set", app_setting[0],
                app_setting[1], app_setting[2]]
    panel = parse_native_panel_spec(spec)
    if panel:
        # CLI deep-link re-invoke (probe-verified switch);
        # argv only, panel id allowlist-checked above.
        return ["gnome-control-center", panel]
    gtk = parse_native_gtk_action_spec(spec)
    if gtk:
        action_id, bus, path = gtk
        # org.gtk.Actions.Activate(name, parameter[], platform_data{})
        # via gdbus argv only; action name is the unprefixed part.
        return ["gdbus", "call", "--session", "--dest", bus,
                "--object-path", path, "--method",
                "org.gtk.Actions.Activate",
                action_id.split(".", 1)[1], "[]", "{}"]
    file_spec = parse_native_file_spec(spec)
    if file_spec:
        if not root:
            raise ActionError(
                "native file op needs a configured root")
        op, old, new = file_spec
        import os
        src = os.path.join(root, old)
        if op == "trash":
            return ["gio", "trash", "--", src]
        if op == "copy":
            return ["cp", "--no-clobber", "--", src,
                    os.path.join(root, new)]
        return ["mv", "--no-clobber", "--", src,
                os.path.join(root, new)]
    schema, key, value = parse_native_spec(spec)
    return ["gsettings", "set", schema, key, value]


@dataclass(frozen=True)
class Action:
    verb: str
    rev: int
    target: Optional[str] = None
    arg: Optional[str] = None
    # int for wait/scroll offsets; float only for rule-emitted
    # absolute slider values (mouse speed 0.5, set EA/EB --
    # the model grammar stays integer-only).
    amount: Optional[float] = None
    absolute: bool = False
    target_fingerprint: Optional[NodeFingerprint] = None

    def to_line(self) -> str:
        q = lambda s: json.dumps(s or "", ensure_ascii=False)
        if self.verb == "act":
            body = f"act {self.target}"
        elif self.verb == "set":
            body = f"set {self.target} {q(self.arg)}"
        elif self.verb == "sel":
            body = f"sel {self.target} {q(self.arg)}"
        elif self.verb == "chk":
            body = f"chk {self.target} {self.arg}"
        elif self.verb == "scr":
            body = f"scr {self.target} " + (
                f"={self.amount:g}" if self.absolute
                else f"{self.amount:+d}")
        elif self.verb == "win":
            body = f"win {self.target} {self.arg}"
        elif self.verb == "key":
            body = f"key {self.arg}"
        elif self.verb == "wait":
            body = f"wait {self.amount}"
        elif self.verb in ("done", "fail"):
            body = f"{self.verb} {q(self.arg)}"
        elif self.verb == "native":
            # Canonicalise (and allowlist-check) on the way out:
            # a hand-built Action with a bad spec must not even
            # serialise into history/trajectory as if it ran.
            body = f"native {canonical_native_spec(self.arg or '')}"
        else:
            raise ActionError(f"unknown verb {self.verb!r}")
        return f"{body} @{self.rev}"


def native_action(rev: int, schema: str, key: str,
                  value: object) -> Action:
    """Rule-layer constructor for a native bypass action.

    The spec is allowlist-checked here, so a rule cannot even
    construct a native action outside NATIVE_ALLOWLIST.
    """
    spec = canonical_native_spec(f"gsettings:{schema}:{key}={value}")
    return Action("native", rev, arg=spec)


def native_app_setting_action(rev: int, schema: str, key: str,
                              value: bool) -> Action:
    """Rule-layer constructor for a negative-map native set
    (bool only, denied schemas rejected at construction)."""
    spec = canonical_native_spec(
        f"app-setting:{schema}:{key}="
        f"{'true' if value else 'false'}")
    return Action("native", rev, arg=spec)


def native_panel_action(rev: int, panel: str) -> Action:
    """Rule-layer native Settings panel navigation (allowlisted)."""
    spec = canonical_native_spec(f"settings-panel:{panel}")
    return Action("native", rev, arg=spec)


def native_gtk_action_action(rev: int, action_id: str,
                             bus_name: str, object_path: str) -> Action:
    """Rule-layer GTK preferences-action activation (allowlisted)."""
    spec = canonical_native_spec(
        f"gtk-action:{action_id}@{bus_name}{object_path}")
    return Action("native", rev, arg=spec)


def native_file_action(rev: int, op: str, old: str,
                       new: str = None) -> Action:
    """Rule-layer native file rename/trash (root-confined)."""
    spec = canonical_native_spec(
        f"file-{op}:{old}" + (f"={new}" if new else ""))
    return Action("native", rev, arg=spec)


def native_text_action(rev: int, op: str, filename, first: str,
                       second: str = None) -> Action:
    """Rule-layer UNO/CDP text-insertion action (validated)."""
    if op == "cdp-insert":
        spec = (f"cdp-insert:{_b64_encode(first)}"
                f"={_b64_encode(second or '')}")
    elif op == "clipboard-set":
        spec = f"clipboard-set:{_b64_encode(first)}"
    elif op == "uno-calc-cell":
        # first is the plain A1 address, second the new value.
        spec = (f"uno-calc-cell:{filename}:{first}"
                f"={_b64_encode(second or '')}")
    elif op == "uno-calc-row":
        # first is the row label, second an (old, new) pair.
        old, new = second
        spec = (f"uno-calc-row:{filename}:{_b64_encode(first)}"
                f":{_b64_encode(old)}={_b64_encode(new)}")
    elif second is None:
        spec = f"{op}:{filename}:{_b64_encode(first)}"
    else:
        spec = (f"{op}:{filename}:{_b64_encode(first)}"
                f"={_b64_encode(second)}")
    return Action("native", rev, arg=canonical_native_spec(spec))


_REV_RE = re.compile(r"^(.*?)(?:\s+@(\d+))?\s*$")
_ID = r"([A-Za-z][A-Za-z0-9_-]*)"
_STR = r'("(?:[^"\\\n]|\\.)*")'
_PATTERNS = [
    ("act", re.compile(rf"^act {_ID}$")),
    ("set", re.compile(rf"^set {_ID} {_STR}$")),
    ("sel", re.compile(rf"^sel {_ID} (?:{_STR}|([\w-]+))$")),
    ("chk", re.compile(rf"^chk {_ID} (on|off)$")),
    ("scr", re.compile(
        rf"^scr {_ID} ([+-]\d+|=-?\d+(?:\.\d+)?)$")),
    ("win", re.compile(rf"^win {_ID} (focus|close)$")),
    ("key", re.compile(r"^key ([A-Za-z]+(?:\+[A-Za-z]+)*)$")),
    ("wait", re.compile(r"^wait (\d+)$")),
    ("done", re.compile(rf"^done {_STR}$")),
    ("fail", re.compile(rf"^fail {_STR}$")),
    ("native", re.compile(r"^native (\S+)$")),
]


def _loads(raw: str) -> str:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ActionError(f"bad string literal {raw!r}: {exc}") from exc


def parse(line: str, default_rev: Optional[int] = None) -> Action:
    line = line.strip().strip("`").strip()
    m = _REV_RE.match(line)
    if not m or not m.group(1).strip():
        raise ActionError(f"unparseable action: {line!r}")
    body = m.group(1).strip()
    if m.group(2) is not None:
        rev = int(m.group(2))
    elif default_rev is not None:
        rev = default_rev
    else:
        raise ActionError(f"action must end with @<rev>: {line!r}")
    for verb, pattern in _PATTERNS:
        pm = pattern.match(body)
        if not pm:
            continue
        g = pm.groups()
        if verb == "act":
            return Action(verb, rev, target=g[0])
        if verb == "set":
            return Action(verb, rev, target=g[0], arg=_loads(g[1]))
        if verb == "sel":
            return Action(verb, rev, target=g[0],
                          arg=_loads(g[1]) if g[1] else g[2])
        if verb == "chk":
            return Action(verb, rev, target=g[0], arg=g[1])
        if verb == "scr":
            raw = g[1]
            if raw.startswith("="):
                num = raw[1:]
                return Action(
                    verb, rev, target=g[0],
                    amount=(float(num) if "." in num
                            else int(num)),
                    absolute=True)
            return Action(verb, rev, target=g[0], amount=int(raw))
        if verb == "win":
            return Action(verb, rev, target=g[0], arg=g[1])
        if verb == "key":
            return Action(verb, rev, arg=canonical_key(g[0]) or g[0])
        if verb == "wait":
            return Action(verb, rev, amount=int(g[0]))
        if verb in ("done", "fail"):
            return Action(verb, rev, arg=_loads(g[0]))
        if verb == "native":
            # Allowlist is enforced at parse: a non-allowlisted
            # spec is not a well-formed action at all.
            return Action(verb, rev,
                          arg=canonical_native_spec(g[0]))
    raise ActionError(f"unparseable action: {line!r}")


# native is recognised here so a model line emitting it is
# extracted and then rejected by parse_batch (rule-only verb),
# instead of being silently treated as prose.
_ACTION_LINE_RE = re.compile(
    r"^\s*(act|set|sel|chk|scr|win|key|wait|done|fail|native)\s+.*$")


def extract_action_line(text: str) -> str:
    """First action-looking line of model output (shared by agent+eval)."""
    for raw in text.splitlines():
        line = raw.strip().strip("`").strip()
        if _ACTION_LINE_RE.match(line):
            return line
    return text.strip().splitlines()[0].strip() if text.strip() else ""


def extract_action_lines(text: str) -> list[str]:
    """Consecutive action-looking lines from the first one (batch output).

    Prose before the first action and anything after the batch ends is
    dropped; validation of the lines themselves is parse_batch's job.
    """
    lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip().strip("`").strip()
        if _ACTION_LINE_RE.match(line):
            lines.append(line)
        elif lines:
            break
    if not lines:
        first = extract_action_line(text)
        return [first] if first else []
    return lines


def validate(action: Action, snapshot: Snapshot,
             allow_destructive: bool = False) -> Action:
    if action.verb not in VERBS:
        raise ActionError(f"unknown verb {action.verb!r}")
    if action.rev != snapshot.rev:
        if (action.verb in ("wait", "key", "done", "fail")
                or (action.verb == "native" and (action.arg or "")
                    .startswith("gtk-action:"))) \
                and action.target is None:
            # Targetless verbs carry no fingerprint to protect:
            # the model planned wait/key against the previous
            # snapshot rev (async menu render bumped it), and
            # rejecting burned a decode + error budget on every
            # unknown-app run (D decibels/tour).  Rebind to the
            # current rev; targeted actions still mismatch.
            action = replace(action, rev=snapshot.rev)
        else:
            raise ActionError(
                f"rev mismatch: action @{action.rev}, "
                f"snapshot @{snapshot.rev}")
    if action.verb == "wait":
        if action.amount is None or not 0 <= action.amount <= MAX_WAIT_MS:
            raise ActionError(f"wait out of range: {action.amount}")
        return action
    if action.verb in ("done", "fail"):
        return action
    if action.verb == "key":
        canon = canonical_key(action.arg or "")
        if canon is None:
            raise ActionError(f"bad key {action.arg!r}; want one of {KEYS}")
        return replace(action, arg=canon) if canon != action.arg \
            else action
    if action.verb == "native":
        # No snapshot node: the bypass exists precisely because
        # the AT-SPI tree cannot operate the control.  The
        # allowlist is the whole validation (plus rev above);
        # a target on a native action is a construction bug.
        if action.target is not None:
            raise ActionError("native takes no target node")
        canon = canonical_native_spec(action.arg or "")
        return replace(action, arg=canon) if canon != action.arg \
            else action

    node = snapshot.find(action.target or "")
    if node is None:
        raise ActionError(f"unknown node id: {action.target!r}")
    if not snapshot.effective_enabled(node.id):
        raise ActionError(f"node {node.id} is disabled (or an ancestor is)")
    if node.destructive and not allow_destructive:
        raise ActionError(
            f"node {node.id} is destructive (!); confirmation policy required")
    if node.readonly and action.verb in ("set", "sel", "chk"):
        raise ActionError(f"node {node.id} is readonly")

    # Set BE GtkNotebook: page tabs report n_actions=0 /
    # non-focusable yet are the only route to inactive-page
    # interiors; live act presses them via grab_focus+Enter
    # (focus-proven, never blind).  Set BP: sidebar page
    # tabs (list/tree item, BO Typing Booster) are the same
    # shape; live act selects them via select_child /
    # proven-focus Enter.  Grammar still never offers
    # noact nodes to the model -- rule-only route.
    if action.verb in ("act", "chk") and not node.pressable \
            and not (action.verb == "act"
                     and node.role in ("page tab", "list item",
                                       "tree item")):
        raise ActionError(
            f"node {node.id} has no AT-SPI actions and is not "
            "focusable (n_actions=0); it is a wrapper/dead "
            "control, not pressable")
    if action.verb == "act" and node.kind not in ACTIONABLE:
        hint = " (use chk <id> on|off)" if node.kind == "chk" else ""
        raise ActionError(f"act needs {'/'.join(ACTIONABLE)}, got {node.kind}{hint}")
    elif action.verb == "set" and node.kind != "txt":
        raise ActionError(f"set needs txt, got {node.kind}")
    elif action.verb == "sel":
        if node.kind != "sel":
            raise ActionError(f"sel needs sel, got {node.kind}")
        if node.options and action.arg not in node.options:
            raise ActionError(
                f"option {action.arg!r} not in {node.options} for {node.id}")
        # Empty options = options not exposed (Firefox closed
        # <select>): rule-only sel by type-ahead; grammar never
        # emits it (gbnf requires known options).
    elif action.verb == "chk" and node.kind != "chk":
        raise ActionError(f"chk needs chk, got {node.kind}")
    elif action.verb == "scr" and node.kind != "scr":
        raise ActionError(f"scr needs scr, got {node.kind}")
    elif action.verb == "win":
        if node.kind != "win":
            raise ActionError(f"win needs win, got {node.kind}")
        if action.arg not in WIN_OPS:
            raise ActionError(f"bad win op {action.arg!r}")
    if action.target is not None and action.target_fingerprint is None:
        return replace(action, target_fingerprint=snapshot.fingerprint(node.id))
    return action


def parse_and_validate(line: str, snapshot: Snapshot,
                       allow_destructive: bool = False) -> Action:
    return validate(parse(line, default_rev=snapshot.rev), snapshot,
                    allow_destructive=allow_destructive)


BARRIER_VERBS = {"act", "win", "key", "wait", "done", "fail",
                 "native"}
STATE_VERBS = {"set", "sel", "chk", "scr"}


def parse_batch(text: str, snapshot: Snapshot,
                allow_destructive: bool = False,
                max_batch: int = 6,
                dedupe_batch: bool = False,
                allow_native: bool = False) -> list[Action]:
    """Latency-first: several state actions + at most one trailing barrier.

    One decode can emit e.g. set+sel+chk+act instead of four LLM
    round-trips.  A barrier (act/win/key/...) may change UI structure,
    so it must be last and unique; state actions before it must target
    distinct nodes.

    ``dedupe_batch`` (opt-in, failure-classification fix 4): a state
    target repeated in one batch keeps only its last action instead
    of raising.  The contained run burned 43-52s on an unrecorded
    duplicate-target error loop (account-delete); the last write is
    the model's final intent, so applying it beats a re-decode.
    Default off: duplicates still raise, preserving comparability
    with conditions measured before this flag existed.  Every line
    is still validated (a dropped earlier duplicate must itself be
    legal) and ``max_batch`` counts lines before dedupe.

    ``allow_native`` defaults False: ``native`` is rule-only, and
    this is the model-output path (the GBNF grammar never offers
    it; the optimistic grammar-free decode must not smuggle it).
    Only internal callers replaying a recorded rule batch opt in.
    """
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        raise ActionError("empty batch")
    if len(lines) > max_batch:
        raise ActionError(f"batch too large: {len(lines)} > {max_batch}")
    actions = [parse_and_validate(ln, snapshot,
                                  allow_destructive=allow_destructive)
               for ln in lines]
    if not allow_native and any(a.verb == "native" for a in actions):
        raise ActionError(
            "native is a rule-only verb (native API bypass); "
            "operate the controls in the snapshot instead")
    for i, a in enumerate(actions):
        if a.verb in BARRIER_VERBS and i != len(actions) - 1:
            raise ActionError(
                f"barrier verb {a.verb!r} must be last in batch")
    if dedupe_batch:
        last_at = {a.target: i for i, a in enumerate(actions)
                   if a.verb in STATE_VERBS}
        return [a for i, a in enumerate(actions)
                if a.verb not in STATE_VERBS or last_at[a.target] == i]
    seen: set[str] = set()
    for a in actions:
        if a.verb in STATE_VERBS:
            if a.target in seen:
                raise ActionError(f"duplicate batch target {a.target!r}")
            seen.add(a.target or "")
    return actions
