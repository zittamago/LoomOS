import json, glob
for f in sorted(glob.glob("/home/akua/aios-unknown-c[de]*results.jsonl")):
    rows = [json.loads(l) for l in open(f)]
    print(f, sum(r["ok"] for r in rows), "/", len(rows),
          "dec", sum(r.get("decodes", 0) for r in rows),
          "rule", sum(r.get("rule_steps", 0) for r in rows))
    for r in rows:
        cl = r.get("inter_task_cleanup", {})
        print(" ", r["task"], r["ok"], r.get("tag"),
              r.get("decodes"), r.get("rule_steps"),
              r.get("rule_names"),
              "funnel", (r.get("toggle_funnel") or {}).get("stage"),
              "clean_before",
              (cl.get("before_launch") or {}).get("verified_clean"),
              "clean_after",
              (cl.get("after_task") or {}).get("verified_clean"))
for f in sorted(glob.glob("/home/akua/aios-unknown-c[de]*stderr.log")):
    print(f)
    print(open(f).read()[:2000])
