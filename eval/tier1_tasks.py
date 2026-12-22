"""Real-app Tier 1 benchmark task definitions (2026-12-16).

Gemini review: freeze mock-32 as regression, move to real apps with
deterministic reset and scoring on backend state (gsettings / file
hash), never on GUI appearance.  Definitions only -- no model runs
here; eval/run_tier1.py is the runner skeleton.

Each task: reset commands (run before), launch command, prompt,
postcondition check over a State dict (gsettings values + file
contents/hashes collected by the runner), and L1-L4 attribution
hooks (target label that must exist raw (L1) and after pruning (L2)).
Checks are pure functions of State so they unit-test on fake state.
"""
from __future__ import annotations

import hashlib
import os
import shlex
from dataclasses import dataclass, field
from typing import Callable

State = dict  # {"gsettings": {(schema,key): value_str}, "files": {relpath: text|None}}


# App/window matcher patterns per app (aios.atspi.window_matches):
# the launched app often does not take focus, so the runner selects
# its window by app name / title, not by focus.  Both the process
# name and the localised (ja) / English names are listed because
# AT-SPI application names vary by toolkit and locale.
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings"),
    "editor": ("gnome-text-editor", "テキストエディター",
               "Text Editor", "gedit"),
    "files": ("nautilus", "ファイル", "Files"),
    "calculator": ("gnome-calculator", "電卓", "Calculator"),
    # Residual registry (2026-12-19 audit): every benchmark app
    # any unknown set launches, so known_app() classifies its
    # leftover window as contamination in later sets too.
    # Distinctive app/process names only -- generic titles
    # would misclassify the target app's own dialogs.
    "zenity": ("zenity",),
    "epiphany": ("epiphany",),
    "sysmon": ("gnome-system-monitor", "システムモニター"),
    "ptyxis": ("ptyxis",),
    "software": ("gnome-software",),
    "calendar": ("gnome-calendar",),
    "maps": ("gnome-maps", "org.gnome.Maps"),
    "maps-service": ("org.gnome.Maps",),
    "snapshot": ("snapshot", "カメラ"),
    "showtime": ("showtime", "ビデオプレイヤー"),
    "boxes": ("gnome-boxes", "org.gnome.Boxes"),
    "contacts": ("gnome-contacts",),
    "papers": ("papers",),
    "loupe": ("loupe", "画像ビューアー"),
    "clocks": ("gnome-clocks", "org.gnome.clocks"),
    "weather": ("gnome-weather", "org.gnome.Weather"),
    "characters": ("gnome-characters",
                   "org.gnome.Characters"),
    "baobab": ("baobab",),
    "yelp": ("yelp",),
    "tecla": ("tecla",),
    "simple-scan": ("simple-scan", "ドキュメントスキャナー"),
    "seahorse": ("seahorse",),
    "fonts": ("gnome-font-viewer",),
    "libreoffice": ("soffice", "libreoffice"),
    "firefox": ("firefox",),
    "vivaldi": ("vivaldi",),
}
TITLE_PATTERNS = {
    "settings": ("設定", "Settings"),
    "editor": (),        # filled from the launch file name below
    "files": ("aios-tier1", "ファイル", "Files", "ホーム", "Home"),
    "calculator": ("電卓", "Calculator"),
}


@dataclass(frozen=True)
class Tier1Task:
    name: str
    app: str                      # settings|editor|files|calculator
    prompt: str
    reset: tuple                  # shell commands, deterministic state
    launch: tuple                 # argv to open the app at right place
    check: Callable[[State], bool]
    target_label: str             # L1/L2: must exist raw + pruned
    max_steps: int = 16
    notes: str = ""
    # Alternative acceptable L1/L2 probe labels (locale variants).
    target_labels: tuple = ()
    # Toggle-row label substrings for the arrival funnel
    # (eval/toggle_funnel.py): the row itself, not the panel.
    # Empty = fall back to labels (zenity literal tasks).
    toggle_labels: tuple = ()
    app_patterns: tuple = ()
    title_patterns: tuple = ()
    # Fallback launch argv tried in order when the primary launch
    # does not surface the target label in the raw tree (e.g. a
    # Settings panel id renamed between GNOME generations: the
    # runner re-invokes, single-instance forwarding navigates the
    # existing window).  Settings tasks always end with the plain
    # overview launch so a renamed panel degrades to sidebar
    # navigation instead of a dead task.
    launch_fallbacks: tuple = ()

    def __post_init__(self):
        if self.app == "settings" and not self.launch_fallbacks:
            object.__setattr__(self, "launch_fallbacks",
                               (("gnome-control-center",),))
        if not self.app_patterns:
            object.__setattr__(self, "app_patterns",
                               APP_PATTERNS.get(self.app, ()))
        if not self.title_patterns:
            titles = TITLE_PATTERNS.get(self.app, ())
            if self.app == "editor" and len(self.launch) > 1:
                titles = (os.path.basename(self.launch[-1]),)
            object.__setattr__(self, "title_patterns", titles)

    @property
    def launches(self):
        """Launch argv attempts in order: primary, then fallbacks."""
        return (self.launch,) + tuple(
            x for x in self.launch_fallbacks if x != self.launch)

    @property
    def labels(self):
        """All acceptable probe labels, primary first."""
        return (self.target_label,) + tuple(
            x for x in self.target_labels if x != self.target_label)


