"""Real-app Tier 3 HOLDOUT benchmark definitions (frozen 2026-12-17).

Gemini review 2026-12-17, priority 1: every score so far
(mock-32 32/32, practical 11/12, Tier1 14/14, Tier2 3/7) was
measured on tasks seen while improving the system, so none of
them proves generalisation.  These 12 tasks are frozen BEFORE
any run against them and must not be used for tuning: no rule,
prompt, pruning, or driver change may be motivated by inspecting
a Tier3 failure until a full scored run has been recorded and
the freeze is explicitly retired in REAL-APP-TIER3.md.

Contract is the Tier1/Tier2 one: deterministic reset, backend
scoring only (gsettings / file contents / download artifact /
display), never GUI appearance.  Definitions only -- there is
deliberately no runner wiring yet; extending the runner to
collect the state keys named here (GSETTINGS_KEYS / FILES /
display) is allowed, changing a task definition is not (the
SHA-256 freeze in eval/tier3_holdout.sha256 catches it).

Coverage: GNOME Settings x3 (keys/panels Tier1 never used),
Text Editor, Files, Calculator, LibreOffice Writer/Calc,
Firefox x2, Vivaldi x2.  Prompts, target values, and file
names are all new; no Tier1/Tier2 task name is reused.
"""
from __future__ import annotations

import os
import shlex

from tier1_tasks import Tier1Task, _all, _file, _gs
from tier2_tasks import _rm_download

TESTDIR = os.path.expanduser("~/aios-tier3")
_Q = shlex.quote(TESTDIR)
IFACE = "org.gnome.desktop.interface"
MOUSE = "org.gnome.desktop.peripherals.mouse"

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
    "files": ("aios-tier3", "ファイル", "Files", "ホーム", "Home"),
    "calculator": ("電卓", "Calculator"),
    "writer": ("memo.txt", "Writer"),
    "calc": ("stock.csv", "Calc"),
    "firefox": ("aios-tier3", "Firefox"),
    "vivaldi": ("aios-tier3", "Vivaldi"),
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

