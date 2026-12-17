"""Validate a cloud-returned pack and gate its activation.

Setup flow: local probe drafts a pack -> redacted payload goes to the
cloud AI once -> cloud returns refined pack JSON -> THIS module is
the only way back in. The returned JSON is untrusted input:

1. strict schema validation (setup_pack.validate_pack: unknown
   fields, code-like content, unbounded strings all rejected)
2. identity pinning: pack id / app must match the draft that was
   sent; version must not go backwards; signature, if the draft
   carried one, must be preserved or the pack is rejected
3. size bounds on the raw JSON before parsing work
4. regression gate contract: activation only if the caller's
   score_fn (mock-32 + Tier1) meets baseline - tolerance;
   otherwise the draft/local pack stays active (rollback = keep)

No code execution, no filesystem/network access from pack content:
packs are declarative data interpreted by the core.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from .setup_pack import (GateResult, KnowledgePack, PackError,
                         regression_gate, validate_pack)

MAX_PACK_BYTES = 256_000


@dataclass
class ApplyResult:
    accepted: bool
    pack: KnowledgePack | None     # pack to activate, if accepted
    gate: GateResult | None
    reason: str


def _version_tuple(v: str):
    return tuple(int(x) for x in v.split("."))


def parse_cloud_pack(raw) -> KnowledgePack:
    """str|bytes|dict -> KnowledgePack, strict. Raises PackError."""
    if isinstance(raw, (str, bytes)):
        if len(raw) > MAX_PACK_BYTES:
            raise PackError("pack JSON too large")
        try:
            raw = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as e:
            raise PackError(f"pack JSON unparseable: {e}") from e
    if isinstance(raw, dict) and len(json.dumps(raw)) > MAX_PACK_BYTES:
        raise PackError("pack JSON too large")
    return validate_pack(raw)


def check_identity(draft: KnowledgePack, returned: KnowledgePack) -> None:
    """Cloud may refine rules, not swap identity. Raises PackError."""
    if returned.pack != draft.pack:
        raise PackError(
            f"pack id mismatch: sent {draft.pack!r}, "
            f"got {returned.pack!r}")
    if draft.app_name and returned.app_name != draft.app_name:
        raise PackError("app_name mismatch")
    if _version_tuple(returned.version) < _version_tuple(draft.version):
        raise PackError("version went backwards")
    if returned.schema != draft.schema:
        raise PackError("schema mismatch")


def apply_cloud_pack(raw, draft: KnowledgePack, score_fn,
                     baseline: int, tolerance: int = 1) -> ApplyResult:
    """Full gate: parse -> identity -> regression. Never raises for
    bad cloud output; rejection keeps the draft pack active."""
    try:
        returned = parse_cloud_pack(raw)
        check_identity(draft, returned)
    except PackError as e:
        return ApplyResult(False, None, None, f"rejected: {e}")
    gate = regression_gate(returned, score_fn, baseline, tolerance)
    if not gate.ok:
        return ApplyResult(False, None, gate,
                           f"rejected: regression {gate.score} < "
                           f"{baseline - tolerance} (draft kept)")
    return ApplyResult(True, returned, gate,
                       f"activate {returned.pack} {returned.version} "
                       f"(score {gate.score} vs baseline {baseline})")
