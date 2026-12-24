"""Turn an invoice document into a structured Invoice.

Two extractors share one interface:
- ClaudeExtractor: sends the document text to Claude with a forced tool call whose
  input schema is the Invoice model, so the reply is always valid JSON.
- RuleExtractor: a deterministic parser for the plain-text invoice layout in
  data/invoices. It needs no API key, so tests and CI run offline.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Protocol

from pypdf import PdfReader

from .models import Invoice, LineItem


def read_text(path: str | Path) -> str:
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    return path.read_text(encoding="utf-8")


class Extractor(Protocol):
    def extract(self, text: str) -> Invoice: ...


# ---------------------------------------------------------------- Claude
EXTRACT_TOOL = {
    "name": "record_invoice",
    "description": "Record the fields of one supplier tax invoice exactly as printed.",
    "input_schema": {
        "type": "object",
        "properties": {
            "invoice": Invoice.model_json_schema(),
            "confidence": {
                "type": "object",
                "description": "Your confidence from 0 to 1 for each top-level invoice field.",
                "additionalProperties": {"type": "number"},
            },
        },
        "required": ["invoice", "confidence"],
    },
}

SYSTEM = (
    "You extract data from Indian GST tax invoices. Copy values exactly; never guess. "
    "Amounts are numbers without currency symbols or commas. Dates are YYYY-MM-DD. "
    "If a field is unreadable, give your best reading and a confidence below 0.5."
)


class ClaudeExtractor:
    def __init__(self, model: str | None = None):
        import anthropic  # imported lazily so offline use needs no key

        self.client = anthropic.Anthropic()
        self.model = model or os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5")

    def extract(self, text: str) -> Invoice:
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=2000,
            system=SYSTEM,
            tools=[EXTRACT_TOOL],
            tool_choice={"type": "tool", "name": "record_invoice"},
            messages=[{"role": "user", "content": f"<invoice>\n{text}\n</invoice>"}],
        )
        block = next(b for b in msg.content if b.type == "tool_use")
        data = block.input
        inv = Invoice.model_validate(data["invoice"])
        inv.confidence = {k: float(v) for k, v in data.get("confidence", {}).items()}
        return inv


# ---------------------------------------------------------------- Rules
FIELD = re.compile(r"^\s*([A-Za-z .]+?)\s*:\s*(.+?)\s*$")
LINE = re.compile(r"^\s*(\S+)\s*\|\s*(.+?)\s*\|\s*([\d.]+)\s*\|\s*([\d,.]+)\s*\|\s*([\d.]+)%\s*$")
KEYS = {
    "invoice no": "invoice_number", "invoice date": "invoice_date", "vendor": "vendor_name",
    "vendor gstin": "vendor_gstin", "buyer gstin": "buyer_gstin", "po no": "po_number",
    "taxable total": "taxable_total", "cgst": "cgst", "sgst": "sgst", "igst": "igst",
    "grand total": "grand_total",
}


def _num(s: str) -> float:
    return float(s.replace(",", "").replace("₹", "").replace("Rs.", "").strip())


class RuleExtractor:
    def extract(self, text: str) -> Invoice:
        fields: dict[str, object] = {}
        items: list[LineItem] = []
        for raw in text.splitlines():
            m = LINE.match(raw)
            if m:
                sku, desc, qty, price, rate = m.groups()
                items.append(LineItem(sku=sku, description=desc, quantity=float(qty),
                                      unit_price=_num(price), gst_rate=float(rate)))
                continue
            m = FIELD.match(raw)
            if m and m.group(1).lower() in KEYS:
                fields[KEYS[m.group(1).lower()]] = m.group(2)
        for k in ("taxable_total", "cgst", "sgst", "igst", "grand_total"):
            if k in fields:
                fields[k] = _num(str(fields[k]))
        inv = Invoice(line_items=items, **fields)
        inv.confidence = {k: 1.0 for k in fields}
        return inv


def default_extractor() -> Extractor:
    return ClaudeExtractor() if os.getenv("ANTHROPIC_API_KEY") else RuleExtractor()


def to_json(inv: Invoice) -> str:
    return json.dumps(inv.model_dump(mode="json"), indent=2)
