"""Pack schema=3 contract targets (spike, 2026-12-20).

One unified ``targets[]`` list replaces the bool-centric v2 tuple
fields (dialog rows / negative_rows / explored_rows / nav_graph /
native_settings) for new packs.  Declarative data only.

Safety invariants: unknown fields rejected, strings bounded, no
code-like content, generic aid never sole identifier, duplicate
generic key requires backend_qualifier, absent_confirmed requires
arrival proof + full scan + incident check in provenance, native
only inside core allowlists.  Non-bool absent_native is
representable but NOT executable: representation is not permission
(core refuses until the absence-native policy decision).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

from .actions import NATIVE_ALLOWLIST

SHAPES = ("bool", "enum", "numeric", "slider", "string",
          "keybinding", "list", "color")
OBSERVATIONS = ("present_pressable", "present_not_pressable",
                "absent_confirmed", "unknown")
ROUTE_CLASSES = ("gui", "native", "absent_native", "decline")
VERB_FAMILIES = ("chk_flip", "sel_option", "scr_value", "set_text",
                 "act_press", "native_set", "decline")
SOURCES = ("material", "exploration", "dconf_diff",
           "absence_scan", "manual")
GENERIC_AIDS = {"suffixes", "enable_switch", "switch", "toggle",
                "prefixes", "row", "button", "check", "label"}
GENERIC_KEYS = {"enable", "disable", "show", "hide", "visible",
                "enabled", "disabled"}
_FORBIDDEN = re.compile(r"(__|https?://|;|\||`|\$\(|<script)",
                        re.IGNORECASE)
_SCHEMA_RE = re.compile(
    r"[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)+"
    r"(?::/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*/)??")
_KEY_RE = re.compile(r"[a-z0-9-]+")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,95}$")
_MAX_STR = 200
_MAX_ITEMS = 256


class Pack3Error(ValueError):
    pass


@dataclass(frozen=True)
class Target:
    id: str
    shape: str
    identity: dict
    domain: dict
    route: dict
    row: dict
    identification: dict
    execution: dict
    provenance: dict
    replay: dict

    def to_dict(self):
        def prune(v):
            if isinstance(v, dict):
                return {k: prune(x) for k, x in v.items()
                        if x not in ("", [], {}, None, False)}
            return v
        d = prune(asdict(self))
        if d.get("domain", {}).get("type") == "bool":
            d.pop("domain", None)
        ex = d.get("execution", {})
        ex.pop("verify", None)
        if ex.get("verb_family") in ("chk_flip", "native_set"):
            ex.pop("verb_family", None)
        row = d.get("row", {})
        if row.get("kind") == "chk":
            row.pop("kind", None)
        if row.get("observation") == "present_pressable":
            row.pop("observation", None)
        d.get("identification", {}).pop("backend_qualifier", None)
        if d.get("shape") == "bool":
            d.pop("shape", None)
        ident = d.get("identity", {})
        derived = f"{ident.get('schema','').rsplit('.',1)[-1].lower()}-{ident.get('key','')}"
        d.pop("id", None)  # derived from identity on read
        prov = d.get("provenance", {})
        if prov.pop("arrival_proof", None):
            prov.pop("full_scan", None); prov.pop("incident_check", None)
            prov["evidence"] = "arrival+full+incident"
        return d


def _str(v, what, allow_empty=False):
    if not isinstance(v, str) or len(v) > _MAX_STR \
            or (not allow_empty and not v):
        raise Pack3Error(f"{what}: bad string")
    if _FORBIDDEN.search(v):
        raise Pack3Error(f"{what}: code-like content rejected")
    return v


def _obj(v, allowed, what):
    if not isinstance(v, dict) or set(v) - allowed:
        raise Pack3Error(f"{what}: bad object/unknown field")
    return v


def _strs(v, what, max_items=16):
    if not isinstance(v, (list, tuple)) or len(v) > max_items:
        raise Pack3Error(f"{what}: bad list")
    return [_str(x, what) for x in v]


def validate_target(data) -> Target:
    _obj(data, {"id", "shape", "identity", "domain", "route",
                "row", "identification", "execution",
                "provenance", "replay"}, "target")
    shape = data.get("shape") or "bool"
    if shape not in SHAPES:
        raise Pack3Error("bad shape")
    tid = data.get("id") or ""
    if tid:
        _str(tid, "id")
        if not _ID_RE.match(tid):
            raise Pack3Error("bad target id")
    ident = _obj(data.get("identity"), {"schema", "key",
                                        "relocatable_path"},
                 "identity")
    schema = _str(ident.get("schema", ""), "schema")
    key = _str(ident.get("key", ""), "key")
    if not _SCHEMA_RE.fullmatch(schema) or not _KEY_RE.fullmatch(key):
        raise Pack3Error("bad identity")
    reloc = ident.get("relocatable_path", "")
    if reloc:
        _str(reloc, "relocatable_path")
        if not re.fullmatch(r"/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*/",
                            reloc):
            raise Pack3Error("bad relocatable_path")
    if not tid:
        tid = f"{schema.rsplit('.',1)[-1].lower()}-{key}"
    domain = dict(_obj(data.get("domain") or {},
                  {"type", "values", "min", "max", "step"}, "domain"))
    dtype = domain.get("type") or shape
    _str(dtype, "domain type")
    values = domain.get("values", [])
    if values:
        values = _strs(values, "domain values", 64)
    for num in ("min", "max", "step"):
        if num in domain and not isinstance(domain[num],
                                            (int, float)):
            raise Pack3Error("bad domain bound")
    if "min" in domain and "max" in domain \
            and domain["min"] > domain["max"]:
        raise Pack3Error("domain min>max")
    if values and ("min" in domain or "max" in domain):
        for v in values:
            try:
                fv = float(v)
            except ValueError:
                raise Pack3Error("numeric domain value")
            if fv < domain.get("min", fv) or fv > domain.get("max", fv):
                raise Pack3Error("domain value outside range")
    if shape == "bool" and set(values) - {"true", "false"}:
        raise Pack3Error("bool domain values")
    route = dict(_obj(data.get("route") or {},
                 {"panel", "subpage_label", "subpage_aid",
                  "window", "page_label", "steps"}, "route"))
    for f in ("panel", "subpage_label", "subpage_aid", "window",
              "page_label"):
        if route.get(f):
            _str(route[f], f"route {f}")
    if route.get("panel") and not re.fullmatch(
            r"[a-z0-9-]{0,32}", route["panel"]):
        raise Pack3Error("bad panel")
    steps = route.get("steps", [])
    if not isinstance(steps, list) or len(steps) > 8:
        raise Pack3Error("bad route steps")
    for s in steps:
        _obj(s, {"verb_family", "label", "aid"}, "route step")
        if s.get("verb_family") not in VERB_FAMILIES:
            raise Pack3Error("bad route verb_family")
        if s.get("label"):
            _str(s["label"], "step label")
        if s.get("aid"):
            _str(s["aid"], "step aid")
    row = dict(_obj(data.get("row") or {},
               {"labels", "aid", "aid_generic", "kind",
                "observation"}, "row"))
    labels = _strs(row.get("labels", []), "row labels")
    aid = row.get("aid", "")
    if aid:
        _str(aid, "row aid")
    aid_generic = bool(row.get("aid_generic", False)) \
        or aid in GENERIC_AIDS
    row.setdefault("observation", "present_pressable")
    if row.get("observation") not in OBSERVATIONS:
        raise Pack3Error("bad observation")
    if row.get("kind"):
        _str(row["kind"], "row kind")
    identification = _obj(
        data.get("identification"),
        {"key_words", "backend_qualifier", "msgid",
         "gettext_domain", "intent_terms"}, "identification")
    kw = _str(identification.get("key_words", ""), "key_words")
    qualifier = identification.get("backend_qualifier", "")
    if qualifier:
        _str(qualifier, "backend_qualifier")
    for f in ("msgid", "gettext_domain"):
        if identification.get(f):
            _str(identification[f], f)
    if identification.get("intent_terms"):
        _strs(identification["intent_terms"], "intent_terms", 16)
    # Contract invariants.
    if aid_generic and not labels:
        raise Pack3Error("generic aid cannot be sole identifier")
    if not labels and not aid and \
            row["observation"] != "absent_confirmed":
        raise Pack3Error("target needs label or aid identification")
    kw_tokens = set(re.findall(r"[a-z0-9]+", kw.casefold()))
    if not qualifier:
        extra = [t for t in re.findall(r"[a-z0-9]+", kw.casefold())
                 if t not in key.split("-")]
        qualifier = extra[0] if extra else ""
        identification = {**identification,
                          "backend_qualifier": qualifier}
    if not set(key.split("-")) <= kw_tokens:
        raise Pack3Error("key_words must contain key tokens")
    if key in GENERIC_KEYS and not qualifier:
        # Duplicate-page generic keys are indistinguishable
        # without the backend qualifier (CW/CY rule, structural).
        raise Pack3Error(
            "generic key requires backend_qualifier")
    if qualifier and qualifier.casefold() not in kw_tokens:
        raise Pack3Error("qualifier must appear in key_words")
    execution = dict(_obj(data.get("execution") or {},
                     {"route_class", "verb_family", "verify"},
                     "execution"))
    if execution.get("route_class") not in ROUTE_CLASSES:
        raise Pack3Error("bad route_class")
    execution.setdefault("verb_family",
        "chk_flip" if execution["route_class"] == "gui"
        else "native_set")
    if execution.get("verb_family") not in VERB_FAMILIES:
        raise Pack3Error("bad verb_family")
    execution.setdefault("verify", "backend_readback")
    if execution.get("verify") != "backend_readback":
        raise Pack3Error("verify must be backend_readback")
    provenance = dict(_obj(
        data.get("provenance") or {},
        {"source", "app_version", "locale", "package",
         "recorded_at", "evidence_hash", "evidence", "arrival_proof",
         "full_scan", "incident_check"}, "provenance"))
    provenance.setdefault("source", "manual")
    if provenance.get("source") not in SOURCES:
        raise Pack3Error("bad provenance source")
    for f in ("app_version", "locale", "package", "recorded_at",
              "evidence_hash"):
        if provenance.get(f):
            _str(provenance[f], f)
    if row["observation"] == "absent_confirmed":
        if not ((provenance.get("arrival_proof")
                and provenance.get("full_scan")
                and provenance.get("incident_check"))
                or provenance.get("evidence")
                == "arrival+full+incident"):
            raise Pack3Error(
                "absent_confirmed requires arrival proof + "
                "full scan + incident check")
        if execution["route_class"] not in ("absent_native",
                                            "decline"):
            raise Pack3Error("absent row route_class mismatch")
    if execution["route_class"] == "native":
        allowed = NATIVE_ALLOWLIST.get(
            schema.split(":", 1)[0], {}).get(key)
        if allowed is None:
            raise Pack3Error("native outside allowlist")
        if values and allowed != "uint" \
                and not set(values) <= set(allowed):
            raise Pack3Error("native values outside allowlist")
    replay = _obj(data.get("replay", {}),
                  {"last_verified_at", "consecutive_failures"},
                  "replay")
    if replay.get("last_verified_at"):
        _str(replay["last_verified_at"], "last_verified_at")
    if not isinstance(replay.get("consecutive_failures", 0), int) \
            or replay.get("consecutive_failures", 0) < 0:
        raise Pack3Error("bad consecutive_failures")
    # Normalised copy (aid_generic made explicit).
    row = {**row, "labels": labels, "aid": aid,
           "aid_generic": aid_generic}
    domain = {**domain, "type": dtype, "values": values}
    return Target(tid, shape, dict(ident), domain, dict(route),
                  row, dict(identification), dict(execution),
                  dict(provenance), dict(replay))


def validate_targets(items):
    if not isinstance(items, (list, tuple)) \
            or len(items) > _MAX_ITEMS:
        raise Pack3Error("bad targets list")
    out = [validate_target(x) for x in items]
    ids = [t.id for t in out]
    if len(set(ids)) != len(ids):
        raise Pack3Error("duplicate target id")
    return tuple(out)


def execution_allowed(target: Target) -> bool:
    """Representation is not permission: non-bool absent_native
    stays refused until the policy decision."""
    rc = target.execution["route_class"]
    if rc == "decline":
        return False
    if rc == "absent_native" and target.shape != "bool":
        return False
    return True


def _qualifier(key_words, key):
    extra = [t for t in re.findall(r"[a-z0-9]+",
                                   key_words.casefold())
             if t not in key.split("-")]
    return extra[0] if extra else ""


def _target(tid, shape, schema, key, kw, labels, route, row,
            execution, source, intent_terms=None, proof=False):
    return validate_target({
        "id": tid, "shape": shape,
        "identity": {"schema": schema, "key": key},
        "domain": {"type": "bool" if shape == "bool" else shape,
                   "values": ["true", "false"]
                   if shape == "bool" else []},
        "route": route, "row": row,
        "identification": {
            "key_words": kw,
            "backend_qualifier": _qualifier(kw, key),
            **({"intent_terms": list(intent_terms)}
               if intent_terms else {})},
        "execution": execution,
        "provenance": {"source": source, **(
            {"arrival_proof": True, "full_scan": True,
             "incident_check": True} if proof else {})},
        "replay": {}}).to_dict()


def convert_v2_to_v3(pack_dict: dict) -> dict:
    """Lossless for bool targets carried in v2 tuple fields.
    Non-target v2 fields (pruning/gates/...) pass through."""
    out = {k: v for k, v in pack_dict.items()
           if k not in ("dialog_pages", "nav_graph",
                        "native_settings")
           and v not in ("", [], {}, None)}
    out["schema"] = 3
    targets = []
    seen = set()

    def add(t):
        # Distinct v2 fields for one identity (explored + nav)
        # both survive; exact duplicates are kept once.
        marker = json.dumps(t, sort_keys=True, ensure_ascii=False)
        if marker in seen:
            return
        seen.add(marker)
        targets.append(t)

    for e in pack_dict.get("nav_graph", []):
        add(_target(
            f"nav-{e['schema'].rsplit('.',1)[-1].lower()}-{e['key_name']}",
            "bool", e["schema"], e["key_name"], e["key_words"],
            [e["row_label"]],
            {"panel": e.get("panel", ""),
             "subpage_label": e.get("subpage_label", ""),
             "subpage_aid": e.get("subpage_aid", ""),
             "window": e.get("window", ""), "steps": []},
            {"labels": [e["row_label"]], "aid": e.get("row_aid", ""),
             "aid_generic": e.get("row_aid", "") in GENERIC_AIDS,
             "kind": "chk", "observation": "present_pressable"},
            {"route_class": "gui", "verb_family": "chk_flip",
             "verify": "backend_readback"}, "exploration"))
    for page in pack_dict.get("dialog_pages", []):
        route = {"page_label": page.get("page_label", ""),
                 "window": page.get("window", ""), "steps": []}
        for kw, schema, key in _tuples(page.get("negative_rows", [])):
            add(_target(
                f"absent-{schema.rsplit('.',1)[-1].lower()}-{key}",
                "bool", schema, key, kw, [], route,
                {"labels": [], "aid": "", "aid_generic": False,
                 "kind": "chk", "observation": "absent_confirmed"},
                {"route_class": "absent_native",
                 "verb_family": "native_set",
                 "verify": "backend_readback"}, "absence_scan",
                proof=True))
        for kw, labs, schema, key in _tuples(
                page.get("explored_rows", [])):
            add(_target(
                f"explored-{schema.rsplit('.',1)[-1].lower()}-{key}",
                "bool", schema, key, kw, list(labs), route,
                {"labels": list(labs), "aid": "",
                 "aid_generic": False, "kind": "chk",
                 "observation": "present_pressable"},
                {"route_class": "gui", "verb_family": "chk_flip",
                 "verify": "backend_readback"}, "dconf_diff"))
        for kw, labs in _tuples(page.get("rows", [])):
            # Material row map has no schema/key identity; it is
            # not a contract target.  Recorded as loss by caller
            # via downgrade report if needed -- keep page shell.
            pass
        # Preserve page shell (entries/negatives/rows) verbatim
        # under dialog_pages so conversion is not lossy overall.
    if pack_dict.get("dialog_pages"):
        out["dialog_pages"] = [
            {k: v for k, v in page.items()
             if k not in ("negative_rows", "explored_rows")
             and v not in ("", [], {}, None)}
            for page in pack_dict["dialog_pages"]]
    for s in pack_dict.get("native_settings", []):
        kw = s["key"].replace("-", " ")
        add(_target(
            f"native-{s['schema'].rsplit('.',1)[-1].lower()}-{s['key']}",
            "bool", s["schema"], s["key"], kw, list(s["labels"]),
            {"window": "", "steps": []},
            {"labels": list(s["labels"]), "aid": "",
             "aid_generic": False, "kind": "chk",
             "observation": "present_not_pressable"},
            {"route_class": "native", "verb_family": "native_set",
             "verify": "backend_readback"}, "material",
            intent_terms=s.get("intent_terms", [])))
        targets[-1]["domain"]["values"] = [s.get("on_value", "true"),
                                           s.get("off_value", "false")]
        validate_target(targets[-1])
    # Intern route/provenance shared by >=2 targets.
    from collections import Counter
    defaults = {}
    for field in ("route", "provenance"):
        counts = Counter(json.dumps(t.get(field, {}),
                                    sort_keys=True)
                         for t in targets)
        common, n = counts.most_common(1)[0] if counts else ("{}", 0)
        if n >= 2 and common != "{}":
            defaults[field] = json.loads(common)
            for t in targets:
                if t.get(field) == defaults[field]:
                    t.pop(field, None)
    if defaults:
        out["target_defaults"] = defaults
    out["targets"] = targets
    validate_targets(_merged_targets(out))
    return out


def _tuples(items):
    for r in items:
        if isinstance(r, dict):
            vals = [r.get(k) for k in
                    ("key", "labels", "schema", "key_name")
                    if k in r]
            # negative_rows dict order: key, schema, key_name
            if "labels" not in r:
                vals = [r["key"], r["schema"], r["key_name"]]
            yield tuple(vals)
        else:
            yield tuple(r)


def _merged_targets(pack_dict):
    defaults = pack_dict.get("target_defaults") or {}
    out = []
    for t in pack_dict.get("targets", []):
        m = {**t}
        for k, v in defaults.items():
            if isinstance(v, dict):
                m[k] = {**v, **(t.get(k) or {})}
            elif k not in m:
                m[k] = v
        out.append(m)
    return out


def downgrade_v3_to_v2(pack_dict: dict):
    """Returns (v2_dict, loss_report).  Bool gui/absent/native
    targets reconstruct their v2 fields; anything else is named
    in the loss report, never silently dropped."""
    out = {k: v for k, v in pack_dict.items()
           if k not in ("targets", "target_defaults")}
    out["schema"] = 2
    nav, native, loss = [], [], []
    pages = {}
    for p in out.get("dialog_pages", []):
        pages[p.get("page_label", "")] = {
            **p, "negative_rows": [], "explored_rows": []}
    for t in _merged_targets(pack_dict):
        validate_target(t)
        schema, key = t["identity"]["schema"], t["identity"]["key"]
        kw = t["identification"]["key_words"]
        rc = t["execution"]["route_class"]
        if t.get("shape", "bool") != "bool":
            loss.append(f"{t.get('id','?')}: non-bool shape {t.get('shape')}")
            continue
        if rc == "gui" and t.get("provenance", {}).get(
                "source") == "exploration":
            nav.append({
                "key_words": kw, "schema": schema, "key_name": key,
                "row_label": t["row"]["labels"][0],
                "row_aid": t["row"].get("aid", ""),
                "panel": t["route"].get("panel", ""),
                "subpage_label": t["route"].get("subpage_label", ""),
                "subpage_aid": t["route"].get("subpage_aid", ""),
                "window": t["route"].get("window", "")})
        elif rc == "absent_native":
            page = pages.setdefault(
                t["route"].get("page_label", ""),
                {"page_label": t["route"].get("page_label", ""),
                 "entries": [], "negatives": [],
                 "window": t["route"].get("window", ""),
                 "rows": [], "negative_rows": [],
                 "explored_rows": []})
            page["negative_rows"].append(
                {"key": kw, "schema": schema, "key_name": key})
        elif rc == "gui":
            page = pages.setdefault(
                t["route"].get("page_label", ""),
                {"page_label": t["route"].get("page_label", ""),
                 "entries": [], "negatives": [],
                 "window": t["route"].get("window", ""),
                 "rows": [], "negative_rows": [],
                 "explored_rows": []})
            page["explored_rows"].append(
                {"key": kw, "labels": t["row"]["labels"],
                 "schema": schema, "key_name": key})
        elif rc == "native":
            vals = t["domain"].get("values") or ["true", "false"]
            native.append({
                "intent_terms": t["identification"].get(
                    "intent_terms", []),
                "labels": t["row"]["labels"], "schema": schema,
                "key": key, "on_value": vals[0],
                "off_value": vals[1] if len(vals) > 1 else "false"})
        else:
            loss.append(f"{t['id']}: route_class {rc}")
    if nav:
        out["nav_graph"] = nav
    if native:
        out["native_settings"] = native
    if pages:
        out["dialog_pages"] = list(pages.values())
    return out, loss
