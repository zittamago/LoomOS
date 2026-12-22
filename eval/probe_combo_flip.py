#!/usr/bin/env python3
"""Probe AdwComboRow arrow-select landing (sets DQ/DR seam).

Manual key sequence with focus/group/gsettings readback after
each key, for the editor indent combo and the Settings
week-start combo.  Read-only except the combo value itself,
which the caller restores.  Run inside the graphical session
(DBUS_SESSION_BUS_ADDRESS etc. set by the caller).
"""
from __future__ import annotations
import os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.live import (AtspiProvider, LiveCompositor,
                       _activate_window, _do_action,
                       _keyboard_walk)
from aios.actions import Action


def gs(schema, key):
    return subprocess.run(["gsettings", "get", schema, key],
                          capture_output=True, text=True).stdout.strip()


def groups(cand):
    out = []
    stack = list(reversed(cand.children or ()))
    while stack:
        child = stack.pop()
        if child.role == "list":
            labels = [c.name for c in child.children or ()
                      if c.role == "list item" and c.name]
            if labels:
                out.append(labels)
        stack.extend(reversed(child.children or ()))
    return out


def report(comp, tag, name_part, schema, key):
    comp.snapshot()
    sels = [c for c in comp._candidates
            if c.kind == "sel" and name_part in (c.name or "")]
    print(f"[{tag}] focus={comp._focus_probe()!r} "
          f"gsettings={gs(schema, key)}")
    for c in sels:
        print(f"[{tag}] sel name={c.name!r} value={c.value!r} "
              f"states={sorted(c.states)} groups={groups(c)} "
              f"win={c.window_chain}")
    for c in comp._candidates:
        if c.role == "list item":
            print(f"[{tag}] item {c.name!r} "
                  f"states={sorted(c.states)}")
    # Any list group anywhere holding option-like labels.
    seen = set()
    for c in comp._candidates:
        for g in groups(c):
            t = tuple(g)
            if t not in seen and len(g) >= 2:
                seen.add(t)
                print(f"[{tag}] listgroup under {c.kind} "
                      f"{c.name!r}: {g}")
    return sels[0] if sels else None


def main():
    which = sys.argv[1]
    if which == "editor":
        name_part, schema, key = "文字", "org.gnome.TextEditor", "indent-style"
        app, title = ("gnome-text-editor", "テキストエディター"), None
        launch = ["gnome-text-editor",
                  os.path.expanduser("~/aios-probe-combo.txt")]
        open_keys = ["ctrl+,"]
    else:
        name_part = "週の始まり"
        schema, key = "org.gnome.desktop.calendar", "week-start-day"
        app, title = ("gnome-control-center", "設定"), None
        launch = ["gnome-control-center", "datetime"]
        open_keys = []
    open(os.path.expanduser("~/aios-probe-combo.txt"), "w").write("ab\n")
    proc = subprocess.Popen(launch, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    comp = LiveCompositor(AtspiProvider(), app=app, window_title=title)
    try:
        sel = None
        for i in range(30):
            time.sleep(0.5)
            comp.snapshot()
            if any(c.kind == "sel" and name_part in (c.name or "")
                   for c in comp._candidates):
                break
            if which == "editor" and i in (4, 12):
                # Menu route (ctrl+, alone did not open prefs
                # in probe 2026-12-19): main menu -> 設定(R).
                for label in ("メインメニュー", "設定(R)"):
                    comp.snapshot()
                    hits = [c for c in comp._candidates
                            if c.name == label and c.pressable]
                    print(f"nav {label}: {len(hits)}")
                    if hits:
                        try:
                            _do_action(hits[0],
                                       key_sender=comp.key_sender,
                                       focus_probe=comp._focus_probe)
                        except Exception as exc:
                            print("nav error", exc)
                    time.sleep(0.8)
            elif i == 4:
                for k in open_keys:
                    comp.key_sender(k)
        if len(sys.argv) > 2 and sys.argv[2] == "apply":
            # Exact production path: sel action via apply().
            want = sys.argv[3]
            snap = comp.snapshot()
            node = next(n for n in snap.walk()
                        if n.kind == "sel"
                        and name_part in n.label)
            print("apply sel", node.id, node.label, "->", want,
                  "before", gs(schema, key))
            comp.apply(Action("sel", snap.rev, target=node.id,
                              arg=want))
            time.sleep(0.8)
            report(comp, "after-apply", name_part, schema, key)
            return 0
        sel = report(comp, "closed", name_part, schema, key)
        if sel is None:
            print("NO SEL FOUND"); return 1
        print("activate:", _activate_window(sel))
        walked = _keyboard_walk(sel.name, comp.key_sender,
                                comp._focus_probe, press_key="Enter")
        print("walk+Enter:", walked)
        time.sleep(0.6)
        report(comp, "after-enter", name_part, schema, key)
        for key_name in ("ArrowDown", "ArrowDown", "ArrowUp"):
            comp.key_sender(key_name)
            time.sleep(0.4)
            report(comp, f"after-{key_name}", name_part, schema, key)
        comp.key_sender("Enter")
        time.sleep(0.6)
        report(comp, "after-commit", name_part, schema, key)
        comp.key_sender("Escape")
        time.sleep(0.3)
        report(comp, "after-escape", name_part, schema, key)
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
