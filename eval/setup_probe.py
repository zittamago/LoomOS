"""Offline setup probe: AT-SPI raw dump JSON -> draft knowledge pack.

Setup wizard step 1 (no cloud, no desktop needed): inventory apps and
windows from a dump produced by eval/atspi_dump.py, infer affordances
from roles present, collect commit-button labels as literal gates,
and emit a draft pack per app for cloud refinement or hand editing.

Usage: python eval/setup_probe.py dump.raw.json [--out packs/]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.atspi import ROLE_KIND          # noqa: E402
from aios.setup_pack import (DEFAULT_NATIVE_SETTINGS, AffordanceRule,  # noqa: E402
                             DriverRule, KnowledgePack, LiteralGate,
                             save_pack, validate_pack)

_KIND_VERBS = {"btn": ("act",), "lnk": ("act",), "txt": ("set",),
               "sel": ("sel",), "chk": ("chk",), "scr": ("scr",)}


def _walk(raw):
    yield raw
    for c in raw.get("children") or ():
        yield from _walk(c)


def inventory(raw_apps) -> list:
    """[{app, windows:[names], roles:Counter, commit_labels:[...]}]"""
    out = []
    for app in raw_apps or ():
        roles, commits, windows = Counter(), [], []
        for node in _walk(app):
            role = str(node.get("role") or "").lower()
            roles[role] += 1
            name = " ".join(str(node.get("name") or "").split())
            if ROLE_KIND.get(role) == "win" and name:
                windows.append(name)
            if ROLE_KIND.get(role) in ("btn", "lnk") and name and \
                    re.search(r"save|apply|submit|保存|適用|送信", name, re.I):
                commits.append(name)
        out.append({"app": str(app.get("name") or "unknown"),
                    "windows": windows, "roles": roles,
                    "commit_labels": sorted(set(commits))})
    return out


def native_settings_present(gsettings_lines):
    """Probe: keep only registry settings whose schema+key
    actually exist on this machine.

    Input is `gsettings list-recursively` output lines
    ("schema key value").  This is the setup-time probing the
    native allowlist expansion is built on: the pack records
    what the machine proved it has, the core allowlist bounds
    what any pack may claim.
    """
    present = set()
    for line in gsettings_lines or ():
        parts = str(line).split()
        if len(parts) >= 2:
            present.add((parts[0], parts[1]))
    return tuple(s for s in DEFAULT_NATIVE_SETTINGS
                 if (s.schema, s.key) in present)


# Toolkit/protocol family -> driver(s). Order = preference:
# native/protocol first, AT-SPI observation always, clipboard
# paste as generic text-insertion fallback.
_FAMILIES = (
    (r"control-center|gnome-settings|設定",
     (DriverRule("native-gnome", "gsettings/dconf"),
      DriverRule("at-spi-gtk", "at-spi2"))),
    (r"soffice|libreoffice|writer|impress|\bcalc\b",
     (DriverRule("uno-libreoffice", "uno-socket",
                 "--accept=socket,host=localhost,port=2002,urp"),
      DriverRule("file-direct", "odf/csv"),
      DriverRule("at-spi-gtk", "at-spi2"),
      DriverRule("clipboard-fallback", "wl-copy+ctrl-v"))),
    (r"firefox",
     (DriverRule("webdriver-bidi-firefox", "bidi"),
      DriverRule("at-spi-gtk", "at-spi2"),
      DriverRule("clipboard-fallback", "wl-copy+ctrl-v"))),
    (r"vivaldi|chromium|chrome|brave|electron|code|slack|discord",
     (DriverRule("cdp-chromium", "cdp-ws",
                 "--remote-debugging-port=9222"),
      DriverRule("at-spi-gtk", "at-spi2"),
      DriverRule("clipboard-fallback", "wl-copy+ctrl-v"))),
    (r"nautilus|files|gnome-text-editor|gedit|calculator|電卓",
     (DriverRule("file-direct", "file-io"),
      DriverRule("at-spi-gtk", "at-spi2"),
      DriverRule("clipboard-fallback", "wl-copy+ctrl-v"))),
)

def drivers_for(app_name: str):
    for pat, drivers in _FAMILIES:
        if re.search(pat, app_name or "", re.I):
            return drivers
    return (DriverRule("at-spi-gtk", "at-spi2"),
            DriverRule("clipboard-fallback", "wl-copy+ctrl-v"))

def draft_pack(inv: dict, gsettings_lines=()) -> KnowledgePack:
    kinds = sorted({ROLE_KIND[r] for r in inv["roles"] if r in ROLE_KIND})
    slug = re.sub(r"[^a-z0-9]+", "-", inv["app"].lower()).strip("-") or "app"
    is_settings = bool(re.search(
        r"settings|設定|control-center", inv["app"], re.I))
    pack = KnowledgePack(
        pack=slug, app_name=inv["app"],
        gates=(LiteralGate(commit_labels=tuple(inv["commit_labels"])),)
        if inv["commit_labels"] else (),
        affordances=tuple(AffordanceRule(k, _KIND_VERBS[k])
                          for k in kinds if k in _KIND_VERBS),
        native_settings=native_settings_present(gsettings_lines)
        if is_settings else (),
        drivers=drivers_for(inv['app']))
    return validate_pack(pack.to_dict())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--out", default="")
    ap.add_argument("--gsettings", default="",
                    help="file with `gsettings list-recursively` "
                         "output; native settings present on "
                         "this machine are probed into the pack")
    args = ap.parse_args()
    raw = json.loads(Path(args.dump).read_text(encoding="utf-8"))
    gs_lines = Path(args.gsettings).read_text(
        encoding="utf-8").splitlines() if args.gsettings else ()
    for inv in inventory(raw):
        pack = draft_pack(inv, gs_lines)
        print(f"{inv['app']}: windows={inv['windows']} "
              f"roles={sum(inv['roles'].values())} "
              f"commits={inv['commit_labels']}")
        if args.out:
            out = Path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            save_pack(pack, out / f"{pack.pack}.json")
            print(f"  draft pack -> {out / (pack.pack + '.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
