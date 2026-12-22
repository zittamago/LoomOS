"""S1: funnel F0-F6 recording and aggregation (pure functions).

Spec: EXPLORE-SPEC-V3.3 §7.4 / handover S1.  Each GUI task is
classified by the first stage it fell at (exclusive).  Native and
already-satisfied passes are *not* GUI funnel members: they are
counted separately so they cannot masquerade as GUI success.

Boundaries:
- F2/F3: target row label absent from the snapshot is F2 (interior
  not observed); a recorded ``present_not_pressable`` is F3 even if
  sibling rows are pressable (target-centric).
- F3/F4: pressable but not uniquely identified is F4.
Denominators are survivors of the previous stage.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class FunnelStage(str, Enum):
    F0 = "F0"   # no seed
    F1 = "F1"   # did not arrive
    F2 = "F2"   # interior / target label not observed
    F3 = "F3"   # target present but not pressable
    F4 = "F4"   # identification failure
    F5 = "F5"   # flip failure
    F6 = "F6"   # verification failure (incl. false success)
    PASS = "pass"
    PASS_NATIVE = "pass:native"
    PASS_ALREADY = "pass:already_satisfied"
    FAIL_NATIVE = "fail:native"
    FAIL_ALREADY = "fail:already_satisfied"


FAILURE_STAGES = tuple(FunnelStage(f"F{i}") for i in range(7))


@dataclass(frozen=True)
class TaskRecord:
    seed_candidates: int = 0
    arrived: bool = False
    dialog_rows_observed: int = 0
    target_label_observed: bool = False
    present_not_pressable: bool = False
    target_pressable: bool = False
    target_identified_uniquely: bool = False
    flip_changed_state: bool = False
    verified: bool = False
    route: str = "gui"          # gui | native | already_satisfied
    family: str = ""            # app family, for per-family funnel


def classify_failure(record: TaskRecord) -> FunnelStage:
    """First stage where the task fell; PASS* if verified."""
    if record.route != "gui":
        if record.verified:
            return (FunnelStage.PASS_NATIVE if record.route == "native"
                    else FunnelStage.PASS_ALREADY)
        return (FunnelStage.FAIL_NATIVE if record.route == "native"
                else FunnelStage.FAIL_ALREADY)
    if record.verified:
        return FunnelStage.PASS
    if record.seed_candidates <= 0:
        return FunnelStage.F0
    if not record.arrived:
        return FunnelStage.F1
    # present_not_pressable implies the label was observed; it wins
    # over F2 so the F2/F3 boundary is target-centric.
    if record.present_not_pressable:
        return FunnelStage.F3
    if record.dialog_rows_observed <= 0 or not record.target_label_observed:
        return FunnelStage.F2
    if not record.target_pressable:
        return FunnelStage.F3
    if not record.target_identified_uniquely:
        return FunnelStage.F4
    if not record.flip_changed_state:
        return FunnelStage.F5
    return FunnelStage.F6


@dataclass(frozen=True)
class FunnelSummary:
    counts: dict = field(default_factory=dict)          # F0..F6 -> n
    denominators: dict = field(default_factory=dict)    # stage -> survivors in
    conditional_fail_rate: dict = field(default_factory=dict)
    gui_pass: int = 0
    total_gui: int = 0
    native_pass: int = 0
    native_fail: int = 0
    already_satisfied_pass: int = 0
    already_satisfied_fail: int = 0
    by_family: dict = field(default_factory=dict)       # family -> FunnelSummary


def _summarize(records, *, with_family: bool) -> FunnelSummary:
    counts = {s.value: 0 for s in FAILURE_STAGES}
    gui_pass = native_pass = native_fail = already_pass = already_fail = 0
    for r in records:
        stage = classify_failure(r)
        if stage in FAILURE_STAGES:
            counts[stage.value] += 1
        elif stage is FunnelStage.PASS:
            gui_pass += 1
        elif stage is FunnelStage.PASS_NATIVE:
            native_pass += 1
        elif stage is FunnelStage.FAIL_NATIVE:
            native_fail += 1
        elif stage is FunnelStage.PASS_ALREADY:
            already_pass += 1
        else:
            already_fail += 1
    total_gui = sum(counts.values()) + gui_pass
    denominators, rates, survivors = {}, {}, total_gui
    for s in FAILURE_STAGES:
        denominators[s.value] = survivors
        rates[s.value] = counts[s.value] / survivors if survivors else 0.0
        survivors -= counts[s.value]
    by_family = {}
    if with_family:
        families = {}
        for r in records:
            if r.family:
                families.setdefault(r.family, []).append(r)
        by_family = {name: _summarize(rs, with_family=False)
                     for name, rs in sorted(families.items())}
    return FunnelSummary(counts, denominators, rates, gui_pass, total_gui,
                         native_pass, native_fail, already_pass,
                         already_fail, by_family)


def summarize(records) -> FunnelSummary:
    """Aggregate TaskRecords; native/already excluded from GUI funnel."""
    return _summarize(list(records), with_family=True)
