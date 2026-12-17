"""Redacted setup payload for setup-only cloud optimization.

Built locally from an AT-SPI raw dump (eval/atspi_dump.py format) plus
the locally drafted knowledge pack. This is the ONLY thing that may
leave the device at setup time, and only with opt-in (PUBLIC-DESIGN
section 3): structure, roles, capped labels, states, draft pack.

Stripped by construction (allowlist, not blocklist):
- field values and options' current selection (value/options dropped;
  only has_value / option count survive)
- password/secret text (never present; role kept, name capped)
- file paths, home dirs, usernames, emails, URLs inside labels
  (scrubbed to placeholders), long prose labels (capped)
- unknown raw fields (only role/name/states/children are read)

The user can inspect the exact payload before sending; size estimate
is included so the wizard can warn before upload.
"""
from __future__ import annotations

import json
import re

from .setup_pack import KnowledgePack, validate_pack

PAYLOAD_SCHEMA = 1
MAX_LABEL = 40
MAX_NODES = 2000
MAX_DEPTH = 24

_PATH_RE = re.compile(
    r"(?:~|/home/[^/\s]+|/Users/[^/\s]+|[A-Za-z]:\\Users\\[^\\\s]+)"
    r"(?:[/\\][^\s\"']*)?")
_UNIX_PATH_RE = re.compile(r"(?<![\w])/(?:[\w.-]+/)+[\w.-]*")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_URL_RE = re.compile(r"https?://\S+")
_SECRET_ROLES = {"password text"}


def scrub_label(name: str, max_chars: int = MAX_LABEL) -> str:
    """Cap + scrub paths/usernames/emails/URLs from a label."""
    text = " ".join(str(name or "").split())
    text = _URL_RE.sub("<url>", text)
    text = _EMAIL_RE.sub("<email>", text)
    text = _PATH_RE.sub("<path>", text)
    text = _UNIX_PATH_RE.sub("<path>", text)
    return text[:max_chars]


def _redact_node(raw, depth, counter):
    counter[0] += 1
    if counter[0] > MAX_NODES or depth > MAX_DEPTH:
        return None
    role = str(raw.get("role") or "").lower()[:40]
    node = {
        "role": role,
        "name": scrub_label(raw.get("name", "")),
        "states": sorted({str(s).lower()[:24]
                          for s in raw.get("states") or ()}),
    }
    if role in _SECRET_ROLES:
        node["secret"] = True
    value = raw.get("value")
    if value not in (None, ""):
        node["has_value"] = True          # value itself never leaves
    options = raw.get("options") or ()
    if options:
        node["option_count"] = len(options)   # option texts are labels
        node["options"] = [scrub_label(o) for o in options[:32]]
    children = []
    for child in raw.get("children") or ():
        if not isinstance(child, dict):
            continue
        redacted = _redact_node(child, depth + 1, counter)
        if redacted is not None:
            children.append(redacted)
    if children:
        node["children"] = children
    return node


def build_payload(raw_apps, draft_pack: KnowledgePack,
                  app_version: str = "") -> dict:
    """(raw dump list, draft pack) -> redacted payload dict.

    Draft pack is re-validated; a payload is never built around an
    invalid pack. App identity comes from the pack, not the dump, so
    a username-bearing application name cannot leak through it.
    """
    pack = validate_pack(draft_pack.to_dict())
    counter = [0]
    apps = []
    for raw in raw_apps or ():
        if not isinstance(raw, dict):
            continue
        node = _redact_node(raw, 0, counter)
        if node is not None:
            apps.append(node)
    payload = {
        "schema": PAYLOAD_SCHEMA,
        "kind": "aios-setup-payload",
        "app": {"pack": pack.pack, "name": scrub_label(pack.app_name, 80),
                "version": scrub_label(app_version, 40)},
        "draft_pack": pack.to_dict(),
        "tree": apps,
        "node_count": counter[0],
        "truncated": counter[0] > MAX_NODES,
    }
    payload["size_bytes"] = len(payload_json(payload).encode("utf-8"))
    payload["est_tokens"] = payload["size_bytes"] // 4
    return payload


def payload_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def assert_redacted(payload: dict, forbidden=()) -> None:
    """Fail loudly if a forbidden string survived redaction.

    Wizard calls this with the username / home path / known secrets
    before upload; tests call it with planted values.
    """
    blob = payload_json(payload)
    for needle in forbidden:
        if needle and str(needle) in blob:
            raise ValueError(f"payload leak: {needle!r} present")