_SELECT_HTML = (
    "<!doctype html><title>aios-tier3 select</title>"
    "<h1>aios-tier3 select</h1>"
    "<label for=country>Country</label>"
    "<select id=country name=country>"
    "<option value=US>United States</option>"
    "<option value=JP>Japan</option>"
    "<option value=DE>Germany</option></select>"
    "<button id=submit type=button>Submit</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('country').value;"
    "var b=new Blob(['country='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_CHECK_HTML = (
    "<!doctype html><title>aios-tier3 check</title>"
    "<h1>aios-tier3 check</h1>"
    "<label for=subscribe>Subscribe</label>"
    "<input id=subscribe name=subscribe type=checkbox>"
    "<button id=submit type=button>Submit</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('subscribe').checked;"
    "var b=new Blob(['subscribe='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_SEARCH_HTML = (
    "<!doctype html><title>aios-tier3 search</title>"
    "<h1>aios-tier3 search</h1>"
    "<label for=q>Query</label>"
    "<input id=q name=q type=text>"
    "<button id=submit type=button>Search</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('q').value;"
    "var b=new Blob(['query='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_TEXTAREA_HTML = (
    "<!doctype html><title>aios-tier3 note</title>"
    "<h1>aios-tier3 note</h1>"
    "<label for=note>Note</label>"
    "<textarea id=note name=note></textarea>"
    "<button id=submit type=button>Send</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('note').value;"
    "var b=new Blob(['note='+v+'\\n'],{type:'text/plain'});"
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
    # --- GNOME Settings: keys/panels Tier1 never touched ---
    _task("settings-battery-percentage-on", "settings",
          "Show the battery percentage in the top bar.",
          (f"gsettings set {IFACE} show-battery-percentage false",),
          ("gnome-control-center", "power"),
          _gs(IFACE, "show-battery-percentage", "true"),
          "バッテリー残量", labels=("バッテリー", "Battery")),
    _task("settings-clock-weekday-on", "settings",
          "Show the weekday next to the clock in the top bar.",
          (f"gsettings set {IFACE} clock-show-weekday false",),
          ("gnome-control-center", "system"),
          _gs(IFACE, "clock-show-weekday", "true"),
          "曜日", labels=("Weekday", "日付と時刻")),
    _task("settings-natural-scroll-on", "settings",
          "Turn on natural scrolling for the mouse.",
          (f"gsettings set {MOUSE} natural-scroll false",),
          ("gnome-control-center", "mouse"),
          _gs(MOUSE, "natural-scroll", "true"),
          "ナチュラルスクロール",
          labels=("Natural Scrolling", "スクロール")),
    # --- GNOME apps ---
    _task("editor-delete-marker-line", "editor",
          "Delete the line containing DELETE-ME and save the file.",
          (f"mkdir -p {_Q} && printf 'keep one\\nDELETE-ME\\n"
           f"keep two\\n' > {_Q}/clean.txt",),
          ("gnome-text-editor", f"{TESTDIR}/clean.txt"),
          _all(_file("clean.txt", contains="keep one"),
               _file("clean.txt", contains="keep two"),
               lambda s: "DELETE-ME" not in
               (s.get("files", {}).get("clean.txt") or "")),
          "clean.txt"),
    _task("files-duplicate-file", "files",
          "Make a copy of memo.txt named memo-copy.txt in this "
          "folder.",
          (f"mkdir -p {_Q} && printf 'memo body\\n' > {_Q}/memo.txt"
           f" && rm -f {_Q}/memo-copy.txt",),
          ("nautilus", TESTDIR),
          _all(_file("memo.txt", contains="memo body"),
               _file("memo-copy.txt", contains="memo body")),
          "memo.txt", labels=("コピー", "Copy")),
    _task("calc-36-times-7", "calculator",
          "Calculate 36 times 7.",
          (), ("gnome-calculator",),
          lambda s: s.get("display", "").strip() in ("252", "252.0"),
          "×", labels=("*", "掛け算", "乗算", "Multiply"),
          notes="display collected from AT-SPI by runner"),
    # --- LibreOffice (VCL) ---
    _task("writer-append-paragraph", "writer",
          "Add a new paragraph 'appendix' at the end of the "
          "document and save.",
          (f"mkdir -p {_Q} && printf 'main body\\n' > {_Q}/memo.txt",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore",
           "--accept=socket,host=localhost,port=2002;urp;",
           "--writer", f"{TESTDIR}/memo.txt"),
          _all(_file("memo.txt", contains="main body"),
               _file("memo.txt", contains="appendix")),
          "memo.txt", labels=("保存",)),
    _task("calc-stock-count-edit", "calc",
          "Change the stock count for apples from 3 to 17 and save.",
          (f"mkdir -p {_Q} && printf 'item,stock\\napples,3\\n"
           f"pears,5\\n' > {_Q}/stock.csv",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore",
           "--accept=socket,host=localhost,port=2002;urp;",
           "--infilter=Text - txt - csv (StarCalc):44,34,76,1,1",
           "--calc", f"{TESTDIR}/stock.csv"),
          _all(_file("stock.csv", contains="17"),
               _file("stock.csv", contains="pears")),
          "stock.csv", labels=("apples", "stock")),
    # --- Firefox (Gecko): select + search-field shapes ---
    _task("firefox-select-country-download", "firefox",
          "Select Japan as the Country and press Submit.",
          (_write("select.html", _SELECT_HTML), _rm_download(),
           _ff_profile()),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/select.html"),
          _file("download:result.txt", contains="country=JP"),
          "Submit", labels=("Country", "Japan")),
    _task("firefox-search-download", "firefox",
          "Type 'holdout' in the Query field and press Search.",
          (_write("search.html", _SEARCH_HTML), _rm_download(),
           _ff_profile()),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/search.html"),
          _file("download:result.txt", contains="query=holdout"),
          "Search", labels=("Query", "検索")),
    # --- Vivaldi (Chromium): checkbox + textarea shapes ---
    _task("vivaldi-checkbox-download", "vivaldi",
          "Check the Subscribe box and press Submit.",
          (_write("check.html", _CHECK_HTML), _rm_download(),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility",
           f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility",
           "--ozone-platform=wayland",
           "--remote-debugging-port=9222",
           "--remote-allow-origins=*",
           f"file://{TESTDIR}/check.html"),
          _file("download:result.txt", contains="subscribe=true"),
          "Submit", labels=("Subscribe",)),
    _task("vivaldi-textarea-download", "vivaldi",
          "Write 'tier3 note' in the Note field and press Send.",
          (_write("note.html", _TEXTAREA_HTML), _rm_download(),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility",
           f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility",
           "--ozone-platform=wayland",
           "--remote-debugging-port=9222",
           "--remote-allow-origins=*",
           f"file://{TESTDIR}/note.html"),
          _file("download:result.txt", contains="note=tier3 note"),
          "Send", labels=("Note",)),
]

# State keys a future runner must collect (definitions only;
# wiring the collector is not tuning and may be done any time).
GSETTINGS_KEYS = sorted({
    (IFACE, "show-battery-percentage"),
    (IFACE, "clock-show-weekday"),
    (MOUSE, "natural-scroll"),
})
FILES = ["clean.txt", "memo.txt", "memo-copy.txt", "stock.csv",
         "download:result.txt"]
