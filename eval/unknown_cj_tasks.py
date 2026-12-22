"""Unknown-app set CJ definitions (frozen 2026-12-19).

Aid+label exercise target, App-seen / Task-unseen shape
coverage, NOT a fresh-key set (fresh strict pool has no
reachable dialog rows left; see CI): 8 Text Editor
preferences bool keys whose rows reach the snapshot
(ambiguous-twin history: highlight-current-line,
spellcheck), polarity set so reset flips each row.
Pack dialog_pages from local gschema; dialog-row aid
identification (set CG) is the mechanism under test.
Backend scoring (gsettings), deterministic reset,
max 20 steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cj")
APP_PATTERNS = {
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-cj"),
}
APP_PROCESSES = {"texteditor": "gnome-text-editor"}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EDIT = "org.gnome.TextEditor"
_Q = TESTDIR
def _t(key, want):
    return _task(f"texteditor-{key}-{'on' if want=='true' else 'off'}",
        "texteditor",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Text Editor preferences.",
        (f"mkdir -p {_Q} && printf 'ab\\n' > {_Q}/note-cj.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-cj.txt"),
        _gs(_EDIT, key, want), "Text Editor",
        labels=("テキストエディター", "Text Editor"),
        toggle=tuple(key.split("-")))

TASKS = [
    _t("show-line-numbers", "false"),
    _t("enable-snippets", "true"),
    _t("highlight-current-line", "true"),
    _t("highlight-matching-brackets", "false"),
    _t("show-grid", "true"),
    _t("show-map", "true"),
    _t("spellcheck", "false"),
    _t("wrap-text", "false"),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.TextEditor", "show-line-numbers"),
    ("org.gnome.TextEditor", "enable-snippets"),
    ("org.gnome.TextEditor", "highlight-current-line"),
    ("org.gnome.TextEditor", "highlight-matching-brackets"),
    ("org.gnome.TextEditor", "show-grid"),
    ("org.gnome.TextEditor", "show-map"),
    ("org.gnome.TextEditor", "spellcheck"),
    ("org.gnome.TextEditor", "wrap-text"),
})
FILES = []
