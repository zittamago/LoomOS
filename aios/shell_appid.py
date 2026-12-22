"""GNOME Shell app-id feasibility (set BH).

BF/BE seam: an empty/not-ready snapshot carries no window
title and sometimes no AT-SPI application identity at all
(Epiphany registered none in the runner), so pack
gtk-action seed / dialog-negative proofs have nothing to
match.  GNOME Shell knows every window's app id, exposed
as org.gnome.Shell.Introspect.GetRunningApplications /
GetWindows -- but that interface is caller-whitelisted.

Dynabook probe 2026-12-18 (Fedora 45, GNOME session,
gdbus from SSH attached to the session bus): both methods
return org.freedesktop.DBus.Error.AccessDenied
("GetRunningApplications is not allowed").  So Shell
app-id is NOT available to an arbitrary local agent
process; using it would need a Shell extension (in-shell
code, the Selvage lane) or a whitelisted desktop file.
Until then, launch/process presence is the fallback
identity source.  This module is the repeatable probe:
injectable runner, no mutation, honest verdict.
"""
from __future__ import annotations

import subprocess

_METHODS = ("GetRunningApplications", "GetWindows")


def _gdbus_call(method):
    return subprocess.run(
        ["gdbus", "call", "--session",
         "--dest", "org.gnome.Shell",
         "--object-path", "/org/gnome/Shell/Introspect",
         "--method", f"org.gnome.Shell.Introspect.{method}"],
        capture_output=True, text=True, timeout=10)


def probe_shell_appid(runner=None):
    """-> {"feasible": bool, "methods": {name: verdict}}.

    Verdict per method: "ok" (call returned data),
    "access-denied" (whitelist), or "error: ..." .
    Feasible only if at least one method returns data.
    """
    run = runner or _gdbus_call
    methods = {}
    for method in _METHODS:
        try:
            proc = run(method)
            out = (getattr(proc, "stdout", "") or "")
            err = (getattr(proc, "stderr", "") or "")
        except Exception as exc:  # noqa: BLE001 - probe
            methods[method] = f"error: {exc}"
            continue
        if "AccessDenied" in err or "not allowed" in err:
            methods[method] = "access-denied"
        elif getattr(proc, "returncode", 1) == 0 and out.strip():
            methods[method] = "ok"
        else:
            methods[method] = (
                "error: " + (err.strip() or out.strip())[:200])
    return {"feasible": any(v == "ok" for v in methods.values()),
            "methods": methods,
            "fallback": "launch/process presence "
                        "(Shell extension required for app-id)"}
