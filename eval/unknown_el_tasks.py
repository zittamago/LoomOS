"""Set EL: color-chooser / color-swatch shape (new shape).

Fresh color-valued keys, EL = inverse polarity
(EK/EL inverse colors).  Not bool/enum-combo/slider/
string/keybinding/list: the GUI shape is picking a
color -- accent swatches, graph color buttons opening
a color chooser, annotation color palette, magnifier
cross-hairs color button.  Pre-freeze check was
gsettings schema/type/range + current value only; UI
labels unconfirmed, no new rules for these keys
(fresh measure).  Backend scoring normalizes color
spellings (named / #rrggbb / rgb() / rgba()) so a
chooser writing an equivalent spelling still passes.
Pack = DC nav-graph pack unchanged.  Max 20 steps.
"""
from __future__ import annotations
import os, re, shlex
from tier1_tasks import Tier1Task

TESTDIR = os.path.expanduser("~/aios-unknown-el")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "sysmon": ("gnome-system-monitor", "System Monitor",
               "システムモニター"),
    "papers": ("papers", "Papers", "ドキュメントビューアー",
               "Document Viewer"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences", "外観",
                 "アクセシビリティ"),
    "sysmon": ("System Monitor", "システムモニター",
               "Preferences", "設定"),
    "papers": ("Papers", "ドキュメント", "Document",
               "test.pdf"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "sysmon": "gnome-system-monitor",
    "papers": "papers",
}
_PDF = os.path.join(TESTDIR, "test.pdf")
_LAUNCH = {
    "settings": ("gnome-control-center",),
    "sysmon": ("gnome-system-monitor",),
    "papers": ("papers", _PDF),
}
_TARGET = {"settings": "Settings", "sysmon": "System Monitor",
            "papers": "Papers"}
_NAMED = {"red": (255, 0, 0), "green": (0, 128, 0),
           "blue": (0, 0, 255), "yellow": (255, 255, 0),
           "orange": (255, 165, 0), "purple": (128, 0, 128)}
_PDF_BODY = ("%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>"
             "endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>"
             "endobj\n3 0 obj<</Type/Page/Parent 2 0 R"
             "/MediaBox[0 0 612 792]>>endobj\n"
             "trailer<</Root 1 0 R>>\n%%EOF\n")

def _rgb(val):
    v = (val or "").strip().strip("'").strip().lower()
    if v in _NAMED:
        return _NAMED[v]
    m = re.fullmatch(r"#([0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\((\d+),\s*(\d+),\s*(\d+)"
                     r"(?:,\s*[0-9.]+)?\)", v)
    if m:
        return tuple(int(x) for x in m.groups())
    return None

def _color(schema, key, want):
    want_rgb = _rgb(want)
    def check(s):
        got = s.get("gsettings", {}).get((schema, key)) or ""
        if got.strip() == want:
            return True
        return want_rgb is not None and _rgb(got) == want_rgb
    return check

_ROWS = [('settings-accent-color-blue', 'settings', 'org.gnome.desktop.interface', 'accent-color', "'blue'", "'red'", 'Set the accent color to blue in the Settings appearance preferences.', 'Set the accent color to red in the Settings appearance preferences.', ('accent', 'color', 'blue', 'red')), ('sysmon-mem-color-blue', 'sysmon', 'org.gnome.gnome-system-monitor', 'mem-color', "'#3584e4'", "'#e01b24'", 'Set the memory graph color to blue (#3584e4) in the System Monitor preferences.', 'Set the memory graph color to red (#e01b24) in the System Monitor preferences.', ('memory', 'color', 'mem')), ('sysmon-swap-color-orange', 'sysmon', 'org.gnome.gnome-system-monitor', 'swap-color', "'#e66100'", "'#33d17a'", 'Set the swap graph color to orange (#e66100) in the System Monitor preferences.', 'Set the swap graph color to green (#33d17a) in the System Monitor preferences.', ('swap', 'color')), ('sysmon-net-in-color-green', 'sysmon', 'org.gnome.gnome-system-monitor', 'net-in-color', "'#33d17a'", "'#3584e4'", 'Set the network receiving graph color to green (#33d17a) in the System Monitor preferences.', 'Set the network receiving graph color to blue (#3584e4) in the System Monitor preferences.', ('network', 'receiving', 'color', 'net')), ('sysmon-disk-read-color-purple', 'sysmon', 'org.gnome.gnome-system-monitor', 'disk-read-color', "'#9141ac'", "'#3584e4'", 'Set the disk read graph color to purple (#9141ac) in the System Monitor preferences.', 'Set the disk read graph color to blue (#3584e4) in the System Monitor preferences.', ('disk', 'read', 'color')), ('papers-highlight-color-green', 'papers', 'org.gnome.Papers.Default', 'highlight-color', "'green'", "'yellow'", 'Set the highlight annotation color to green in the Papers document viewer.', 'Set the highlight annotation color to yellow in the Papers document viewer.', ('highlight', 'color', 'annotation')), ('papers-pen-color-red', 'papers', 'org.gnome.Papers.Default', 'pen-color', "'red'", "'blue'", 'Set the pen annotation color to red in the Papers document viewer.', 'Set the pen annotation color to blue in the Papers document viewer.', ('pen', 'color', 'annotation')), ('settings-cross-hairs-color-blue', 'settings', 'org.gnome.desktop.a11y.magnifier', 'cross-hairs-color', "'#0000ff'", "'#ff0000'", 'Set the magnifier cross-hairs color to blue (#0000ff) in the Settings accessibility preferences.', 'Set the magnifier cross-hairs color to red (#ff0000) in the Settings accessibility preferences.', ('cross', 'hairs', 'color', 'magnifier', 'zoom'))]
_WANT_IDX = 1

def _make(row):
    name, app, schema, key, ek, el, p_ek, p_el, toggle = row
    want = (ek, el)[_WANT_IDX]
    reset_val = (el, ek)[_WANT_IDX]
    reset = [f"gsettings set {schema} {key} "
             f"{shlex.quote(reset_val)}"]
    if app == "papers":
        reset.insert(0, f"mkdir -p {TESTDIR} && printf %s "
                     f"{shlex.quote(_PDF_BODY)} > {_PDF}")
    return Tier1Task(
        f"{name}-{'a' if _WANT_IDX == 0 else 'b'}",
        app, (p_ek, p_el)[_WANT_IDX], tuple(reset),
        _LAUNCH[app], _color(schema, key, want),
        _TARGET[app], max_steps=20,
        target_labels=(_TARGET[app],), toggle_labels=toggle,
        app_patterns=APP_PATTERNS[app],
        title_patterns=TITLE_PATTERNS[app])

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({ (r[2], r[3]) for r in _ROWS })
FILES = []
