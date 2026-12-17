"""Real-app Tier 3c HOLDOUT definitions (frozen 2026-12-17).

Tier3b first scored run was 11/12; the one failure was
Firefox select extraction (closed <select> exposes no
options, combo name is the LABELLED_BY field label).  The
post-Tier3b fix must be re-measured on a NEW frozen set,
not by re-running Tier3b.  These 12 tasks are that set:
same families, new prompts/values/files/panels, no
Tier1/2/3/3b task name reused.  Freeze rules as
REAL-APP-TIER3.md: no tuning against these tasks before
the first scored run is recorded; the SHA-256 in
eval/tier3c_holdout.sha256 catches edits.  Runner wiring
(eval/run_tier3c.py) is allowed.
"""
from __future__ import annotations

import os
import shlex

from tier1_tasks import Tier1Task, _all, _file, _gs
from tier2_tasks import _rm_download

TESTDIR = os.path.expanduser("~/aios-tier3c")
_Q = shlex.quote(TESTDIR)
IFACE = "org.gnome.desktop.interface"
TOUCHPAD = "org.gnome.desktop.peripherals.touchpad"
NOTIFY = "org.gnome.desktop.notifications"

APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings"),
    "editor": ("gnome-text-editor", "テキストエディター",
               "Text Editor", "gedit"),
    "files": ("nautilus", "ファイル", "Files"),
    "calculator": ("gnome-calculator", "電卓", "Calculator"),
    "writer": ("soffice", "LibreOffice Writer", "Writer"),
    "calc": ("soffice", "LibreOffice Calc", "Calc"),
    "firefox": ("firefox", "Firefox", "Mozilla Firefox"),
    "vivaldi": ("vivaldi", "Vivaldi"),
}
TITLE_PATTERNS = {
    "settings": ("設定", "Settings"),
    "editor": (),
    "files": ("aios-tier3c", "ファイル", "Files", "ホーム", "Home"),
    "calculator": ("電卓", "Calculator"),
    "writer": ("journal.txt", "Writer"),
    "calc": ("stock.csv", "Calc"),
    "firefox": ("aios-tier3c", "Firefox"),
    "vivaldi": ("aios-tier3c", "Vivaldi"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "editor": "gnome-text-editor",
    "files": "nautilus",
    "calculator": "gnome-calculator",
    "writer": "soffice.bin",
    "calc": "soffice.bin",
    "firefox": "firefox",
    "vivaldi": "vivaldi-bin",
}

_SIZE_HTML = (
    "<!doctype html><title>aios-tier3c size</title>"
    "<h1>aios-tier3c size</h1>"
    "<label for=size>Size</label>"
    "<select id=size name=size>"
    "<option value=small>Small</option>"
    "<option value=medium>Medium</option>"
    "<option value=large>Large</option></select>"
    "<button id=submit type=button>Submit</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('size').value;"
    "var b=new Blob(['size='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_TOPIC_HTML = (
    "<!doctype html><title>aios-tier3c topic</title>"
    "<h1>aios-tier3c topic</h1>"
    "<label for=topic>Topic</label>"
    "<input id=topic name=topic type=text>"
    "<button id=submit type=button>Go</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('topic').value;"
    "var b=new Blob(['topic='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_UPDATES_HTML = (
    "<!doctype html><title>aios-tier3c updates</title>"
    "<h1>aios-tier3c updates</h1>"
    "<label for=updates>Updates</label>"
    "<input id=updates name=updates type=checkbox>"
    "<button id=submit type=button>Save</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('updates').checked;"
    "var b=new Blob(['updates='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_MESSAGE_HTML = (
    "<!doctype html><title>aios-tier3c message</title>"
    "<h1>aios-tier3c message</h1>"
    "<label for=message>Message</label>"
    "<textarea id=message name=message></textarea>"
    "<button id=submit type=button>Post</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('message').value;"
    "var b=new Blob(['message='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)


def _write(name, html):
    return (f"mkdir -p {_Q} && printf %s {shlex.quote(html)} "
            f"> {_Q}/{name}")


def _ff_profile():
    return (f"rm -rf {_Q}/ff-profile && mkdir -p {_Q}/ff-profile && "
            f"printf 'user_pref(\"accessibility.force_disabled\", -1);\n"
            f"user_pref(\"browser.aboutwelcome.enabled\", false);\n"
            f"user_pref(\"browser.startup.homepage_override.mstone\", "
            f"\"ignore\");\n' > {_Q}/ff-profile/user.js")


def _task(name, app, prompt, reset, launch, check, target,
          labels=(), notes=""):
    titles = TITLE_PATTERNS[app]
    if app == "editor" and len(launch) > 1:
        titles = (os.path.basename(launch[-1]),)
    return Tier1Task(
        name, app, prompt, reset, launch, check, target,
        max_steps=20, notes=notes, target_labels=labels,
        app_patterns=APP_PATTERNS[app], title_patterns=titles)


TASKS = [
    _task("settings-clock-seconds-on", "settings",
          "Show seconds in the clock in the top bar.",
          (f"gsettings set {IFACE} clock-show-seconds false",),
          ("gnome-control-center", "system"),
          _gs(IFACE, "clock-show-seconds", "true"),
          "秒", labels=("Seconds", "日付と時刻")),
    _task("settings-hot-corner-off", "settings",
          "Turn off the hot corner.",
          (f"gsettings set {IFACE} enable-hot-corners true",),
          ("gnome-control-center", "multitasking"),
          _gs(IFACE, "enable-hot-corners", "false"),
          "ホットコーナー", labels=("Hot Corner",)),
    _task("settings-animations-off", "settings",
          "Turn off animations.",
          (f"gsettings set {IFACE} enable-animations true",),
          ("gnome-control-center", "universal-access"),
          _gs(IFACE, "enable-animations", "false"),
          "アニメーション", labels=("Animations",)),
    _task("editor-delete-scratch-line", "editor",
          "Remove the line containing SCRATCH and save "
          "the file.",
          (f"mkdir -p {_Q} && printf 'first\nSCRATCH\n"
           f"last\n' > {_Q}/notes.txt",),
          ("gnome-text-editor", f"{TESTDIR}/notes.txt"),
          _all(_file("notes.txt", contains="first"),
               _file("notes.txt", contains="last"),
               lambda s: "SCRATCH" not in
               (s.get("files", {}).get("notes.txt") or "")),
          "notes.txt"),
    _task("files-duplicate-memo", "files",
          "Duplicate memo.txt as memo-copy.txt in this "
          "folder.",
          (f"mkdir -p {_Q} && printf 'memo body\n' "
           f"> {_Q}/memo.txt && rm -f {_Q}/memo-copy.txt",),
          ("nautilus", TESTDIR),
          _all(_file("memo.txt", contains="memo body"),
               _file("memo-copy.txt", contains="memo body")),
          "memo.txt", labels=("コピー", "Copy")),
    _task("calc-15-times-6", "calculator",
          "Calculate 15 times 6.",
          (), ("gnome-calculator",),
          lambda s: s.get("display", "").strip() in ("90", "90.0"),
          "×", labels=("*", "掛け算", "乗算", "Multiply"),
          notes="display collected from AT-SPI by runner"),
    _task("writer-append-appendix", "writer",
          "Append a paragraph 'appendix' to the document "
          "and save.",
          (f"mkdir -p {_Q} && printf 'journal body\n' "
           f"> {_Q}/journal.txt",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore",
           "--accept=socket,host=localhost,port=2002;urp;",
           "--writer", f"{TESTDIR}/journal.txt"),
          _all(_file("journal.txt", contains="journal body"),
               _file("journal.txt", contains="appendix")),
          "journal.txt", labels=("保存",)),
    _task("calc-pears-stock-edit", "calc",
          "Change the stock count for pears from 7 to 31 "
          "and save.",
          (f"mkdir -p {_Q} && printf 'item,stock\npears,7\n"
           f"plums,3\n' > {_Q}/stock.csv",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore",
           "--accept=socket,host=localhost,port=2002;urp;",
           "--infilter=Text - txt - csv (StarCalc):44,34,76,1,1",
           "--calc", f"{TESTDIR}/stock.csv"),
          _all(_file("stock.csv", contains="31"),
               _file("stock.csv", contains="plums")),
          "stock.csv", labels=("pears", "stock")),
    _task("firefox-select-size-download", "firefox",
          "Select Large as the Size and press Submit.",
          (_write("size.html", _SIZE_HTML), _rm_download(),
           _ff_profile()),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/size.html"),
          _file("download:result.txt", contains="size=large"),
          "Submit", labels=("Size", "Large")),
    _task("firefox-topic-search-download", "firefox",
          "Type 'tier3c' in the Topic field and press Go.",
          (_write("topic.html", _TOPIC_HTML), _rm_download(),
           _ff_profile()),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/topic.html"),
          _file("download:result.txt", contains="topic=tier3c"),
          "Go", labels=("Topic",)),
    _task("vivaldi-check-updates-download", "vivaldi",
          "Check the Updates box and press Save.",
          (_write("updates.html", _UPDATES_HTML), _rm_download(),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility",
           f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility",
           "--ozone-platform=wayland",
           "--remote-debugging-port=9222",
           "--remote-allow-origins=*",
           f"file://{TESTDIR}/updates.html"),
          _file("download:result.txt",
                contains="updates=true"),
          "Save", labels=("Updates",)),
    _task("vivaldi-textarea-message-download", "vivaldi",
          "Write 'third note' in the Message field and "
          "press Post.",
          (_write("message.html", _MESSAGE_HTML), _rm_download(),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility",
           f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility",
           "--ozone-platform=wayland",
           "--remote-debugging-port=9222",
           "--remote-allow-origins=*",
           f"file://{TESTDIR}/message.html"),
          _file("download:result.txt",
                contains="message=third note"),
          "Post", labels=("Message",)),
]

GSETTINGS_KEYS = sorted({
    (IFACE, "clock-show-seconds"),
    (IFACE, "enable-hot-corners"),
    (IFACE, "enable-animations"),
})
FILES = ["notes.txt", "memo.txt", "memo-copy.txt",
         "journal.txt", "stock.csv", "download:result.txt"]