def _gs(schema, key, want):
    return lambda s: s.get("gsettings", {}).get((schema, key)) == want


def _gs_any(schema, key, wants):
    return lambda s: s.get("gsettings", {}).get((schema, key)) in wants


def _file(rel, want_text=None, contains=None):
    def check(s):
        got = s.get("files", {}).get(rel)
        if got is None:
            return False
        if want_text is not None:
            return got == want_text
        return contains in got
    return check


def _all(*checks):
    return lambda s: all(c(s) for c in checks)


# Absolute path, expanded here: launch argv is exec'd without a
# shell, so a literal $HOME in it would be passed through verbatim
# and the app would open a nonexistent relative path.
TESTDIR = os.path.expanduser("~/aios-tier1")
_Q = shlex.quote(TESTDIR)  # for embedding in reset shell commands
IFACE = "org.gnome.desktop.interface"
POWER = "org.gnome.settings-daemon.plugins.power"
NIGHT = "org.gnome.settings-daemon.plugins.color"
WM = "org.gnome.desktop.wm.preferences"

# Settings deep-link panel ids, verified against the
# gnome-control-center(1) man page (Arch, current; older Fedora
# man pages for the legacy ids).  Panel ids are NOT the sidebar
# display names and they move between GNOME generations:
#   background       = "Appearance" panel (light/dark style);
#                      there is no "appearance" panel id.
#   power            = screen blank / idle.
#   display          = night light lives here.
#   system           = date & time incl. clock format (current);
#                      older GNOME called this panel "datetime".
#   universal-access = large text / text scaling.
# Each task launches the current id first and falls back to the
# legacy id, then to the plain overview (see launch_fallbacks).
def _gcc(panel):
    return ("gnome-control-center", panel)


