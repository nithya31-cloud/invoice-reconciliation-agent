"""Reconcile a folder of invoices and print a report.

Usage: python -m app.cli data/invoices
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from .ledger import Ledger
from .pipeline import Pipeline

ICON = {"matched": "OK  ", "needs_review": "REVIEW", "blocked": "BLOCK"}


def main(folder: str = "data/invoices") -> None:
    pipeline = Pipeline(ledger=Ledger("sqlite:///:memory:"))
    counts: Counter[str] = Counter()
    for path in sorted(Path(folder).glob("*")):
        if path.suffix.lower() not in {".txt", ".pdf"}:
            continue
        result = pipeline.process_file(path)
        counts[result.status] += 1
        print(f"[{ICON[result.status]:6}] {result.invoice_number:14} {path.name}")
        for e in result.exceptions:
            sku = f" ({e.sku})" if e.sku else ""
            print(f"          - {e.code}{sku}: {e.message}")
    tb = pipeline.ledger.trial_balance()
    print(f"\n{sum(counts.values())} invoices: {counts['matched']} matched, "
          f"{counts['needs_review']} need review, {counts['blocked']} blocked")
    print(f"Ledger posted: debit ₹{tb['debit']:,.2f} = credit ₹{tb['credit']:,.2f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
