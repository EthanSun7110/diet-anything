"""Realistic multi-module service fixture (including a dynamic-import trap to demonstrate auto-revert)."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from .models import ProofReport, ScanReport
from .proof import run_diet_proof
from .scanner import scan_repository


def _create_bloated_fixture(root: Path) -> None:
    (root / "billing_api" / "plugins").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)

    (root / "package.json").write_text(
        json.dumps(
            {
                "name": "checkout-worker",
                "version": "1.4.2",
                "scripts": {"build": "tsc"},
                "dependencies": {
                    "typescript": "^5.6.0",
                    "moment": "^2.30.1",
                    "lodash.debounce": "^4.0.8",
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    (root / "billing_api" / "__init__.py").write_text("", encoding="utf-8")
    (root / "billing_api" / "plugins" / "__init__.py").write_text("", encoding="utf-8")

    # Core pricing engine: real code + unused imports + dead helper left by previous refactors
    (root / "billing_api" / "pricing.py").write_text(
        '''"""Order totals, tax rules, and coupon application."""

import csv
import decimal
from dataclasses import dataclass


@dataclass
class LineItem:
    sku: str
    unit_cents: int
    qty: int

    @property
    def subtotal_cents(self) -> int:
        return self.unit_cents * self.qty


TAX_RATES: dict[str, float] = {
    "US-CA": 0.0825,
    "US-NY": 0.08875,
    "US-OR": 0.0,
    "DE": 0.19,
    "GB": 0.20,
    "JP": 0.10,
}


def compute_invoice_cents(items: list[LineItem], region: str = "US-CA", coupon_pct: int = 0) -> dict[str, int]:
    if coupon_pct < 0 or coupon_pct > 90:
        raise ValueError("coupon_pct out of range")
    raw = sum(i.subtotal_cents for i in items)
    discounted = round(raw * (100 - coupon_pct) / 100)
    tax = round(discounted * TAX_RATES.get(region, 0.0))
    return {
        "subtotal_cents": raw,
        "discounted_cents": discounted,
        "tax_cents": tax,
        "total_cents": discounted + tax,
    }


def format_usd(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, rem = divmod(abs(cents), 100)
    return f"{sign}${whole:,}.{rem:02d}"


def build_legacy_xml_receipt(order_id: str, items: list[LineItem]) -> str:
    rows = [f"<receipt id=\\"{order_id}\\">"]
    running = 0
    for item in items:
        sub = item.subtotal_cents
        running += sub
        rows.append(f"  <item sku=\\"{item.sku}\\" qty=\\"{item.qty}\\" cents=\\"{sub}\\"/>")
    rows.append(f"  <total cents=\\"{running}\\"/>")
    rows.append("</receipt>")
    return "\\n".join(rows)


def estimate_fx_hedging_buffer(cents: int, currency: str = "EUR") -> dict[str, float]:
    spreads = {"EUR": 0.014, "GBP": 0.016, "JPY": 0.022, "CAD": 0.011}
    spread = spreads.get(currency, 0.025)
    padded = round(cents * (1.0 + spread), 2)
    return {"base_cents": float(cents), "spread": spread, "hedged_cents": padded}
''',
        encoding="utf-8",
    )

    # Ledger module that loads webhook_stripe dynamically via importlib!
    # Static analysis thinks webhook_stripe.py is an orphan file — tests catch it and proof auto-reverts!
    (root / "billing_api" / "ledger.py").write_text(
        '''"""Ledger postings and dynamic webhook dispatch."""

import importlib
import uuid
from .pricing import LineItem, compute_invoice_cents, format_usd


def record_charge(order_id: str, items: list[LineItem], region: str = "US-CA", gateway: str = "stripe") -> dict[str, object]:
    summary = compute_invoice_cents(items, region=region)
    provider = importlib.import_module(f"billing_api.plugins.{gateway}_hook")
    signature = provider.sign_event(order_id, summary["total_cents"])
    return {
        "order_id": order_id,
        "display_total": format_usd(summary["total_cents"]),
        "total_cents": summary["total_cents"],
        "signature": signature,
    }


def reconcile_legacy_batch_v1(records: list[dict[str, int]]) -> dict[str, int]:
    matched = 0
    drift_cents = 0
    for rec in records:
        expected = rec.get("expected", 0)
        settled = rec.get("settled", 0)
        if expected == settled:
            matched += 1
        else:
            drift_cents += settled - expected
    return {"matched": matched, "drift_cents": drift_cents}
''',
        encoding="utf-8",
    )

    # Dynamically loaded plugin: NO static import anywhere, so static tools delete it and break runtime!
    # diet-anything tries deleting it, sees unittest fail, and AUTOMATICALLY REVERTS it!
    (root / "billing_api" / "plugins" / "stripe_hook.py").write_text(
        '''"""Loaded dynamically via importlib in ledger.record_charge."""

import hashlib


def sign_event(order_id: str, total_cents: int) -> str:
    payload = f"{order_id}:{total_cents}:v2".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]
''',
        encoding="utf-8",
    )

    # Genuine dead orphan files left over from agent iterations
    (root / "billing_api" / "pricing_v1_backup.py").write_text(
        '''"""Old float-based pricing draft left behind during migration to integer cents."""


def compute_total_float_old(prices: list[float], tax: float = 0.08) -> float:
    subtotal = 0.0
    for p in prices:
        if p < 0:
            continue
        subtotal += p
    taxed = subtotal * (1.0 + tax)
    return round(taxed, 2)


def parse_coupon_csv_old(raw_text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for ln in raw_text.splitlines():
        parts = [x.strip() for x in ln.split(",")]
        if len(parts) == 2 and parts[0]:
            try:
                out[parts[0]] = float(parts[1])
            except ValueError:
                continue
    return out
''',
        encoding="utf-8",
    )

    (root / "billing_api" / "abstract_strategy_bridge.py").write_text(
        '''"""Over-engineered strategy factory generated during an earlier prompt."""


class BaseTaxResolutionStrategy:
    def resolve_rate(self, jurisdiction: str) -> float:
        raise NotImplementedError


class StaticMapTaxStrategy(BaseTaxResolutionStrategy):
    def __init__(self, mapping: dict[str, float] | None = None) -> None:
        self._mapping = mapping or {"DEFAULT": 0.0}

    def resolve_rate(self, jurisdiction: str) -> float:
        return self._mapping.get(jurisdiction, self._mapping.get("DEFAULT", 0.0))


class TaxStrategyFactoryRegistry:
    def __init__(self) -> None:
        self._cache: dict[str, BaseTaxResolutionStrategy] = {}

    def get_or_create(self, key: str) -> BaseTaxResolutionStrategy:
        if key not in self._cache:
            self._cache[key] = StaticMapTaxStrategy()
        return self._cache[key]
''',
        encoding="utf-8",
    )

    (root / "tests" / "test_billing.py").write_text(
        '''import unittest
from billing_api.ledger import record_charge
from billing_api.pricing import LineItem, compute_invoice_cents, format_usd


class TestBillingService(unittest.TestCase):
    def test_invoice_math_and_coupon(self) -> None:
        items = [LineItem("pro-seat", 2500, 2), LineItem("addon", 1000, 1)]
        res = compute_invoice_cents(items, region="DE", coupon_pct=10)
        self.assertEqual(res["subtotal_cents"], 6000)
        self.assertEqual(res["discounted_cents"], 5400)
        self.assertEqual(res["tax_cents"], 1026)
        self.assertEqual(res["total_cents"], 6426)

    def test_record_charge_uses_dynamic_stripe_plugin(self) -> None:
        items = [LineItem("starter", 1900, 1)]
        rec = record_charge("ord_901", items, region="US-OR")
        self.assertEqual(rec["display_total"], "$19.00")
        self.assertEqual(len(str(rec["signature"])), 16)

    def test_negative_usd_format(self) -> None:
        self.assertEqual(format_usd(-1205), "-$12.05")


if __name__ == "__main__":
    unittest.main()
''',
        encoding="utf-8",
    )


def run_builtin_demo(
    svg_out: Path | None = None,
    html_out: Path | None = None,
) -> tuple[ScanReport, ProofReport]:
    """Run the realistic checkout-worker demo (including 1 dynamic-import auto-revert)."""
    tmp = Path(tempfile.mkdtemp(prefix="diet-demo-"))
    fixture = tmp / "checkout-worker"
    try:
        _create_bloated_fixture(fixture)
        before_scan = scan_repository(fixture)
        py = f'"{sys.executable}"'
        proof = run_diet_proof(
            fixture,
            test_command=f"{py} -m unittest discover -s tests",
            apply_changes=False,
        )
        if svg_out:
            from .scorecard import render_proof_svg

            svg_out.parent.mkdir(parents=True, exist_ok=True)
            svg_out.write_text(render_proof_svg(proof), encoding="utf-8")
        if html_out:
            from .scorecard import render_html_report

            html_out.parent.mkdir(parents=True, exist_ok=True)
            html_out.write_text(render_html_report(before_scan, proof), encoding="utf-8")
        return before_scan, proof
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
