"""Measure field-level extraction accuracy against hand-checked labels.

Usage:
  python eval/evaluate.py            # uses Claude if ANTHROPIC_API_KEY is set, else the rule parser
  python eval/evaluate.py --rules    # force the offline rule parser
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.extractor import RuleExtractor, default_extractor, read_text  # noqa: E402

FIELDS = ["invoice_number", "invoice_date", "vendor_gstin", "buyer_gstin", "po_number",
          "taxable_total", "cgst", "sgst", "igst", "grand_total"]


def same(a, b) -> bool:
    if isinstance(b, float):
        return abs(float(a) - b) < 0.01
    return str(a).strip().upper() == str(b).strip().upper()


def main() -> None:
    extractor = RuleExtractor() if "--rules" in sys.argv else default_extractor()
    labels = json.loads((ROOT / "data" / "labels.json").read_text())
    hits, total, misses = 0, 0, []
    for fname, truth in labels.items():
        inv = extractor.extract(read_text(ROOT / "data" / "invoices" / fname)).model_dump(mode="json")
        for f in FIELDS:
            total += 1
            if same(inv[f], truth[f]):
                hits += 1
            else:
                misses.append(f"{fname}: {f} got {inv[f]!r}, expected {truth[f]!r}")
    print(f"Extractor: {type(extractor).__name__}")
    print(f"Field accuracy: {hits}/{total} = {hits / total:.1%}")
    for m in misses:
        print("  miss:", m)


if __name__ == "__main__":
    main()
