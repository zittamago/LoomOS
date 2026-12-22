#!/usr/bin/env python3
"""OS-exposure cost probe: Settings full-panel materialization.

Launches gnome-control-center, walks AT-SPI tree, then deep-links
through every panel (single instance) recording RSS/PSS, node
counts (total/showing/labelled/actionable), scan time, and the
cumulative union of unique (role,name,aid) nodes across panels --
an empirical proxy for 'all panels materialized + full tree
exposed'.  Also estimates serialized size of union vs one panel.
Read-only: no row is pressed/flipped.
"""
import json, os, re, statistics, subprocess, sys, time

os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/1000")
os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
os.environ.setdefault("DISPLAY", ":0")
os.environ.setdefault("XDG_CURRENT_DESKTOP", "GNOME")

import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi

ACTIONABLE = {"push button","button","toggle button","check box","switch",
 "radio button","menu item","check menu item","list item","tree item",
 "page tab","combo box","entry","link","spin button","slider","scroll bar"}
TOKEN_RE = re.compile(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]")

def safe(fn, d=None):
    try: return fn()
    except Exception: return d

def mem_kb(pid):
    out = {}
    try:
        for line in open(f"/proc/{pid}/smaps_rollup"):
            k, _, v = line.partition(":")
            if k in ("Rss","Pss","Private_Clean","Private_Dirty","Shared_Clean"):
                out[k] = int(v.split()[0])
    except Exception as e:
        out["err"] = str(e)
    try:
        for line in open(f"/proc/{pid}/status"):
            if line.startswith(("VmRSS:","VmHWM:","Threads:")):
                k, _, v = line.partition(":"); out[k.strip()] = v.strip()
    except Exception: pass
    return out

def find_app():
    desktop = Atspi.get_desktop(0)
    for i in range(safe(desktop.get_child_count,0) or 0):
        app = safe(lambda i=i: desktop.get_child_at_index(i))
        if app is None: continue
        name = safe(app.get_name,"") or ""
        if "control" in name.casefold() or "設定" in name or name in ("gnome-control-center",):
            return app
    return None

def walk(obj, rows, depth=0):
    if depth > 40 or len(rows) > 30000: return
    role = safe(obj.get_role_name,"") or ""
    name = safe(obj.get_name,"") or ""
    aid = safe(obj.get_accessible_id,"") or "" if hasattr(obj,"get_accessible_id") else ""
    ss = safe(obj.get_state_set)
    showing = visible = False
    if ss is not None:
        showing = bool(safe(lambda: ss.contains(Atspi.StateType.SHOWING), False))
        visible = bool(safe(lambda: ss.contains(Atspi.StateType.VISIBLE), False))
    rows.append((role, name, aid, showing, visible,
                 safe(obj.get_n_actions,0) or 0))
    for i in range(safe(obj.get_child_count,0) or 0):
        c = safe(lambda i=i: obj.get_child_at_index(i))
        if c is not None: walk(c, rows, depth+1)

def scan(app, reps=5):
    times, rows = [], []
    for _ in range(reps):
        rows = []
        t0 = time.perf_counter(); walk(app, rows); times.append(time.perf_counter()-t0)
    return rows, round(statistics.median(times)*1000,1), round(max(times)*1000,1)

def summarize(rows):
    lab = [r for r in rows if r[1].strip()]
    act = [r for r in rows if r[0] in ACTIONABLE]
    act_lab_show = [r for r in act if r[1].strip() and r[3]]
    lines = "\n".join(f"{i} {r[0]} {r[1]}" for i,r in enumerate(act_lab_show))
    return {"nodes": len(rows),
            "showing": sum(r[3] for r in rows),
            "visible": sum(r[4] for r in rows),
            "labelled": len(lab),
            "actionable": len(act),
            "act_lab_showing": len(act_lab_show),
            "with_aid": sum(1 for r in rows if r[2]),
            "act_lines_bytes": len(lines.encode()),
            "act_lines_est_tokens": len(TOKEN_RE.findall(lines))}

