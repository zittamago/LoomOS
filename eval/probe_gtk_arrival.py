#!/usr/bin/env python3
"""Main-session gtk-action dialog-arrival verification (set AT).

AS seeded exploration in isolation: the gdbus activation was
accepted but dialog labels never appeared in the isolated
snapshot, and full BFS in the main session is too slow
(restart-replay against a single-instance app).  This probe
does exactly one thing in the main session: launch, snapshot,
activate app.preferences, poll the snapshot diff
(aios.explore.verify_dialog_arrival), and report whether the
preferences dialog arrived and whether a target row is
reachable inside it.  --out writes a KnowledgePack carrying
the gtk_action with the verified reveals, for runtime
pack-gtk-action consumption.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.explore import RouteStep, verify_dialog_arrival  # noqa: E402
from aios.setup_pack import (GtkActionRule, KnowledgePack,  # noqa: E402
                             save_pack)
from probe_arrival import AtspiExploreDriver  # noqa: E402
from setup_probe import drivers_for  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--match", required=True)
    ap.add_argument("--window-hint", default="")
    ap.add_argument("--argv", required=True)
    ap.add_argument("--bus-name", required=True)
    ap.add_argument("--object-path", required=True)
    ap.add_argument("--action", default="app.preferences")
    ap.add_argument("--target-label", action="append", default=[])
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    if args.action not in ("app.preferences", "app.settings",
                           "app.options"):
        print(json.dumps({"error": "unsafe action"}))
        return 2
    driver = AtspiExploreDriver(
        shlex.split(args.argv), args.match,
        bus_name=args.bus_name, object_path=args.object_path)
    driver.target_labels = tuple(args.target_label)
    try:
        driver.restart()
        before = driver.snapshot()
        ok = driver.seed_act(RouteStep(args.action, "gtk-action"))
        after = driver.snapshot()
        verdict = verify_dialog_arrival(
            before, after, driver.target_labels)
        report = {"app": args.app, "seed_ok": ok,
                  "before_labels": len({n.label for n in before}),
                  "after_labels": len({n.label for n in after}),
                  **verdict.to_dict()}
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            slug = "".join(c if c.isalnum() else "-"
                           for c in args.app.lower()).strip("-")
            pack = KnowledgePack(
                pack=slug, app_name=args.app,
                drivers=drivers_for(args.app),
                gtk_actions=(GtkActionRule(
                    args.action, args.bus_name, args.object_path,
                    "preferences",
                    tuple(verdict.new_labels[:64]),
                    args.window_hint or args.match),))
            save_pack(pack, os.path.join(args.out, f"{slug}.json"))
            report["pack"] = os.path.join(args.out, f"{slug}.json")
        print(json.dumps(report, ensure_ascii=False))
        return 0 if ok else 1
    finally:
        driver.close()
        time.sleep(0.5)


if __name__ == "__main__":
    raise SystemExit(main())
