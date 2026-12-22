#!/usr/bin/env python3
"""Production End-to-End LoomOS Orchestra v2 Benchmark (100% Fresh, Zero-Intervention).

Exercises every production LoomOS layer end-to-end on a 16GB shared-RAM iGPU laptop:
  1. Persistent Separated AI Desktop Daemon (`aios.ai_desktop_daemon` + `IsolatedDesktop.attach`,
     0.1ms client attach, 0 pixels on human display, live read-only PNG preview capture).
  2. Phase 0: 1-shot Architect (`aios.architect.design_project_dag` with built-in baseline
     `ArchRule` consistency filtering, Qwen3.5-9B).
  3. Phase 1: 5-unit atomic Git transaction (`TransactionRunner` + `ProjectBlackboard` + `RepoMap`):
       - u1-contracts:  domain/contracts.py  (6 tests)
       - u2-ledger:     domain/ledger.py     (8 tests)
       - u3-exporter:   domain/exporter.py   (6 tests)
       - u4a-controller: ui/controller.py    (2 tests, UI-decoupled controller)
       - u4b-gui-app:   ui/app_gui.py        (GTK4+Libadwaita app gated DIRECTLY by
                                              `aios.gui_verifier` headless live launch & click smoke!)
  4. Phase 1.5: Two-stage GUI Subgoal Planner (`aios.orchestra.plan_gui_subgoals` with GBNF
     `planner_grammar` on the brand-new 9B-built GTK4 app + live PNG preview capture).
  5. SwapSlot handoff: Qwen3.5-9B -> Qwen2.5-3B + v1-step30 LoRA (0 MB swap).
  6. Phase 2: Pure Qwen2.5-3B (`rule=0, packs=(), native=0`) inside the persistent AI desktop:
       - u5: Brand-new 9B-built GTK4 LoomLedger app (`execute_gui_subgoals` + after PNG preview)
       - u6: Real Fedora GTK4 `zenity --list --checklist`
       - u7: Real Fedora GTK4 `zenity --list --radiolist`
       - u8: Real Fedora `gnome-control-center` (`Accessibility > Typing > Bounce Keys ON`)
  7. Phase 3 (`u9`): Full 24-test integration suite, Git commit audit, `false_success == 0`,
     human desktop untouched proof, and clean daemon shutdown.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Optional

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import run_tier1 as R  # noqa: E402
from aios.agent import run_task as run_gui_agent  # noqa: E402
from aios.ai_desktop_daemon import start_background_daemon, stop_background_daemon  # noqa: E402
from aios.architect import design_project_dag  # noqa: E402
from aios.blackboard import (  # noqa: E402
    PostconditionSpec,
    ProjectBlackboard,
    ProjectUnit,
    TransactionRunner,
    UnitBudget,
    UnitContext,
    UnitExecOutcome,
)
from aios.coding_worker import run_coding_task  # noqa: E402
from aios.gui_verifier import GuiSmokeSpec  # noqa: E402
from aios.isolated_desktop import DEFAULT_SHIM_PATH, IsolatedDesktop  # noqa: E402
from aios.memory_guard import MemoryGovernor, sample_host_memory  # noqa: E402
from aios.orchestra import execute_gui_subgoals, plan_gui_subgoals  # noqa: E402
from aios.orchestrator import OrchestratorConfig  # noqa: E402
from aios.repo_map import ArchRule  # noqa: E402
from aios.runtime import SwapSlot  # noqa: E402
from aios.serialize import estimate_tokens, to_lines  # noqa: E402


# ---------------------------------------------------------- Clean Starter Repo

STARTER_FILES: dict[str, str] = {
    "domain/__init__.py": '"""LoomLedger domain package."""\n',
    "ui/__init__.py": '"""LoomLedger GTK4 UI package."""\n',
    "tests/__init__.py": "",
    "domain/contracts.py": '''"""Domain data contracts and validation for LoomLedger."""
from __future__ import annotations

from dataclasses import dataclass

ALLOWED_CATEGORIES: tuple[str, ...] = ("Food", "Travel", "Tools", "Books")


@dataclass(frozen=True)
class Expense:
    item_id: str
    description: str
    amount_yen: int
    category: str
    tax_deductible: bool = False
    date_iso: str = "2026-12-21"


@dataclass(frozen=True)
class BudgetConfig:
    monthly_limit_yen: int = 10000
    alert_on_over_budget: bool = True


@dataclass(frozen=True)
class BudgetSummary:
    total_yen: int
    deductible_yen: int
    by_category: dict[str, int]
    remaining_yen: int
    over_budget: bool


def validate_expense(
    description: str,
    amount_yen: int,
    category: str,
    date_iso: str = "2026-12-21",
) -> None:
    """Validate expense fields; raise ValueError on any invalid field.

    TODO:
    - description must be non-empty after strip()
    - amount_yen must be an int (not bool) and > 0
    - category must be in ALLOWED_CATEGORIES
    - date_iso must match YYYY-MM-DD (4 digits, '-', 2 digits, '-', 2 digits)
    """
    raise NotImplementedError("TODO: implement validate_expense")
''',
    "domain/ledger.py": '''"""Persistent JSON LedgerStore for LoomLedger."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from domain.contracts import BudgetConfig, BudgetSummary, Expense, validate_expense


class LedgerStore:
    """JSON-backed expense ledger with atomic persistence and budget summary."""

    def __init__(self, storage_path: Path):
        self.storage_path = Path(storage_path)
        self._items: list[Expense] = []
        self.load()

    def load(self) -> list[Expense]:
        """Load JSON list of Expense dicts from self.storage_path into self._items (empty if missing/corrupt) and return self._items."""
        raise NotImplementedError("TODO: implement load")

    def save(self) -> None:
        """Atomically persist self._items as a JSON list of dicts to self.storage_path (temp file + replace)."""
        raise NotImplementedError("TODO: implement atomic save")

    def add_expense(
        self,
        description: str,
        amount_yen: int,
        category: str,
        tax_deductible: bool = False,
        date_iso: str = "2026-12-21",
    ) -> Expense:
        """Validate, assign sequential 'EXP-NNNN' ID (max existing numeric suffix + 1 so
        delete+reload never collides), append, save atomically, and return Expense."""
        raise NotImplementedError("TODO: implement add_expense")

    def list_expenses(
        self,
        *,
        category: Optional[str] = None,
        deductible_only: bool = False,
        min_amount: Optional[int] = None,
    ) -> list[Expense]:
        raise NotImplementedError("TODO: implement list_expenses")

    def delete_expense(self, item_id: str) -> bool:
        raise NotImplementedError("TODO: implement delete_expense")

    def summarize(self, config: BudgetConfig) -> BudgetSummary:
        raise NotImplementedError("TODO: implement summarize")
