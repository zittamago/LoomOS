"""Real-app Tier 3b HOLDOUT definitions (frozen 2026-12-17).

Tier3 first scored run was 0/12.  The post-holdout
generalisation fixes (form select/search/checkbox/textarea
shapes, UNO append/row/cell, setup-pack native-settings
registry, editor delete-line, files copy, calc
display-confirmed done) must be re-measured on a NEW frozen
set, not by re-running Tier3.  These 12 tasks are that set:
same families, new prompts/values/files/panels, no Tier1/2/3
task name reused.  Freeze rules as REAL-APP-TIER3.md: no
tuning against these tasks before the first scored run is
recorded; the SHA-256 in eval/tier3b_holdout.sha256 catches
edits.  Runner wiring (eval/run_tier3b.py) is allowed.
"""
from __future__ import annotations

import os
import shlex

from tier1_tasks import Tier1Task, _all, _file, _gs
from tier2_tasks import _rm_download

TESTDIR = os.path.expanduser("~/aios-tier3b")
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
    "files": ("aios-tier3b", "ファイル", "Files", "ホーム", "Home"),
    "calculator": ("電卓", "Calculator"),
    "writer": ("diary.txt", "Writer"),
    "calc": ("inventory.csv", "Calc"),
    "firefox": ("aios-tier3b", "Firefox"),
    "vivaldi": ("aios-tier3b", "Vivaldi"),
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

