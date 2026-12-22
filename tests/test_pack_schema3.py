"""Schema=3 contract spike: validator, converter, mutations, size."""
import copy, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from aios.model import Node, Snapshot
from aios.pack_schema3 import (Pack3Error, convert_v2_to_v3,
    downgrade_v3_to_v2, execution_allowed, validate_target)
from aios.rules import match_rule
from aios.setup_pack import PackError, validate_pack
from test_nav_graph import _EDITOR, _RDP, _settings_snap
from test_cy_absence_negative import pack as cy_pack, snap as cy_snap

DC = {"pack": "dc", "schema": 2, "nav_graph": [_RDP, _EDITOR]}


class Converter(unittest.TestCase):
    def test_dc_roundtrip_decisions_identical(self):
        v3 = convert_v2_to_v3(copy.deepcopy(DC))
        self.assertEqual(v3["schema"], 3)
        validate_pack(v3)
        v2, loss = downgrade_v3_to_v2(v3)
        self.assertEqual(loss, [])
        orig, back = validate_pack(DC), validate_pack(v2)
        self.assertEqual(back.nav_graph, orig.nav_graph)
        row = Node("c1", "chk", "デスクトップ共有(D)", checked=False,
                   role="check box",
                   accessible_id="desktop_sharing_switch")
        snap = _settings_snap([row], title="リモートデスクトップ")
        task = "Turn on rdp enable in the Settings preferences."
        a, b = match_rule(task, snap, packs=[orig]), \
            match_rule(task, snap, packs=[back])
        self.assertEqual((a.rule, a.reason, a.actions),
                         (b.rule, b.reason, b.actions))

    def test_cy_roundtrip_decisions_identical(self):
        orig = cy_pack()[0]
        v3 = convert_v2_to_v3(orig.to_dict())
        validate_pack(v3)
        v2, loss = downgrade_v3_to_v2(v3)
        self.assertEqual(loss, [])
        back = validate_pack(v2)
        for task in ("Turn on vnc enable in the Settings preferences.",
                     "Turn off rdp negotiate port in the Settings "
                     "preferences."):
            a = match_rule(task, cy_snap(), packs=[orig])
            b = match_rule(task, cy_snap(), packs=[back])
            self.assertEqual((a.rule, a.actions), (b.rule, b.actions))

    def test_v3_pack_loads_with_v2_decisions(self):
        # Stage-5 wiring: validate_pack merges reconstructable
        # targets into runtime fields, so loading the v3 pack
        # directly (no manual downgrade) matches v2 decisions.
        orig = validate_pack(DC)
        loaded = validate_pack(convert_v2_to_v3(copy.deepcopy(DC)))
        self.assertEqual(loaded.schema, 3)
        self.assertTrue(loaded.targets)
        self.assertEqual(loaded.nav_graph, orig.nav_graph)
        row = Node("c1", "chk", "デスクトップ共有(D)", checked=False,
                   role="check box",
                   accessible_id="desktop_sharing_switch")
        snap = _settings_snap([row], title="リモートデスクトップ")
        task = "Turn on rdp enable in the Settings preferences."
        a = match_rule(task, snap, packs=[orig])
        b = match_rule(task, snap, packs=[loaded])
        self.assertEqual((a.rule, a.reason, a.actions),
                         (b.rule, b.reason, b.actions))

    def test_v3_absence_pack_loads_with_v2_decisions(self):
        orig = cy_pack()[0]
        loaded = validate_pack(convert_v2_to_v3(orig.to_dict()))
        self.assertEqual(loaded.dialog_pages, orig.dialog_pages)
        for task in ("Turn on vnc enable in the Settings preferences.",
                     "Turn off rdp negotiate port in the Settings "
                     "preferences."):
            a = match_rule(task, cy_snap(), packs=[orig])
            b = match_rule(task, cy_snap(), packs=[loaded])
            self.assertEqual((a.rule, a.actions), (b.rule, b.actions))

    def test_size_within_2x(self):
        for src in (DC, cy_pack()[0].to_dict()):
            v3 = convert_v2_to_v3(copy.deepcopy(src))
            ratio = len(json.dumps(v3)) / len(json.dumps(src))
            self.assertLess(ratio, 2.0, ratio)


def base_target():
    return convert_v2_to_v3(copy.deepcopy(DC))["targets"][0]


class Mutations(unittest.TestCase):
    def reject(self, mut):
        t = base_target(); mut(t)
        with self.assertRaises(Pack3Error):
            validate_target(t)

    def test_mutation_table(self):
        self.reject(lambda t: t.update(extra=1))
        self.reject(lambda t: t["row"].update(
            labels=[], aid="suffixes", aid_generic=True))
        self.reject(lambda t: t["identification"].update(
            key_words="enable", backend_qualifier=""))
        self.reject(lambda t: t["row"].update(
            observation="absent_confirmed", labels=[]))
        self.reject(lambda t: t.update(shape="numeric", domain={
            "type": "int", "values": ["99"], "min": 0, "max": 10}))
        self.reject(lambda t: t.update(
            identity={"schema": "org.example.evil", "key": "enable"},
            execution={"route_class": "native",
                       "verb_family": "native_set",
                       "verify": "backend_readback"}))
        self.reject(lambda t: t["row"].update(labels=["x; rm -rf"]))
        self.reject(lambda t: t.update(shape="bogus"))
        self.reject(lambda t: t["execution"].update(
            route_class="teleport"))

    def test_nonbool_absent_native_representable_not_executable(self):
        t = base_target()
        t.update(shape="enum",
                 domain={"type": "enum", "values": ["prefer-light"]},
                 row={"labels": [], "aid": "", "aid_generic": False,
                      "kind": "sel",
                      "observation": "absent_confirmed"},
                 execution={"route_class": "absent_native",
                            "verb_family": "native_set",
                            "verify": "backend_readback"})
        t.setdefault("provenance", {}).update(arrival_proof=True, full_scan=True,
                               incident_check=True)
        target = validate_target(t)  # representation OK
        self.assertFalse(execution_allowed(target))  # not permission
        v2, loss = downgrade_v3_to_v2(
            {"pack": "x", "schema": 3, "targets": [t]})
        self.assertTrue(loss and "non-bool" in loss[0])

    def test_targets_require_schema3(self):
        v3 = convert_v2_to_v3(copy.deepcopy(DC)); v3["schema"] = 2
        with self.assertRaises(PackError):
            validate_pack(v3)


if __name__ == "__main__":
    unittest.main()
