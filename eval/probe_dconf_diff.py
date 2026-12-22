#!/usr/bin/env python3
"""Setup exploration: flip chk rows, diff dconf, record identity.

Set CW (CU seam): same-page duplicate generic keys
(remote-desktop rdp.enable vs vnc.enable, both pack
key_words "enable") cannot be told apart from gschema
summary labels -- the live row is tab-named
(デスクトップ共有 / リモートログイン) and the summary
translation matches neither.  Exploration can: flip the
row in a setup session, diff the candidate schemas'
gsettings before/after, and record the observed row/tab
labels against the exact schema/key that moved, as pack
explored_rows with a backend-qualified key ("rdp enable").

Safety contract (exploration spec): chk rows only, never a
destructive-labelled control, every flip restored
(gsettings values put back even when the flip-back press
fails), a multi-key or non-bool diff is an incident and
records nothing, candidate schemas are explicit argv --
the probe never guesses which backend a row belongs to.
Runs on the target machine in the graphical session; the
app must already be open at the claiming page (caller
launches/navigates, e.g. Settings remote-desktop subpage).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.actions import Action, app_setting_denied
from aios.commit import core_label
from aios.setup_pack import load_pack, save_pack, validate_pack

# Never flip these even if a chk carries the label.
_BANNED = ("削除", "delete", "remove", "リセット", "reset",
           "初期化", "erase", "wipe", "ログアウト", "logout",
           "再起動", "restart", "シャットダウン", "shutdown")


def _gsettings_state(schemas):
    """{(schema, key): value_str} for candidate schemas."""
    state = {}
    for schema in schemas:
        out = subprocess.run(
            ["gsettings", "list-recursively", schema],
            capture_output=True, text=True, timeout=20).stdout
        for line in out.splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[0] == schema:
                state[(schema, parts[1])] = parts[2].strip()
    return state


def _restore(state, changed):
    for (schema, key), _new in changed.items():
        subprocess.run(
            ["gsettings", "set", schema, key, state[(schema, key)]],
            capture_output=True, text=True, timeout=20)


def _qualified_key(schema, key_name):
    """'rdp enable' from (...remote-desktop.rdp, enable).

    The schema tail is the backend disambiguator; when the
    tail already appears in the key, the key alone is
    specific enough."""
    tail = schema.rsplit(".", 1)[-1].casefold()
    words = key_name.replace("-", " ")
    if tail and tail not in words.split():
        return f"{tail} {words}"
    return words


def _parents(snapshot):
    parents = {}
    def walk(node, anc):
        parents[node.id] = anc
        for c in node.children:
            walk(c, anc + (node,))
    for w in snapshot.windows:
        walk(w, ())
    return parents


def _in_page(node, parents, page):
    """Node under the claiming page grp (set CW dry-run:
    header chk 検索/メインメニュー and sidebar btns are
    outside it and must never be flipped/pressed)."""
    if not page:
        return True
    return any(a.kind == "grp"
               and core_label(a.label) == page
               for a in parents.get(node.id, ()))


def _chk_rows(snapshot, page=""):
    parents = _parents(snapshot)
    rows = []
    for n in snapshot.walk():
        if not _in_page(n, parents, page):
            continue
        if n.kind != "chk" or n.checked is None:
            continue
        if not n.pressable or not n.enabled or n.destructive:
            continue
        label = core_label(n.label)
        if not label or any(b in label.casefold()
                            for b in _BANNED):
            continue
        rows.append(n)
    return rows


def _tabs(snapshot, entry_label, page=""):
    """View-switcher tab candidates: page-tab btns inside
    the page grp (CW live: AdwViewSwitcherButton, role
    "page tab").  Sidebar panels, copy/port buttons and
    the back row are excluded -- pressing any of those
    would leave the claiming page or act on it."""
    parents = _parents(snapshot)
    tabs = []
    for n in snapshot.walk():
        if n.kind != "btn" or not n.pressable or not n.enabled:
            continue
        if not _in_page(n, parents, page):
            continue
        if n.role != "page tab":
            continue
        label = core_label(n.label)
        if not label or label in ("戻る", "back", entry_label):
            continue
        if any(b in label.casefold() for b in _BANNED):
            continue
        tabs.append(n)
    return tabs


def explore(live, schemas, entry_label, page="",
            settle=0.8,
            max_flips=24):
    """Flip each chk row per tab view.

    Returns (rows, incidents, flips, info).  rows:
    {(schema, key): {"key": qualified, "labels": [...]}}.
    info carries the absence evidence (set CY): which tab
    views were actually scanned, every chk label seen per
    view, and whether the scan completed (all tabs visited,
    flip budget not exhausted, no tab-press failure).
    """
    found = {}
    incidents = []
    flips = 0
    visited_tabs = set()
    all_tabs = set()
    views = []
    complete = True
    # View 0 is the page as opened; then each unvisited tab.
    for view in range(8):
        snap = live.refresh()
        tab_labels = {core_label(t.label)
                      for t in _tabs(snap, entry_label, page)}
        focused = [core_label(n.label) for n in snap.walk()
                   if n.kind == "btn" and n.focused
                   and core_label(n.label) in tab_labels]
        tab_label = focused[0] if focused else ""
        if tab_label:
            visited_tabs.add(tab_label)
        all_tabs |= tab_labels
        rows_here = _chk_rows(snap, page)
        views.append({"tab": tab_label, "chk": [
            core_label(r.label) for r in rows_here]})
        for row in rows_here:
            if flips >= max_flips:
                complete = False
                break
            label = core_label(row.label)
            before = _gsettings_state(schemas)
            try:
                live.apply(Action(
                    "chk", snap.rev, target=row.id,
                    arg="off" if row.checked else "on"))
            except Exception as exc:
                incidents.append({"row": label, "tab": tab_label,
                                  "error": f"{type(exc).__name__}: {exc}"})
                snap = live.refresh()
                continue
            flips += 1
            time.sleep(settle)
            after = _gsettings_state(schemas)
            changed = {k: v for k, v in after.items()
                       if before.get(k) != v}
            # Restore backend values unconditionally; the UI
            # row follows gsettings, so no flip-back press
            # (which could itself be misresolved) is needed.
            _restore(before, changed)
            time.sleep(settle)
            bool_changed = {k: v for k, v in changed.items()
                            if v in ("true", "false")
                            and before.get(k) in ("true", "false")}
            if len(changed) == 1 and len(bool_changed) == 1:
                (schema, key_name), _v = next(
                    iter(bool_changed.items()))
                slot = found.setdefault((schema, key_name), {
                    "key": _qualified_key(schema, key_name),
                    "labels": [], "aids": {}})
                for lab in (label, tab_label):
                    if lab and lab not in slot["labels"]:
                        slot["labels"].append(lab)
                # L0 nav graph: the flipped row's own aid
                # (tab labels carry no row aid).
                aid = getattr(row, "accessible_id", "") or ""
                if aid and label not in slot["aids"]:
                    slot["aids"][label] = aid
            elif changed:
                incidents.append({
                    "row": label, "tab": tab_label,
                    "changed": [f"{s} {k}" for s, k in changed]})
            snap = live.refresh()
        # Next tab view.
        snap = live.refresh()
        nxt = None
        for tab in _tabs(snap, entry_label, page):
            lab = core_label(tab.label)
            if lab not in visited_tabs and lab != tab_label:
                nxt = tab
                break
        if nxt is None:
            break
        visited_tabs.add(core_label(nxt.label))
        try:
            live.apply(Action("act", snap.rev, target=nxt.id))
        except Exception as exc:
            incidents.append({"tab": core_label(nxt.label),
                              "error": f"{type(exc).__name__}: {exc}"})
            complete = False
            break
        time.sleep(settle)
    else:
        complete = False
    if all_tabs and not all_tabs <= visited_tabs:
        complete = False
    info = {"visited_tabs": sorted(visited_tabs),
            "all_tabs": sorted(all_tabs), "views": views,
            "complete": complete}
    return found, incidents, flips, info


def absence_decisions(absent, found, incidents, info,
                      row_labels, state, writable):
    """Which explicit candidate keys are confirmed absent.

    Set CY (CW seam): vnc.enable / rdp.negotiate-port /
    rdp.view-only have no chk row on either remote-desktop
    tab in this build, so exploration recorded nothing and
    runtime burned steps hunting rows that do not exist.
    Recording them as pack negative_rows (native set,
    labelled native) is only honest under the spec's
    absent conditions, adapted to this probe: (1) arrival
    proof -- caller only runs this on_page; (2) full scan
    -- every tab view visited, flip budget intact;
    (3) no flip moved the key and it was not found as an
    explored row; (4) every incident is accounted: a
    multi-key/non-bool diff blocks all absence claims, an
    error incident (refused flip) blocks only keys whose
    material row labels include that row's label (that row
    could be theirs, present-not-pressable); (5) the key
    is bool, writable, and not in a denied schema family
    (negative_rows must never record an unclosable key).
    Returns (confirmed, unconfirmed) lists of dicts.
    """
    confirmed, unconfirmed = [], []
    multi = [i for i in incidents if i.get("changed")]
    error_labels = {core_label(i.get("row", "")).casefold()
                    for i in incidents if i.get("error")
                    and i.get("row")}
    for schema, key_name in absent:
        entry = {"key": _qualified_key(schema, key_name),
                 "schema": schema, "key_name": key_name}
        reasons = []
        if not info.get("complete"):
            reasons.append("scan incomplete")
        if (schema, key_name) in found:
            reasons.append("row found by exploration")
        if multi:
            reasons.append("multi-key diff incident")
        labels = {core_label(x).casefold() for x in
                  row_labels.get((schema, key_name), ())}
        if labels & error_labels:
            reasons.append("refused flip on a candidate row")
        if state.get((schema, key_name)) not in (
                "true", "false"):
            reasons.append("not a bool key in candidate state")
        if not writable.get((schema, key_name), False):
            reasons.append("key not writable")
        if app_setting_denied(schema.split(":", 1)[0]):
            reasons.append("denied schema family")
        if reasons:
            unconfirmed.append({**entry, "reasons": reasons})
        else:
            confirmed.append(entry)
    return confirmed, unconfirmed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--page", required=True,
                    help="dialog page_label to record into")
    ap.add_argument("--schema", action="append", required=True,
                    help="candidate schema (repeat)")
    ap.add_argument("--app", action="append", default=[])
    ap.add_argument("--title", action="append", default=[])
    ap.add_argument("--entry", default="",
                    help="subpage entry label to press first")
    ap.add_argument("--launch", default="",
                    help="argv to launch the app if absent")
    ap.add_argument("--absent", action="append", default=[],
                    metavar="SCHEMA:KEY",
                    help="explicit bool key expected on this "
                         "page; recorded as negative_row "
                         "only if absence is confirmed "
                         "(repeat)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print chk/tab labels, flip nothing")
    args = ap.parse_args()

    from aios.live import AtspiProvider, LiveCompositor
    provider = AtspiProvider()
    live = LiveCompositor(
        provider,
        app=tuple(args.app) or None,
        window_title=tuple(args.title) or None)

    def wait_for(label, timeout=30):
        deadline = time.time() + timeout
        snap = live.refresh()
        while time.time() < deadline:
            if any(core_label(n.label) == label
                   for n in snap.walk()):
                return snap
            time.sleep(1.0)
            snap = live.refresh()
        return snap

    if args.launch:
        snap = live.refresh()
        if not any(core_label(n.label) == (args.entry or args.page)
                   for n in snap.walk()):
            subprocess.Popen(args.launch.split(),
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            wait_for(args.entry or args.page)
    if args.entry:
        snap = wait_for(args.entry)
        entry = next(
            (n for n in snap.walk()
             if n.kind in ("btn", "lnk")
             and core_label(n.label) == args.entry
             and n.pressable), None)
        # Already inside (page grp present) is fine; press
        # the entry only when the page grp is absent --
        # host-panel chk rows (検索 etc.) must not block
        # navigation, and must never be flipped.
        on_page = any(n.kind in ("grp", "win")
                      and core_label(n.label) == args.page
                      for n in snap.walk())
        if entry is not None and not on_page:
            live.apply(Action("act", snap.rev, target=entry.id))
            time.sleep(1.0)
    # Safety: never flip rows unless the claiming page
    # itself is present as a grp/win (the entry btn alone
    # means we are still on the host panel, whose chk rows
    # belong to other schemas).
    snap = live.refresh()
    on_page = any(n.kind in ("grp", "win")
                  and core_label(n.label) == args.page
                  for n in snap.walk())
    if args.dry_run or not on_page:
        print(json.dumps({
            "on_page": on_page,
            "chk": [core_label(n.label)
                    for n in _chk_rows(snap, args.page)],
            "tabs": [core_label(t.label) for t in _tabs(
                snap, args.entry or args.page, args.page)],
            "labels": sorted({core_label(n.label)
                              for n in snap.walk()
                              if core_label(n.label)})},
            ensure_ascii=False))
        return 0 if args.dry_run else 2
    found, incidents, flips, info = explore(
        live, args.schema, args.entry or args.page,
        page=args.page)

    pack = load_pack(args.pack)
    data = pack.to_dict()
    recorded = []
    absent = []
    for spec in args.absent:
        schema, _, key_name = spec.rpartition(":")
        if schema and key_name:
            absent.append((schema, key_name))
    # Material row labels per absent key (conservative:
    # every pack row naming this key's words, qualified or
    # not -- generic duplicates share labels).
    row_labels = {}
    for page in data.get("dialog_pages", []):
        if page.get("page_label") != args.page:
            continue
        for schema, key_name in absent:
            words = {key_name.replace("-", " "),
                     _qualified_key(schema, key_name)}
            labs = []
            for r in page.get("rows", []):
                if isinstance(r, dict) and \
                        r.get("key") in words:
                    labs.extend(r.get("labels", []))
            row_labels[(schema, key_name)] = labs
    writable = {}
    for schema, key_name in absent:
        out = subprocess.run(
            ["gsettings", "writable", schema, key_name],
            capture_output=True, text=True, timeout=20)
        writable[(schema, key_name)] = \
            out.stdout.strip() == "true"
    confirmed, unconfirmed = absence_decisions(
        absent, found, incidents, info, row_labels,
        _gsettings_state(args.schema), writable)
    absent_recorded = []
    for page in data.get("dialog_pages", []):
        if page.get("page_label") != args.page:
            continue
        existing = {(r[2], r[3]) if isinstance(r, (list, tuple))
                    else (r.get("schema"), r.get("key_name"))
                    for r in page.get("explored_rows", [])}
        rows = list(page.get("explored_rows", []))
        for (schema, key_name), slot in sorted(found.items()):
            if (schema, key_name) in existing:
                continue
            rows.append({"key": slot["key"],
                         "labels": slot["labels"][:16],
                         "schema": schema,
                         "key_name": key_name})
            recorded.append({"key": slot["key"],
                             "labels": slot["labels"],
                             "schema": schema,
                             "key_name": key_name})
        page["explored_rows"] = rows
        neg_existing = {
            (r[1], r[2]) if isinstance(r, (list, tuple))
            else (r.get("schema"), r.get("key_name"))
            for r in page.get("negative_rows", [])}
        neg = list(page.get("negative_rows", []))
        for entry in confirmed:
            if (entry["schema"], entry["key_name"]) \
                    in neg_existing:
                continue
            neg.append({"key": entry["key"],
                        "schema": entry["schema"],
                        "key_name": entry["key_name"]})
            absent_recorded.append(entry)
        page["negative_rows"] = neg
    out_pack = validate_pack(data)
    save_pack(out_pack, args.out)
    print(json.dumps({
        "flips": flips, "recorded": recorded,
        "absent_recorded": absent_recorded,
        "absent_unconfirmed": unconfirmed,
        "scan": info,
        "incidents": incidents, "out": args.out},
        ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
