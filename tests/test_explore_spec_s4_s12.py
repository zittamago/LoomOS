import unittest
from aios.explore import (ExploreNode, gate_decision, guided_explore,
    MockExploreApp, snapshot_to_explore_nodes, row_inventory_diff)
from aios.setup_pack import (validate_pack, PackError,
    PackOverflowError, check_overflow, stale_check)
from aios.setup_explore import run_setup, merge_exploration
from eval.measure_harness import (freeze_hash, check_contamination,
    summarize)
from aios.model import Node, Snapshot

class Gate(unittest.TestCase):
    def test_stages(self):
        self.assertEqual(gate_decision(ExploreNode("削除","tab")).stage,1)
        self.assertEqual(gate_decision(ExploreNode("x","chk")).stage,1)
        self.assertEqual(gate_decision(ExploreNode("メニュー","menu"),phase=1).stage,2)
        self.assertTrue(gate_decision(ExploreNode("メニュー","menu"),phase=0).allowed)
        self.assertEqual(gate_decision(ExploreNode("謎","btn")).stage,3)
        self.assertTrue(gate_decision(ExploreNode("設定","btn")).allowed)
        # later stage cannot override: nav label but destructive
        self.assertFalse(gate_decision(ExploreNode("設定を削除","btn")).allowed)
class Guided(unittest.TestCase):
    def test_mock_reaches_and_no_state_change(self):
        app=MockExploreApp(); before=app.snapshot()
        res=guided_explore(app, targets=("深夜モード通知",), max_steps=60)
        self.assertIn("深夜モード通知", res["found"])
        self.assertEqual(len(res["incidents"]),1)  # trap branch pruned
        self.assertFalse(app.deleted)
class ObserveUnify(unittest.TestCase):
    def test_snapshot_nodes(self):
        snap=Snapshot(rev=0, windows=(Node("w1","win","設定",children=(
            Node("c1","chk","通知",checked=True),)),))
        nodes=snapshot_to_explore_nodes(snap)
        self.assertEqual([n.kind for n in nodes],["win","chk"])
        self.assertEqual(nodes[1].state,"on")
        self.assertEqual(row_inventory_diff(["通知","隠れた行"],snap),
                         ("隠れた行",))
class Schema2(unittest.TestCase):
    def test_v1_compat_and_v2(self):
        p=validate_pack({"pack":"x","schema":1}); self.assertEqual(p.schema,1)
        p=validate_pack({"pack":"x","schema":2,"exploration":{
            "routes":[],"coverage":{"target_total":1,
            "target_pressable":1,"target_present_not_pressable":0,
            "target_unknown":0,"dialog_arrival_proven":True},
            "row_presence":[{"key_class":"negative",
            "status":"absent_confirmed"}]}})
        self.assertEqual(p.schema,2)
    def test_target_absent_rejected(self):
        with self.assertRaises(PackError):
            validate_pack({"pack":"x","schema":2,"exploration":{
                "coverage":{"target_total":0,"target_pressable":0,
                "target_present_not_pressable":0,"target_unknown":0,
                "dialog_arrival_proven":True},
                "row_presence":[{"key_class":"target",
                "status":"absent_confirmed"}]}})
    def test_overflow_and_stale(self):
        with self.assertRaises(PackOverflowError):
            check_overflow({"routes":65},{"routes":64})
        self.assertEqual(check_overflow({"routes":65},{"routes":64},
            allow=True)["completeness"],"partial")
        p=validate_pack({"pack":"x","schema":1,"app_versions":"1.0"})
        self.assertTrue(stale_check(p,app_version="2.0")["stale"])
        self.assertFalse(stale_check(p,app_version="1.0")["stale"])
class Orchestrator(unittest.TestCase):
    def test_run_setup_mock(self):
        out=run_setup({"pack":"mock","schema":1},
                      driver=MockExploreApp(), targets=("深夜モード通知",))
        self.assertTrue(out["promoted"])
        self.assertEqual(out["pack"]["schema"],2)
        self.assertIn("S4_VERIFY", out["states"])
class Harness(unittest.TestCase):
    def test_freeze_contamination_summary(self):
        self.assertEqual(freeze_hash([{"a":1}]),freeze_hash([{"a":1}]))
        with self.assertRaises(ValueError):
            check_contamination(["web"],["web"])
        s=summarize([{"condition":"no-pack","ok":True,"decodes":0,
                      "route":"gui"}])
        self.assertEqual(s["no-pack"]["pass"],1)
if __name__=="__main__": unittest.main()
