"""GUI transition map in setup-pack (post-N, set O)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import (KnowledgePack, PackError,
                             TransitionRule, validate_pack)
from probe_transition import diff_reveals, transitions_from

def snap(*nodes):
    win = Node("w1", "win", "設定", children=tuple(nodes))
    return Snapshot(1, (win,))

class TransitionPackTest(unittest.TestCase):
    def test_validate_roundtrip(self):
        pack = KnowledgePack(
            pack="t", transitions=(TransitionRule(
                "プライバシー", "btn", ("位置情報", "画面ロック")),))
        got = validate_pack(pack.to_dict())
        assert got.transitions[0].trigger_label == "プライバシー"
        assert got.transitions[0].reveals == ("位置情報", "画面ロック")

    def test_validate_rejects_bad(self):
        for bad in ({"trigger_label": "", "reveals": ["x"]},
                    {"trigger_label": "x", "reveals": []},
                    {"trigger_label": "x", "trigger_kind": "txt",
                     "reveals": ["y"]},
                    {"trigger_label": "x", "reveals": ["y"],
                     "code": "evil"}):
            try:
                validate_pack({"pack": "t", "transitions": [bad]})
                raise AssertionError(bad)
            except PackError:
                pass

    def test_diff_and_build(self):
        assert diff_reveals(["a", "Menu"], ["a", "Menu", "位置情報"],
                            "Menu") == ("位置情報",)
        trs = transitions_from([("プライバシー", "btn",
                                 ["設定"], ["設定", "位置情報"])])
        assert trs[0].reveals == ("位置情報",)

    def test_rule_fires_when_target_absent(self):
        pack = KnowledgePack(pack="t", transitions=(
            TransitionRule("プライバシー", "btn", ("位置情報",)),))
        s = snap(Node("b1", "btn", "プライバシー"),
                 Node("b2", "btn", "ネットワーク"))
        # Panel-named Settings tasks now go through the
        # probe-verified search-entry route first (sidebar
        # press never switched panels, set O); pack-transition
        # still owns non-panel-named navigation.
        hit = match_rule(
            "Turn on location services in the privacy settings.",
            s, packs=(pack,))
        assert hit is not None \
            and hit.rule == "settings-target-search"
        hit = match_rule(
            "Turn on location services.", s, packs=(pack,))
        assert hit is not None and hit.rule == "pack-transition"
        assert hit.actions[0].target == "b1"

    def test_rule_declines_when_visible_or_pressed(self):
        pack = KnowledgePack(pack="t", transitions=(
            TransitionRule("プライバシー", "btn", ("位置情報",)),))
        s = snap(Node("b1", "btn", "プライバシー"),
                 Node("c1", "chk", "位置情報"))
        assert match_rule(
            "Turn on location services in the privacy settings.",
            s, packs=(pack,)) is None or \
            match_rule("Turn on location services in the privacy "
                       "settings.", s, packs=(pack,)).rule \
            != "pack-transition"
        s2 = snap(Node("b1", "btn", "プライバシー"))
        hit = match_rule(
            "Turn on location services in the privacy settings.",
            s2, packs=(pack,), history=("act b1",))
        assert hit is None or hit.rule != "pack-transition"

    def test_no_pack_no_transition(self):
        s = snap(Node("b1", "btn", "プライバシー"))
        hit = match_rule(
            "Turn on location services in the privacy settings.", s)
        assert hit is None or hit.rule != "pack-transition"

if __name__ == "__main__":
    unittest.main()
