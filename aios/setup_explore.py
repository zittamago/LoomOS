"""S10 setup orchestrator: material -> probe -> explore -> verify
replay -> merge -> gate, one path. Pure/state-machine skeleton;
real driver injected (S8 observe-based)."""
from __future__ import annotations
from .explore import guided_explore, replay_route, Route, RouteStep
from .setup_pack import validate_pack, check_overflow, stale_check

STATES = ("S0_MATERIAL","S1_PROBE","S2_SEED","S3_EXPLORE",
          "S4_VERIFY","S5_PROMOTE","S6_STALE")

def merge_exploration(pack_dict: dict, exploration: dict) -> dict:
    """Merge rule: exploration replaces prior exploration only;
    material fields untouched; schema raised to 2; validated."""
    out = dict(pack_dict)
    out["schema"] = 2
    out["exploration"] = exploration
    validate_pack(out)
    return out

def run_setup(pack_dict, driver=None, targets=(), score_fn=None,
              baseline=0, allow_overflow=False):
    log = []
    log.append("S0_MATERIAL"); log.append("S1_PROBE")
    exploration = {"screens":[],"routes":[],"row_presence":[],
        "incidents":[],"banned_triggers":[],"coverage":{},
        "provenance":{"source_kind":"exploration"},
        "overflow":[],"completeness":"full"}
    if driver is not None:
        log.append("S2_SEED"); log.append("S3_EXPLORE")
        res = guided_explore(driver, targets=targets)
        log.append("S4_VERIFY")
        routes=[]
        for label, route in sorted(res["found"].items()):
            steps=tuple(RouteStep(l,k) for l,k in route)
            r=Route(steps=steps, target_label=label)
            rep=replay_route(driver, r)
            if rep.ok:
                routes.append({"target":label,"verified":True,
                    "steps":[{"trigger_label":l,"trigger_kind":k}
                             for l,k in route]})
        exploration["routes"]=routes
        exploration["incidents"]=[{"trigger_label":i.trigger_label,
            "trigger_kind":i.trigger_kind} for i in res["incidents"]]
        if res["truncated"]:
            exploration["completeness"]="partial"
    check_overflow({"routes":len(exploration["routes"])},
                   {"routes":64}, allow=allow_overflow)
    merged = merge_exploration(pack_dict, exploration)
    log.append("S5_PROMOTE")
    gate_ok = True
    if score_fn is not None:
        gate_ok = int(score_fn(merged)) >= baseline - 1
    log.append("S6_STALE")
    return {"pack": merged if gate_ok else pack_dict,
            "promoted": gate_ok, "states": log,
            "exploration": exploration}
