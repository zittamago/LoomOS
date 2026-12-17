"""Core data model: a UI semantic tree snapshot.

A Snapshot is an immutable view of the compositor state at a given
revision (``rev``).  Actions produced by a model cite the rev they were
planned against; the compositor rejects stale revs (optimistic locking).

v2 (2026-12-15, after Gemini + Muse reviews): strict ID invariants,
duplicate-ID rejection, ancestor-disabled propagation, and
secret/destructive/readonly node flags.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from typing import Iterator, Optional

KINDS = ("win", "btn", "lnk", "txt", "sel", "chk", "scr", "lbl", "grp")
ACTIONABLE = ("btn", "lnk")  # chk is set explicitly via the chk verb
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    label: str = ""
    value: Optional[str] = None
    options: tuple[str, ...] = ()
    checked: Optional[bool] = None
    enabled: bool = True
    focused: bool = False
    scroll: int = 0
    scroll_max: int = 0
    secret: bool = False        # value must never be serialized (password)
    destructive: bool = False   # delete/send/purchase: needs confirmation policy
    readonly: bool = False
    children: tuple["Node", ...] = ()
    # AT-SPI action count when the backend knows it (live trees);
    # None = unknown (mock/web), assumed actionable.  An explicit
    # 0 without FOCUSABLE is a wrapper/dead control: it stays in
    # the snapshot for context but must leave the grammar/
    # actionable set, because
    # do_action on it silently does nothing (dynabook probe:
    # wrapper button n_actions=0 next to the real menu toggle).
    n_actions: Optional[int] = None
    # AT-SPI FOCUSABLE state (live trees).  GNOME AdwActionRow
    # rows (夜間モード(N) / 見る(S), src11 probe) report
    # n_actions=0 yet are FOCUSABLE: they press via
    # grab_focus + Enter, unlike the メインメニュー wrapper
    # (n_actions=0, not focusable), which stays dead.
    focusable: bool = False
    role: str = ""  # AT-SPI role when known (document text etc.)

    @property
    def has_actions(self) -> bool:
        return self.n_actions is None or self.n_actions > 0

    @property
    def pressable(self) -> bool:
        """Actuator can press it: AT-SPI actions, or focusable
        (grab_focus + Enter fallback in aios.live)."""
        return self.has_actions or self.focusable

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown node kind: {self.kind!r}")
        if not ID_RE.match(self.id):
            raise ValueError(f"bad node id: {self.id!r} (want {ID_RE.pattern})")
        if self.kind == "sel" and self.options and self.value is not None \
                and self.value not in self.options:
            raise ValueError(f"sel {self.id}: value {self.value!r} not in options")
        if self.scroll_max < 0 or not 0 <= self.scroll <= max(self.scroll_max, 0):
            raise ValueError(f"scr {self.id}: scroll {self.scroll}/{self.scroll_max} out of range")

    def walk(self) -> Iterator["Node"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def find(self, node_id: str) -> Optional["Node"]:
        for node in self.walk():
            if node.id == node_id:
                return node
        return None

    def map(self, fn) -> "Node":
        node = replace(self, children=tuple(c.map(fn) for c in self.children))
        return fn(node)

    def to_dict(self) -> dict:
        d: dict = {"id": self.id, "kind": self.kind, "label": self.label}
        if self.value is not None:
            d["value"] = "***" if self.secret else self.value
        if self.options:
            d["options"] = list(self.options)
        if self.checked is not None:
            d["checked"] = self.checked
        if not self.enabled:
            d["enabled"] = False
        if self.focused:
            d["focused"] = True
        if self.destructive:
            d["destructive"] = True
        if self.readonly:
            d["readonly"] = True
        if self.n_actions is not None:
            d["n_actions"] = self.n_actions
        if self.focusable:
            d["focusable"] = True
        if self.kind == "scr":
            d["scroll"] = self.scroll
            d["scroll_max"] = self.scroll_max
        if self.children:
            d["children"] = [c.to_dict() for c in self.children]
        return d



@dataclass(frozen=True)
class NodeFingerprint:
    """Action-relevant invariants of a target node (Gemini, 2026-12-15).

    Lets a stale-rev action rebase when only unrelated UI changed.
    Secret values are SHA-256 digests, never plaintext.
    """
    id: str
    window_id: Optional[str]
    kind: str
    label: str
    value: Optional[str]
    options: tuple[str, ...]
    checked: Optional[bool]
    enabled: bool
    effective_enabled: bool
    focused: bool
    scroll: int
    scroll_max: int
    secret: bool
    destructive: bool
    readonly: bool
    n_actions: Optional[int] = None
    focusable: bool = False

    def diff(self, other: "NodeFingerprint") -> dict:
        changes = {}
        for name in ("id", "window_id", "kind", "label", "value", "options",
                     "checked", "enabled", "effective_enabled", "focused",
                     "scroll", "scroll_max", "secret", "destructive",
                     "readonly", "n_actions", "focusable"):
            old, new = getattr(self, name), getattr(other, name)
            if old != new:
                if name == "value" and (self.secret or other.secret):
                    changes[name] = ("***", "*** (changed)")
                else:
                    changes[name] = (old, new)
        return changes


@dataclass(frozen=True)
class Snapshot:
    rev: int
    windows: tuple[Node, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        seen: set[str] = set()
        for node in self.walk():
            if node.id in seen:
                raise ValueError(f"duplicate node id in snapshot: {node.id!r}")
            seen.add(node.id)

    def walk(self) -> Iterator[Node]:
        for win in self.windows:
            yield from win.walk()

    def walk_effective(self) -> Iterator[tuple[Node, bool]]:
        """Yield (node, effective_enabled); a disabled ancestor disables
        the whole subtree (modal background, disabled group, ...)."""
        def rec(node: Node, ancestor_enabled: bool):
            eff = ancestor_enabled and node.enabled
            yield node, eff
            for child in node.children:
                yield from rec(child, eff)
        for win in self.windows:
            yield from rec(win, True)

    def effective_enabled(self, node_id: str) -> bool:
        for node, eff in self.walk_effective():
            if node.id == node_id:
                return eff
        return False

    def find(self, node_id: str) -> Optional[Node]:
        for node in self.walk():
            if node.id == node_id:
                return node
        return None


    def fingerprint(self, node_id: str) -> Optional[NodeFingerprint]:
        for win in self.windows:
            stack: list[tuple[Node, bool]] = [(win, True)]
            while stack:
                node, ancestor_enabled = stack.pop()
                eff = ancestor_enabled and node.enabled
                if node.id == node_id:
                    val = node.value
                    if node.secret and val is not None:
                        val = hashlib.sha256(val.encode("utf-8")).hexdigest()
                    return NodeFingerprint(
                        id=node.id, window_id=win.id, kind=node.kind,
                        label=node.label, value=val, options=node.options,
                        checked=node.checked, enabled=node.enabled,
                        effective_enabled=eff, focused=node.focused,
                        scroll=node.scroll, scroll_max=node.scroll_max,
                        secret=node.secret, destructive=node.destructive,
                        readonly=node.readonly,
                        n_actions=node.n_actions,
                        focusable=node.focusable)
                for child in reversed(node.children):
                    stack.append((child, eff))
        return None

    def to_dict(self) -> dict:
        return {"rev": self.rev,
                "windows": [w.to_dict() for w in self.windows]}
