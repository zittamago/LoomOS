#!/usr/bin/env bash
# LoomOS v0.3 Plan B Launcher: DeepSeek Harness (`dsh`) + Rust OS-Root Daemon (`loomosd`)
set -euo pipefail
export PATH="$HOME/.local/node/bin:$HOME/.cargo/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
LOOMOSD_BIN="$REPO_DIR/loomosd/target/release/loomosd"

export DSH_HOME="${DSH_HOME:-$SCRIPT_DIR/.dsh-home}"
export LOOMOS_LOCAL_KEY="local-only"

# Auto-start loomosd on 127.0.0.1:8088 if not already running
STARTED_LOOMOSD=0
if ! curl -fsS http://127.0.0.1:8088/health >/dev/null 2>&1; then
  "$LOOMOSD_BIN" --repo-dir "$REPO_DIR" serve --port 8088 >/tmp/loomosd.log 2>&1 &
  LOOM_PID=$!
  STARTED_LOOMOSD=1
  trap 'if [ "$STARTED_LOOMOSD" -eq 1 ]; then kill "$LOOM_PID" 2>/dev/null || true; fi' EXIT
  for _ in $(seq 1 30); do
    if curl -fsS http://127.0.0.1:8088/health >/dev/null 2>&1; then break; fi
    sleep 0.2
  done
fi

cd "$SCRIPT_DIR"
exec ./node_modules/.bin/dsh headless --patch ./loomos-overlay.yml "$@"
