"""Unified LoomOS CLI & Interactive REPL with automatic local AI model switching.

Starts/attaches to the separated AI desktop daemon on demand and automatically
switches between ``3b-gui``, ``9b-fast`` (non-thinking), and ``9b-think``
(bounded thinking, 0s per-request toggle) depending on each task!

Examples:
    # Interactive mode (auto-switches 3B / 9B-fast / 9B-think per prompt):
    python3 -m aios.loomos

    # One-shot Q&A (auto routes to 9b-fast or 9b-think):
    python3 -m aios.loomos "LinuxのWaylandとX11の違いを3行で"
    python3 -m aios.loomos "LoomOSのメモリ管理アーキテクチャのトレードオフを設計して"

    # One-shot coding task (auto 9b-fast attempt 1 -> 9b-think on retry):
    python3 -m aios.loomos --repo /path/to/repo "Fix failing tests in parser.py"

    # One-shot GUI task inside the separated headless AI desktop:
    python3 -m aios.loomos --gui --launch "gnome-control-center" "Turn on Bounce Keys in Accessibility Typing"
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import time
from typing import Callable, Optional

from .ai_desktop_daemon import start_background_daemon, stop_background_daemon
from .auto_router import AutoModelRouter, RouterConfig, sanitize_text
from .isolated_desktop import (
    DEFAULT_PERSISTENT_STATE_DIR,
    DEFAULT_SHIM_PATH,
    IsolatedDesktop,
    read_session_metadata,
    session_is_healthy,
)


def _ensure_ai_desktop(state_dir: str, shim_path: str) -> IsolatedDesktop:
    sdir = os.path.expanduser(state_dir)
    if not session_is_healthy(read_session_metadata(sdir)):
        res = start_background_daemon(state_dir=sdir, shim_path=shim_path)
        if not res.get("ok"):
            raise RuntimeError(f"Failed to start AI desktop daemon: {res}")
    return IsolatedDesktop.attach(sdir)


def _print_outcome(out, *, show_pending_details: bool = False) -> None:
    d = out.to_dict()
    r = d["route"]
    dec = d["decodes"]
    print(
        f"\n[LoomOS] route={r['route']} slot={r['initial_slot']}"
        f"{'->'+r['escalate_slot'] if d['escalated'] else ''} "
        f"thinking={d['thinking_used']} ok={d['ok']} "
        f"dec(9b_fast={dec['9b_fast']}, 9b_think={dec['9b_think']}, 3b={dec['3b_gui']}) "
        f"rule={d['rule_steps']} native={d['native_steps']} "
        f"swaps={d['swap_count_delta']}({d['swap_wall_s_delta']}s) "
        f"wall={d['wall_s']}s"
    )
    if d["reasoning_excerpt"]:
        print(f"  [thinking excerpt] {d['reasoning_excerpt'].replace(chr(10), ' ')[:200]}")
    if d["answer"]:
        print(d["answer"])
    if show_pending_details and d.get("pending_fix"):
        pf = d["pending_fix"]
        print(f"  [提案コマンド(未実行)] {pf['command_str']}")
        print(f"  [影響] {pf['impact']}")
        print(f"  [戻し方] {pf['rollback']}")
    if d["history"]:
        print(f"  [actions] {d['history'][-8:]}")
    if d["errors"]:
        print(f"  [errors] {d['errors'][:3]}")


def _confirm_and_apply_fix(
    router: AutoModelRouter,
    pending_fix: dict,
    *,
    input_fn: Callable[[str], str] = input,
) -> Optional[dict]:
    """Prompt human once before mutating real desktop settings; verify deterministically."""
    print("\n[LoomOS 確認] 人間の実デスクトップ設定を変更しますか？（未実行）")
    print(f"  内容: {pending_fix['title']}")
    print(f"  コマンド: {pending_fix['command_str']}")
    print(f"  影響: {pending_fix['impact']}")
    print(f"  戻し方: {pending_fix['rollback']}")
    try:
        ans = sanitize_text(input_fn("実行しますか？ [y/N]: ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n[LoomOS] 変更をキャンセルしました（実環境は未変更）。")
        return None
    if ans not in ("y", "yes"):
        print("[LoomOS] 変更をキャンセルしました（実環境は未変更）。")
        return None
    res = router.apply_pending_fix(pending_fix)
    if res.get("verified"):
        print(f"[LoomOS] 変更・事後検証完了 (verify={res.get('verify_output', '')})")
    else:
        print(f"[LoomOS] 変更の検証に失敗しました (false_success=0): {res.get('error')}")
        print(f"  戻し方: {pending_fix['rollback']}")
    return res


def _run_repl(router: AutoModelRouter, state_dir: str, shim_path: str) -> int:
    try:
        import readline  # noqa: F401 - enables UTF-8-aware multibyte backspace editing
    except Exception:
        pass
    env = router.init_env_profile()
    print("LoomOS Auto-Router REPL (mode=auto: 3b-gui <-> 9b-fast <-> 9b-think, local_only)")
    print(f"Env: {env.os_name} | {env.de}/{env.session} | {env.locale} | Anthy typing_method={env.anthy_typing_method or '?'}")
    print("Commands: /status  /env  /clear  /mode auto|3b|9b-fast|9b-think  /launch <cmd>  /settings  /snapshot  /preview [path]  /repo <dir>  /quit")
    mode = "auto"
    repo_dir: Optional[str] = None
    desk: Optional[IsolatedDesktop] = None
    live_comp = None

    try:
        while True:
            try:
                raw_line = input(f"\nloomos[{mode}{' repo' if repo_dir else ''}{' gui' if live_comp else ''}]> ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            line = sanitize_text(raw_line).strip()
            if not line:
                continue
            if line in ("/quit", "/exit", "quit", "exit"):
                break
            if line == "/clear":
                router.clear_memory()
                print("Conversation memory cleared.")
                continue
            if line == "/env":
                print(json.dumps(env.to_dict(), indent=2, ensure_ascii=False))
                continue
            if line == "/status":
                st = router.status()
                st["mode"] = mode
                st["repo"] = repo_dir
                st["ai_desktop_attached"] = desk is not None
                print(json.dumps(st, indent=2, ensure_ascii=False))
                continue
            if line.startswith("/mode "):
                cand = line.split(None, 1)[1].strip()
                if cand in ("auto", "3b", "9b-fast", "9b-think"):
                    mode = cand
                    print(f"Mode set to: {mode}")
                else:
                    print("Valid modes: auto | 3b | 9b-fast | 9b-think")
                continue
            if line.startswith("/repo"):
                parts = line.split(None, 1)
                repo_dir = os.path.expanduser(parts[1].strip()) if len(parts) > 1 and parts[1].strip() else None
                print(f"Active repo: {repo_dir}")
                continue
            if line == "/settings":
                line = "/launch gnome-control-center"
            if line.startswith("/launch "):
                try:
                    cmd = shlex.split(line[len("/launch "):].strip())
                    if desk is None:
                        desk = _ensure_ai_desktop(state_dir, shim_path)
                        desk.bind_current_process()
                    proc = desk.launch(cmd)
                    time.sleep(1.2)
                    from .live import AtspiProvider, LiveCompositor
                    live_comp = LiveCompositor(AtspiProvider(), allow_destructive=False)
                    live_comp.refresh()
                    print(f"Launched inside isolated AI desktop (pid={proc.pid}): {cmd}")
                except Exception as exc:
                    print(f"[LoomOS launch error] {exc}")
                continue
            if line == "/snapshot":
                try:
                    if desk is None:
                        desk = _ensure_ai_desktop(state_dir, shim_path)
                        desk.bind_current_process()
                    from .live import AtspiProvider, LiveCompositor
                    from .serialize import to_lines
                    if live_comp is None:
                        live_comp = LiveCompositor(AtspiProvider(), allow_destructive=False)
                    print(to_lines(live_comp.refresh()))
                except Exception as exc:
                    print(f"[LoomOS snapshot error] {exc}")
                continue
            if line.startswith("/preview"):
                try:
                    parts = line.split(None, 1)
                    out_png = parts[1].strip() if len(parts) > 1 else "/tmp/loomos_ai_preview.png"
                    if desk is None:
                        desk = _ensure_ai_desktop(state_dir, shim_path)
                    print(json.dumps(desk.capture_preview(out_png, max_width=640), indent=2))
                except Exception as exc:
                    print(f"[LoomOS preview error] {exc}")
                continue

            try:
                out = router.run(
                    line,
                    force_mode=mode,
                    repo_path=repo_dir,
                    compositor=live_comp,
                )
                _print_outcome(out, show_pending_details=False)
                if out.pending_fix is not None and live_comp is None:
                    _confirm_and_apply_fix(router, out.pending_fix)
            except Exception as exc:
                print(f"[LoomOS error] {exc}")
    finally:
        if desk is not None:
            desk.close()
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="LoomOS Unified Local AI Launcher (Auto-Switching)")
    ap.add_argument("prompt", nargs="?", default="", help="One-shot task prompt (omit for interactive REPL)")
    ap.add_argument("--mode", default="auto", choices=("auto", "3b", "9b-fast", "9b-think"))
    ap.add_argument("--repo", default="", help="Target code repository path for coding tasks")
    ap.add_argument("--gui", action="store_true", help="Attach to isolated AI desktop for GUI task")
    ap.add_argument("--launch", default="", help="Launch a GUI command inside the isolated AI desktop first")
    ap.add_argument("--state-dir", default=DEFAULT_PERSISTENT_STATE_DIR)
    ap.add_argument("--shim", default=os.path.expanduser(DEFAULT_SHIM_PATH))
    ap.add_argument("--reasoning-budget", type=int, default=512, help="Max thinking tokens for 9b-think")
    ap.add_argument("--json", action="store_true", help="Output structured JSON for one-shot runs")
    args = ap.parse_args(argv)

    cfg = RouterConfig(reasoning_budget_9b=args.reasoning_budget)
    with AutoModelRouter(cfg, log=(None if args.json else print)) as router:
        if not args.prompt:
            return _run_repl(router, args.state_dir, args.shim)

        router.init_env_profile()
        desk = None
        live_comp = None
        started_ephemeral = False
        try:
            if args.gui or args.launch:
                sdir = os.path.expanduser(args.state_dir)
                was_running = session_is_healthy(read_session_metadata(sdir))
                desk = _ensure_ai_desktop(sdir, args.shim)
                started_ephemeral = not was_running
                desk.bind_current_process()
                if args.launch:
                    desk.launch(shlex.split(args.launch))
                    time.sleep(1.5)
                from .live import AtspiProvider, LiveCompositor
                live_comp = LiveCompositor(AtspiProvider(), allow_destructive=False)
                live_comp.refresh()

            out = router.run(
                sanitize_text(args.prompt),
                force_mode=args.mode,
                repo_path=args.repo or None,
                compositor=live_comp,
            )
            if args.json:
                print(json.dumps(out.to_dict(), indent=2, ensure_ascii=False))
            else:
                _print_outcome(out, show_pending_details=True)
            return 0 if out.ok else 1
        finally:
            if desk is not None:
                desk.close()
            if started_ephemeral:
                stop_background_daemon(state_dir=os.path.expanduser(args.state_dir))


if __name__ == "__main__":
    raise SystemExit(main())