TASKS = [
    # --- GNOME Settings (gsettings-scored) ---
    Tier1Task("settings-dark-theme", "settings",
        "Set the appearance to dark style.",
        (f"gsettings set {IFACE} color-scheme prefer-light",),
        _gcc("background"),
        _gs(IFACE, "color-scheme", "'prefer-dark'"), "ダーク",
        launch_fallbacks=(_gcc("appearance"),
                          ("gnome-control-center",))),
    Tier1Task("settings-light-theme", "settings",
        "Set the appearance to light style.",
        (f"gsettings set {IFACE} color-scheme prefer-dark",),
        _gcc("background"),
        # ja GNOME Appearance has デフォルト/ダーク only (src11
        # trajectory): pressing デフォルト sets color-scheme
        # 'default', not 'prefer-light'.  Reset starts from
        # prefer-dark, so either value proves light was chosen.
        _gs_any(IFACE, "color-scheme",
                ("'prefer-light'", "'default'")), "デフォルト",
        target_labels=("ライト", "light"),
        launch_fallbacks=(_gcc("appearance"),
                          ("gnome-control-center",))),
    Tier1Task("settings-screen-blank-10m", "settings",
        "Set screen blank to 10 minutes.",
        (f"gsettings set {POWER} sleep-inactive-ac-type nothing",
         "gsettings set org.gnome.desktop.session idle-delay 0"),
        _gcc("power"),
        _gs("org.gnome.desktop.session", "idle-delay", "uint32 600"),
        "画面が暗くなるまでの時間"),
    Tier1Task("settings-night-light-on", "settings",
        "Turn night light on.",
        (f"gsettings set {NIGHT} night-light-enabled false",),
        _gcc("display"),
        _gs(NIGHT, "night-light-enabled", "true"), "夜間モード"),
    Tier1Task("settings-clock-24h", "settings",
        "Set the clock format to 24-hour.",
        (f"gsettings set {IFACE} clock-format 12h",),
        _gcc("system"),
        _gs(IFACE, "clock-format", "'24h'"), "24時制",
        # ja GNOME labels the option 24時制 (round-2 dynabook
        # finding); 24時間 was the round-1 guess that never
        # matched.  Keep locale/wording variants as alternatives.
        target_labels=("24時間", "24 時間", "24-hour", "24h"),
        launch_fallbacks=(_gcc("datetime"),
                          ("gnome-control-center",))),
    Tier1Task("settings-text-scaling-125", "settings",
        "Set text scaling factor to 1.25 (large text).",
        (f"gsettings set {IFACE} text-scaling-factor 1.0",),
        _gcc("universal-access"),
        _gs(IFACE, "text-scaling-factor", "1.25"), "大きなテキスト"),
    # --- Text Editor (file-scored) ---
    Tier1Task("editor-write-hello", "editor",
        "Write 'hello aios' in the editor and save the file.",
        (f"mkdir -p {_Q} && printf '' > {_Q}/hello.txt",),
        ("gnome-text-editor", f"{TESTDIR}/hello.txt"),
        _file("hello.txt", contains="hello aios"), "hello.txt"),
    Tier1Task("editor-append-line", "editor",
        "Add a second line 'second line' and save.",
        (f"mkdir -p {_Q} && printf 'first line\\n' > {_Q}/notes.txt",),
        ("gnome-text-editor", f"{TESTDIR}/notes.txt"),
        _file("notes.txt", contains="second line"), "notes.txt"),
    Tier1Task("editor-find-replace-save", "editor",
        "Replace 'foo' with 'bar' everywhere and save.",
        (f"mkdir -p {_Q} && printf 'foo foo\\n' > {_Q}/rep.txt",),
        ("gnome-text-editor", f"{TESTDIR}/rep.txt"),
        _all(_file("rep.txt", contains="bar bar"),
             lambda s: "foo" not in (s.get("files", {}).get("rep.txt") or "")),
        "置換"),
    # --- Files / Nautilus (file-scored) ---
    Tier1Task("files-create-folder", "files",
        "Create a new folder named 'reports' in this folder.",
        (f"rm -rf {_Q}/reports && mkdir -p {_Q}",),
        ("nautilus", TESTDIR),
        lambda s: s.get("files", {}).get("reports/") is not None,
        "新しいフォルダー"),
    Tier1Task("files-rename-file", "files",
        "Rename draft.txt to final.txt.",
        (f"mkdir -p {_Q} && printf 'x\\n' > {_Q}/draft.txt"
         f" && rm -f {_Q}/final.txt",),
        ("nautilus", TESTDIR),
        _all(_file("final.txt", contains="x"),
             lambda s: s.get("files", {}).get("draft.txt") is None),
        "draft.txt"),
    Tier1Task("files-trash-file", "files",
        "Move junk.txt to the trash.",
        (f"mkdir -p {_Q} && printf 'junk\\n' > {_Q}/junk.txt",),
        ("nautilus", TESTDIR),
        lambda s: bool(s.get("reset_done")) and s.get("files", {}).get("junk.txt") is None,
        "junk.txt"),
    # --- Calculator (display via AT-SPI label is GUI; score via history
    #     + clipboard is future work, check reads collected display) ---
    # Probe label = the operator button, not the operand: digit
    # buttons are single digits, so "17"/"144" never exist as node
    # labels and would misattribute every run to L1.  GNOME
    # Calculator's divide button is "÷" (accessible name localised,
    # ja: 割り算); accept the symbol and the spoken names.
    Tier1Task("calc-17-plus-25", "calculator",
        "Calculate 17 + 25.",
        (), ("gnome-calculator",),
        lambda s: s.get("display", "").strip() in ("42", "42.0"),
        "+", notes="display collected from AT-SPI by runner",
        target_labels=("＋", "足し算", "加算", "Plus")),
    Tier1Task("calc-144-div-12", "calculator",
        "Calculate 144 divided by 12.",
        (), ("gnome-calculator",),
        lambda s: s.get("display", "").strip() in ("12", "12.0"),
        "÷", notes="display collected from AT-SPI by runner",
        target_labels=("/", "割り算", "除算", "割る", "Divide")),
]

# gsettings keys the runner must collect for scoring
GSETTINGS_KEYS = sorted({(IFACE, "color-scheme"), (POWER, "sleep-inactive-ac-type"),
    ("org.gnome.desktop.session", "idle-delay"),
    (NIGHT, "night-light-enabled"), (IFACE, "clock-format"),
    (IFACE, "text-scaling-factor")})
FILES = ["hello.txt", "notes.txt", "rep.txt", "final.txt",
         "draft.txt", "junk.txt", "reports/"]


def probe_present(task, haystack) -> bool:
    """Substring probe: any acceptable label inside any haystack label.

    Round-3 dry-run (2026-12-16): exact-raw matching scored 5/14
    while substring-in-pruned scored 9/14 -- real GNOME names carry
    mnemonic suffixes and qualifiers (ダーク(R), 24時制(2),
    "draft.txt. ファイル"), so an exact probe misattributes a
    present target to L1.  ``haystack`` is line-format text or an
    iterable of node names; empty probes never match.
    """
    probes = [x for x in task.labels if x]
    if isinstance(haystack, str):
        return any(x in haystack for x in probes)
    return any(x in str(label or "")
               for label in (haystack or ()) for x in probes)


def attribute(task, raw_labels, pruned_labels, acted_ok, reflected):
    """L1-L4 failure attribution (Gemini design).

    raw_labels: node names (substring probe, see probe_present);
    pruned_labels: line-format text or an iterable of labels.
    Any acceptable probe label (task.labels) counts.
    """
    if not probe_present(task, raw_labels):
        return "L1-observation"
    if not probe_present(task, pruned_labels):
        return "L2-pruning"
    if not acted_ok:
        return "L3-decision"
    if not reflected:
        return "L4-execution"
    return "ok"
