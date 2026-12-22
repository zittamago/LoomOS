"""Parse LD_PRELOAD gettext-shim logs and measure msgid joins.

Spike B (msgid exposure, 2026-12-19): translation happens at the
app's _() call, so msgid only exists there.  eval/gettext_shim.c
intercepts dgettext-family calls and logs one escaped TSV line per
call: pid, domain, msgid, msgstr.  Loomd-side, a snapshot label
(msgstr as displayed) joins on (pid, msgstr) -> candidate msgids.
This module is the pure join/measurement half; ambiguity (same
msgstr from several msgids in one process) is reported, not hidden.
"""
from __future__ import annotations

from collections import defaultdict


def _unescape(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            n = text[i + 1]
            out.append({"t": "\t", "n": "\n", "r": "\r",
                        "\\": "\\"}.get(n, n))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def parse_log(text: str) -> list[dict]:
    """Shim TSV -> [{pid, domain, msgid, msgstr}], deduped."""
    seen, rows = set(), []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        pid_s, domain, msgid, msgstr = (_unescape(p) for p in parts)
        try:
            pid = int(pid_s)
        except ValueError:
            continue
        key = (pid, domain, msgid, msgstr)
        if key in seen:
            continue
        seen.add(key)
        rows.append({"pid": pid, "domain": domain,
                     "msgid": msgid, "msgstr": msgstr})
    return rows


def join_stats(labels, rows, pid=None) -> dict:
    """labels: displayed strings; rows: parse_log output.

    Returns coverage of the (pid, msgstr) join: how many distinct
    labels resolve to exactly one msgid, several, or none.  When
    pid is given only that process's rows count (the real join);
    pid=None measures the weaker msgstr-only join for contrast.
    Mnemonic-stripped variants are tried as a fallback because
    AT-SPI names often drop the (_X) suffix gettext returned.
    """
    by_msgstr = defaultdict(set)
    for r in rows:
        if pid is not None and r["pid"] != pid:
            continue
        # msgctxt is encoded msgid-side as "ctxt\x04msgid";
        # the English identity is the part after it.
        by_msgstr[r["msgstr"]].add(r["msgid"].split("\x04")[-1])
    uniq = ambig = miss = 0
    examples = {"unique": [], "ambiguous": [], "miss": []}
    for label in sorted({str(x) for x in labels if str(x).strip()}):
        cands = by_msgstr.get(label)
        if not cands:
            # AT-SPI name may lack the (_X) mnemonic suffix, or
            # carry it when gettext returned the bare string.
            for variant in (label + "(",):
                cands = set()
                for msgstr, ids in by_msgstr.items():
                    if msgstr.startswith(variant):
                        cands |= ids
                if cands:
                    break
        if not cands:
            miss += 1
            if len(examples["miss"]) < 8:
                examples["miss"].append(label)
        elif len(cands) == 1:
            uniq += 1
            if len(examples["unique"]) < 8:
                examples["unique"].append(
                    [label, next(iter(cands))])
        else:
            ambig += 1
            if len(examples["ambiguous"]) < 8:
                examples["ambiguous"].append(
                    [label, sorted(cands)[:4]])
    total = uniq + ambig + miss
    return {"labels": total, "unique": uniq, "ambiguous": ambig,
            "miss": miss,
            "unique_rate": round(uniq / total, 3) if total else None,
            "examples": examples}
