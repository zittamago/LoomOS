"""Set AS: seed exploration + gtk-actions runtime consumption."""
import unittest

from aios.actions import (ActionError, canonical_native_spec,
                          native_argv, parse_native_gtk_action_spec)
from aios.arrival_probe import (gtk_action_rules, parse_gtk_actions,
                                seed_steps)
from aios.explore import (ExploreNode, Route, RouteStep, explore,
                          replay_route)
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import (GtkActionRule, KnowledgePack,
                             PackError, validate_pack)

SPEC = ("gtk-action:app.preferences"
        "@org.gnome.Epiphany/org/gnome/Epiphany")


class GtkActionSpecTest(unittest.TestCase):
    def test_parse_argv_canonical(self):
        self.assertEqual(
            parse_native_gtk_action_spec(SPEC),
            ("app.preferences", "org.gnome.Epiphany",
             "/org/gnome/Epiphany"))
        self.assertEqual(canonical_native_spec(SPEC), SPEC)
        argv = native_argv(SPEC)
        self.assertEqual(argv[:2], ["gdbus", "call"])
        self.assertIn("org.gtk.Actions.Activate", argv)
        self.assertIn("preferences", argv)

    def test_rejects_non_preferences_and_shell(self):
        for bad in ("gtk-action:app.quit@org.gnome.Epiphany"
                    "/org/gnome/Epiphany",
                    "gtk-action:app.delete@org.gnome.X/org/gnome/X",
                    SPEC + ";rm", SPEC + " extra",
                    "gtk-action:app.preferences@evil/org/../etc"):
            with self.assertRaises(ActionError, msg=bad):
                canonical_native_spec(bad)


class PackGtkActionTest(unittest.TestCase):
    def test_roundtrip_and_reject(self):
        pack = KnowledgePack(
            pack="web", gtk_actions=(GtkActionRule(
                "app.preferences", "org.gnome.Epiphany",
                "/org/gnome/Epiphany", "preferences",
                ("プライバシー",), "Web"),))
        self.assertEqual(validate_pack(pack.to_dict()), pack)
        with self.assertRaises(PackError):
            validate_pack({"pack": "x", "gtk_actions": [{
                "action_id": "app.quit",
                "bus_name": "org.gnome.Epiphany",
                "object_path": "/org/gnome/Epiphany"}]})


class SeedDriver:
    """Main window has no pressable prefs entry; seed opens dialog."""

    def __init__(self):
        self.screen = "main"
        self.seeded = []

    def restart(self):
        self.screen = "main"

    def snapshot(self):
        if self.screen == "main":
            return (ExploreNode("メインメニュー", "btn",
                                pressable=False, window="Web"),
                    ExploreNode("同期", "chk", state="on",
                                window="Web"))
        return (ExploreNode("メインメニュー", "btn",
                            pressable=False, window="Web"),
                ExploreNode("プライバシー", "sidebar",
                            window="設定"),
                ExploreNode("履歴を保存", "chk", state="on",
                            window="設定"))

    def act(self, node):
        pass

    def seed_act(self, step):
        self.seeded.append(step.label)
        self.screen = "prefs"
        return True

    def back(self):
        return False


class SeedExploreTest(unittest.TestCase):
    def test_seed_reveals_dialog_as_separate_screen(self):
        cands = parse_gtk_actions(
            {"preferences": (True, "", []),
             "quit": (True, "", [])})
        seeds = seed_steps(cands)
        self.assertEqual(seeds,
                         (RouteStep("app.preferences",
                                    "gtk-action"),))
        result = explore(SeedDriver(), max_depth=3, seeds=seeds)
        self.assertIn("プライバシー", result.routes)
        self.assertEqual(result.routes["プライバシー"].steps,
                         seeds)
        # popover/dialog recorded as its own window screen
        self.assertIn(("設定", ("プライバシー", "履歴を保存")),
                      result.window_screens)
        rules = gtk_action_rules(cands, result,
                                 "org.gnome.Epiphany",
                                 "/org/gnome/Epiphany",
                                 window="Web")
        self.assertEqual(len(rules), 1)
        self.assertIn("プライバシー", rules[0].reveals)

    def test_replay_seed_route_and_unsafe_seed(self):
        route = Route("プライバシー",
                      (RouteStep("app.preferences", "gtk-action"),))
        self.assertTrue(replay_route(SeedDriver(), route).ok)
        bad = Route("x", (RouteStep("app.quit", "gtk-action"),))
        self.assertFalse(replay_route(SeedDriver(), bad).ok)


def _snap(title="Web"):
    win = Node("w1", "win", title, children=(
        Node("b1", "btn", "メインメニュー"),))
    return Snapshot(rev=1, windows=(win,))


class RuntimeConsumptionTest(unittest.TestCase):
    PACK = KnowledgePack(pack="web", gtk_actions=(GtkActionRule(
        "app.preferences", "org.gnome.Epiphany",
        "/org/gnome/Epiphany", "preferences", (), "Web"),))

    def test_fires_once_with_window_hint(self):
        hit = match_rule(
            "Turn off history in the Web preferences.",
            _snap(), packs=(self.PACK,))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "pack-gtk-action")
        self.assertEqual(hit.actions[0].to_line(),
                         f"native {SPEC} @1")
        again = match_rule(
            "Turn off history in the Web preferences.",
            _snap(), packs=(self.PACK,),
            history=(f"native {SPEC}",))
        self.assertTrue(again is None
                        or again.rule != "pack-gtk-action")

    def test_no_fire_wrong_window_or_no_pack(self):
        hit = match_rule(
            "Turn off history in the Calendar preferences.",
            _snap("Calendar"), packs=(self.PACK,))
        self.assertTrue(hit is None
                        or hit.rule != "pack-gtk-action")
        hit = match_rule(
            "Turn off history in the Web preferences.", _snap())
        self.assertTrue(hit is None
                        or hit.rule != "pack-gtk-action")


if __name__ == "__main__":
    unittest.main()
