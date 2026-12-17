import hashlib
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
from aios.model import Node, Snapshot  # noqa: E402
from aios.verifier import (Verdict, all_of, verify_cli, verify_file,  # noqa: E402
                           verify_gsettings, verify_gui, verify_predicate)
import tier1_tasks as T  # noqa: E402


def snap():
    return Snapshot(rev=0, windows=(Node("w1", "win", "Settings", focused=True,
        children=(Node("t-name", "txt", "Name", value="zitta"),
                  Node("c-wifi", "chk", "Wi-Fi", checked=True))),))


class VerifierTest(unittest.TestCase):
    def test_gui(self):
        self.assertTrue(verify_gui(snap(), "t-name", value="zitta"))
        v = verify_gui(snap(), "t-name", value="other")
        self.assertFalse(v.ok); self.assertIn("gui:t-name", v.artifact)
        self.assertTrue(verify_gui(snap(), "c-wifi", checked=True))
        self.assertFalse(verify_gui(snap(), "missing").ok)

    def test_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.txt")
            open(p, "w").write("hello aios\n")
            digest = hashlib.sha256(b"hello aios\n").hexdigest()
            self.assertTrue(verify_file(p, contains="aios", sha256=digest))
            self.assertFalse(verify_file(p, contains="nope").ok)
            self.assertFalse(verify_file(p + ".x").ok)
            self.assertTrue(verify_file(p + ".x", exists=False))
            self.assertFalse(verify_file(p, exists=False).ok)

    def test_gsettings_injectable(self):
        ok_runner = lambda argv: SimpleNamespace(
            returncode=0, stdout="'prefer-dark'\n", stderr="")
        self.assertTrue(verify_gsettings(T.IFACE, "color-scheme",
                                         "'prefer-dark'", ok_runner))
        v = verify_gsettings(T.IFACE, "color-scheme", "'prefer-light'",
                             ok_runner)
        self.assertFalse(v.ok); self.assertIn("prefer-dark", v.artifact)
        bad = lambda argv: SimpleNamespace(returncode=1, stdout="",
                                           stderr="no schema")
        self.assertFalse(verify_gsettings("x", "y", "z", bad).ok)
        boom = lambda argv: (_ for _ in ()).throw(OSError("nope"))
        self.assertFalse(verify_gsettings("x", "y", "z", boom).ok)

    def test_cli_and_predicate_and_all_of(self):
        runner = lambda argv: SimpleNamespace(returncode=0, stdout="42\n",
                                              stderr="")
        self.assertTrue(verify_cli(["calc"], stdout_contains="42",
                                   runner=runner))
        self.assertFalse(verify_cli(["calc"], want_exit=1,
                                    runner=runner).ok)
        self.assertFalse(verify_predicate(
            lambda: 1 / 0, "tier1:x").ok)
        v = all_of(Verdict(True, "a"), Verdict(False, "b", "why"))
        self.assertFalse(v.ok); self.assertEqual(v.reason, "why")
        self.assertIn("a; b", v.artifact)

    def test_tier1_checks_via_contract(self):
        empty = {"gsettings": {}, "files": {}, "display": ""}
        for t in T.TASKS:
            v = verify_predicate(lambda t=t: t.check(empty),
                                 f"tier1:{t.name}")
            self.assertIsInstance(v, Verdict)
            self.assertFalse(v.ok, t.name)
            self.assertTrue(v.reason)


if __name__ == "__main__":
    unittest.main()
