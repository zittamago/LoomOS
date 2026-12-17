"""Real-app Tier 2 benchmark: heterogeneous toolkits (2026-12-17).

Tier1 (GNOME/GTK4) saturated at 14/14 rule/native-only, so the
next measurement value is other toolkits' AT-SPI quirks:
LibreOffice (VCL), Firefox (Gecko), Vivaldi (Chromium).  Apps
checked on dynabook 2026-12-17: soffice + firefox + vivaldi
present; chromium/google-chrome/keepassxc/code/thunderbird absent.

Same contract as Tier1: deterministic reset, backend scoring
(file contents / download artifact / bookmark store), never GUI
appearance.  Browser tasks use a local file:// form whose submit
downloads result.txt (blob) -- the download file is the backend
artifact.  Bookmark tasks score the profile's bookmark store
(Firefox places.sqlite / Chromium Bookmarks JSON) via synthetic
state entries collected by run_tier2.
"""
from __future__ import annotations

import os
import shlex

from tier1_tasks import Tier1Task, _all, _file  # reuse dataclass

TESTDIR = os.path.expanduser("~/aios-tier2")
_Q = shlex.quote(TESTDIR)


def _download_dirs():
    """Real XDG download dir(s): dynabook ja locale is
    ~/ダウンロード, not ~/Downloads (probe 2026-12-17: form
    downloads landed there while scoring looked in ~/Downloads).
    Parse user-dirs.dirs, keep both candidates for scoring."""
    dirs = []
    try:
        with open(os.path.expanduser(
                "~/.config/user-dirs.dirs"), encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("XDG_DOWNLOAD_DIR="):
                    val = line.split("=", 1)[1].strip().strip('"')
                    dirs.append(os.path.expandvars(
                        val.replace("$HOME", os.path.expanduser("~"))))
    except OSError:
        pass
    for cand in ("~/ダウンロード", "~/Downloads"):
        path = os.path.expanduser(cand)
        if path not in dirs:
            dirs.append(path)
    return dirs


DOWNLOAD_DIRS = _download_dirs()
DOWNLOADS = DOWNLOAD_DIRS[0]

APP_PATTERNS = {
    "writer": ("soffice", "LibreOffice Writer", "Writer"),
    "calc": ("soffice", "LibreOffice Calc", "Calc"),
    "firefox": ("firefox", "Firefox", "Mozilla Firefox"),
    "vivaldi": ("vivaldi", "Vivaldi"),
}
TITLE_PATTERNS = {
    "writer": ("note.txt", "doc.txt", "Writer"),
    "calc": ("data.csv", "Calc"),
    "firefox": ("aios-tier2", "Firefox"),
    "vivaldi": ("aios-tier2", "Vivaldi"),
}
# Process names for inter-task cleanup (pkill -f anchored).
APP_PROCESSES = {
    "writer": "soffice.bin",
    "calc": "soffice.bin",
    "firefox": "firefox",
    "vivaldi": "vivaldi-bin",
}

_FORM_HTML = (
    "<!doctype html><title>aios-tier2 form</title>"
    "<h1>aios-tier2 form</h1>"
    "<label for=name>Name</label>"
    "<input id=name name=name type=text>"
    "<button id=submit type=button>Submit</button>"
    "<script>document.getElementById('submit').onclick=function(){"
    "var v=document.getElementById('name').value;"
    "var b=new Blob(['name='+v+'\\n'],{type:'text/plain'});"
    "var a=document.createElement('a');"
    "a.href=URL.createObjectURL(b);a.download='result.txt';"
    "document.body.appendChild(a);a.click();};</script>"
)
_PAGE_HTML = ("<!doctype html><title>aios-tier2 page</title>"
              "<h1>aios-tier2 page</h1><p>bookmark me</p>")


def _write(name, html):
    return (f"mkdir -p {_Q} && printf %s {shlex.quote(html)} "
            f"> {_Q}/{name}")


def _rm_download():
    # Chromium/Firefox dedupe as result(1).txt / result (1).txt;
    # clear every variant in every candidate download dir.
    parts = []
    for d in DOWNLOAD_DIRS:
        parts.append(f"rm -f {shlex.quote(d)}/result.txt "
                     f"{shlex.quote(d)}/result\\(*\\).txt "
                     f"{shlex.quote(d)}/result\\ \\(*\\).txt")
    return " && ".join(parts)


def _task(name, app, prompt, reset, launch, check, target,
          labels=(), notes=""):
    return Tier1Task(
        name, app, prompt, reset, launch, check, target,
        max_steps=20, notes=notes, target_labels=labels,
        app_patterns=APP_PATTERNS[app],
        title_patterns=TITLE_PATTERNS[app])


TASKS = [
    # --- LibreOffice Writer (VCL) ---
    _task("writer-write-save", "writer",
          "Write 'tier2 writer' in the document and save the file.",
          (f"mkdir -p {_Q} && printf '' > {_Q}/note.txt",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore", "--accept=socket,host=localhost,port=2002;urp;", "--writer", f"{TESTDIR}/note.txt"),
          _file("note.txt", contains="tier2 writer"), "note.txt",
          labels=("保存",)),
    _task("writer-replace-save", "writer",
          "Replace 'alpha' with 'beta' everywhere and save.",
          (f"mkdir -p {_Q} && printf 'alpha alpha\\n' > {_Q}/doc.txt",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore", "--accept=socket,host=localhost,port=2002;urp;", "--writer", f"{TESTDIR}/doc.txt"),
          _all(_file("doc.txt", contains="beta beta"),
               lambda s: "alpha" not in
               (s.get("files", {}).get("doc.txt") or "")),
          "doc.txt", labels=("置換",)),
    # --- LibreOffice Calc (VCL, CSV import dialog expected) ---
    _task("calc-csv-edit-save", "calc",
          "Change the value 1 to 42 in the spreadsheet and save.",
          (f"mkdir -p {_Q} && printf 'item,value\\nanswer,1\\n' "
           f"> {_Q}/data.csv",),
          ("env", "SAL_USE_VCLPLUGIN=gtk3", "soffice", "-norestore", "--accept=socket,host=localhost,port=2002;urp;", "--infilter=Text - txt - csv (StarCalc):44,34,76,1,1", "--calc", f"{TESTDIR}/data.csv"),
          _file("data.csv", contains="42"), "data.csv",
          labels=("data.csv", "answer")),
    # --- Firefox (Gecko) ---
    _task("firefox-form-download", "firefox",
          "Fill the Name field with 'zitta' and press Submit.",
          (_write("form.html", _FORM_HTML), _rm_download(),
           f"rm -rf {_Q}/ff-profile && mkdir -p {_Q}/ff-profile && "
           f"printf 'user_pref(\"accessibility.force_disabled\", -1);\\nuser_pref(\"browser.aboutwelcome.enabled\", false);\\nuser_pref(\"browser.startup.homepage_override.mstone\", \"ignore\");\\nuser_pref(\"datareporting.policy.dataSubmissionPolicyBypassNotification\", true);\\n' > {_Q}/ff-profile/user.js"),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/form.html"),
          _file("download:result.txt", contains="name=zitta"),
          "Submit", labels=("Name", "送信")),
    _task("firefox-bookmark-page", "firefox",
          "Bookmark this page.",
          (_write("page.html", _PAGE_HTML),
           f"rm -rf {_Q}/ff-profile && mkdir -p {_Q}/ff-profile && "
           f"printf 'user_pref(\"accessibility.force_disabled\", -1);\\nuser_pref(\"browser.aboutwelcome.enabled\", false);\\nuser_pref(\"browser.startup.homepage_override.mstone\", \"ignore\");\\nuser_pref(\"datareporting.policy.dataSubmissionPolicyBypassNotification\", true);\\n' > {_Q}/ff-profile/user.js"),
          ("firefox", "-profile", f"{TESTDIR}/ff-profile",
           "-no-remote", f"file://{TESTDIR}/page.html"),
          _file("bookmark:firefox", contains="page.html"),
          "aios-tier2", labels=("ブックマーク", "Bookmark")),
    # --- Vivaldi (Chromium) ---
    _task("vivaldi-form-download", "vivaldi",
          "Fill the Name field with 'zitta' and press Submit.",
          (_write("form.html", _FORM_HTML), _rm_download(),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility", f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility", "--ozone-platform=wayland", "--remote-debugging-port=9222", "--remote-allow-origins=*",
           f"file://{TESTDIR}/form.html"),
          _file("download:result.txt", contains="name=zitta"),
          "Submit", labels=("Name", "送信")),
    _task("vivaldi-bookmark-page", "vivaldi",
          "Bookmark this page.",
          (_write("page.html", _PAGE_HTML),
           f"rm -rf {_Q}/viv-profile && mkdir -p {_Q}/viv-profile"),
          ("env", "ACCESSIBILITY_ENABLED=1", "vivaldi",
           "--enable-accessibility", f"--user-data-dir={TESTDIR}/viv-profile",
           "--no-first-run", "--disable-extensions",
           "--force-renderer-accessibility", "--ozone-platform=wayland", "--remote-debugging-port=9222", "--remote-allow-origins=*",
           f"file://{TESTDIR}/page.html"),
          _file("bookmark:vivaldi", contains="page.html"),
          "aios-tier2", labels=("ブックマーク", "Bookmark")),
]

FILES = ["note.txt", "doc.txt", "data.csv"]
