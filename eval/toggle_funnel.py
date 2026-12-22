"""Toggle arrival funnel measurement (set U, 2026-12-17 night).

Pass/fail alone cannot say where a Settings toggle task
died: navigation, pruning, on-screen arrival, or the press
itself.  The funnel records, over every snapshot observed
during the run (not just launch), how far the target toggle
got:

  raw       label present in the raw AT-SPI candidate tree
            (any state; includes off-panel rows)
  pruned    label present in the pruned snapshot the
            operator actually sees
  on_screen raw candidate label-matched with SHOWING state
            (the row is really displayed, not merely in a
            hidden panel subtree)
  flip      backend postcondition true at the end

plus on_screen_pressable (pruned node label-matched,
enabled and pressable) and the flip route (native vs gui)
so a native bypass flip is never read as GUI arrival.
Stage is the furthest funnel stage reached; booleans are
kept verbatim because flip can bypass on_screen (native)
and on_screen can bypass pruned (wrapper collapse).
"""
from __future__ import annotations


def _matches(labels, text) -> bool:
    text = str(text or "")
    return bool(text) and any(x and x in text for x in labels)


class ToggleFunnel:
    def __init__(self, labels):
        self.labels = tuple(x for x in (labels or ()) if x)
        self.raw = False
        self.pruned = False
        self.on_screen = False
        self.on_screen_pressable = False
        self.observations = 0
        self.matched_labels = []

    def _note(self, text):
        for x in self.labels:
            if x and x in str(text or "") \
                    and x not in self.matched_labels:
                self.matched_labels.append(x)

    def observe_raw_labels(self, raw_labels):
        """Initial-probe path: names only, no states known."""
        for name in raw_labels or ():
            if _matches(self.labels, name):
                self.raw = True
                self._note(name)

    def observe_candidates(self, candidates):
        """Raw candidates (objects or dicts with name/states)."""
        for cand in candidates or ():
            if isinstance(cand, dict):
                name = cand.get("name", "")
                states = cand.get("states") or ()
            else:
                name = getattr(cand, "name", "")
                states = getattr(cand, "states", ()) or ()
            if not _matches(self.labels, name):
                continue
            self.raw = True
            self._note(name)
            if "showing" in {str(s).lower() for s in states}:
                self.on_screen = True

    def observe_snapshot(self, snapshot):
        """Pruned snapshot (aios.model.Snapshot or lines str)."""
        self.observations += 1
        if snapshot is None:
            return
        if isinstance(snapshot, str):
            if _matches(self.labels, snapshot):
                self.pruned = True
                self._note(snapshot)
            return
        walk = getattr(snapshot, "walk", None)
        if walk is None:
            return
        for node in walk():
            if not _matches(self.labels, node.label):
                continue
            self.pruned = True
            self._note(node.label)
            if getattr(node, "enabled", True) \
                    and getattr(node, "pressable", False):
                self.on_screen_pressable = True

    def observe(self, snapshot, candidates=None):
        self.observe_snapshot(snapshot)
        if candidates is not None:
            self.observe_candidates(candidates)

    def result(self, flip: bool, route: str = "") -> dict:
        if flip:
            stage = "flip"
        elif self.on_screen:
            stage = "on_screen"
        elif self.pruned:
            stage = "pruned"
        elif self.raw:
            stage = "raw"
        else:
            stage = "none"
        return {
            "labels": list(self.labels),
            "matched_labels": list(self.matched_labels),
            "raw": self.raw,
            "pruned": self.pruned,
            "on_screen": self.on_screen,
            "on_screen_pressable": self.on_screen_pressable,
            "flip": bool(flip),
            "stage": stage,
            "route": route or ("native" if flip else ""),
            "observations": self.observations,
        }


def funnel_route(rule_names, history) -> str:
    """native if a gsettings native spec fired, else gui."""
    names = list(rule_names or ())
    hist = [str(h) for h in (history or ())]
    if any(h.startswith("native gsettings:") for h in hist) \
            or any("native" in n and "panel" not in n
                   for n in names):
        return "native"
    return "gui"
