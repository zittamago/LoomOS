"""Demo: a scripted policy completes a settings task on the mock compositor.

Run:  python3 -m aios.demo
"""
from __future__ import annotations

import re

from .agent import run_task
from .compositor import MockCompositor
from .model import Node
from .serialize import estimate_tokens, to_json, to_lines, token_ratio


def build_settings() -> MockCompositor:
    saved: dict = {}

    def on_act(comp: MockCompositor, node: Node) -> None:
        if node.id == "b-save":
            snap = comp.snapshot()
            saved["name"] = snap.find("t-name").value
            saved["theme"] = snap.find("s-theme").value
            saved["wifi"] = snap.find("c-wifi").checked
            comp.mutate(lambda wins: wins)  # status label would change here

    win = Node("w-settings", "win", "Settings", focused=True, children=(
        Node("t-name", "txt", "Display name", value=""),
        Node("s-theme", "sel", "Theme", value="light",
             options=("light", "dark")),
        Node("c-wifi", "chk", "Wi-Fi", checked=False),
        Node("v-list", "scr", "Devices", scroll=0, scroll_max=100),
        Node("b-save", "btn", "Save"),
        Node("b-delete", "btn", "Delete account", enabled=False, destructive=True),
    ))
    comp = MockCompositor([win], on_act=on_act)
    comp.saved = saved  # type: ignore[attr-defined]
    return comp


def scripted_policy(prompt: str, grammar: str) -> str:
    """Stand-in for the local model: reads the line format, emits actions.

    Works for both stateless prompts and the append-only transcript:
    for each node the *last* snapshot/diff line wins, and the current
    rev is the last ``@rev`` mentioned.  Emits one batch when several
    state changes are pending (the latency-first path).
    """
    revs = re.findall(r"@rev (\d+)", prompt)
    rev = int(revs[-1]) if revs else 0

    def current(pattern: str) -> bool:
        hits = [m.start() for m in re.finditer(pattern, prompt)]
        return bool(hits)

    def last_is(yes: str, no: str) -> bool:
        y = [m.start() for m in re.finditer(re.escape(yes), prompt)]
        n = [m.start() for m in re.finditer(re.escape(no), prompt)]
        return bool(n) and (not y or n[-1] > y[-1])

    pending = []
    if last_is('t-name "Display name" ="zitta"',
               't-name "Display name" =""'):
        pending.append('set t-name "zitta"')
    if last_is('s-theme "Theme" ="dark"', 's-theme "Theme" ="light"'):
        pending.append('sel s-theme "dark"')
    if last_is('c-wifi "Wi-Fi" on', 'c-wifi "Wi-Fi" off'):
        pending.append("chk c-wifi on")
    if pending:
        return "\n".join(pending + ["act b-save"])
    if "act b-save" in prompt:  # history shows we already saved
        return f'done "settings saved" @{rev}'
    if current(r"b-save"):
        return "act b-save"
    return f'done "nothing to do" @{rev}'


def main() -> None:
    comp = build_settings()
    snap = comp.snapshot()
    print(to_lines(snap))
    print(f"\nline-format tokens ~{estimate_tokens(to_lines(snap))}, "
          f"JSON tokens ~{estimate_tokens(to_json(snap))}, "
          f"ratio {token_ratio(snap):.2f}\n")

    result = run_task(
        comp,
        "Set display name to zitta, theme to dark, turn Wi-Fi on, save.",
        scripted_policy)
    for line in result.history:
        print(">", line)
    print(f"\ndone={result.done} summary={result.summary!r} "
          f"steps={result.steps} errors={result.errors}")
    print(f"decodes={result.decodes} (grammar={result.grammar_decodes}, "
          f"optimistic_hits={result.optimistic_hits}, "
          f"fallbacks={result.fallbacks}) "
          f"actions={result.actions_applied} batches={result.batch_sizes}")
    print(f"prompt_chars={result.prompt_chars} "
          f"new_chars(prefill proxy)={result.new_chars}")
    print("saved:", comp.saved)  # type: ignore[attr-defined]
    print("\nfinal snapshot:")
    print(to_lines(comp.snapshot()))


if __name__ == "__main__":
    main()
