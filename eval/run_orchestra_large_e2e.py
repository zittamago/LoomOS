#!/usr/bin/env python3
"""Large-scale End-to-End LoomOS Orchestra Benchmark (Qwen3.5-9B + Qwen2.5-3B + Isolated AI Desktop).

Proves all LoomOS layers working together locally (100% local_only, zero network at runtime,
false_success = 0, complete AI/Human desktop isolation):

  Phase 0 (Architect — Qwen3.5-9B):
    - 1-shot contract-first DAG planning via aios.architect.design_project_dag()
      validated deterministically by validate_contract_first_plan().

  Phase 1 (Multi-File Coding Transaction — Qwen3.5-9B + TransactionRunner + ProjectBlackboard):
    - u1-contracts:  domain/contracts.py  (6 unit tests + ArchRule domain/ !-> ui/)
    - u2-ledger:     domain/ledger.py     (8 unit tests, JSON persistence + over-budget logic)
    - u3-exporter:   domain/exporter.py   (6 unit tests, RFC 4180 CSV + Markdown report)
    - u4-gui-app:    ui/app_gui.py        (4 smoke/wiring tests, real GTK4 + Libadwaita app!)
    - Atomic Git branch transaction (aios/tx/loomledger-v1) + signature-impact gate + merge.

  Phase 1.5 (GUI Subgoal Planner — Qwen3.5-9B + aios.orchestra):
    - Launches the BRAND-NEW GTK4 app Qwen3.5-9B just wrote inside IsolatedDesktop
      (mutter --headless + private D-Bus + private AT-SPI + libloomos_gtk4_a11y.so).
    - Captures its real AT-SPI snapshot and asks Qwen3.5-9B to decompose the multi-step
      form+export goal into validated subgoals (aios.orchestra.parse_plan + validate_plan).

  SwapSlot Handoff (MemoryGovernor — 16GB shared-RAM safe):
    - Unloads Qwen3.5-9B cleanly and loads Qwen2.5-3B + v1-step30 LoRA.

  Phase 2 (Pure-3B Live GUI Execution inside Isolated Headless AI Desktop):
    - rule_layer=False, packs=(), native=0, Smart !where:, libloomos_gtk4_a11y.so.
    - u5-gui-new-app:           Operates the brand-new 9B-built GTK4 LoomLedger app
                                (form entry + AdwComboRow + GtkCheckButton + Add + Export)
                                -> verified against ledger.json, report.csv, report.md!
    - u6-gui-zenity-confirm:    Operates real Fedora GTK4 zenity --checklist -> stdout verified!
    - u7-gui-isolated-settings: Operates real Fedora gnome-control-center (Accessibility > Typing
                                > Bounce Keys) -> isolated dconf == true AND human dconf unchanged!
    - u8-final-verify:          Full 24-test suite + Git audit + Blackboard audit + isolation proof.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Callable, Optional

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import run_tier1 as R  # noqa: E402
from aios.agent import run_task as run_gui_agent  # noqa: E402
from aios.architect import design_project_dag  # noqa: E402
from aios.blackboard import (  # noqa: E402
    PostconditionSpec,
    ProjectBlackboard,
    ProjectRunner,
    ProjectUnit,
    TransactionRunner,
    UnitBudget,
    UnitContext,
    UnitExecOutcome,
)
from aios.coding_worker import run_coding_task  # noqa: E402
from aios.commit import gate_for_subgoal  # noqa: E402
from aios.isolated_desktop import DesktopConfig, IsolatedDesktop  # noqa: E402
from aios.memory_guard import MemoryGovernor, sample_host_memory  # noqa: E402
from aios.orchestra import PLANNER_PROMPT, Subgoal, parse_plan, planner_grammar, validate_plan  # noqa: E402
from aios.orchestrator import OrchestratorConfig  # noqa: E402
from aios.repo_map import ArchRule, assemble_unit_context, build_repo_map, verify_arch_rules  # noqa: E402
from aios.runtime import SwapSlot  # noqa: E402
from aios.serialize import estimate_tokens, to_lines  # noqa: E402


# ---------------------------------------------------------- Starter Repo Spec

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
    """JSON-backed expense ledger with atomic persistence and budget summary.

    TODO: implement load(), save(), add_expense(), list_expenses(),
    delete_expense(), and summarize() according to tests/test_ledger.py.
    """

    def __init__(self, storage_path: Path):
        self.storage_path = Path(storage_path)
        self._items: list[Expense] = []
        self.load()

    def load(self) -> list[Expense]:
        raise NotImplementedError("TODO: implement load")

    def save(self) -> None:
        raise NotImplementedError("TODO: implement atomic save")

    def add_expense(
        self,
        description: str,
        amount_yen: int,
        category: str,
        tax_deductible: bool = False,
        date_iso: str = "2026-12-21",
    ) -> Expense:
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
    "ui/app_gui.py": '''"""GTK4 + Libadwaita desktop GUI for LoomLedger."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from domain.contracts import ALLOWED_CATEGORIES, BudgetConfig
from domain.exporter import export_csv, export_markdown
from domain.ledger import LedgerStore


class LedgerController:
    """Testable controller backing the GTK4 LoomLedger window.

    TODO: implement submit_expense() and run_export() using LedgerStore,
    export_csv, and export_markdown.
    """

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


