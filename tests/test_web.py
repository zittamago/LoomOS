"""Web backend tests (aios/web.py): HTML -> same Snapshot/gate/verbs."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import parse
from aios.commit import auto_gate_ids
from aios.serialize import to_lines
from aios.web import action_to_command, page_snapshot

PAGE = """
<html><head><title>Settings</title><script>evil()</script></head>
<body>
<h1>Account settings</h1>
<form aria-label="Profile">
  <label for="name">Display name</label>
  <input id="name" type="text" value="zitta">
  <label for="pw">Password</label>
  <input id="pw" type="password" value="hunter2">
  <label for="theme">Theme</label>
  <select id="theme"><option>light</option>
    <option selected>dark</option></select>
  <label for="wifi">Wi-Fi</label>
  <input id="wifi" type="checkbox" checked>
  <button id="save" type="submit">Save</button>
  <button type="button">Cancel</button>
  <button type="button">Delete account</button>
  <input type="hidden" name="csrf" value="x">
  <button style="display:none">Ghost</button>
</form>
<a href="/help">Help</a>
<canvas id="chart"></canvas>
<div><p>Long marketing prose that must not cost tokens.</p></div>
</body></html>
"""


class TestWebSnapshot(unittest.TestCase):
    def setUp(self):
        self.page = page_snapshot(PAGE, url="https://example.test/")
        self.snap = self.page.snapshot

    def test_form_becomes_semantic_tree(self):
        kinds = {n.id: n.kind for n in self.snap.walk()}
        self.assertEqual(kinds["name"], "txt")
        self.assertEqual(kinds["theme"], "sel")
        self.assertEqual(kinds["wifi"], "chk")
        self.assertEqual(kinds["save"], "btn")
        self.assertEqual(self.snap.find("theme").value, "dark")
        self.assertTrue(self.snap.find("wifi").checked)
        self.assertEqual(self.snap.find("name").label, "Display name")

    def test_password_masked_everywhere(self):
        lines = to_lines(self.snap)
        self.assertNotIn("hunter2", lines)
        self.assertIn('"***"', lines)

    def test_hidden_and_prose_pruned(self):
        labels = [n.label for n in self.snap.walk()]
        self.assertNotIn("Ghost", labels)
        self.assertFalse(any("marketing" in l for l in labels))

    def test_commit_gate_reused_unchanged(self):
        # Save gated, Cancel never, destructive Delete separate policy.
        self.assertEqual(auto_gate_ids(self.snap), frozenset({"save"}))
        delete = [n for n in self.snap.walk()
                  if n.label == "Delete account"][0]
        self.assertTrue(delete.destructive)

    def test_canvas_is_labelled_blind_spot(self):
        labels = [n.label for n in self.snap.walk()]
        self.assertIn("[canvas: no semantic tree]", labels)

    def test_action_becomes_backend_command(self):
        cmd = action_to_command(self.page, parse('set name "aoi" @1'))
        self.assertEqual(cmd["op"], "fill")
        self.assertEqual(cmd["html_id"], "name")
        self.assertEqual(cmd["value"], "aoi")
        cmd = action_to_command(self.page, parse("chk wifi off @1"))
        self.assertEqual((cmd["op"], cmd["checked"]),
                         ("set_checked", False))

    def test_duplicate_html_ids_deduped(self):
        page = page_snapshot(
            '<button id="x">One</button><button id="x">Two</button>')
        ids = [n.id for n in page.snapshot.walk() if n.kind == "btn"]
        self.assertEqual(len(ids), len(set(ids)))

    def test_truncation_reported_not_silent(self):
        html = "".join(f"<button>B{i}</button>" for i in range(50))
        page = page_snapshot(html, max_nodes=10)
        self.assertTrue(page.truncated)


if __name__ == "__main__":
    unittest.main()
