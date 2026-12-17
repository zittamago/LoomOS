#!/usr/bin/env python3
"""Setup-pack probing E2E (local, no cloud).

Probe installed apps (.desktop + binaries), gsettings schemas,
capabilities (wl-copy, pyuno, toolkit-accessibility) and the
live AT-SPI tree; generate a draft pack per app family,
validate strictly, run the apply gate (identity + regression
contract), and emit a driver map (app -> preferred driver).

Usage (on the target machine, graphical session):
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus \
    python3 eval/run_setup_e2e.py --out ~/aios-setup-packs
"""
from __future__ import annotations
import argparse, configparser, json, os, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from aios.setup_apply import apply_cloud_pack          # noqa: E402
from aios.setup_pack import save_pack, validate_pack    # noqa: E402
from setup_probe import draft_pack, drivers_for, inventory  # noqa: E402

KNOWN = {  # binary -> display app name for family classification
    "gnome-control-center": "gnome-control-center",
    "soffice": "libreoffice-soffice", "firefox": "firefox",
    "vivaldi": "vivaldi", "chromium": "chromium",
    "google-chrome": "google-chrome", "code": "code",
    "nautilus": "nautilus", "gnome-text-editor": "gnome-text-editor",
    "gnome-calculator": "gnome-calculator",
    "thunderbird": "thunderbird", "keepassxc": "keepassxc",
}

def desktop_apps():
    apps = []
    for base in ("/usr/share/applications",
                 os.path.expanduser("~/.local/share/applications")):
        for f in sorted(Path(base).glob("*.desktop")) if Path(base).exists() else ():
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                sec = cp["Desktop Entry"]
                if sec.get("NoDisplay", "false").lower() == "true":
                    continue
                apps.append({"id": f.stem, "name": sec.get("Name", f.stem),
                             "exec": (sec.get("Exec", "").split() or [""])[0]})
            except Exception:
                continue
    return apps

def probe():
    bins = {b: shutil.which(b) for b in KNOWN}
    gs = subprocess.run(["gsettings", "list-recursively"],
                        capture_output=True, text=True, timeout=60)
    gs_lines = gs.stdout.splitlines() if gs.returncode == 0 else []
    ta = subprocess.run(["gsettings", "get",
                         "org.gnome.desktop.interface",
                         "toolkit-accessibility"],
                        capture_output=True, text=True, timeout=30)
    caps = {"wl-copy": bool(shutil.which("wl-copy")),
            "gsettings": bool(gs_lines),
            "toolkit-accessibility": ta.stdout.strip(),
            "pyuno": subprocess.run(
                [sys.executable, "-c", "import uno"],
                capture_output=True, timeout=30).returncode == 0}
    return bins, gs_lines, caps

def atspi_inventory():
    try:
        import gi; gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        from atspi_dump import read_accessible, _safe
        desktop = Atspi.get_desktop(0)
        apps = []
        for i in range(_safe(desktop.get_child_count, 0) or 0):
            a = _safe(lambda i=i: desktop.get_child_at_index(i))
            if a is not None:
                apps.append(read_accessible(a))
        return inventory(apps)
    except Exception as e:  # noqa: BLE001
        print(f"atspi probe unavailable: {e}")
        return []

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.expanduser("~/aios-setup-packs"))
    args = ap.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    bins, gs_lines, caps = probe()
    desktops = desktop_apps()
    invs = atspi_inventory()
    print(f"desktop_apps={len(desktops)} atspi_apps={len(invs)} caps={caps}")
    print("binaries:", {k: bool(v) for k, v in bins.items()})
    # One pack per present known family + per live AT-SPI app.
    targets = {}
    for b, app in KNOWN.items():
        if bins.get(b):
            targets[app] = {"app": app, "windows": [], "roles": {},
                            "commit_labels": []}
    for inv in invs:
        targets.setdefault(inv["app"], inv)
    driver_map, results = {}, []
    for app, inv in sorted(targets.items()):
        if not inv.get("roles"):
            inv = dict(inv, roles={"push button": 1, "entry": 1})
        pack = draft_pack(inv, gs_lines)
        validate_pack(pack.to_dict())
        # Apply gate: identity pinning + regression contract.
        # score_fn here is the contract stub (valid+drivers ->
        # baseline); real activation runs mock32+Tier1 suites.
        res = apply_cloud_pack(
            pack.to_json(), pack,
            lambda p: 46 if p.drivers else 0, baseline=46)
        save_pack(pack, out / f"{pack.pack}.json")
        driver_map[app] = [d.driver for d in pack.drivers]
        results.append({"app": app, "pack": pack.pack,
                        "accepted": res.accepted, "reason": res.reason,
                        "drivers": driver_map[app],
                        "native_settings": len(pack.native_settings),
                        "gates": [list(g.commit_labels) for g in pack.gates]})
        print(f"{app}: drivers={driver_map[app]} "
              f"native={len(pack.native_settings)} accepted={res.accepted}")
    (out / "driver-map.json").write_text(json.dumps(
        {"caps": caps, "binaries": {k: bool(v) for k, v in bins.items()},
         "desktop_apps": len(desktops), "packs": results},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"packs+driver-map -> {out}")
    return 0 if all(r["accepted"] for r in results) else 1

if __name__ == "__main__":
    raise SystemExit(main())
