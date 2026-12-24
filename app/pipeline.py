"""Glue: load master data, extract, reconcile, persist."""
from __future__ import annotations

import json
from pathlib import Path

from .extractor import Extractor, default_extractor, read_text
from .ledger import Ledger
from .matcher import Matcher
from .models import GoodsReceipt, PurchaseOrder, ReconResult

DATA = Path(__file__).resolve().parent.parent / "data"


def load_master(data_dir: Path = DATA) -> tuple[list[PurchaseOrder], list[GoodsReceipt]]:
    pos = [PurchaseOrder.model_validate(p) for p in json.loads((data_dir / "purchase_orders.json").read_text())]
    grns = [GoodsReceipt.model_validate(g) for g in json.loads((data_dir / "goods_receipts.json").read_text())]
    return pos, grns


class Pipeline:
    def __init__(self, extractor: Extractor | None = None, ledger: Ledger | None = None,
                 data_dir: Path = DATA):
        pos, grns = load_master(data_dir)
        self.matcher = Matcher(pos, grns)
        self.extractor = extractor or default_extractor()
        self.ledger = ledger or Ledger()

    def process_text(self, text: str) -> ReconResult:
        inv = self.extractor.extract(text)
        result = self.matcher.reconcile(inv)
        self.ledger.save(inv, result)
        return result

    def process_file(self, path: str | Path) -> ReconResult:
        return self.process_text(read_text(path))
