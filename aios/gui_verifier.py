"""Deterministic Headless Live GUI Verifier for LoomOS (IsolatedDesktop-backed).

Solves the measured false-pass failure mode of static ``inspect.getsource`` GUI
smoke tests: launches a freshly coded desktop GUI inside ``IsolatedDesktop``
(either ephemeral or fast-attaching to a persistent AI desktop daemon), checks
zero Python tracebacks, verifies required AT-SPI widgets actually render, runs
optional deterministic wiring smoke actions, and checks resulting output files.

Usable directly from Python OR as a machine-checkable ``PostconditionSpec`` CLI:
    python3 -m aios.gui_verifier --repo <path> --spec <spec.json> [--attach-state-dir <dir>]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .isolated_desktop import (
    DEFAULT_SHIM_PATH,
    DesktopConfig,
    IsolatedDesktop,
    read_session_metadata,
    session_is_healthy,
)
from .serialize import to_lines
from .verifier import Verdict


@dataclass(frozen=True)
class GuiSmokeSpec:
    """Declarative live GUI integration smoke specification."""
    command: tuple[str, ...]
    window_title: str
    app_filter: tuple[str, ...] = ()
    required_controls: tuple[tuple[str, str], ...] = ()  # ((kind, label_substr), ...)
    smoke_actions: tuple[tuple[str, str, str], ...] = ()  # ((verb, label_substr, arg), ...)
    expected_files: dict[str, tuple[str, ...]] = field(default_factory=dict)
    unit_test_cmd: tuple[str, ...] = ()
    launch_timeout_s: float = 8.0
    source_file_for_diag: str = ""

    def to_dict(self) -> dict:
        return {
            "command": list(self.command),
            "window_title": self.window_title,
            "app_filter": list(self.app_filter),
            "required_controls": [list(x) for x in self.required_controls],
            "smoke_actions": [list(x) for x in self.smoke_actions],
            "expected_files": {k: list(v) for k, v in self.expected_files.items()},
            "unit_test_cmd": list(self.unit_test_cmd),
            "launch_timeout_s": self.launch_timeout_s,
            "source_file_for_diag": self.source_file_for_diag,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "GuiSmokeSpec":
        return cls(
            command=tuple(str(x) for x in d["command"]),
            window_title=str(d["window_title"]),
            app_filter=tuple(str(x) for x in d.get("app_filter", ())),
            required_controls=tuple((str(a), str(b)) for a, b in d.get("required_controls", ())),
            smoke_actions=tuple((str(a), str(b), str(c)) for a, b, c in d.get("smoke_actions", ())),
            expected_files={str(k): tuple(str(s) for s in v) for k, v in (d.get("expected_files") or {}).items()},
            unit_test_cmd=tuple(str(x) for x in d.get("unit_test_cmd", ())),
            launch_timeout_s=float(d.get("launch_timeout_s", 8.0)),
            source_file_for_diag=str(d.get("source_file_for_diag", "")),
        )


@dataclass
class GuiVerifyResult:
    ok: bool
    verdict: Verdict
    snapshot_text: str = ""
    message: str = ""
    wall_s: float = 0.0
    used_persistent_daemon: bool = False


def _find_node(nodes, kind: str, label_substr: str):
    needle = label_substr.casefold()
    for n in nodes:
        if (not kind or n.kind == kind) and needle in (n.label or "").casefold():
            return n
    return None


def verify_gui_app(
    repo_root: Path,
    spec: GuiSmokeSpec,
    *,
    shim_path: str = DEFAULT_SHIM_PATH,
    attach_state_dir: str = "",
    trace_log: str = "",
) -> GuiVerifyResult:
    """Run deterministic unit tests + headless live GTK4/desktop verification."""
    from .actions import parse_batch

    t0 = time.perf_counter()
    root = Path(repo_root).resolve()

    def _fail(msg: str, snap_txt: str = "", used_daemon: bool = False) -> GuiVerifyResult:
        if trace_log:
            try:
                with open(trace_log, "a", encoding="utf-8") as lf:
                    lf.write(f"\n--- GUI VERIFY FAIL ({time.strftime('%H:%M:%S')}) ---\n{msg}\n")
            except OSError:
                pass
        return GuiVerifyResult(
            ok=False,
            verdict=Verdict(False, f"gui_smoke:{spec.window_title}", msg[:240]),
            snapshot_text=snap_txt,
            message=msg,
            wall_s=round(time.perf_counter() - t0, 3),
            used_persistent_daemon=used_daemon,
        )

    # 1. Optional unit tests first (fast fail before spawning GUI)
    if spec.unit_test_cmd:
        tp = subprocess.run(
            list(spec.unit_test_cmd),
            cwd=root,
            capture_output=True,
            text=True,
            timeout=45,
        )
        if tp.returncode != 0:
            return _fail((tp.stdout + tp.stderr)[-3000:])

    # 2. Choose persistent AI desktop daemon (fast <50ms attach) or ephemeral desktop
    use_daemon = False
    if attach_state_dir:
        meta = read_session_metadata(attach_state_dir)
        use_daemon = session_is_healthy(meta)

    with tempfile.TemporaryDirectory(prefix="loomos_gui_verify_") as td:
        data_dir = Path(td) / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        err_file = Path(td) / "gui_stderr.log"

        resolved_cmd = [
            arg.replace("{repo_root}", str(root)).replace("{data_dir}", str(data_dir))
            for arg in spec.command
        ]

        desk_ctx = (
            IsolatedDesktop.attach(attach_state_dir)
            if use_daemon
            else IsolatedDesktop(DesktopConfig(shim_path=os.path.expanduser(shim_path)))
        )

        snap_txt = ""
        with desk_ctx as desk:
            desk.bind_current_process()
            from .live import AtspiProvider, LiveCompositor

            with open(err_file, "w", encoding="utf-8") as efh:
                proc = desk.launch(
                    resolved_cmd,
                    cwd=str(root),
                    stderr=efh,
                    extra_env={"PYTHONPATH": str(root)},
                )
                app_arg = spec.app_filter if spec.app_filter else None
                live = LiveCompositor(AtspiProvider(), app=app_arg, allow_destructive=False)
                snap = None
                deadline = time.monotonic() + spec.launch_timeout_s
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        break
                    time.sleep(0.25)
                    snap = live.refresh()
                    if any(spec.window_title in w.label for w in snap.windows):
                        time.sleep(0.4)
                        snap = live.refresh()
                        break

                if proc.poll() is not None:
                    desk.stop_apps()
                    efh.flush()
                    return _fail(
                        f"GUI process exited early (rc={proc.returncode}):\n"
                        + err_file.read_text(encoding="utf-8", errors="replace")[-3000:],
                        used_daemon=use_daemon,
                    )

                if not snap or not any(spec.window_title in w.label for w in snap.windows):
                    desk.stop_apps()
                    efh.flush()
                    return _fail(
                        f"GUI window {spec.window_title!r} did not appear in AT-SPI.\n"
                        + err_file.read_text(encoding="utf-8", errors="replace")[-3000:],
                        used_daemon=use_daemon,
                    )

                snap_txt = to_lines(snap)
                nodes = [n for w in snap.windows for n in w.walk()]
                missing = []
                for req_kind, req_lbl in spec.required_controls:
                    if _find_node(nodes, req_kind, req_lbl) is None:
                        missing.append(f"{req_kind} {req_lbl}")
                if missing:
                    desk.stop_apps()
                    diag = (
                        f"Missing required AT-SPI controls: {missing}\n"
                        "Live rendered AT-SPI tree (verify every container is appended to its parent):\n"
                        + snap_txt
                    )
                    if spec.source_file_for_diag:
                        sp = root / spec.source_file_for_diag
                        if sp.exists():
                            diag += "\nCandidate source tail:\n" + sp.read_text(
                                encoding="utf-8", errors="replace"
                            )[-2400:]
                    return _fail(diag, snap_txt=snap_txt, used_daemon=use_daemon)

                # 3. Optional deterministic UI wiring smoke actions
                verb_kind = {"set": "txt", "sel": "sel", "chk": "chk", "act": "btn"}
                try:
                    for verb, lbl_sub, arg in spec.smoke_actions:
                        s_cur = live.refresh()
                        cur_nodes = [n for w in s_cur.windows for n in w.walk()]
                        tgt = _find_node(cur_nodes, verb_kind.get(verb, ""), lbl_sub)
                        if tgt is None:
                            raise RuntimeError(f"smoke action target not found: {verb} {lbl_sub!r}")
                        if verb in ("set", "sel"):
                            cmd_str = f'{verb} {tgt.id} {json.dumps(arg)} @{s_cur.rev}'
                        elif verb == "chk":
                            cmd_str = f'chk {tgt.id} {arg} @{s_cur.rev}'
                        else:
                            cmd_str = f'{verb} {tgt.id} @{s_cur.rev}'
                        act = parse_batch(cmd_str, s_cur)[0]
                        live.apply(act)
                        time.sleep(0.15)
                except Exception as exc:
                    desk.stop_apps()
                    efh.flush()
                    return _fail(
                        f"GUI smoke action failed: {exc}\n"
                        + err_file.read_text(encoding="utf-8", errors="replace")[-3000:],
                        snap_txt=snap_txt,
                        used_daemon=use_daemon,
                    )

                time.sleep(0.25)
                snap_after_txt = ""
                try:
                    snap_after_txt = to_lines(live.refresh())
                except Exception:
                    pass
                desk.stop_apps()
                efh.flush()
                err_txt = err_file.read_text(encoding="utf-8", errors="replace")
                if "Traceback (most recent call last):" in err_txt:
                    return _fail(
                        "GUI raised Python traceback during smoke execution:\n" + err_txt[-3000:],
                        snap_txt=snap_after_txt or snap_txt,
                        used_daemon=use_daemon,
                    )

        # 4. Deterministic file postconditions
        present_files = sorted(p.name for p in data_dir.iterdir()) if data_dir.exists() else []
        for rel_name, required_substrings in spec.expected_files.items():
            fp = data_dir / rel_name
            if not fp.exists():
                diag = (
                    f"Expected GUI output file missing: {rel_name}\n"
                    f"Files present in data_dir: {present_files}\n"
                    f"Live AT-SPI snapshot AFTER smoke actions:\n{snap_after_txt or snap_txt}"
                )
                if err_txt.strip():
                    diag += f"\nGUI stderr:\n{err_txt[-1200:]}"
                return _fail(
                    diag,
                    snap_txt=snap_after_txt or snap_txt,
                    used_daemon=use_daemon,
                )
            txt = fp.read_text(encoding="utf-8", errors="replace")
            for sub in required_substrings:
                if sub.casefold() not in txt.casefold():
                    return _fail(
                        f"GUI output {rel_name} missing expected content {sub!r}:\n{txt[:500]}\n"
                        f"Live AT-SPI snapshot AFTER smoke actions:\n{snap_after_txt or snap_txt}",
                        snap_txt=snap_after_txt or snap_txt,
                        used_daemon=use_daemon,
                    )

    return GuiVerifyResult(
        ok=True,
        verdict=Verdict(True, f"gui_smoke:{spec.window_title}", ""),
        snapshot_text=snap_txt,
        message="GUI SMOKE VERIFIED OK",
        wall_s=round(time.perf_counter() - t0, 3),
        used_persistent_daemon=use_daemon,
    )


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="LoomOS Headless Live GUI Verifier")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--spec", required=True, help="Path to GuiSmokeSpec JSON file")
    ap.add_argument("--shim", default=DEFAULT_SHIM_PATH)
    ap.add_argument("--attach-state-dir", default="")
    ap.add_argument("--trace-log", default="")
    args = ap.parse_args(argv)

    spec_data = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    spec = GuiSmokeSpec.from_dict(spec_data)
    res = verify_gui_app(
        Path(args.repo),
        spec,
        shim_path=args.shim,
        attach_state_dir=args.attach_state_dir,
        trace_log=args.trace_log,
    )
    print(res.message)
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
