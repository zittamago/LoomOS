#!/usr/bin/env python3
"""Setup probe: local gschema + po/mo -> dialog_pages pack.

Reads installed *.gschema.xml (entry/negative map via
aios.gschema_map) and optional .po/.mo translations, groups
bool entries by dialog page (--page Label=schema[,schema]),
and merges DialogPageRule data into a base pack (e.g. the
gtk-action pack from probe_gtk_arrival) or writes a fresh
pack.  Fully local; no app is launched.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.gschema_map import (build_entry_map,
                              build_negative_map,
                              build_row_map,
                              infer_domains,
                              parse_gschema_xml,
                              relocatable_candidate_path,
                              parse_source_labels,
                              parse_mo, parse_po)
from aios.setup_pack import (DialogPageRule, KnowledgePack,
                             load_pack, save_pack, validate_pack)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema-file", action="append", default=[])
    ap.add_argument("--po", action="append", default=[])
    ap.add_argument("--mo", action="append", default=[])
    ap.add_argument("--source-file", action="append",
                    default=[],
                    help="installed setup source (.py) binding "
                         "gsettings keys to UI labels")
    ap.add_argument("--locale", action="append", default=[],
                    help="locale for .mo discovery "
                         "(default ja,ko,zh_CN,zh_TW + LANG)")
    ap.add_argument("--page", action="append", default=[],
                    help="Label=schema1,schema2")
    ap.add_argument("--schema-path", action="append",
                    default=[],
                    help="relocatable schema instance path: "
                         "schema.id=/dconf/path/ (set BV); "
                         "without it, the conventional "
                         "candidate path is recorded only "
                         "when dconf list proves it exists")
    ap.add_argument("--base-pack", default=None)
    ap.add_argument("--pack-id", default="gschema-map")
    ap.add_argument("--app-name", default="")
    ap.add_argument("--window", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    entries = []
    for path in args.schema_file:
        with open(path, encoding="utf-8", errors="replace") as f:
            entries += parse_gschema_xml(f.read())
    # Set BV relocatable instance paths: explicit mapping
    # wins; otherwise the conventional candidate is used
    # only when dconf list shows the subtree exists (an
    # unverified guess would write a dead subtree and the
    # backend would never move -- BU Epiphany.state).
    explicit_paths = {}
    for spec in args.schema_path:
        sid, _, ipath = spec.partition("=")
        sid, ipath = sid.strip(), ipath.strip()
        if not sid or not (ipath.startswith("/")
                           and ipath.endswith("/")):
            ap.error(f"bad --schema-path {spec!r}")
        explicit_paths[sid] = ipath
    schema_paths = {}
    resolved = []
    for e in entries:
        ipath = (explicit_paths.get(e.schema, "")
                 or schema_paths.get(e.schema, ""))
        if not ipath and e.relocatable:
            cand = relocatable_candidate_path(e.schema)
            if cand:
                try:
                    out = subprocess.run(
                        ["dconf", "list", cand],
                        capture_output=True, text=True,
                        timeout=10).stdout.strip()
                except Exception:
                    out = ""
                if out:
                    ipath = cand
        if ipath:
            schema_paths[e.schema] = ipath
            e = replace(e, instance_path=ipath)
        resolved.append(e)
    entries = resolved
    tables = []
    for path in args.po:
        with open(path, encoding="utf-8", errors="replace") as f:
            tables.append(parse_po(f.read()))
    mo_paths = list(args.mo)
    if not mo_paths:
        # Set BD: auto-discover ja .mo by gettext domain.
        # Set BH: IBus engine gschema files declare no
        # gettext-domain, so discovery found nothing and
        # rows stayed en-only; infer candidate domains
        # from schema id / file name, and load .mo across
        # locales (ja/ko/zh_CN/zh_TW + LANG) so the pack
        # carries the row label in whichever language the
        # dialog shows.  Existence-checked, fully local.
        locales = list(args.locale) or [
            "ja", "ko", "zh_CN", "zh_TW"]
        lang = os.environ.get("LANG", "").split(".")[0]
        if lang and lang not in locales:
            locales.append(lang)
        for domain in infer_domains(entries, args.schema_file):
            for loc in locales:
                cand = (f"/usr/share/locale/{loc}/"
                        f"LC_MESSAGES/{domain}.mo")
                if os.path.exists(cand) \
                        and cand not in mo_paths:
                    mo_paths.append(cand)
    for path in mo_paths:
        with open(path, "rb") as f:
            tables.append(parse_mo(f.read()))
    emap = build_entry_map(entries, tables)
    rmap = build_row_map(entries, tables)
    nmap = build_negative_map(entries, addressed_only=True)
    # Set BH source material: key -> UI label literals from
    # installed setup source, localized through the same
    # .mo tables, merged ahead of summary-derived labels.
    if args.source_file:
        bool_keys = [e.key for e in entries if e.type == "b"]
        source_labels = {}
        for path in args.source_file:
            with open(path, encoding="utf-8",
                      errors="replace") as f:
                for k, labs in parse_source_labels(
                        f.read(), bool_keys).items():
                    source_labels.setdefault(k, [])
                    for lab in labs:
                        if lab not in source_labels[k]:
                            source_labels[k].append(lab)
        for e in entries:
            labs = source_labels.get(e.key)
            if not labs:
                continue
            merged = []
            for lab in labs:
                for table in tables:
                    hit = (table.get(lab)
                           or table.get(lab.replace("_", "")))
                    if hit and hit not in merged:
                        merged.append(hit)
                if lab not in merged:
                    merged.append(lab)
            slot = rmap.setdefault(e.schema, {})
            kw = e.key.replace("-", " ")
            for lab in slot.get(kw, ()):
                if lab not in merged:
                    merged.append(lab)
            slot[kw] = tuple(merged[:16])
            # Set BQ: a source-bound label proves the row
            # exists, so the key leaves the negative map
            # (BP disableinterminals: disable-* heuristic
            # said no row, options page has one, and
            # dialog-negative/native competed with the
            # real row identification).
            nmap.get(e.schema, {}).pop(kw, None)
            nmap.get(e.addressed_schema, {}).pop(kw, None)
            eslot = emap.get(e.schema)
            if eslot and e.key in eslot["negative"]:
                eslot["negative"] = tuple(
                    k for k in eslot["negative"]
                    if k != e.key)
                eslot["entries"][e.key] = slot[kw]

    pages = []
    for spec in args.page:
        label, _, schemas = spec.partition("=")
        schemas = [s.strip() for s in schemas.split(",") if s.strip()]
        page_entries, page_negatives = [], []
        for sid, slot in emap.items():
            labels = [lab for labs in slot["entries"].values()
                      for lab in labs]
            neg = [k.replace("-", " ") for k in slot["negative"]]
            if sid in schemas:
                page_entries += labels
                page_negatives += neg
            else:
                page_negatives += labels + neg
        page_rows = []
        for sid in schemas:
            for key_words, labs in rmap.get(sid, {}).items():
                page_rows.append((key_words, tuple(labs)))
        page_negative_rows = []
        for addressed, slot in nmap.items():
            # Set BV: negative map is keyed by addressed
            # schema (relocatable id:/path/); page specs
            # name the plain id.
            if addressed.split(":", 1)[0] in schemas:
                for key_words, key_name in slot.items():
                    # Set CA: denied sensitive schemas
                    # (lockdown/remote-access/...) can never
                    # fire dialog-negative -- actions layer
                    # rejects them by design (BZ disable-
                    # lock-screen).  Do not record them as
                    # closable negative rows.
                    from aios.actions import (
                        app_setting_denied)
                    _base = addressed.split(":", 1)[0]
                    if app_setting_denied(_base):
                        continue
                    page_negative_rows.append(
                        (key_words, addressed, key_name))
        # Set CD: gschema summaries can carry code-like
        # text (proxy URL examples with ; or https://);
        # pack validation rejects those strings wholesale,
        # which killed the whole CE settings pack.  Drop
        # forbidden-pattern labels at probe time instead --
        # they are not UI row labels anyway.
        import re as _re
        _bad = _re.compile(
            r"(__|https?://|;|\||`|\$\(|<script)", _re.I)
        page_entries = [x for x in page_entries
                        if not _bad.search(x)]
        page_negatives = [x for x in page_negatives
                          if not _bad.search(x)]
        page_rows = [(k, tuple(l for l in labs
                                if not _bad.search(l)))
                     for k, labs in page_rows]
        pages.append(DialogPageRule(
            label.strip(),
            tuple(dict.fromkeys(page_entries))[:64],
            tuple(dict.fromkeys(page_negatives))[:64],
            args.window or args.app_name,
            tuple(page_rows)[:64],
            tuple(page_negative_rows)[:64]))

    if args.base_pack:
        base = load_pack(args.base_pack).to_dict()
    else:
        base = KnowledgePack(pack=args.pack_id,
                             app_name=args.app_name).to_dict()
    base["dialog_pages"] = [
        {"page_label": p.page_label, "entries": list(p.entries),
         "negatives": list(p.negatives), "window": p.window,
         "rows": [{"key": k, "labels": list(labs)}
                  for k, labs in p.rows],
         "negative_rows": [
             {"key": kw, "schema": sid, "key_name": kn}
             for kw, sid, kn in p.negative_rows]}
        for p in pages]
    pack = validate_pack(base)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)),
                exist_ok=True)
    save_pack(pack, args.out)
    print(json.dumps({
        "out": args.out, "mo_paths": mo_paths,
        "schemas": sorted(emap),
        "schema_paths": schema_paths,
        "entries": {s: len(v["entries"]) for s, v in emap.items()},
        "negative": {s: list(v["negative"])
                     for s, v in emap.items()},
        "pages": [{"page": p.page_label,
                   "entries": len(p.entries),
                   "negatives": len(p.negatives),
                   "rows": len(p.rows),
                   "negative_rows": len(p.negative_rows)}
                  for p in pages],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