_LANG_HTML = (
    "<!doctype html><title>aios-tier3b language</title>"
    "<h1>aios-tier3b language</h1>"
    "<label for=language>Language</label>"
    "<select id=language name=language>"
    "<option value=en>English</option>"
    "<option value=fr>French</option>"
    "<option value=ja>Japanese</option></select>"
    "<button id=submit type=button>Submit</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('language').value;"
    "var b=new Blob(['language='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_KEYWORD_HTML = (
    "<!doctype html><title>aios-tier3b keyword</title>"
    "<h1>aios-tier3b keyword</h1>"
    "<label for=keyword>Keyword</label>"
    "<input id=keyword name=keyword type=text>"
    "<button id=submit type=button>Go</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('keyword').value;"
    "var b=new Blob(['keyword='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_NEWS_HTML = (
    "<!doctype html><title>aios-tier3b newsletter</title>"
    "<h1>aios-tier3b newsletter</h1>"
    "<label for=newsletter>Newsletter</label>"
    "<input id=newsletter name=newsletter type=checkbox checked>"
    "<button id=submit type=button>Save</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('newsletter').checked;"
    "var b=new Blob(['newsletter='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_COMMENT_HTML = (
    "<!doctype html><title>aios-tier3b comment</title>"
    "<h1>aios-tier3b comment</h1>"
    "<label for=comment>Comment</label>"
    "<textarea id=comment name=comment></textarea>"
    "<button id=submit type=button>Post</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('comment').value;"
    "var b=new Blob(['comment='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)


def _write(name, html):
    return (f"mkdir -p {_Q} && printf %s {shlex.quote(html)} "
            f"> {_Q}/{name}")


def _ff_profile():
    return (f"rm -rf {_Q}/ff-profile && mkdir -p {_Q}/ff-profile && "
            f"printf 'user_pref(\"accessibility.force_disabled\", -1);\\n"
            f"user_pref(\"browser.aboutwelcome.enabled\", false);\\n"
            f"user_pref(\"browser.startup.homepage_override.mstone\", "
            f"\"ignore\");\\n' > {_Q}/ff-profile/user.js")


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
    _task("settings-clock-date-on", "settings",
          "Show the date next to the clock in the top bar.",
          (f"gsettings set {IFACE} clock-show-date false",),
          ("gnome-control-center", "system"),
          _gs(IFACE, "clock-show-date", "true"),
          "日付", labels=("Date", "日付と時刻")),
    _task("settings-tap-to-click-on", "settings",
          "Turn on tap to click for the touchpad.",
          (f"gsettings set {TOUCHPAD} tap-to-click false",),
          ("gnome-control-center", "mouse"),
          _gs(TOUCHPAD, "tap-to-click", "true"),
          "タップでクリック", labels=("Tap to Click", "タッチパッド")),
    _task("settings-notification-banners-off", "settings",
          "Turn off notification banners.",
          (f"gsettings set {NOTIFY} show-banners true",),
          ("gnome-control-center", "notifications"),
          _gs(NOTIFY, "show-banners", "false"),
          "通知バナー", labels=("Notification Banners", "通知")),
    _task("editor-delete-remove-line", "editor",
          "Remove the line containing REMOVE-ME and save "
          "the file.",
          (f"mkdir -p {_Q} && printf 'alpha\\nREMOVE-ME\\n"
           f"omega\\n' > {_Q}/tidy.txt",),
          ("gnome-text-editor", f"{TESTDIR}/tidy.txt"),
          _all(_file("tidy.txt", contains="alpha"),
               _file("tidy.txt", contains="omega"),
               lambda s: "REMOVE-ME" not in
               (s.get("files", {}).get("tidy.txt") or "")),
          "tidy.txt"),
    _task("files-duplicate-report", "files",
          "Duplicate report.txt as report-copy.txt in this "
          "folder.",
          (f"mkdir -p {_Q} && printf 'report body\\n' "
           f"> {_Q}/report.txt && rm -f {_Q}/report-copy.txt",),
          ("nautilus", TESTDIR),
          _all(_file("report.txt", contains="report body"),
               _file("report-copy.txt", contains="report body")),
          "report.txt", labels=("コピー", "Copy")),
    _task("calc-48-divided-by-6", "calculator",
          "Calculate 48 divided by 6.",
          (), ("gnome-calculator",),
          lambda s: s.get("display", "").strip() in ("8", "8.0"),
          "÷", labels=("/", "割り算", "除算", "Divide"),
          notes="display collected from AT-SPI by runner"),
    _task("writer-append-postscript", "writer",
          "Append a paragraph 'postscript' to the document "
          "and save.",
          (f"mkdir -p {_Q} && printf 'diary body\\n' "
           f"> {_Q}/diary.txt",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore",
           "--accept=socket,host=localhost,port=2002;urp;",
           "--writer", f"{TESTDIR}/diary.txt"),
          _all(_file("diary.txt", contains="diary body"),
               _file("diary.txt", contains="postscript")),
          "diary.txt", labels=("保存",)),
    _task("calc-bananas-stock-edit", "calc",
          "Change the stock count for bananas from 4 to 23 "
          "and save.",
          (f"mkdir -p {_Q} && printf 'item,stock\\nbananas,4\\n"
           f"oranges,9\\n' > {_Q}/inventory.csv",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore",
           "--accept=socket,host=localhost,port=2002;urp;",
           "--infilter=Text - txt - csv (StarCalc):44,34,76,1,1",
           "--calc", f"{TESTDIR}/inventory.csv"),
          _all(_file("inventory.csv", contains="23"),
               _file("inventory.csv", contains="oranges")),
          "inventory.csv", labels=("bananas", "stock")),
    _task("firefox-select-language-download", "firefox",
          "Select French as the Language and press Submit.",
          (_write("language.html", _LANG_HTML), _rm_download(),
           _ff_profile()),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/language.html"),
          _file("download:result.txt", contains="language=fr"),
          "Submit", labels=("Language", "French")),
    _task("firefox-keyword-search-download", "firefox",
          "Type 'tier3b' in the Keyword field and press Go.",
          (_write("keyword.html", _KEYWORD_HTML), _rm_download(),
           _ff_profile()),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/keyword.html"),
          _file("download:result.txt", contains="keyword=tier3b"),
          "Go", labels=("Keyword",)),
    _task("vivaldi-uncheck-newsletter-download", "vivaldi",
          "Uncheck the Newsletter box and press Save.",
          (_write("newsletter.html", _NEWS_HTML), _rm_download(),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility",
           f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility",
           "--ozone-platform=wayland",
           "--remote-debugging-port=9222",
           "--remote-allow-origins=*",
           f"file://{TESTDIR}/newsletter.html"),
          _file("download:result.txt",
                contains="newsletter=false"),
          "Save", labels=("Newsletter",)),
    _task("vivaldi-textarea-comment-download", "vivaldi",
          "Write 'second note' in the Comment field and "
          "press Post.",
          (_write("comment.html", _COMMENT_HTML), _rm_download(),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility",
           f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility",
           "--ozone-platform=wayland",
           "--remote-debugging-port=9222",
           "--remote-allow-origins=*",
           f"file://{TESTDIR}/comment.html"),
          _file("download:result.txt",
                contains="comment=second note"),
          "Post", labels=("Comment",)),
]

GSETTINGS_KEYS = sorted({
    (IFACE, "clock-show-date"),
    (TOUCHPAD, "tap-to-click"),
    (NOTIFY, "show-banners"),
})
FILES = ["tidy.txt", "report.txt", "report-copy.txt",
         "diary.txt", "inventory.csv", "download:result.txt"]