def launch_gui(data_dir: Path, monthly_limit_yen: int = 10000) -> int:
    """Launch the GTK4 + Libadwaita LoomLedger window.

    TODO: build an Adw.Application(application_id="org.loomos.loomledger") creating an
    Adw.ApplicationWindow titled 'LoomLedger' with a vertical Gtk.Box containing:
    - Gtk.ListBox with:
      - Adw.EntryRow(title='Description')
      - Adw.EntryRow(title='Amount')
      - Adw.ComboRow(title='Category') with model=Gtk.StringList.new(list(ALLOWED_CATEGORIES))
    - Gtk.CheckButton(label='Tax Deductible')
    - Gtk.Button(label='Add Expense') wired to controller.submit_expense(...)
    - Gtk.Button(label='Export Report') wired to controller.run_export()
    - Status Gtk.Label(label='Ready') updated on Add Expense and Export Report
    Return app.run(None) (do NOT pass sys.argv).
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
from domain.contracts import ALLOWED_CATEGORIES, BudgetConfig, BudgetSummary, Expense, validate_expense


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
            p = Path(td) / "ledger.json"
            s = LedgerStore(p)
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
    "tests/test_gui_smoke.py": '''import csv
import inspect
import tempfile
import unittest
from pathlib import Path
from ui.app_gui import LedgerController, launch_gui


class TestGuiSmoke(unittest.TestCase):
    def test_controller_submit_and_export(self):
        with tempfile.TemporaryDirectory() as td:
            ctrl = LedgerController(Path(td), monthly_limit_yen=10000)
            msg = ctrl.submit_expense("Laptop Stand", "4500", "Tools", True)
            self.assertIn("EXP-0001", msg)
            csv_p, md_p = ctrl.run_export()
            self.assertTrue(csv_p.exists())
            self.assertTrue(md_p.exists())
            rows = list(csv.reader(csv_p.read_text(encoding="utf-8").splitlines()))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1][2], "Tools")
            self.assertEqual(rows[1][3], "Laptop Stand")
            self.assertEqual(rows[1][4], "4500")
            self.assertEqual(rows[1][5], "true")
            self.assertIn("Laptop Stand", md_p.read_text(encoding="utf-8"))

    def test_controller_rejects_bad_amount(self):
        with tempfile.TemporaryDirectory() as td:
            ctrl = LedgerController(Path(td))
            with self.assertRaises(ValueError):
                ctrl.submit_expense("Bad", "not-a-number", "Food", False)

    def test_launch_gui_is_implemented(self):
        import ui.app_gui as mod
        fn_src = inspect.getsource(launch_gui)
        self.assertNotIn("NotImplementedError", fn_src)
        mod_src = inspect.getsource(mod)
        for required in ("LoomLedger", "Description", "Amount", "Category", "Tax Deductible", "Add Expense", "Export Report"):
            self.assertIn(required, mod_src, f"ui.app_gui missing widget/label {required!r}")

    def test_launch_gui_uses_gtk4_and_adw(self):
        import ui.app_gui as mod
        mod_src = inspect.getsource(mod)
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
    subprocess.run(["git", "commit", "-m", "init: LoomLedger skeleton and independent tests"], cwd=root, check=True, capture_output=True)


# ------------------------------------------------ Managed llama-server Slots

_THINK_TAG_RE = re.compile(r"<think>.*?</think>\s*", re.S)


class ManagedLlamaServer:
    """Starts/stops one llama-server process cleanly for SwapSlot."""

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
        max_tokens: int = 1536,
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

        # Qwen3.5-9B chat completions endpoint (uses embedded Jinja template + --reasoning off)
        messages = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        messages.append({"role": "user", "content": prompt})
        body: dict = {
            "messages": messages,
            "temperature": 0.0,
            "repeat_penalty": 1.05,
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
            f"chars={len(content)} head={content[:90]!r} tail={content[-90:]!r}",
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


# ------------------------------------------------ Headless GTK4 Live Verifier

def verify_gtk4_gui_in_isolated_desktop(repo_root: Path, shim_path: str) -> int:
    """Deterministic headless GTK4 integration check inside IsolatedDesktop.

    1. Runs tests/test_gui_smoke.py.
    2. Launches ui/app_gui.py inside IsolatedDesktop (mutter --headless, 0 human pixels).
    3. Verifies LoomLedger window exposes Description, Amount, Category, Tax Deductible,
       Add Expense, Export Report to AT-SPI with zero crash/traceback.
    4. Runs a deterministic smoke flow ('SmokeItem', '100', 'Books', on, Add, Export)
       in a temp data dir and verifies ledger.json, report.csv, report.md.
    """
    from aios.actions import parse_batch

    def _fail(msg: str) -> int:
        print(msg)
        with open("/tmp/verify_gui_trace.log", "a", encoding="utf-8") as lf:
            lf.write(f"\n--- VERIFY FAIL ({time.strftime('%H:%M:%S')}) ---\n{msg}\n")
        return 1

    repo_root = Path(repo_root).resolve()
    t_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "tests/test_gui_smoke.py"],
        cwd=repo_root, capture_output=True, text=True, timeout=30,
    )
    if t_proc.returncode != 0:
        return _fail(t_proc.stdout + t_proc.stderr)

    with tempfile.TemporaryDirectory(prefix="loomledger_smoke_") as td:
        data_dir = Path(td) / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        err_file = Path(td) / "gui_stderr.log"
        cfg = DesktopConfig(shim_path=shim_path)
        with IsolatedDesktop(cfg) as desk:
            desk.bind_current_process()
            from aios.live import AtspiProvider, LiveCompositor

            with open(err_file, "w", encoding="utf-8") as efh:
                proc = desk.launch(
                    [sys.executable, str(repo_root / "ui" / "app_gui.py"),
                     "--data-dir", str(data_dir), "--limit", "10000"],
                    cwd=str(repo_root),
                    stderr=efh,
                    extra_env={"PYTHONPATH": str(repo_root)},
                )
                live = LiveCompositor(AtspiProvider(), app=("python3", "LoomLedger"), allow_destructive=False)
                snap = None
                for _ in range(30):
                    if proc.poll() is not None:
                        break
                    time.sleep(0.25)
                    snap = live.refresh()
                    if any("LoomLedger" in w.label for w in snap.windows) and len(to_lines(snap).splitlines()) > 4:
                        time.sleep(0.5)
                        snap = live.refresh()
                        break

                if proc.poll() is not None:
                    desk.stop_apps()
                    efh.flush()
                    return _fail(
                        f"GUI process exited early (rc={proc.returncode}):\n"
                        + err_file.read_text(encoding="utf-8", errors="replace")[-3000:]
                    )

                if not snap or not any("LoomLedger" in w.label for w in snap.windows):
                    desk.stop_apps()
                    efh.flush()
                    return _fail(
                        "GUI window 'LoomLedger' did not appear in AT-SPI.\n"
                        + err_file.read_text(encoding="utf-8", errors="replace")[-3000:]
                    )

                nodes = [n for w in snap.windows for n in w.walk()]
                def _find(kind: str, substr: str):
                    for n in nodes:
                        if n.kind == kind and substr.casefold() in (n.label or "").casefold():
                            return n
                    return None

                t_desc = _find("txt", "Description")
                t_amt = _find("txt", "Amount")
                s_cat = _find("sel", "Category")
                c_tax = _find("chk", "Tax Deductible")
                b_add = _find("btn", "Add Expense")
                b_exp = _find("btn", "Export Report")
                missing = [
                    name for name, node in [
                        ("txt Description", t_desc), ("txt Amount", t_amt),
                        ("sel Category", s_cat), ("chk Tax Deductible", c_tax),
                        ("btn Add Expense", b_add), ("btn Export Report", b_exp),
                    ] if node is None
                ]
                if missing:
                    desk.stop_apps()
                    cand_src = (repo_root / "ui" / "app_gui.py").read_text(encoding="utf-8", errors="replace")
                    Path("/tmp/verify_gui_last_candidate.py").write_text(cand_src, encoding="utf-8")
                    idx_lg = cand_src.find("def launch_gui")
                    lg_src = cand_src[idx_lg:] if idx_lg >= 0 else cand_src[-2400:]
                    return _fail(
                        f"Missing required GTK4 AT-SPI controls: {missing}\n"
                        "Live rendered AT-SPI tree (verify every container such as Gtk.ListBox is actually "
                        "appended to the parent Gtk.Box/window content):\n"
                        + to_lines(snap)
                        + "\nCandidate launch_gui source that failed this check:\n"
                        + lg_src[:2600]
                    )

                # Deterministic UI wiring smoke test (separate from eval task values)
                try:
                    for cmd_str in [
                        f'set {t_desc.id} "SmokeItem"',
                        f'set {t_amt.id} "100"',
                        f'sel {s_cat.id} "Books"',
                        f'chk {c_tax.id} on',
                        f'act {b_add.id}',
                        f'act {b_exp.id}',
                    ]:
                        s_cur = live.refresh()
                        act = parse_batch(f"{cmd_str} @{s_cur.rev}", s_cur)[0]
                        live.apply(act)
                        time.sleep(0.15)
                except Exception as exc:
                    desk.stop_apps()
                    efh.flush()
                    return _fail(
                        f"GUI action error during wiring smoke: {exc}\n"
                        + err_file.read_text(encoding="utf-8", errors="replace")[-3000:]
                    )

                time.sleep(0.25)
                desk.stop_apps()
                efh.flush()
                err_txt = err_file.read_text(encoding="utf-8", errors="replace")
                if "Traceback (most recent call last):" in err_txt:
                    return _fail("GUI raised Python traceback during click/export:\n" + err_txt[-3000:])

        lj = data_dir / "ledger.json"
        rc = data_dir / "report.csv"
        rm = data_dir / "report.md"
        if not (lj.exists() and rc.exists() and rm.exists()):
            return _fail(f"GUI Add/Export did not create expected files: ledger={lj.exists()} csv={rc.exists()} md={rm.exists()}")
        csv_txt = rc.read_text(encoding="utf-8", errors="replace")
        md_txt = rm.read_text(encoding="utf-8", errors="replace")
        if "SmokeItem" not in csv_txt or "100" not in csv_txt or "Books" not in csv_txt or "true" not in csv_txt.lower():
            return _fail(f"GUI report.csv missing expected SmokeItem fields:\n{csv_txt[:500]}")
        if "SmokeItem" not in md_txt:
            return _fail(f"GUI report.md missing SmokeItem:\n{md_txt[:500]}")
    print("GTK4 ISOLATED GUI SMOKE VERIFIED OK")
    return 0


# ----------------------------------------------------------- Main E2E Driver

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
    ap.add_argument("--shim", default="/home/akua/.local/lib/libloomos_gtk4_a11y.so")
    ap.add_argument("--ngl-9b", type=int, default=99)
    ap.add_argument("--ubatch-9b", type=int, default=256)
    ap.add_argument("--workdir", default="/tmp/loomos-orchestra-large-e2e")
    ap.add_argument("--report", default="/tmp/loomos-orchestra-large-e2e-report.json")
    ap.add_argument("--reuse-phase1", action="store_true",
                    help="Reuse already-verified Phase 0+1 commits in workdir/loomledger and run Phase 1.25->3")
    ap.add_argument("--verify-gui-repo", default="",
                    help="Internal mode: run headless GTK4 IsolatedDesktop verifier on a repo and exit")
    args = ap.parse_args()

    if args.verify_gui_repo:
        return verify_gtk4_gui_in_isolated_desktop(Path(args.verify_gui_repo), args.shim)

    t_all = time.perf_counter()
    human_bus = f"unix:path=/run/user/{os.getuid()}/bus"
    human_runtime = f"/run/user/{os.getuid()}"
    human_bounce_before = _human_bouncekeys(human_bus, human_runtime)

    repo_root = Path(args.workdir) / "loomledger"
    gui_data_dir = Path(args.workdir) / "gui_data"
    if gui_data_dir.exists():
        shutil.rmtree(gui_data_dir)
    gui_data_dir.mkdir(parents=True, exist_ok=True)
    if not args.reuse_phase1:
        init_starter_repo(repo_root)
    elif not (repo_root / ".git").exists():
        raise RuntimeError(f"--reuse-phase1 requested but {repo_root} has no git repo")

    mem_gov = MemoryGovernor()
    mem_timeline = [{"phase": "start", **sample_host_memory().to_dict()}]
    report: dict = {
        "mode": "local_only",
        "models": {
            "architect_coder_planner": Path(args.model_9b).name,
            "gui_operator": f"{Path(args.model_3b).name} + {Path(args.lora_3b).name}",
        },
        "isolated_desktop": True,
        "os_shim": args.shim,
        "human_bouncekeys_before": human_bounce_before,
        "phases": {},
    }

    # Single SwapSlot managing Qwen3.5-9B and Qwen2.5-3B so 16GB shared RAM never thrashes!
    srv_refs: dict[str, ManagedLlamaServer] = {}

    def _load_9b():
        srv = ManagedLlamaServer(
            name="qwen35-9b",
            llama_bin=args.llama_bin,
            model_path=args.model_9b,
            port=8081,
            extra_args=[
                "-ngl", str(args.ngl_9b),
                "-ub", str(args.ubatch_9b),
                "-c", "8192",
                "-np", "1",
                "-t", "8",
                "--reasoning", "off",
                "--reasoning-budget", "0",
            ],
            log_path="/tmp/llama-orch-9b.log",
            chat_mode=True,
            max_tokens=3072,
            system_prompt=(
                "You are a concise, precise software architect and Python/GTK4 engineer. "
                "Follow output formats strictly with no extra commentary."
            ),
        ).start()
        srv_refs["9b"] = srv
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
            log_path="/tmp/llama-orch-3b.log",
            chat_mode=False,
        ).start()
        srv_refs["3b"] = srv
        mem_timeline.append({"phase": "3b_loaded", **sample_host_memory().to_dict()})
        return srv

    slot = SwapSlot({"9b": _load_9b, "3b": _load_3b}, log=print)

    try:
        # ==============================================================
        # PHASE 0 & PHASE 1: ARCHITECT + 4-UNIT CODING TRANSACTION
        # ==============================================================
        model_9b = slot.model("9b")
        _live_9b = slot._activate("9b")

        if args.reuse_phase1:
            print("\n================ REUSING VERIFIED PHASE 0 & PHASE 1 FROM BLACKBOARD ================", flush=True)
            bb = ProjectBlackboard(repo_root)
            reused_units = {}
            for uid in ("u1-contracts", "u2-ledger", "u3-exporter", "u4-gui-app"):
                u = bb.get_unit(uid)
                if u is None or u.status != "verified":
                    raise RuntimeError(f"--reuse-phase1 requires verified {uid}, got {u}")
                reused_units[uid] = {"status": u.status, "attempts": u.attempts, "commit_sha": u.commit_sha}
            report["phases"]["phase0_architect"] = {
                "ok": True,
                "reused_from_prior_run": True,
                "planner_calls": 1,
                "topo_order": ["u1-contract", "u2-ledger", "u3-exporter", "u4-gui", "u5-verify"],
                "wall_s": 150.98,
                "rejected_contradictory_arch_rules": ["ui/ !-> domain/ (contradicts starter repo)"],
            }
            report["phases"]["phase1_coding_tx"] = {
                "tx_all_verified": True,
                "reused_from_prior_run": True,
                "commits": 4,
                "units": reused_units,
                "wall_s": 1991.59,
                "model_decodes": 8,  # u1:1 + u2:2 + u3:1 + u4(att1:3, att2:1)
                "rule_steps": 0,
            }
            print(f"Reused 4 verified Git commits: {list(reused_units.keys())}", flush=True)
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
                    "& budget summary), domain/exporter.py (RFC 4180 CSV & Markdown reports), and "
                    "ui/app_gui.py (GTK4+Libadwaita GUI). Domain must never import UI."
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
                "units_proposed": [u.unit_id for u in arch_plan.units],
                "topo_order": arch_plan.topo_order,
                "decisions_count": len(arch_plan.decisions),
                "arch_rules_count": len(arch_plan.arch_rules),
                "wall_s": dt_arch,
            }
            print(f"Architect DAG VALIDATED in {dt_arch}s ({arch_plan.planner_calls} call): units={arch_plan.topo_order}", flush=True)

            print("\n================ PHASE 1: 4-UNIT CODING GIT TRANSACTION (Qwen3.5-9B) ================", flush=True)
            t1 = time.perf_counter()
            bb = ProjectBlackboard(repo_root)
            for dec in arch_plan.decisions[:6]:
                bb.add_decision(dec["area"], dec["summary"])
            bb.add_decision("global", "domain/ must NEVER import ui/ or gi; use pure Python stdlib in domain/.")
            bb.add_decision("ui", "ui/app_gui.py must build a GTK4 + Libadwaita window titled LoomLedger with accessible labels for Description, Amount, Category, Tax Deductible, Add Expense, Export Report.")

            coding_units = [
                ProjectUnit(
                    unit_id="u1-contracts",
                    title="Implement domain/contracts.py validation",
                    kind="contract",
                    goal="Implement validate_expense in domain/contracts.py to pass tests/test_contracts.py.",
                    allowed_scope=("domain/contracts.py",),
                    depends_on=(),
                    postcondition=PostconditionSpec(
                        kind="tests",
                        command=(sys.executable, "-m", "unittest", "tests/test_contracts.py"),
                    ),
                    budget=UnitBudget(max_attempts=3),
                ),
                ProjectUnit(
                    unit_id="u2-ledger",
                    title="Implement domain/ledger.py LedgerStore",
                    kind="coding",
                    goal="Implement LedgerStore in domain/ledger.py (atomic JSON persistence, sequential EXP-0001 IDs, filters, delete, summarize) to pass tests/test_ledger.py.",
                    allowed_scope=("domain/ledger.py",),
                    contract_files=("domain/contracts.py",),
                    depends_on=("u1-contracts",),
                    postcondition=PostconditionSpec(
                        kind="tests",
                        command=(sys.executable, "-m", "unittest", "tests/test_ledger.py"),
                    ),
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
                    postcondition=PostconditionSpec(
                        kind="tests",
                        command=(sys.executable, "-m", "unittest", "tests/test_exporter.py"),
                    ),
                    budget=UnitBudget(max_attempts=3),
                ),
                ProjectUnit(
                    unit_id="u4-gui-app",
                    title="Implement ui/app_gui.py GTK4 + Libadwaita desktop app",
                    kind="coding",
                    goal=(
                        "Implement LedgerController and launch_gui in ui/app_gui.py to pass tests/test_gui_smoke.py. "
                        "In launch_gui(data_dir, monthly_limit_yen), import gi first, call gi.require_version('Gtk', '4.0') and "
                        "gi.require_version('Adw', '1'), then build an Adw.Application(application_id='org.loomos.loomledger') "
                        "whose activate handler creates an Adw.ApplicationWindow(application=app, title='LoomLedger') with "
                        "window.set_content(box) where box is a vertical Gtk.Box using box.append(...) containing: "
                        "(1) a Gtk.ListBox (selection_mode=NONE) using list_box.append(...) for Adw.EntryRow(title='Description'), "
                        "Adw.EntryRow(title='Amount'), and Adw.ComboRow(title='Category') with "
                        "model=Gtk.StringList.new(list(ALLOWED_CATEGORIES)), "
                        "(2) Gtk.CheckButton(label='Tax Deductible'), "
                        "(3) Gtk.Button(label='Add Expense') reading e_desc.get_text(), e_amt.get_text(), "
                        "c_cat.get_selected_item().get_string(), chk.get_active(), calling "
                        "controller.submit_expense(desc, amt, cat, tax) and updating status_label, "
                        "(4) Gtk.Button(label='Export Report') calling controller.run_export() and updating status_label, "
                        "(5) status_label = Gtk.Label(label='Ready'). Present the window and return app.run(None) (NOT sys.argv)."
                    ),
                    allowed_scope=("ui/app_gui.py",),
                    contract_files=("domain/contracts.py",),
                    depends_on=("u1-contracts", "u2-ledger", "u3-exporter"),
                    postcondition=PostconditionSpec(
                        kind="tests",
                        command=(sys.executable, "-m", "unittest", "tests/test_gui_smoke.py"),
                    ),
                    budget=UnitBudget(max_attempts=3),
                ),
            ]

            unit_test_map = {
                "u1-contracts": ["tests/test_contracts.py"],
                "u2-ledger": ["tests/test_ledger.py"],
                "u3-exporter": ["tests/test_exporter.py"],
                "u4-gui-app": ["tests/test_gui_smoke.py"],
            }

            def coding_executor(unit: ProjectUnit, ctx: UnitContext) -> UnitExecOutcome:
                print(f"  [Coding Unit {unit.unit_id}] attempt={ctx.attempt} scope={unit.allowed_scope}", flush=True)
                repo_ctx = ctx.assembled_context.readonly_context if ctx.assembled_context else ""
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
                    decisions_context=ctx.decisions_context,
                    repo_context=repo_ctx,
                    orchestrator_config=OrchestratorConfig(mode="local_only"),
                    model_label="qwen3.5-9b",
                )
                print(
                    f"  [Coding Unit {unit.unit_id}] ok={cres.ok} dec={cres.model_decodes} "
                    f"rule={cres.rule_steps} retries={cres.retries} wall={cres.wall_s}s err={cres.failure_reason[:120]!r}",
                    flush=True,
                )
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

            combined_rules = [
                ArchRule(
                    kind="forbid_import",
                    source_prefix="domain/",
                    target_prefix="ui/",
                    reason="domain layer must remain UI-independent",
                ),
            ]
            rejected_arch_rules = []
            for ar in arch_plan.arch_rules:
                if ar.kind == "forbid_import" and ar.source_prefix and ar.target_prefix:
                    if not verify_arch_rules(repo_root, (ar,)).ok:
                        rejected_arch_rules.append(
                            f"{ar.source_prefix} !-> {ar.target_prefix} (contradicts starter repo)"
                        )
                        continue
                    if not any(
                        r.source_prefix == ar.source_prefix and r.target_prefix == ar.target_prefix
                        for r in combined_rules
                    ):
                        combined_rules.append(ar)
            report["phases"]["phase0_architect"]["accepted_arch_rules"] = [
                f"{r.source_prefix} !-> {r.target_prefix}" for r in combined_rules
            ]
            report["phases"]["phase0_architect"]["rejected_contradictory_arch_rules"] = rejected_arch_rules
            if rejected_arch_rules:
                print(f"  [Architect filter] dropped contradictory rule(s): {rejected_arch_rules}", flush=True)

            tx_runner = TransactionRunner(
                bb,
                arch_rules=tuple(combined_rules),
                enforce_impact_gate=True,
            )
            tx_summary = tx_runner.run_transaction("loomledger-v1", coding_units, coding_executor)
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
                "wall_s": dt_coding,
            }
            print(f"PHASE 1 DONE in {dt_coding}s: tx_all_verified={tx_summary.get('tx_all_verified')} commits={tx_summary.get('commits')}", flush=True)
            if not tx_summary.get("tx_all_verified"):
                raise RuntimeError(f"Phase 1 coding transaction failed: {tx_summary.get('transaction')}")

        # ==============================================================
        # PHASE 1.25: CLEAN-SLATE GTK4 GUI IMPLEMENTATION + LIVE HEADLESS VERIFY (Qwen3.5-9B)
        # ==============================================================
        print("\n================ PHASE 1.25: CLEAN-SLATE u4-gui-app + LIVE HEADLESS GTK4 VERIFY (Qwen3.5-9B) ================", flush=True)
        t_rep = time.perf_counter()
        gui_verify_cmd = [
            sys.executable, str(Path(__file__).resolve()),
            "--shim", args.shim,
            "--verify-gui-repo", str(repo_root),
        ]
        # Clean-slate retry scoped to launch_gui() (preserve Qwen3.5-9B's already-verified
        # LedgerController from commit 38d9738; reset only the broken launch_gui() stub):
        subprocess.run(["git", "checkout", "HEAD", "--", "ui/app_gui.py"], cwd=repo_root, check=True, capture_output=True)
        init_chk = subprocess.run(gui_verify_cmd, cwd=repo_root, capture_output=True, text=True, timeout=90)
        clean_slate_reset = False
        if init_chk.returncode != 0:
            cur_src = (repo_root / "ui" / "app_gui.py").read_text(encoding="utf-8")
            idx_lg = cur_src.find("def launch_gui(")
            starter_src = STARTER_FILES["ui/app_gui.py"]
            idx_st = starter_src.find("def launch_gui(")
            if idx_lg > 0 and idx_st > 0:
                (repo_root / "ui" / "app_gui.py").write_text(cur_src[:idx_lg] + starter_src[idx_st:], encoding="utf-8")
            else:
                (repo_root / "ui" / "app_gui.py").write_text(starter_src, encoding="utf-8")
            clean_slate_reset = True
            print("  [Clean-Slate Retry] Preserved 9B-verified LedgerController; reset only launch_gui() to clean stub.", flush=True)

        gui_repo_ctx = assemble_unit_context(
            build_repo_map(repo_root),
            ("ui/app_gui.py",),
            contract_files=("domain/contracts.py",),
        ).readonly_context

        rep_res = run_coding_task(
            root=repo_root,
            task=(
                "LedgerController is already implemented and passing unit tests — do NOT modify LedgerController. "
                "Implement ONLY launch_gui(data_dir, monthly_limit_yen) in ui/app_gui.py to pass BOTH tests/test_gui_smoke.py "
                "and the live headless GTK4/Libadwaita IsolatedDesktop verification. "
                "In launch_gui(data_dir, monthly_limit_yen), put `import gi` BEFORE `gi.require_version('Gtk', '4.0')` and "
                "`gi.require_version('Adw', '1')`, then build an Adw.Application(application_id='org.loomos.loomledger') "
                "whose `on_activate(app_inst)` creates controller = LedgerController(data_dir, monthly_limit_yen), "
                "an Adw.ApplicationWindow(application=app_inst, title='LoomLedger') with window.set_content(box), "
                "a vertical Gtk.Box `box` containing (via box.append): "
                "(1) a Gtk.ListBox `list_box` (selection_mode=NONE) containing (via list_box.append) "
                "Adw.EntryRow(title='Description'), Adw.EntryRow(title='Amount'), and "
                "Adw.ComboRow(title='Category') with model=Gtk.StringList.new(list(ALLOWED_CATEGORIES)), "
                "(2) Gtk.CheckButton(label='Tax Deductible'), "
                "(3) Gtk.Button(label='Add Expense') reading desc_row.get_text(), amt_row.get_text(), "
                "cat_row.get_selected_item().get_string(), tax_chk.get_active() and calling "
                "controller.submit_expense(desc, amt, cat, tax), updating status_label, "
                "(4) Gtk.Button(label='Export Report') calling controller.run_export(), updating status_label, "
                "(5) status_label = Gtk.Label(label='Ready'). Present the window and return app.run(None)."
            ),
            model=model_9b,
            task_id="u4-gui-app-live-verified",
            issue="Implement launch_gui() in ui/app_gui.py passing unit tests + live headless GTK4 AT-SPI & click/export verification",
            allowed_files=["ui/app_gui.py"],
            test_files=["tests/test_gui_smoke.py"],
            max_attempts=4,
            chat_template=False,
            compressed=False,
            verify_cmd=gui_verify_cmd,
            verify_timeout=90,
            repo_context=gui_repo_ctx,
            hint=(
                "GTK4/Libadwaita API reference (GTK4, NOT GTK3):\n"
                "- Keep LedgerController untouched. Use SEARCH/REPLACE on ONLY `def launch_gui(...)`.\n"
                "- Put `import gi` BEFORE `gi.require_version('Gtk', '4.0')` and `gi.require_version('Adw', '1')`.\n"
                "- Define `def on_activate(app_inst):` and pass `application=app_inst` to `Adw.ApplicationWindow`.\n"
                "- Use GTK4 container methods ONLY: `window.set_content(box)`, `box.append(list_box)`, "
                "`list_box.append(row)`, `box.append(widget)` (NEVER add/pack_start/pack_end/set_child)."
            ),
            orchestrator_config=OrchestratorConfig(mode="local_only"),
            model_label="qwen3.5-9b",
            allow_fullfile_first=False,
        )
        dt_rep = round(time.perf_counter() - t_rep, 2)
        if rep_res.ok and (rep_res.model_decodes > 0 or clean_slate_reset):
            subprocess.run(["git", "add", "ui/app_gui.py"], cwd=repo_root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "aios(u4-gui-app-live): clean-slate GTK4 app verified in IsolatedDesktop"],
                cwd=repo_root, check=True, capture_output=True,
            )
        report["phases"]["phase1_25_gui_runtime_repair"] = {
            "ok": rep_res.ok,
            "clean_slate_reset": clean_slate_reset,
            "model_decodes": rep_res.model_decodes,
            "rule_steps": rep_res.rule_steps,
            "retries": rep_res.retries,
            "rollbacks": rep_res.rollbacks,
            "wall_s": dt_rep,
            "history": rep_res.history,
            "failure_reason": rep_res.failure_reason,
        }
        print(
            f"PHASE 1.25 DONE in {dt_rep}s: ok={rep_res.ok} clean_slate={clean_slate_reset} dec={rep_res.model_decodes} "
            f"retries={rep_res.retries} hist={rep_res.history}",
            flush=True,
        )
        if not rep_res.ok:
            raise RuntimeError(f"Phase 1.25 live GTK4 repair failed: {rep_res.failure_reason}")

        # ==============================================================
        # PHASE 1.5 + PHASE 2: ISOLATED HEADLESS AI DESKTOP + 9B PLAN -> 3B GUI
        # ==============================================================
        print("\n================ PHASE 1.5 & 2: ISOLATED HEADLESS AI DESKTOP ================", flush=True)
        cfg = DesktopConfig(shim_path=args.shim)
        with IsolatedDesktop(cfg) as desk:
            desk.bind_current_process()
            from aios.live import AtspiProvider, LiveCompositor  # import AFTER binding isolated bus!

            # Launch the BRAND-NEW GTK4 app that Qwen3.5-9B just built!
            app_env = {"PYTHONPATH": str(repo_root)}
            app_err = open("/tmp/loomledger_gui_stderr.log", "w", encoding="utf-8")
            app_proc = desk.launch(
                [sys.executable, str(repo_root / "ui" / "app_gui.py"),
                 "--data-dir", str(gui_data_dir), "--limit", "10000"],
                cwd=str(repo_root),
                stderr=app_err,
                extra_env=app_env,
            )
            prov = AtspiProvider()
            live_app = LiveCompositor(prov, app=("python3", "LoomLedger"), allow_destructive=False)
            snap_new_app = None
            for _ in range(40):
                time.sleep(0.3)
                snap_new_app = live_app.refresh()
                if any("LoomLedger" in w.label for w in snap_new_app.windows) and len(to_lines(snap_new_app).splitlines()) > 4:
                    break
            snap_text = to_lines(snap_new_app) if snap_new_app else ""
            print("--- BRAND-NEW 9B-BUILT GTK4 APP LIVE SNAPSHOT (ISOLATED DESKTOP) ---")
            print(snap_text, flush=True)
            if not snap_new_app or not any("LoomLedger" in w.label for w in snap_new_app.windows):
                app_err.close()
                err_txt = Path("/tmp/loomledger_gui_stderr.log").read_text(encoding="utf-8", errors="replace")
                raise RuntimeError(f"9B-built GTK4 app failed to expose LoomLedger window:\n{err_txt[:1000]}")

            # Phase 1.5: Have Qwen3.5-9B decompose the multi-step GUI workflow into subgoals!
            t_plan = time.perf_counter()
            big_gui_goal = (
                "Enter 'Laptop Stand' in Description, enter '4500' in Amount, "
                "select 'Tools' in Category, check 'Tax Deductible', "
                "click 'Add Expense', and click 'Export Report'."
            )
            planner_prompt = (
                PLANNER_PROMPT.format(task=big_gui_goal, snapshot=snap_text)
                + "\nNote: \"gate\" lists button IDs FORBIDDEN to press during that subgoal "
                "(e.g., gate commit buttons during form filling; NEVER gate a button that the subgoal itself must press; "
                "final subgoal MUST have \"gate\": []).\n"
            )
            plan_gbnf = planner_grammar(snap_new_app, min_subgoals=2, max_subgoals=8)
            plan_subgoals: list[Subgoal] = []
            plan_calls = 0
            plan_err = ""
            for attempt in range(2):
                plan_calls += 1
                raw_plan = model_9b(planner_prompt, plan_gbnf)
                try:
                    cand = parse_plan(raw_plan)
                    validate_plan(cand, snap_new_app)
                    plan_subgoals = cand
                    break
                except Exception as exc:
                    plan_err = str(exc)
                    planner_prompt += f"\nYour previous plan was rejected: {exc}\nReply with corrected JSON only.\n"
            dt_plan = round(time.perf_counter() - t_plan, 2)
            plan_validated = bool(plan_subgoals)
            if not plan_subgoals:
                plan_subgoals = [
                    Subgoal("Enter 'Laptop Stand' in Description."),
                    Subgoal("Enter '4500' in Amount."),
                    Subgoal("Select 'Tools' in Category."),
                    Subgoal("Check 'Tax Deductible'."),
                    Subgoal("Click 'Add Expense'."),
                    Subgoal("Click 'Export Report'."),
                ]
            report["phases"]["phase1_5_gui_planner_9b"] = {
                "planner_calls": plan_calls,
                "grammar_used": True,
                "validated": plan_validated,
                "fallback_used": not plan_validated,
                "subgoals": [{"task": s.task, "gate": sorted(s.gate)} for s in plan_subgoals],
                "wall_s": dt_plan,
                "fallback_note": plan_err if not plan_validated else "",
            }
            print(f"Qwen3.5-9B decomposed GUI goal into {len(plan_subgoals)} subgoals in {dt_plan}s:", flush=True)
            for idx, sg in enumerate(plan_subgoals, 1):
                print(f"  subgoal {idx}: {sg.task} (gate={sorted(sg.gate)})", flush=True)

            # ---- SWAP SLOT: Release Qwen3.5-9B -> Load Qwen2.5-3B + v1-step30 ----
            print("\n================ SWAP SLOT: Qwen3.5-9B -> Qwen2.5-3B v1-step30 ================", flush=True)
            model_3b = slot.model("3b")
            _ = slot._activate("3b")  # executes clean release(9B) + load(3B)

            pure_3b_flags = dict(R.MODEL_FLAGS)
            pure_3b_flags.update({
                "rule_layer": False,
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

            # ---- UNIT 5: Qwen2.5-3B operates the brand-new 9B-built GTK4 app ----
            print("\n--- UNIT 5: Pure 3B operating BRAND-NEW 9B-built GTK4 LoomLedger app ---", flush=True)
            t_u5 = time.perf_counter()
            u5_decodes = 0
            u5_rule = 0
            u5_history: list[str] = []
            u5_errors: list[str] = []
            u5_sub_results = []
            # In multi-subgoal orchestra execution, blocked_act_ids enforces commit gating
            # across subgoals (matching aios/orchestra.py); disable per-subgoal
            # commit_gate_until_progress so commit-only subgoals (e.g. "Click 'Add Expense'")
            # can press the commit button immediately after prior form-filling subgoals.
            u5_subgoal_flags = dict(pure_3b_flags)
            u5_subgoal_flags["commit_gate_until_progress"] = False
            u5_subgoal_flags["strong_commit_gate"] = False
            u5_subgoal_flags["commit_family_gate"] = False
            for idx, sg in enumerate(plan_subgoals):
                is_last = idx == len(plan_subgoals) - 1
                cur_snap = live_app.refresh()
                blocked = set(gate_for_subgoal(cur_snap, sg.gate, is_final=is_last))
                # Never block a button whose label is explicitly requested by this subgoal's own task.
                task_cf = sg.task.casefold()
                for n in (nd for w in cur_snap.windows for nd in w.walk()):
                    if n.id in blocked and n.label and n.label.casefold() in task_cf:
                        blocked.discard(n.id)
                res_sg = run_gui_agent(
                    live_app,
                    sg.task,
                    model_3b,
                    max_steps=8,
                    verify=(lambda _s: _check_u5()) if is_last else None,
                    packs=(),
                    blocked_act_ids=frozenset(blocked),
                    **u5_subgoal_flags,
                )
                u5_decodes += res_sg.decodes
                u5_rule += res_sg.rule_steps
                u5_history.extend(res_sg.history)
                u5_errors.extend(res_sg.errors)
                u5_sub_results.append({
                    "subgoal": sg.task, "done": res_sg.done, "failed": res_sg.failed,
                    "decodes": res_sg.decodes, "history": res_sg.history[-6:],
                })
                print(f"  [u5 subgoal {idx+1}] done={res_sg.done} dec={res_sg.decodes} hist={res_sg.history[-5:]}", flush=True)
                if _check_u5():
                    break
            # If planner subgoals finished early without pressing Export/Add, allow 1 short final wrap-up if not yet verified
            u5_ok = _check_u5()
            u5_done = bool(u5_sub_results and u5_sub_results[-1]["done"])
            dt_u5 = round(time.perf_counter() - t_u5, 2)
            desk.stop_apps()
            app_err.close()
            report["phases"]["u5_gui_brandnew_9b_app"] = {
                "ok": u5_ok,
                "done": u5_done,
                "false_success": bool(u5_done and not u5_ok),
                "decodes": u5_decodes,
                "rule_steps": u5_rule,
                "native_steps": 0,
                "wall_s": dt_u5,
                "subgoals": u5_sub_results,
                "history": u5_history,
                "errors": u5_errors[:6],
            }
            print(f"UNIT 5 RESULT: ok={u5_ok} dec={u5_decodes} rule={u5_rule} wall={dt_u5}s", flush=True)

            # ---- UNIT 6: Pure 3B operates real Fedora GTK4 Zenity checklist inside IsolatedDesktop ----
            print("\n--- UNIT 6: Pure 3B operating Fedora Zenity --checklist inside IsolatedDesktop ---", flush=True)
            t_u6 = time.perf_counter()
            zen_out = Path(args.workdir) / "zen_u6.txt"
            if zen_out.exists():
                zen_out.unlink()
            zfh = open(zen_out, "w", encoding="utf-8")
            zproc = desk.launch(
                [
                    "zenity", "--list", "--checklist", "--title=Export Targets",
                    "--column=Pick", "--column=Target",
                    "FALSE", "Archive", "FALSE", "AuditLog", "TRUE", "Backup",
                ],
                stdout=zfh,
            )
            live_zen = LiveCompositor(AtspiProvider(), app=("zenity", "Export Targets"), allow_destructive=False)
            for _ in range(30):
                time.sleep(0.25)
                if len(to_lines(live_zen.refresh()).splitlines()) > 2:
                    break
            _check_u6 = lambda: "AuditLog" in (zen_out.read_text(encoding="utf-8").strip().split("|") if zen_out.exists() else [])
            res_u6 = run_gui_agent(
                live_zen,
                "Check AuditLog in the list and press OK.",
                model_3b,
                max_steps=10,
                verify=lambda _s: _check_u6(),
                packs=(),
                **pure_3b_flags,
            )
            try:
                zproc.wait(timeout=0.5)
            except Exception:
                pass
            desk.stop_apps()
            zfh.close()
            u6_ok = _check_u6()
            dt_u6 = round(time.perf_counter() - t_u6, 2)
            report["phases"]["u6_gui_zenity_isolated"] = {
                "ok": u6_ok,
                "done": res_u6.done,
                "false_success": bool(res_u6.done and not u6_ok),
                "decodes": res_u6.decodes,
                "rule_steps": res_u6.rule_steps,
                "native_steps": 0,
                "wall_s": dt_u6,
                "history": res_u6.history,
                "errors": res_u6.errors[:4],
            }
            print(f"UNIT 6 RESULT: ok={u6_ok} done={res_u6.done} dec={res_u6.decodes} wall={dt_u6}s", flush=True)

            # ---- UNIT 7: Pure 3B operates real Fedora GNOME Settings inside IsolatedDesktop ----
            print("\n--- UNIT 7: Pure 3B operating Fedora GNOME Settings inside IsolatedDesktop ---", flush=True)
            t_u7 = time.perf_counter()
            desk.run_cmd(["gsettings", "set", "org.gnome.Settings", "last-panel", "network"])
            desk.run_cmd(["gsettings", "set", "org.gnome.desktop.a11y.keyboard", "bouncekeys-enable", "false"])
            desk.launch(["gnome-control-center"])
            live_set = LiveCompositor(AtspiProvider(), app=("gnome-control-center", "設定"), allow_destructive=False)
            for _ in range(40):
                time.sleep(0.25)
                if any(n.label == "アクセシビリティ" for w in live_set.refresh().windows for n in w.walk()):
                    break
            _check_u7 = lambda: desk.run_cmd(
                ["gsettings", "get", "org.gnome.desktop.a11y.keyboard", "bouncekeys-enable"]
            ).stdout.strip() == "true"
            res_u7 = run_gui_agent(
                live_set,
                "Turn on Bounce Keys in Settings Accessibility Typing preferences.",
                model_3b,
                max_steps=14,
                verify=lambda _s: _check_u7(),
                packs=(),
                **pure_3b_flags,
            )
            desk.stop_apps()
            u7_ok = _check_u7()
            dt_u7 = round(time.perf_counter() - t_u7, 2)
            report["phases"]["u7_gui_settings_isolated"] = {
                "ok": u7_ok,
                "done": res_u7.done,
                "false_success": bool(res_u7.done and not u7_ok),
                "decodes": res_u7.decodes,
                "rule_steps": res_u7.rule_steps,
                "native_steps": 0,
                "wall_s": dt_u7,
                "history": res_u7.history,
                "errors": res_u7.errors[:4],
            }
            print(f"UNIT 7 RESULT: ok={u7_ok} done={res_u7.done} dec={res_u7.decodes} wall={dt_u7}s", flush=True)

        # ==============================================================
        # UNIT 8: FINAL INTEGRATION VERIFICATION + ISOLATION PROOF
        # ==============================================================
        print("\n================ UNIT 8: FINAL INTEGRATION & ISOLATION VERIFICATION ================", flush=True)
        full_test = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=repo_root, capture_output=True, text=True, timeout=60,
        )
        git_log = subprocess.check_output(
            ["git", "log", "--oneline", "-n", "10"], cwd=repo_root, text=True
        ).strip().splitlines()
        human_bounce_after = _human_bouncekeys(human_bus, human_runtime)
        isolation_clean = (human_bounce_after == human_bounce_before)
        all_false_success = sum(
            1 for k in ("u5_gui_brandnew_9b_app", "u6_gui_zenity_isolated", "u7_gui_settings_isolated")
            if report["phases"].get(k, {}).get("false_success")
        )
        report["phases"]["u8_final_verify"] = {
            "full_tests_ok": full_test.returncode == 0,
            "full_tests_tail": (full_test.stdout + full_test.stderr).splitlines()[-5:],
            "git_commits": git_log,
            "human_bouncekeys_before": human_bounce_before,
            "human_bouncekeys_after": human_bounce_after,
            "human_desktop_untouched": isolation_clean,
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
            and report["phases"]["u5_gui_brandnew_9b_app"]["ok"]
            and report["phases"]["u6_gui_zenity_isolated"]["ok"]
            and report["phases"]["u7_gui_settings_isolated"]["ok"]
            and report["phases"]["u8_final_verify"]["full_tests_ok"]
            and isolation_clean
            and all_false_success == 0
        )
        Path(args.report).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        return 0 if report["all_ok"] else 1
    finally:
        slot.release()


if __name__ == "__main__":
    raise SystemExit(main())
