#!/usr/bin/env python3
"""Setup probe for unknown-F with-pack condition.

Runs ON the target machine, after the no-pack run: walks
`gsettings list-recursively`, keeps allowlisted bool keys
that actually exist and are not already in the built-in
registry, and emits declarative packs whose NativeSetting
intent terms are derived from the key name itself
("fade-screen" -> "fade screen") plus the schema tail.
This is the local-probe half of setup (no cloud): the pack
records what the machine proved it has; validate_pack
bounds it by NATIVE_ALLOWLIST.  Also records AT-SPI app
inventory names for the driver map.

Usage: python3 eval/probe_unknown_f.py --out ~/aios-f-packs
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.actions import NATIVE_ALLOWLIST
from aios.setup_pack import (DEFAULT_NATIVE_SETTINGS,
                             DriverRule, KnowledgePack,
                             NativeSetting, save_pack)
from setup_probe import drivers_for

def humanize(key):
    return key.replace("-", " ")

def probed_settings(gs_lines):
    present = set()
    for line in gs_lines:
        parts = line.split()
        if len(parts) >= 3:
            present.add((parts[0], parts[1], parts[2]))
    builtin = {(s.schema, s.key) for s in DEFAULT_NATIVE_SETTINGS}
    out = []
    for schema, keys in sorted(NATIVE_ALLOWLIST.items()):
        for key, allowed in sorted(keys.items()):
            if allowed != ("true", "false"):
                continue
            if (schema, key) in builtin:
                continue
            if not any(s == schema and k == key
                       for s, k, _v in present):
                continue
            tail = schema.rsplit(".", 1)[-1]
            # Context terms first-class: eyesight/movement
            # share key names, bare "fade screen" is ambiguous
            # across schemas; longest-match sorting in the
            # rule layer then picks the contextual mapping.
            ctx = {"eyesight": "eye"}.get(tail, tail)
            terms = tuple(dict.fromkeys((
                f"{humanize(key)} for {ctx}",
                f"{humanize(key)} {tail}",
                f"{ctx} {humanize(key)}",
                humanize(key), key)))
            out.append(NativeSetting(
                terms, (humanize(key), key), schema, key))
    return tuple(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    gs = subprocess.run(["gsettings", "list-recursively"],
                        capture_output=True, text=True,
                        timeout=60).stdout.splitlines()
    settings = probed_settings(gs)
    os.makedirs(args.out, exist_ok=True)
    pack = KnowledgePack(
        pack="gnome-settings-probed", app_name="Settings",
        native_settings=settings,
        drivers=drivers_for("gnome-control-center"))
    save_pack(pack, os.path.join(args.out, pack.pack + ".json"))
    print(json.dumps({
        "pack": pack.pack,
        "native_settings": [
            {"schema": s.schema, "key": s.key,
             "intent_terms": list(s.intent_terms)}
            for s in settings],
        "drivers": [d.driver for d in pack.drivers]},
        ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
