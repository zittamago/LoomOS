"""Mock compositor: owns the semantic tree, applies validated actions.

Every mutation bumps ``rev`` (at most once per action, even when an
on_act callback mutates).  Stale-rev actions are rejected.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Callable, Optional

from .actions import Action, validate
from .model import Node, Snapshot


class StaleRevError(RuntimeError):
    def __init__(self, action_rev: int, current_rev: int,
                 reason: Optional[str] = None):
        detail = f" ({reason})" if reason else ""
        super().__init__(
            f"stale rev: action planned at @{action_rev}, "
            f"compositor is at @{current_rev}{detail}; re-snapshot and re-plan")
        self.action_rev = action_rev
        self.current_rev = current_rev
        self.reason = reason


class MockCompositor:
    def __init__(self, windows: list[Node],
                 on_act: Optional[Callable[["MockCompositor", Node], None]] = None,
                 allow_destructive: bool = False,
                 allow_rebase: bool = True):
        self._windows = tuple(windows)
        self._rev = 0
        self.on_act = on_act
        self.allow_destructive = allow_destructive
        self.allow_rebase = allow_rebase
        self.rebased_count: int = 0
        self.log: list[str] = []
        self.done_summary: Optional[str] = None
        self.fail_reason: Optional[str] = None
        self.last_key: Optional[str] = None
        # Native API bypass (rule-only): the mock has no OS to
        # apply gsettings to, so native is a recorded no-op --
        # rev bumps like key/wait, last_native carries the spec
        # for verify/prediction predicates, windows unchanged.
        # Mock tests therefore see progress without state change;
        # the rule layer's history guard stops re-emission.
        self.last_native: Optional[str] = None
        self.native_log: list[str] = []
        self.key_supported = True   # agent grammar gate (round 6)

    @property
    def rev(self) -> int:
        return self._rev

    def snapshot(self) -> Snapshot:
        return Snapshot(rev=self._rev, windows=self._windows)

    def mutate(self, fn: Callable[[tuple[Node, ...]], tuple[Node, ...]]) -> None:
        self._windows = fn(self._windows)
        self._rev += 1

    def _update_node(self, node_id: str, fn: Callable[[Node], Node]) -> None:
        self._windows = tuple(
            win.map(lambda n: fn(n) if n.id == node_id else n)
            for win in self._windows)


    def apply_batch(self, actions: list[Action]) -> Snapshot:
        """Apply a validated batch sequentially; fingerprints rebase
        each action as rev advances.  Stops at first failure, leaving
        earlier actions applied (partial progress is reported by the
        exception's applied count)."""
        applied = 0
        try:
            for action in actions:
                if action.target is None and action.rev != self._rev:
                    # Trailing barrier (key/wait/done/fail) planned
                    # against the batch's snapshot rev: sequential
                    # execution means it intentionally runs after the
                    # state actions, so bind it to the current rev.
                    # Standalone stale targetless actions still reject
                    # in apply().
                    action = replace(action, rev=self._rev)
                self.apply(action)
                applied += 1
        except Exception as exc:
            exc.applied = applied  # type: ignore[attr-defined]
            raise
        return self.snapshot()

    def _rebase_or_raise(self, action: Action, current: Snapshot) -> Action:
        """Gemini design: rebase iff target fingerprint is unchanged."""
        if not self.allow_rebase:
            raise StaleRevError(action.rev, self._rev, "rebase disabled")
        if action.rev > self._rev:
            raise StaleRevError(action.rev, self._rev,
                                "action rev is ahead of compositor")
        if action.target is None or action.target_fingerprint is None:
            raise StaleRevError(action.rev, self._rev,
                                "no target fingerprint available for rebase")
        current_fp = current.fingerprint(action.target)
        if current_fp is None:
            raise StaleRevError(action.rev, self._rev,
                                f"target {action.target!r} disappeared")
        if not current_fp.effective_enabled:
            raise StaleRevError(
                action.rev, self._rev,
                f"target {action.target!r} is disabled (or an ancestor is)")
        if current_fp != action.target_fingerprint:
            diffs = action.target_fingerprint.diff(current_fp)
            summary = ", ".join(f"{k}: {old!r} -> {new!r}"
                                for k, (old, new) in diffs.items())
            raise StaleRevError(action.rev, self._rev,
                                f"target {action.target!r} changed ({summary})")
        self.rebased_count += 1
        return replace(action, rev=self._rev)

    def apply(self, action: Action) -> Snapshot:
        current = self.snapshot()
        if action.rev != self._rev:
            action = self._rebase_or_raise(action, current)
        validate(action, current,
                 allow_destructive=self.allow_destructive)
        self.log.append(action.to_line())
        start_rev = self._rev

        if action.verb == "done":
            self.done_summary = action.arg or ""
            return self.snapshot()
        if action.verb == "fail":
            self.fail_reason = action.arg or ""
            return self.snapshot()
        if action.verb == "wait":
            self._rev += 1
            return self.snapshot()
        if action.verb == "key":
            self.last_key = action.arg
            self._rev += 1
            return self.snapshot()
        if action.verb == "native":
            # validate() above already allowlist-checked the
            # spec; record and no-op (see __init__).
            self.last_native = action.arg
            self.native_log.append(action.arg or "")
            self._rev += 1
            return self.snapshot()

        node = current.find(action.target or "")
        assert node is not None

        if action.verb == "act":
            if self.on_act is not None:
                self.on_act(self, node)
        elif action.verb == "set":
            self._update_node(node.id,
                              lambda n: replace(n, value=action.arg or ""))
        elif action.verb == "sel":
            self._update_node(node.id,
                              lambda n: replace(n, value=action.arg))
        elif action.verb == "chk":
            self._update_node(
                node.id, lambda n: replace(n, checked=(action.arg == "on")))
        elif action.verb == "scr":
            def scroll(n: Node) -> Node:
                pos = (action.amount if action.absolute
                       else n.scroll + (action.amount or 0))
                return replace(n, scroll=max(0, min(pos or 0, n.scroll_max)))
            self._update_node(node.id, scroll)
        elif action.verb == "win":
            if action.arg == "focus":
                self._windows = tuple(
                    win.map(lambda n: replace(n, focused=(n.id == node.id))
                            if n.kind == "win" else n)
                    for win in self._windows)
            elif action.arg == "close":
                self._windows = tuple(w for w in self._windows
                                       if w.id != node.id)

        if self._rev == start_rev:  # callback may already have bumped it
            self._rev += 1
        return self.snapshot()
