#!/usr/bin/env python3
"""Shell app-id feasibility probe (set BH, read-only).

Run inside the graphical session:
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus \
    python3 eval/probe_shell_appid.py
Prints JSON verdict; exit 0 either way (feasibility is
data, not failure).
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.shell_appid import probe_shell_appid  # noqa: E402


def main():
    print(json.dumps(probe_shell_appid(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
