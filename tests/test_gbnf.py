"""GBNF validity: llama-server HTTP 400 regression tests.

Root causes covered: empty ``barrier ::=`` / empty root when every
escape verb is gated at once, raw control chars in sel option
literals, duplicate/surrogate AT-SPI options, and the llama
callable swallowing the server error body.
"""
import io
import itertools
import os
import sys
import unittest
import urllib.error
from contextlib import redirect_stderr

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
import run_tier1 as R  # noqa: E402

from aios.gbnf import grammar_for, validate_grammar  # noqa: E402
from aios.model import Node, Snapshot  # noqa: E402


def snap_with_sel(options, value=None, extra=()):
    sel = Node(id="s1", kind="sel", label="画面が暗くなるまでの時間",
               value=options[0] if value is None else value,
               options=tuple(options))
    win = Node(id="w1", kind="win", label="設定", focused=True,
               children=(sel,) + tuple(extra))
    return Snapshot(rev=1, windows=(win,))


class SelGrammarTest(unittest.TestCase):
    def assertValid(self, grammar):
        self.assertEqual(validate_grammar(grammar), [], grammar)

    def test_japanese_options(self):
        g = grammar_for(snap_with_sel(
            ["しない", "1 分", "2 分", "5 分", "10 分", "15 分"]),
            batch=True, include_rev=False, enter_requires_state=True)
        self.assertValid(g)
        self.assertIn('"\\"10 分\\""', g)
        self.assertIn("enter-barrier", g)

    def test_symbol_and_space_options(self):
        opts = ["a/b", "a-b", "a_b", "a.b", "(x)", "[x]", "{x}",
                "a|b", "a\\b", 'a"b', "a'b", "100%", "＋", "÷",
                "−", "…", "→", "#tag", "", " ", " a", "a ",
                "a  b", "\t", "a\tb", "ctrl+s"]
        g = grammar_for(snap_with_sel(opts), batch=True,
                        include_rev=False)
        self.assertValid(g)

    def test_control_char_options_escaped(self):
        opts = ["a\nb", "a\rb", "a\bb", "a\fb", "a\x01b",
                "a\x7fb", "a\x85b"]
        g = grammar_for(snap_with_sel(opts), batch=True,
                        include_rev=False)
        self.assertValid(g)
        # No raw control byte inside the grammar text at all
        # (newlines only as rule separators).
        for line in g.splitlines():
            self.assertFalse(
                any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F
                    for c in line), repr(line))

    def test_duplicate_options_deduped(self):
        g = grammar_for(snap_with_sel(["x", "x", "y", "x"]),
                        batch=True, include_rev=False)
        self.assertValid(g)
        sel_rule = [ln for ln in g.splitlines()
                    if ln.startswith("sel-0")][0]
        self.assertEqual(sel_rule.count('"\\"x\\""'), 1)

    def test_surrogate_option_dropped(self):
        g = grammar_for(snap_with_sel(["ok", "bad\ud800x"]),
                        batch=True, include_rev=False)
        self.assertValid(g)
        self.assertNotIn("bad", g)
        g.encode("utf-8")  # request body must encode

    def test_affordance_excludes_current_but_stays_valid(self):
        g = grammar_for(snap_with_sel(["a", "b"], value="a"),
                        batch=True, include_rev=False,
                        affordance=True)
        self.assertValid(g)
        self.assertNotIn('"\\"a\\""', g)


class EmptyGrammarTest(unittest.TestCase):
    def assertValid(self, grammar):
        self.assertEqual(validate_grammar(grammar), [], grammar)

    def test_empty_barrier_omitted(self):
        # done+fail+wait+key all gated, sel is the only control:
        # previously emitted ``barrier ::=`` (empty) -> HTTP 400.
        g = grammar_for(
            snap_with_sel(["a", "b"]), batch=True, include_rev=False,
            exclude_done=True, exclude_fail=True, exclude_wait=True,
            exclude_key=True, close_window_ids=frozenset())
        self.assertValid(g)
        self.assertNotIn("barrier ::=", g)
        self.assertIn("state", g)

    def test_empty_root_falls_back_to_fail(self):
        g = grammar_for(
            Snapshot(rev=0, windows=()), batch=True,
            include_rev=False, exclude_done=True, exclude_fail=True,
            exclude_wait=True, exclude_key=True)
        self.assertValid(g)
        self.assertIn('root ::= "fail " string', g)

    def test_flag_matrix_always_valid(self):
        shapes = [
            snap_with_sel(["しない", "10 分", "a|b", ""]),
            snap_with_sel(["a", "b"], extra=(
                Node(id="b-save", kind="btn", label="保存"),)),
            Snapshot(rev=1, windows=(Node(
                id="w1", kind="win", focused=True, children=(
                    Node(id="t1", kind="txt", label="名前", value=""),
                    Node(id="c1", kind="chk", label="Wi-Fi",
                         checked=False),
                    Node(id="b1", kind="btn", label="OK"))),)),
            Snapshot(rev=1, windows=()),
        ]
        for snap in shapes:
            for batch, done, fail, wait, key, enter, afford in \
                    itertools.product([False, True], repeat=7):
                g = grammar_for(
                    snap, batch=batch, include_rev=False,
                    exclude_done=done, exclude_fail=fail,
                    exclude_wait=wait, exclude_key=key,
                    enter_requires_state=enter, affordance=afford,
                    close_window_ids=frozenset(),
                    allowed_keys=frozenset() if key else None,
                    commit_act_ids=frozenset({"b-save"}),
                    commit_requires_state=True)
                self.assertEqual(
                    validate_grammar(g), [],
                    f"batch={batch} done={done} fail={fail} "
                    f"wait={wait} key={key} enter={enter} "
                    f"afford={afford}\n{g}")


class ValidatorTest(unittest.TestCase):
    def test_catches_bad_grammars(self):
        self.assertTrue(validate_grammar("root ::= missing\n"))
        self.assertTrue(validate_grammar(
            'root ::= "a"\nroot ::= "b"\n'))
        self.assertTrue(validate_grammar('root ::= "a\\q"\n'))
        self.assertTrue(validate_grammar("barrier ::= \n"
                                         "root ::= barrier\n"))
        self.assertTrue(validate_grammar('root ::= "unterminated\n'))
        self.assertEqual(
            validate_grammar('root ::= "a" | "b"\n'), [])


class LlamaHttpErrorTest(unittest.TestCase):
    def test_error_body_logged_and_raised(self):
        def opener(req, timeout=None):
            raise urllib.error.HTTPError(
                req.full_url, 400, "Bad Request", {},
                io.BytesIO(b'{"error":{"message":'
                           b'"failed to parse grammar"}}'))
        model = R.make_llama_model("http://127.0.0.1:8080",
                                   opener=opener)
        err = io.StringIO()
        with redirect_stderr(err):
            with self.assertRaises(RuntimeError) as ctx:
                model("prompt", 'root ::= "x"\n')
        self.assertIn("400", str(ctx.exception))
        self.assertIn("failed to parse grammar", str(ctx.exception))
        self.assertIn("failed to parse grammar", err.getvalue())
        self.assertIn('root ::= "x"', err.getvalue())


if __name__ == "__main__":
    unittest.main()