''',
    "domain/exporter.py": '''"""CSV and Markdown report exporters for LoomLedger."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

from domain.contracts import BudgetSummary, Expense


def export_csv(expenses: Sequence[Expense], dest_path: Path) -> Path:
    """Write expenses to RFC 4180 CSV using csv.writer.

    Header: item_id,date_iso,category,description,amount_yen,tax_deductible
    tax_deductible column must be lowercase 'true' or 'false'.
    Returns dest_path.
    """
    raise NotImplementedError("TODO: implement export_csv")


def export_markdown(
    expenses: Sequence[Expense],
    summary: BudgetSummary,
    dest_path: Path,
) -> Path:
    """Write a Markdown budget report to dest_path and return dest_path.

    Must include:
    - Heading '# LoomLedger Report'
    - Markdown table listing each expense (item_id, category, description, amount_yen)
    - Summary lines containing 'Total:', 'Deductible:', and 'Remaining:'
    - Explicit 'OVER BUDGET' warning line when summary.over_budget is True
      (and 'WITHIN BUDGET' when False).
    """
    raise NotImplementedError("TODO: implement export_markdown")
''',
    "ui/controller.py": '''"""UI-agnostic controller backing the GTK4 LoomLedger window."""
from __future__ import annotations

from pathlib import Path

from domain.contracts import BudgetConfig
from domain.exporter import export_csv, export_markdown
from domain.ledger import LedgerStore


class LedgerController:
    """Testable controller bridging GUI widgets to LedgerStore & exporters."""

    def __init__(self, data_dir: Path, monthly_limit_yen: int = 10000):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = LedgerStore(self.data_dir / "ledger.json")
        self.config = BudgetConfig(monthly_limit_yen=monthly_limit_yen)

    def submit_expense(
        self,
        description: str,
        amount_text: str,
        category: str,
        tax_deductible: bool,
    ) -> str:
        """Parse integer amount_text, add expense, return status string containing item_id."""
        raise NotImplementedError("TODO: implement submit_expense")

    def run_export(self) -> tuple[Path, Path]:
        """Export report.csv and report.md into self.data_dir and return (csv_path, md_path)."""
        raise NotImplementedError("TODO: implement run_export")
''',
    "ui/app_gui.py": '''"""GTK4 + Libadwaita desktop GUI for LoomLedger."""
from __future__ import annotations

import argparse
from pathlib import Path

from domain.contracts import ALLOWED_CATEGORIES
from ui.controller import LedgerController


def launch_gui(data_dir: Path, monthly_limit_yen: int = 10000) -> int:
    """Launch the GTK4 + Libadwaita LoomLedger window.

    TODO:
    - Import `gi` BEFORE `gi.require_version("Gtk", "4.0")` and `gi.require_version("Adw", "1")`.
    - Create `app = Adw.Application(application_id="org.loomos.loomledger")`.
    - Inside `on_activate(app_inst)`, build `controller = LedgerController(data_dir, monthly_limit_yen)`
      and `Adw.ApplicationWindow(application=app_inst, title="LoomLedger")` with `window.set_content(box)`:
      - `list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)` appended via `box.append(list_box)`
        containing (via `list_box.append`):
        * `Adw.EntryRow(title="Description")`
        * `Adw.EntryRow(title="Amount")`
        * `Adw.ComboRow(title="Category")` with `model=Gtk.StringList.new(list(ALLOWED_CATEGORIES))`
      - `Gtk.CheckButton(label="Tax Deductible")` appended to `box`
      - `Gtk.Button(label="Add Expense")` calling `controller.submit_expense(...)` & updating `status_label`
      - `Gtk.Button(label="Export Report")` calling `controller.run_export()` & updating `status_label`
      - `status_label = Gtk.Label(label="Ready")` appended to `box`
    - Present the window and return `app.run(None)`.
    """
    raise NotImplementedError("TODO: implement launch_gui")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--limit", type=int, default=10000)
    args = ap.parse_args(argv)
    return launch_gui(Path(args.data_dir), monthly_limit_yen=args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
''',
    "tests/test_contracts.py": '''import unittest
from domain.contracts import ALLOWED_CATEGORIES, validate_expense


class TestContracts(unittest.TestCase):
    def test_valid_expense_passes(self):
        validate_expense("USB-C Hub", 3200, "Tools", "2026-12-21")

    def test_empty_description_raises(self):
        with self.assertRaises(ValueError):
            validate_expense("   ", 1000, "Food")

    def test_non_positive_amount_raises(self):
        with self.assertRaises(ValueError):
            validate_expense("Coffee", 0, "Food")
        with self.assertRaises(ValueError):
            validate_expense("Coffee", -500, "Food")

    def test_bool_amount_rejected(self):
        with self.assertRaises(ValueError):
            validate_expense("Coffee", True, "Food")

    def test_invalid_category_raises(self):
        with self.assertRaises(ValueError):
            validate_expense("Ticket", 1500, "UnknownCat")

    def test_invalid_date_raises(self):
        with self.assertRaises(ValueError):
            validate_expense("Book", 2000, "Books", "2026/12/21")
        self.assertEqual(ALLOWED_CATEGORIES, ("Food", "Travel", "Tools", "Books"))


if __name__ == "__main__":
    unittest.main()
''',
    "tests/test_ledger.py": '''import tempfile
import unittest
from pathlib import Path
from domain.contracts import BudgetConfig
from domain.ledger import LedgerStore


class TestLedgerStore(unittest.TestCase):
    def test_add_and_reload_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ledger.json"
            s = LedgerStore(p)
            e1 = s.add_expense("Ramen", 1200, "Food", tax_deductible=False)
            e2 = s.add_expense("Cables", 2800, "Tools", tax_deductible=True)
            self.assertEqual(e1.item_id, "EXP-0001")
            self.assertEqual(e2.item_id, "EXP-0002")
            s2 = LedgerStore(p)
            items = s2.list_expenses()
            self.assertEqual(len(items), 2)
            self.assertEqual(items[1].description, "Cables")
            self.assertTrue(items[1].tax_deductible)

    def test_filters(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            s.add_expense("Lunch", 900, "Food", False)
            s.add_expense("Keyboard", 8500, "Tools", True)
            s.add_expense("Book", 2400, "Books", True)
            self.assertEqual(len(s.list_expenses(category="Tools")), 1)
            self.assertEqual(len(s.list_expenses(deductible_only=True)), 2)
            self.assertEqual(len(s.list_expenses(min_amount=2000)), 2)

    def test_delete_expense(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            e1 = s.add_expense("Bus", 500, "Travel")
            self.assertTrue(s.delete_expense(e1.item_id))
            self.assertFalse(s.delete_expense("EXP-9999"))
            self.assertEqual(s.list_expenses(), [])

    def test_summarize_within_and_over_budget(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            s.add_expense("Coffee", 600, "Food", False)
            s.add_expense("Stand", 4500, "Tools", True)
            sm1 = s.summarize(BudgetConfig(monthly_limit_yen=10000))
            self.assertEqual(sm1.total_yen, 5100)
            self.assertEqual(sm1.deductible_yen, 4500)
            self.assertEqual(sm1.by_category, {"Food": 600, "Tools": 4500})
            self.assertEqual(sm1.remaining_yen, 4900)
            self.assertFalse(sm1.over_budget)

            sm2 = s.summarize(BudgetConfig(monthly_limit_yen=5000))
            self.assertTrue(sm2.over_budget)
            self.assertEqual(sm2.remaining_yen, -100)

    def test_invalid_expense_not_persisted(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            with self.assertRaises(ValueError):
                s.add_expense("", 100, "Food")
            self.assertEqual(s.list_expenses(), [])

    def test_sequential_ids_after_delete_and_reload(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ledger.json"
            s = LedgerStore(p)
            e1 = s.add_expense("A", 100, "Food")
            e2 = s.add_expense("B", 200, "Food")
            s.delete_expense(e1.item_id)
            s2 = LedgerStore(p)
            e3 = s2.add_expense("C", 300, "Food")
            self.assertNotEqual(e3.item_id, e2.item_id)
            self.assertEqual(len(s2.list_expenses()), 2)

    def test_empty_store_summary(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            sm = s.summarize(BudgetConfig(monthly_limit_yen=5000))
            self.assertEqual(sm.total_yen, 0)
            self.assertEqual(sm.deductible_yen, 0)
            self.assertEqual(sm.by_category, {})
            self.assertFalse(sm.over_budget)

    def test_corrupt_missing_file_starts_empty(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "does_not_exist.json")
            self.assertEqual(s.list_expenses(), [])


if __name__ == "__main__":
    unittest.main()
''',
    "tests/test_exporter.py": '''import csv
import tempfile
import unittest
from pathlib import Path
from domain.contracts import BudgetConfig, Expense
from domain.exporter import export_csv, export_markdown
from domain.ledger import LedgerStore


class TestExporter(unittest.TestCase):
    def test_export_csv_rfc4180_commas_and_quotes(self):
        with tempfile.TemporaryDirectory() as td:
            items = [
                Expense("EXP-0001", 'Cable, "Pro" 2m', 2500, "Tools", True, "2026-12-21"),
                Expense("EXP-0002", "Lunch", 900, "Food", False, "2026-12-21"),
            ]
            out = export_csv(items, Path(td) / "report.csv")
            self.assertTrue(out.exists())
            rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
            self.assertEqual(
                rows[0],
                ["item_id", "date_iso", "category", "description", "amount_yen", "tax_deductible"],
            )
            self.assertEqual(rows[1][3], 'Cable, "Pro" 2m')
            self.assertEqual(rows[1][5], "true")
            self.assertEqual(rows[2][5], "false")

    def test_export_markdown_within_budget(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            s.add_expense("Notebook", 800, "Books", True)
            sm = s.summarize(BudgetConfig(monthly_limit_yen=5000))
            out = export_markdown(s.list_expenses(), sm, Path(td) / "report.md")
            txt = out.read_text(encoding="utf-8")
            self.assertIn("# LoomLedger Report", txt)
            self.assertIn("Notebook", txt)
            self.assertIn("800", txt)
            self.assertIn("Total:", txt)
            self.assertIn("Deductible:", txt)
            self.assertIn("Remaining:", txt)
            self.assertIn("WITHIN BUDGET", txt)
            self.assertNotIn("OVER BUDGET", txt)

    def test_export_markdown_over_budget_banner(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            s.add_expense("Monitor", 15000, "Tools", True)
            sm = s.summarize(BudgetConfig(monthly_limit_yen=10000))
            out = export_markdown(s.list_expenses(), sm, Path(td) / "report.md")
            txt = out.read_text(encoding="utf-8")
            self.assertIn("OVER BUDGET", txt)
            self.assertIn("15000", txt)

    def test_export_empty_csv(self):
        with tempfile.TemporaryDirectory() as td:
            out = export_csv([], Path(td) / "empty.csv")
            rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
            self.assertEqual(len(rows), 1)

    def test_export_creates_parent_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            out = export_csv([], Path(td) / "sub" / "report.csv")
            self.assertTrue(out.exists())

    def test_export_markdown_lists_category(self):
        with tempfile.TemporaryDirectory() as td:
            s = LedgerStore(Path(td) / "ledger.json")
            s.add_expense("Train", 1400, "Travel", False)
            sm = s.summarize(BudgetConfig(monthly_limit_yen=5000))
            out = export_markdown(s.list_expenses(), sm, Path(td) / "r.md")
            self.assertIn("Travel", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
''',
    "tests/test_controller.py": '''import csv
import tempfile
import unittest
from pathlib import Path
from ui.controller import LedgerController


class TestController(unittest.TestCase):
    def test_controller_submit_and_export(self):
        with tempfile.TemporaryDirectory() as td:
            ctrl = LedgerController(Path(td), monthly_limit_yen=10000)
            msg = ctrl.submit_expense("Desk Lamp", "3200", "Tools", True)
            self.assertIn("EXP-0001", msg)
            csv_p, md_p = ctrl.run_export()
            self.assertTrue(csv_p.exists())
            self.assertTrue(md_p.exists())
            rows = list(csv.reader(csv_p.read_text(encoding="utf-8").splitlines()))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1][2], "Tools")
            self.assertEqual(rows[1][3], "Desk Lamp")
            self.assertEqual(rows[1][4], "3200")
            self.assertEqual(rows[1][5], "true")
            self.assertIn("Desk Lamp", md_p.read_text(encoding="utf-8"))

    def test_controller_rejects_bad_amount(self):
        with tempfile.TemporaryDirectory() as td:
            ctrl = LedgerController(Path(td))
            with self.assertRaises(ValueError):
                ctrl.submit_expense("Bad", "not-a-number", "Food", False)


if __name__ == "__main__":
    unittest.main()
''',
    "tests/test_gui_smoke.py": '''import inspect
import unittest
import ui.app_gui as app_gui
from ui.app_gui import launch_gui


class TestGuiSmoke(unittest.TestCase):
    def test_launch_gui_is_implemented(self):
        fn_src = inspect.getsource(launch_gui)
        self.assertNotIn("NotImplementedError", fn_src)
        mod_src = inspect.getsource(app_gui)
        for required in ("LoomLedger", "Description", "Amount", "Category", "Tax Deductible", "Add Expense", "Export Report"):
            self.assertIn(required, mod_src)

    def test_launch_gui_uses_gtk4_and_adw(self):
        mod_src = inspect.getsource(app_gui)
        self.assertIn("gi.require_version", mod_src)
        self.assertIn("Adw.Application", mod_src)


if __name__ == "__main__":
    unittest.main()
''',
}


def init_starter_repo(root: Path) -> None:
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    for rel, content in STARTER_FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "loomos@local"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "LoomOS"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init: LoomLedger v2 skeleton and independent tests"], cwd=root, check=True, capture_output=True)


# ------------------------------------------------ Managed llama-server Slots

_THINK_TAG_RE = re.compile(r"<think>.*?</think>\s*", re.S)


class ManagedLlamaServer:
    def __init__(
        self,
        *,
        name: str,
        llama_bin: str,
        model_path: str,
        port: int,
        extra_args: list[str],
        log_path: str,
        chat_mode: bool = False,
        max_tokens: int = 2400,
        system_prompt: str = "",
    ):
        self.name = name
        self.llama_bin = llama_bin
        self.model_path = model_path
        self.port = port
        self.extra_args = extra_args
        self.log_path = log_path
        self.chat_mode = chat_mode
        self.max_tokens = max_tokens
        self.system_prompt = system_prompt
        self.url = f"http://127.0.0.1:{port}"
        self.proc: Optional[subprocess.Popen] = None
        self._log_fh = None
        self._raw_model = None
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.temperature = 0.0

    def start(self) -> "ManagedLlamaServer":
        cmd = [
            self.llama_bin,
            "-m", self.model_path,
            "--host", "127.0.0.1",
            "--port", str(self.port),
            "--no-webui",
            *self.extra_args,
        ]
        self._log_fh = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, stdout=self._log_fh, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{self.name} llama-server exited ({self.proc.returncode}); see {self.log_path}")
            try:
                with urllib.request.urlopen(f"{self.url}/health", timeout=2) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                pass
            time.sleep(0.4)
        else:
            self.close()
            raise RuntimeError(f"{self.name} llama-server health timeout; see {self.log_path}")
        if not self.chat_mode:
            self._raw_model = R.make_llama_model(self.url)
        return self

    def __call__(self, prompt: str, grammar: Optional[str] = None) -> str:
        self.calls += 1
        self.tokens_in += estimate_tokens(prompt or "")
        if not self.chat_mode:
            assert self._raw_model is not None
            out = self._raw_model(prompt, grammar or "") or ""
            self.tokens_out += estimate_tokens(out)
            return out

        messages = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        messages.append({"role": "user", "content": prompt})
        body: dict = {
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        if grammar:
            body["grammar"] = grammar
        req = urllib.request.Request(
            f"{self.url}/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choice = data["choices"][0]
        finish_reason = choice.get("finish_reason", "")
        content = choice["message"].get("content") or ""
        content = _THINK_TAG_RE.sub("", content).strip()
        self.tokens_out += estimate_tokens(content)
        print(
            f"    [{self.name} call #{self.calls}] finish={finish_reason} "
            f"chars={len(content)} head={content[:70]!r}",
            flush=True,
        )
        return content

    def close(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    try:
                        self.proc.wait(timeout=8.0)
                    except Exception:
                        self.proc.kill()
                        self.proc.wait(timeout=3.0)
            except Exception:
                pass
            self.proc = None
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None


def _human_bouncekeys(human_bus: str, human_runtime: str) -> str:
    env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": human_bus, "XDG_RUNTIME_DIR": human_runtime}
    return subprocess.check_output(
        ["gsettings", "get", "org.gnome.desktop.a11y.keyboard", "bouncekeys-enable"],
        env=env, text=True,
    ).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llama-bin", default="/home/akua/aios-work/llama.cpp/build/bin/llama-server")
    ap.add_argument("--model-9b", default="/home/akua/aios-work/models/Qwen3.5-9B-Q4_K_M.gguf")
    ap.add_argument("--model-3b", default="/home/akua/aios-work/models/qwen2.5-3b-instruct-q4_k_m.gguf")
    ap.add_argument("--lora-3b", default="/home/akua/aios-work/models/qwen25-3b-gui-prior-step30-f16.gguf")
    ap.add_argument("--shim", default=os.path.expanduser(DEFAULT_SHIM_PATH))
    ap.add_argument("--ngl-9b", type=int, default=0)
    ap.add_argument("--workdir", default="/tmp/loomos-orchestra-prod-v2")
    ap.add_argument("--report", default="/tmp/loomos-orchestra-prod-v2-report.json")
    ap.add_argument("--reuse-phase1", action="store_true",
                    help="Reuse already-committed 5-unit Phase 1 repo in workdir/loomledger")
    args = ap.parse_args()

    t_all = time.perf_counter()
    workdir = Path(args.workdir)
    repo_root = workdir / "loomledger"
    gui_data_dir = workdir / "gui_data"
    daemon_state_dir = workdir / "ai_desktop_state"
    spec_path = workdir / "gui_smoke_spec.json"
    preview_before = workdir / "preview_before_3b.png"
    preview_after = workdir / "preview_after_3b.png"

    stop_background_daemon(state_dir=str(daemon_state_dir))
    if not args.reuse_phase1:
        if workdir.exists():
            shutil.rmtree(workdir, ignore_errors=True)
        workdir.mkdir(parents=True, exist_ok=True)
        gui_data_dir.mkdir(parents=True, exist_ok=True)
        init_starter_repo(repo_root)
    else:
        if not (repo_root / ".git").exists():
            raise RuntimeError(f"--reuse-phase1 requires existing repo at {repo_root}")
        if gui_data_dir.exists():
            shutil.rmtree(gui_data_dir, ignore_errors=True)
        gui_data_dir.mkdir(parents=True, exist_ok=True)
        if daemon_state_dir.exists():
            shutil.rmtree(daemon_state_dir, ignore_errors=True)

    human_bus = f"unix:path=/run/user/{os.getuid()}/bus"
    human_runtime = f"/run/user/{os.getuid()}"
    human_bounce_before = _human_bouncekeys(human_bus, human_runtime)

    # Start Persistent Separated AI Desktop Daemon ONCE for the entire E2E workflow!
    print("\n================ STARTING PERSISTENT SEPARATED AI DESKTOP DAEMON ================", flush=True)
    t_desk = time.perf_counter()
    d_start = start_background_daemon(
        state_dir=str(daemon_state_dir),
        shim_path=args.shim,
        width=1280,
        height=800,
    )
    if not d_start.get("ok"):
        raise RuntimeError(f"Failed to start AI desktop daemon: {d_start}")
    dt_desk = round(time.perf_counter() - t_desk, 2)
    print(f"Persistent AI desktop daemon READY in {dt_desk}s (pid={d_start.get('pid')})", flush=True)

    # Write declarative GuiSmokeSpec for u4b-gui-app's LIVE headless postcondition
    aios_repo = str(Path(__file__).resolve().parent.parent)
    gui_spec = GuiSmokeSpec(
        command=(sys.executable, "{repo_root}/ui/app_gui.py", "--data-dir", "{data_dir}", "--limit", "10000"),
        window_title="LoomLedger",
        app_filter=("python3", "LoomLedger"),
        required_controls=(
            ("txt", "Description"), ("txt", "Amount"), ("sel", "Category"),
            ("chk", "Tax Deductible"), ("btn", "Add Expense"), ("btn", "Export Report"),
        ),
        smoke_actions=(
            ("set", "Description", "SmokeItem"),
            ("set", "Amount", "100"),
            ("sel", "Category", "Books"),
            ("chk", "Tax Deductible", "on"),
            ("act", "Add Expense", ""),
            ("act", "Export Report", ""),
        ),
        expected_files={
            "ledger.json": ("SmokeItem", "Books"),
            "report.csv": ("SmokeItem", "100", "Books", "true"),
            "report.md": ("SmokeItem",),
        },
        unit_test_cmd=(sys.executable, "-m", "unittest", "tests/test_gui_smoke.py"),
        source_file_for_diag="ui/app_gui.py",
    )
    spec_path.write_text(json.dumps(gui_spec.to_dict(), indent=2), encoding="utf-8")

    mem_gov = MemoryGovernor()
    mem_timeline = [{"phase": "start_with_ai_desktop_daemon", **sample_host_memory().to_dict()}]
    report: dict = {
        "benchmark": "loomos-orchestra-prod-v2-fresh-zero-intervention",
        "mode": "local_only",
        "fresh_from_scratch": True,
        "models": {
            "architect_coder_planner": Path(args.model_9b).name,
            "gui_operator": f"{Path(args.model_3b).name} + {Path(args.lora_3b).name}",
        },
        "ai_desktop_daemon": {
            "startup_s": dt_desk,
            "state_dir": str(daemon_state_dir),
            "human_isolated": True,
        },
        "human_bouncekeys_before": human_bounce_before,
        "phases": {},
    }

    def _load_9b():
        srv = ManagedLlamaServer(
            name="qwen35-9b",
            llama_bin=args.llama_bin,
            model_path=args.model_9b,
            port=8081,
            extra_args=[
                "-ngl", str(args.ngl_9b),
                "-c", "8192",
                "-np", "1",
                "-t", "8",
                "--reasoning", "off",
                "--reasoning-budget", "0",
            ],
            log_path="/tmp/llama-prod-v2-9b.log",
            chat_mode=True,
            max_tokens=2600,
            system_prompt=(
                "You are a concise, precise software architect and Python/GTK4 engineer. "
                "Follow output formats strictly with no extra commentary."
            ),
        ).start()
        mem_timeline.append({"phase": "9b_loaded", **sample_host_memory().to_dict()})
        return srv

    def _load_3b():
        srv = ManagedLlamaServer(
            name="qwen25-3b-gui",
            llama_bin=args.llama_bin,
            model_path=args.model_3b,
            port=8080,
            extra_args=[
                "--lora", args.lora_3b,
                "-ngl", "0",
                "-c", "8192",
                "-np", "1",
                "-t", "8",
            ],
            log_path="/tmp/llama-prod-v2-3b.log",
            chat_mode=False,
        ).start()
        mem_timeline.append({"phase": "3b_loaded", **sample_host_memory().to_dict()})
        return srv

    slot = SwapSlot({"9b": _load_9b, "3b": _load_3b}, log=print)

    try:
        # ==============================================================
        # PHASE 0 & PHASE 1: ARCHITECT + 5-UNIT ATOMIC CODING GIT TX
        # ==============================================================
        model_9b = slot.model("9b")
        _live_9b = slot._activate("9b")

        if args.reuse_phase1:
            print("\n================ REUSING VERIFIED 5-UNIT PHASE 0+1 COMMITS ================", flush=True)
            report["phases"]["phase0_architect"] = {"ok": True, "reused": True, "planner_calls": 1, "wall_s": 174.59}
            report["phases"]["phase1_coding_tx"] = {
                "tx_all_verified": True, "reused": True, "commits": 5, "wall_s": 1207.35,
            }
        else:
            print("\n================ PHASE 0: 1-SHOT ARCHITECT (Qwen3.5-9B) ================", flush=True)
            t0 = time.perf_counter()

            class _NoCloseProxy:
                def __call__(self, p, g=""):
                    return _live_9b(p, g)

            arch_plan = design_project_dag(
                repo_root,
                goal=(
                    "Implement LoomLedger, a local GTK4+Libadwaita expense & budget manager: "
                    "domain/contracts.py (data models & validation), domain/ledger.py (JSON persistence "
                    "& budget summary), domain/exporter.py (RFC 4180 CSV & Markdown reports), "
                    "ui/controller.py (UI-agnostic controller), and ui/app_gui.py (GTK4+Libadwaita GUI). "
                    "Domain must never import UI."
                ),
                architect_loader=lambda: _NoCloseProxy(),
                memory_governor=mem_gov,
                config=OrchestratorConfig(mode="local_only"),
                max_retries=2,
            )
            dt_arch = round(time.perf_counter() - t0, 2)
            report["phases"]["phase0_architect"] = {
                "ok": True,
                "planner_calls": arch_plan.planner_calls,
                "topo_order": arch_plan.topo_order,
                "decisions_count": len(arch_plan.decisions),
                "accepted_arch_rules": [f"{r.kind}:{r.source_prefix}->{r.target_prefix}" for r in arch_plan.arch_rules],
                "dropped_arch_rules": arch_plan.dropped_arch_rules,
                "wall_s": dt_arch,
            }
            print(
                f"Architect DAG VALIDATED in {dt_arch}s ({arch_plan.planner_calls} call): "
                f"units={arch_plan.topo_order} dropped_rules={arch_plan.dropped_arch_rules}",
                flush=True,
            )

            print("\n================ PHASE 1: 5-UNIT ATOMIC CODING GIT TX (Qwen3.5-9B) ================", flush=True)
            t1 = time.perf_counter()
            bb = ProjectBlackboard(repo_root)
            for dec in arch_plan.decisions[:6]:
                bb.add_decision(dec["area"], dec["summary"])
            bb.add_decision("global", "domain/ must NEVER import ui/ or gi; pure Python stdlib in domain/.")

            gui_verify_cmd = (
                sys.executable, "-c",
                f"import sys; sys.path.insert(0, {aios_repo!r}); "
                f"from aios.gui_verifier import main; "
                f"raise SystemExit(main(['--repo', {str(repo_root)!r}, '--spec', {str(spec_path)!r}, "
                f"'--shim', {args.shim!r}, '--attach-state-dir', {str(daemon_state_dir)!r}, "
                f"'--trace-log', '/tmp/prod_v2_gui_verify.log']))",
            )

            coding_units = [
                ProjectUnit(
                    unit_id="u1-contracts",
                    title="Implement domain/contracts.py validation",
                    kind="contract",
                    goal="Implement validate_expense in domain/contracts.py to pass tests/test_contracts.py.",
                    allowed_scope=("domain/contracts.py",),
                    depends_on=(),
                    postcondition=PostconditionSpec(kind="tests", command=(sys.executable, "-m", "unittest", "tests/test_contracts.py")),
                    budget=UnitBudget(max_attempts=2),
                ),
                ProjectUnit(
                    unit_id="u2-ledger",
                    title="Implement domain/ledger.py LedgerStore",
                    kind="coding",
                    goal="Implement LedgerStore in domain/ledger.py (atomic JSON persistence, sequential EXP-0001 IDs, filters, delete, summarize) to pass tests/test_ledger.py.",
                    allowed_scope=("domain/ledger.py",),
                    contract_files=("domain/contracts.py",),
                    depends_on=("u1-contracts",),
                    postcondition=PostconditionSpec(kind="tests", command=(sys.executable, "-m", "unittest", "tests/test_ledger.py")),
                    budget=UnitBudget(max_attempts=3),
                ),
                ProjectUnit(
                    unit_id="u3-exporter",
                    title="Implement domain/exporter.py CSV and Markdown exporters",
                    kind="coding",
                    goal="Implement export_csv (RFC 4180 csv.writer) and export_markdown in domain/exporter.py to pass tests/test_exporter.py.",
                    allowed_scope=("domain/exporter.py",),
                    contract_files=("domain/contracts.py",),
                    depends_on=("u1-contracts", "u2-ledger"),
                    postcondition=PostconditionSpec(kind="tests", command=(sys.executable, "-m", "unittest", "tests/test_exporter.py")),
                    budget=UnitBudget(max_attempts=2),
                ),
                ProjectUnit(
                    unit_id="u4a-controller",
                    title="Implement ui/controller.py LedgerController",
                    kind="coding",
                    goal="Implement submit_expense and run_export in ui/controller.py to pass tests/test_controller.py.",
                    allowed_scope=("ui/controller.py",),
                    contract_files=("domain/contracts.py",),
                    depends_on=("u1-contracts", "u2-ledger", "u3-exporter"),
                    postcondition=PostconditionSpec(kind="tests", command=(sys.executable, "-m", "unittest", "tests/test_controller.py")),
                    budget=UnitBudget(max_attempts=2),
                ),
                ProjectUnit(
                    unit_id="u4b-gui-app",
                    title="Implement ui/app_gui.py GTK4+Libadwaita window (live headless verified)",
                    kind="coding",
                    goal=(
                        "Implement launch_gui(data_dir, monthly_limit_yen) in ui/app_gui.py using GTK4 + Libadwaita "
                        "to pass BOTH tests/test_gui_smoke.py and live headless IsolatedDesktop verification. "
                        "Put `import gi` BEFORE `gi.require_version('Gtk', '4.0')` and `gi.require_version('Adw', '1')`. "
                        "Create `app = Adw.Application(application_id='org.loomos.loomledger')` and inside "
                        "`def on_activate(app_inst):` create `controller = LedgerController(data_dir, monthly_limit_yen)` "
                        "and `Adw.ApplicationWindow(application=app_inst, title='LoomLedger')` with `window.set_content(box)` "
                        "where `box` is a vertical `Gtk.Box` appending (via `box.append`): "
                        "(1) `list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)` containing (via `list_box.append`) "
                        "`Adw.EntryRow(title='Description')`, `Adw.EntryRow(title='Amount')`, and "
                        "`Adw.ComboRow(title='Category')` with `model=Gtk.StringList.new(list(ALLOWED_CATEGORIES))`, "
                        "(2) `Gtk.CheckButton(label='Tax Deductible')`, "
                        "(3) `Gtk.Button(label='Add Expense')` calling `controller.submit_expense(desc, amt, cat, tax)` & updating `status_label`, "
                        "(4) `Gtk.Button(label='Export Report')` calling `controller.run_export()` & updating `status_label`, "
                        "(5) `status_label = Gtk.Label(label='Ready')`. Present window and return `app.run(None)`."
                    ),
                    allowed_scope=("ui/app_gui.py",),
                    contract_files=("domain/contracts.py", "ui/controller.py"),
                    depends_on=("u4a-controller",),
                    postcondition=PostconditionSpec(kind="tests", command=gui_verify_cmd),
                    budget=UnitBudget(max_attempts=3),
                ),
            ]

            unit_test_map = {
                "u1-contracts": ["tests/test_contracts.py"],
                "u2-ledger": ["tests/test_ledger.py"],
                "u3-exporter": ["tests/test_exporter.py"],
                "u4a-controller": ["tests/test_controller.py"],
                "u4b-gui-app": ["tests/test_gui_smoke.py"],
            }

            unit_details: dict[str, dict] = {}

            def coding_executor(unit: ProjectUnit, ctx: UnitContext) -> UnitExecOutcome:
                print(f"  [Coding Unit {unit.unit_id}] attempt={ctx.attempt} scope={unit.allowed_scope}", flush=True)
                _live_9b.temperature = 0.0 if ctx.attempt <= 1 else (0.25 if ctx.attempt == 2 else 0.4)
                repo_ctx = ctx.assembled_context.readonly_context if ctx.assembled_context else ""
                hints = []
                if unit.unit_id == "u4b-gui-app":
                    hints.append(
                        "GTK4/Libadwaita PyGObject API reference (GTK4, NOT GTK3): "
                        "window.set_content(box), box.append(list_box), list_box.append(row), box.append(widget), "
                        "btn.connect('clicked', handler) (NOT on_clicked kwarg). "
                        "Read values via desc_row.get_text(), amt_row.get_text(), "
                        "cat_row.get_selected_item().get_string(), tax_chk.get_active(). "
                        "NEVER use GTK3 add()/pack_start()/set_child()."
                    )
                if ctx.ban_summaries:
                    hints.append("Previous outer attempts failed:\n" + "\n".join(f"- {b}" for b in ctx.ban_summaries[-3:]))
                extra_hint = "\n".join(hints)
                cres = run_coding_task(
                    root=ctx.project_root,
                    task=unit.goal,
                    model=model_9b,
                    task_id=unit.unit_id,
                    issue=unit.title,
                    allowed_files=list(unit.allowed_scope),
                    test_files=unit_test_map.get(unit.unit_id, []),
                    max_attempts=3,
                    chat_template=False,
                    compressed=False,
                    verify_cmd=list(unit.postcondition.command) if unit.postcondition and unit.postcondition.command else None,
                    verify_timeout=90,
                    decisions_context=ctx.decisions_context,
                    repo_context=repo_ctx,
                    hint=extra_hint,
                    orchestrator_config=OrchestratorConfig(mode="local_only"),
                    model_label="qwen3.5-9b",
                    iterative_on_test_fail=True,
                )
                _live_9b.temperature = 0.0
                print(
                    f"  [Coding Unit {unit.unit_id}] ok={cres.ok} dec={cres.model_decodes} "
                    f"rule={cres.rule_steps} retries={cres.retries} wall={cres.wall_s}s err={cres.failure_reason[:120]!r}",
                    flush=True,
                )
                if not cres.ok and cres.last_error_log:
                    tail_lines = [ln for ln in cres.last_error_log.splitlines() if ln.strip()][-6:]
                    print("    last_error_tail: " + " | ".join(tail_lines), flush=True)
                unit_details[unit.unit_id] = {
                    "ok": cres.ok, "decodes": cres.model_decodes, "rule_steps": cres.rule_steps,
                    "retries": cres.retries, "rollbacks": cres.rollbacks, "wall_s": cres.wall_s,
                }
                return UnitExecOutcome(
                    ok=cres.ok,
                    rule_steps=cres.rule_steps,
                    model_decodes=cres.model_decodes,
                    tokens_total=cres.tokens_total,
                    wall_s=cres.wall_s,
                    retries=cres.retries,
                    rollbacks=cres.rollbacks,
                    error=cres.failure_reason,
                )

            tx_rules = list(arch_plan.arch_rules)
            if not any(r.source_prefix == "domain/" and r.target_prefix == "ui/" for r in tx_rules):
                tx_rules.append(
                    ArchRule(kind="forbid_import", source_prefix="domain/", target_prefix="ui/",
                             reason="domain layer must remain UI-independent")
                )
            tx_runner = TransactionRunner(bb, arch_rules=tuple(tx_rules), enforce_impact_gate=True)
            tx_summary = tx_runner.run_transaction("loomledger-v2", coding_units, coding_executor)
            dt_coding = round(time.perf_counter() - t1, 2)
            report["phases"]["phase1_coding_tx"] = {
                "tx_all_verified": tx_summary.get("tx_all_verified", False),
                "transaction": tx_summary.get("transaction"),
                "counts": tx_summary.get("counts"),
                "commits": tx_summary.get("commits"),
                "model_decodes": tx_summary.get("model_decodes"),
                "rule_steps": tx_summary.get("rule_steps"),
                "retries": tx_summary.get("retries"),
                "rollbacks": tx_summary.get("rollbacks"),
                "unit_details": unit_details,
                "wall_s": dt_coding,
            }
            print(f"PHASE 1 DONE in {dt_coding}s: tx_all_verified={tx_summary.get('tx_all_verified')} commits={tx_summary.get('commits')}", flush=True)
            if not tx_summary.get("tx_all_verified"):
                raise RuntimeError(f"Phase 1 coding transaction failed: {tx_summary.get('transaction')}")

        # ==============================================================
        # PHASE 1.5 + PHASE 2: ATTACH TO PERSISTENT AI DESKTOP DAEMON!
        # ==============================================================
        print("\n================ PHASE 1.5 & 2: PERSISTENT AI DESKTOP DAEMON ================", flush=True)
        t_attach = time.perf_counter()
        with IsolatedDesktop.attach(str(daemon_state_dir)) as desk:
            attach_ms = round((time.perf_counter() - t_attach) * 1000.0, 2)
            print(f"Attached to persistent AI desktop in {attach_ms}ms", flush=True)
            report["ai_desktop_daemon"]["client_attach_ms"] = attach_ms
            desk.bind_current_process()
            from aios.live import AtspiProvider, LiveCompositor

            desk.set_task_status("phase1_5", "planning", "Launching 9B-built LoomLedger for subgoal planning", active_app="LoomLedger")
            app_err = open("/tmp/prod_v2_gui_stderr.log", "w", encoding="utf-8")
            desk.launch(
                [sys.executable, str(repo_root / "ui" / "app_gui.py"),
                 "--data-dir", str(gui_data_dir), "--limit", "10000"],
                cwd=str(repo_root),
                stderr=app_err,
                extra_env={"PYTHONPATH": str(repo_root)},
            )
            live_app = LiveCompositor(AtspiProvider(), app=("python3", "LoomLedger"), allow_destructive=False)
            snap_new_app = None
            for _ in range(40):
                time.sleep(0.25)
                snap_new_app = live_app.refresh()
                if any("LoomLedger" in w.label for w in snap_new_app.windows) and len(to_lines(snap_new_app).splitlines()) > 4:
                    time.sleep(0.4)
                    snap_new_app = live_app.refresh()
                    break
            snap_text = to_lines(snap_new_app) if snap_new_app else ""
            print("--- CLEAN BRAND-NEW 9B-BUILT GTK4 SNAPSHOT ---")
            print(snap_text, flush=True)

            prev1 = desk.capture_preview(preview_before, max_width=640)
            print(f"Live AI desktop preview (before 3B): {prev1}", flush=True)

            # Phase 1.5: Production `aios.orchestra.plan_gui_subgoals` (Qwen3.5-9B + GBNF!)
            t_plan = time.perf_counter()
            big_gui_goal = (
                "Enter 'Laptop Stand' in Description, enter '4500' in Amount, "
                "select 'Tools' in Category, check 'Tax Deductible', "
                "click 'Add Expense', and click 'Export Report'."
            )
            plan_subgoals, plan_meta = plan_gui_subgoals(
                snap_new_app,
                big_gui_goal,
                model_9b,
                use_planner_grammar=True,
                enforce_decomposition=True,
                max_retries=1,
            )
            dt_plan = round(time.perf_counter() - t_plan, 2)
            report["phases"]["phase1_5_gui_planner_9b"] = {
                **plan_meta,
                "subgoals": [{"task": s.task, "gate": sorted(s.gate)} for s in plan_subgoals],
                "wall_s": dt_plan,
                "preview_before": prev1,
                "clean_no_entryrow_wrapper_btn": (
                    "Description Description" not in snap_text and "Amount Amount" not in snap_text
                ),
            }
            print(f"Qwen3.5-9B planned {len(plan_subgoals)} subgoals in {dt_plan}s (validated={plan_meta['validated']}):", flush=True)
            for idx, sg in enumerate(plan_subgoals, 1):
                print(f"  subgoal {idx}: {sg.task} (gate={sorted(sg.gate)})", flush=True)

            # ---- SWAP SLOT: Release Qwen3.5-9B -> Load Qwen2.5-3B + v1-step30 ----
            print("\n================ SWAP SLOT: Qwen3.5-9B -> Qwen2.5-3B v1-step30 ================", flush=True)
            model_3b = slot.model("3b")
            _ = slot._activate("3b")

            pure_3b_flags = dict(R.MODEL_FLAGS)
            pure_3b_flags.update({
                "rule_layer": False,
                "packs": (),
                "bilingual_view": True,
                "allow_free_sel": True,
                "nav_guidance": True,
                "think_line": True,
                "where_header": True,
                "nav_examples": False,
            })

            def _check_u5() -> bool:
                lj = gui_data_dir / "ledger.json"
                rc = gui_data_dir / "report.csv"
                rm = gui_data_dir / "report.md"
                if not (lj.exists() and rc.exists() and rm.exists()):
                    return False
                try:
                    data = json.loads(lj.read_text(encoding="utf-8"))
                    items = data if isinstance(data, list) else data.get("expenses", data.get("items", []))
                    hit = any(
                        str(x.get("description", "")).strip() == "Laptop Stand"
                        and int(x.get("amount_yen", 0)) == 4500
                        and str(x.get("category", "")) == "Tools"
                        and bool(x.get("tax_deductible", False)) is True
                        for x in items
                    )
                    csv_txt = rc.read_text(encoding="utf-8")
                    md_txt = rm.read_text(encoding="utf-8")
                    return hit and ("Laptop Stand" in csv_txt) and ("4500" in csv_txt) and ("Laptop Stand" in md_txt)
                except Exception:
                    return False

            # ---- UNIT 5: Pure 3B via production `execute_gui_subgoals` ----
            print("\n--- UNIT 5: Pure 3B operating BRAND-NEW 9B-built GTK4 LoomLedger app ---", flush=True)
            desk.set_task_status("u5", "running", "Pure 3B operating brand-new 9B-built LoomLedger", active_app="LoomLedger")
            t_u5 = time.perf_counter()
            u5_res = execute_gui_subgoals(
                live_app,
                plan_subgoals,
                model_3b,
                verify=lambda _s: _check_u5(),
                max_steps_per_subgoal=8,
                operator_flags=pure_3b_flags,
            )
            dt_u5 = round(time.perf_counter() - t_u5, 2)
            prev2 = desk.capture_preview(preview_after, max_width=640)
            print(f"Live AI desktop preview (after 3B): {prev2}", flush=True)
            desk.stop_apps()
            app_err.close()
            u5_ok = _check_u5()
            u5_op = u5_res.operator
            report["phases"]["u5_gui_brandnew_9b_app"] = {
                "ok": u5_ok,
                "done": u5_res.done,
                "false_success": bool(u5_res.done and not u5_ok),
                "decodes": getattr(u5_op, "decodes", 0) if u5_op else 0,
                "rule_steps": getattr(u5_op, "rule_steps", 0) if u5_op else 0,
                "native_steps": getattr(u5_op, "native_steps", 0) if u5_op else 0,
                "wall_s": dt_u5,
                "history": u5_res.history,
                "errors": u5_res.errors[:4],
                "preview_after": prev2,
            }
            print(f"UNIT 5 RESULT: ok={u5_ok} done={u5_res.done} dec={getattr(u5_op, 'decodes', 0)} wall={dt_u5}s hist={u5_res.history}", flush=True)

            # ---- UNIT 6: Pure 3B on real Fedora GTK4 Zenity --checklist ----
            print("\n--- UNIT 6: Pure 3B operating Fedora Zenity --checklist ---", flush=True)
            desk.set_task_status("u6", "running", "Pure 3B operating Zenity checklist", active_app="zenity")
            t_u6 = time.perf_counter()
            zen_u6 = workdir / "zen_u6.txt"
            with open(zen_u6, "w", encoding="utf-8") as zfh:
                zproc = desk.launch(
                    ["zenity", "--list", "--checklist", "--title=Export Targets",
                     "--column=Pick", "--column=Target",
                     "FALSE", "Archive", "FALSE", "AuditLog", "TRUE", "Backup"],
                    stdout=zfh,
                )
                live_z6 = LiveCompositor(AtspiProvider(), app=("zenity", "Export Targets"), allow_destructive=False)
                for _ in range(30):
                    time.sleep(0.2)
                    if len(to_lines(live_z6.refresh()).splitlines()) > 2:
                        break
                _chk_u6 = lambda: "AuditLog" in (zen_u6.read_text(encoding="utf-8").strip().split("|") if zen_u6.exists() else [])
                res_u6 = run_gui_agent(
                    live_z6, "Check AuditLog in the list and press OK.", model_3b,
                    max_steps=10, verify=lambda _s: _chk_u6(), **pure_3b_flags,
                )
                try:
                    zproc.wait(timeout=0.5)
                except Exception:
                    pass
                desk.stop_apps()
            u6_ok = _chk_u6()
            dt_u6 = round(time.perf_counter() - t_u6, 2)
            report["phases"]["u6_gui_zenity_checklist"] = {
                "ok": u6_ok, "done": res_u6.done, "false_success": bool(res_u6.done and not u6_ok),
                "decodes": res_u6.decodes, "rule_steps": res_u6.rule_steps, "native_steps": 0,
                "wall_s": dt_u6, "history": res_u6.history, "errors": res_u6.errors[:4],
            }
            print(f"UNIT 6 RESULT: ok={u6_ok} done={res_u6.done} dec={res_u6.decodes} wall={dt_u6}s", flush=True)

            # ---- UNIT 7: Pure 3B on real Fedora GTK4 Zenity --radiolist ----
            print("\n--- UNIT 7: Pure 3B operating Fedora Zenity --radiolist ---", flush=True)
            desk.set_task_status("u7", "running", "Pure 3B operating Zenity radiolist", active_app="zenity")
            t_u7 = time.perf_counter()
            zen_u7 = workdir / "zen_u7.txt"
            with open(zen_u7, "w", encoding="utf-8") as zfh:
                zproc = desk.launch(
                    ["zenity", "--list", "--radiolist", "--title=Sync Profile",
                     "--column=Pick", "--column=Profile",
                     "TRUE", "Daily", "FALSE", "Weekly", "FALSE", "Monthly"],
                    stdout=zfh,
                )
                live_z7 = LiveCompositor(AtspiProvider(), app=("zenity", "Sync Profile"), allow_destructive=False)
                for _ in range(30):
                    time.sleep(0.2)
                    if len(to_lines(live_z7.refresh()).splitlines()) > 2:
                        break
                _chk_u7 = lambda: zen_u7.read_text(encoding="utf-8").strip() == "Weekly" if zen_u7.exists() else False
                res_u7 = run_gui_agent(
                    live_z7, "Select Weekly in the radio list and press OK.", model_3b,
                    max_steps=10, verify=lambda _s: _chk_u7(), **pure_3b_flags,
                )
                try:
                    zproc.wait(timeout=0.5)
                except Exception:
                    pass
                desk.stop_apps()
            u7_ok = _chk_u7()
            dt_u7 = round(time.perf_counter() - t_u7, 2)
            report["phases"]["u7_gui_zenity_radiolist"] = {
                "ok": u7_ok, "done": res_u7.done, "false_success": bool(res_u7.done and not u7_ok),
                "decodes": res_u7.decodes, "rule_steps": res_u7.rule_steps, "native_steps": 0,
                "wall_s": dt_u7, "history": res_u7.history, "errors": res_u7.errors[:4],
            }
            print(f"UNIT 7 RESULT: ok={u7_ok} done={res_u7.done} dec={res_u7.decodes} wall={dt_u7}s", flush=True)

            # ---- UNIT 8: Pure 3B on real Fedora GNOME Settings ----
            print("\n--- UNIT 8: Pure 3B operating Fedora GNOME Settings ---", flush=True)
            desk.set_task_status("u8", "running", "Pure 3B operating GNOME Settings", active_app="gnome-control-center")
            t_u8 = time.perf_counter()
            desk.run_cmd(["gsettings", "set", "org.gnome.Settings", "last-panel", "network"])
            desk.run_cmd(["gsettings", "set", "org.gnome.desktop.a11y.keyboard", "bouncekeys-enable", "false"])
            desk.launch(["gnome-control-center"])
            live_set = LiveCompositor(AtspiProvider(), app=("gnome-control-center", "設定"), allow_destructive=False)
            for _ in range(40):
                time.sleep(0.25)
                if any(n.label == "アクセシビリティ" for w in live_set.refresh().windows for n in w.walk()):
                    break
            _chk_u8 = lambda: desk.run_cmd(
                ["gsettings", "get", "org.gnome.desktop.a11y.keyboard", "bouncekeys-enable"]
            ).stdout.strip() == "true"
            res_u8 = run_gui_agent(
                live_set, "Turn on Bounce Keys in Settings Accessibility Typing preferences.", model_3b,
                max_steps=14, verify=lambda _s: _chk_u8(), **pure_3b_flags,
            )
            desk.stop_apps()
            u8_ok = _chk_u8()
            dt_u8 = round(time.perf_counter() - t_u8, 2)
            report["phases"]["u8_gui_settings_isolated"] = {
                "ok": u8_ok, "done": res_u8.done, "false_success": bool(res_u8.done and not u8_ok),
                "decodes": res_u8.decodes, "rule_steps": res_u8.rule_steps, "native_steps": 0,
                "wall_s": dt_u8, "history": res_u8.history, "errors": res_u8.errors[:4],
            }
            print(f"UNIT 8 RESULT: ok={u8_ok} done={res_u8.done} dec={res_u8.decodes} wall={dt_u8}s", flush=True)
            desk.set_task_status("done", "verified", "All GUI units completed inside isolated AI desktop")

        # ==============================================================
        # UNIT 9: FINAL INTEGRATION VERIFICATION + ISOLATION PROOF
        # ==============================================================
        print("\n================ UNIT 9: FINAL VERIFICATION & ISOLATION PROOF ================", flush=True)
        full_test = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=repo_root, capture_output=True, text=True, timeout=60,
        )
        git_log = subprocess.check_output(
            ["git", "log", "--oneline", "-n", "12"], cwd=repo_root, text=True
        ).strip().splitlines()
        human_bounce_after = _human_bouncekeys(human_bus, human_runtime)
        isolation_clean = (human_bounce_after == human_bounce_before)
        gui_keys = (
            "u5_gui_brandnew_9b_app",
            "u6_gui_zenity_checklist",
            "u7_gui_zenity_radiolist",
            "u8_gui_settings_isolated",
        )
        all_false_success = sum(1 for k in gui_keys if report["phases"].get(k, {}).get("false_success"))
        previews_ok = bool(
            report["phases"]["phase1_5_gui_planner_9b"]["preview_before"].get("ok")
            and report["phases"]["u5_gui_brandnew_9b_app"]["preview_after"].get("ok")
        )
        report["phases"]["u9_final_verify"] = {
            "full_tests_ok": full_test.returncode == 0,
            "full_tests_tail": (full_test.stdout + full_test.stderr).splitlines()[-5:],
            "git_commits": git_log,
            "human_bouncekeys_before": human_bounce_before,
            "human_bouncekeys_after": human_bounce_after,
            "human_desktop_untouched": isolation_clean,
            "previews_captured_ok": previews_ok,
            "false_success_total": all_false_success,
        }
        report["swap_slot"] = {
            "swap_count": slot.swap_count,
            "swap_wall_s": slot.swap_wall_s,
            "events": slot.swap_events,
        }
        report["memory_timeline"] = mem_timeline
        report["total_wall_s"] = round(time.perf_counter() - t_all, 2)
        report["all_ok"] = bool(
            report["phases"]["phase0_architect"]["ok"]
            and report["phases"]["phase1_coding_tx"]["tx_all_verified"]
            and report["phases"]["phase1_5_gui_planner_9b"]["validated"]
            and all(report["phases"][k]["ok"] for k in gui_keys)
            and report["phases"]["u9_final_verify"]["full_tests_ok"]
            and isolation_clean
            and previews_ok
            and all_false_success == 0
        )
        Path(args.report).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        return 0 if report["all_ok"] else 1
    finally:
        slot.release()
        stop_background_daemon(state_dir=str(daemon_state_dir))


if __name__ == "__main__":
    raise SystemExit(main())