def main():
    panels_out = subprocess.run(["gnome-control-center","--list"],
        capture_output=True, text=True, timeout=20)
    panels = [l.strip().split()[0] for l in panels_out.stdout.splitlines()
              if l.strip() and not l.startswith("Available")]
    print("panels:", panels, flush=True)
    # cold-ish launch (page cache warm; note in report)
    t0 = time.perf_counter()
    proc = subprocess.Popen(["gnome-control-center","wifi"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    app = None; t_app = None; t_window = None
    while time.perf_counter()-t0 < 30:
        app = find_app()
        if app is not None:
            if t_app is None: t_app = time.perf_counter()-t0
            rows,_ ,_ = scan(app, reps=1)
            if any(r[0] in ("frame","window") and r[3] for r in rows) and len(rows) > 50:
                t_window = time.perf_counter()-t0; break
        time.sleep(0.05)
    time.sleep(2.0)
    app = find_app()
    pid = safe(app.get_process_id) if app is not None else proc.pid
    print(f"launch pid={pid} proc={proc.pid} t_app={t_app} t_window={t_window}", flush=True)
    report = {"panels_list": panels, "pid": pid,
              "t_atspi_app_s": round(t_app,3) if t_app else None,
              "t_window_showing_s": round(t_window,3) if t_window else None,
              "per_panel": []}
    union = {}
    for panel in panels:
        tp = time.perf_counter()
        subprocess.run(["gnome-control-center", panel],
            capture_output=True, timeout=20)
        time.sleep(1.5)
        app = find_app()
        if app is None:
            report["per_panel"].append({"panel":panel,"error":"app gone"}); continue
        rows, med, mx = scan(app, reps=5)
        for r in rows:
            if r[1].strip() or r[2]:
                union[(r[0],r[1],r[2])] = r
        entry = {"panel": panel, "switch_s": round(time.perf_counter()-tp,2),
                 "mem": mem_kb(pid), "scan_ms_median": med, "scan_ms_max": mx,
                 "union_so_far": len(union), **summarize(rows)}
        report["per_panel"].append(entry)
        print(json.dumps(entry, ensure_ascii=False), flush=True)
    # final: back to first panel, idle CPU over 5s, scan 20x
    subprocess.run(["gnome-control-center", panels[0]], capture_output=True, timeout=20)
    time.sleep(1.5)
    app = find_app(); rows, med, mx = scan(app, reps=20)
    def cpu_ticks(p):
        f = open(f"/proc/{p}/stat").read().split()
        return int(f[13]) + int(f[14])
    c0 = cpu_ticks(pid); time.sleep(5.0); c1 = cpu_ticks(pid)
    hz = os.sysconf("SC_CLK_TCK")
    union_rows = list(union.values())
    union_act = [r for r in union_rows if r[0] in ACTIONABLE and r[1].strip()]
    ulines = "\n".join(f"{i} {r[0]} {r[1]}" for i,r in enumerate(union_act))
    report["final"] = {"mem": mem_kb(pid), "scan20_ms_median": med,
        "scan20_ms_max": mx, **summarize(rows),
        "idle_cpu_pct_5s": round((c1-c0)/hz/5.0*100,2)}
    report["union"] = {"unique_labelled_or_aid_nodes": len(union_rows),
        "unique_actionable_labelled": len(union_act),
        "union_act_lines_bytes": len(ulines.encode()),
        "union_act_est_tokens": len(TOKEN_RE.findall(ulines)),
        "union_with_aid": sum(1 for r in union_rows if r[2])}
    print("FINAL", json.dumps(report["final"], ensure_ascii=False))
    print("UNION", json.dumps(report["union"], ensure_ascii=False))
    with open(os.path.expanduser("~/aios-os-exposure-probe.json"),"w") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    # terminate settings only
    subprocess.run(["pkill","-TERM","-x","gnome-control-center"], timeout=10)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
