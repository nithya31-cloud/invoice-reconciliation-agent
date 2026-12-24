"""3-way match: invoice vs purchase order vs goods receipt.

Rules
- Every invoiced SKU must exist on the PO.
- Billed quantity must not exceed quantity received (GRN).
- Unit price must be within PRICE_TOLERANCE of the PO price.
- GST rate on the invoice must match the PO.
- Header checks: GSTINs valid, vendor matches the PO, totals and tax split add up.
- The same vendor + invoice number seen twice is a duplicate.
"""
from __future__ import annotations

from collections import defaultdict

from . import gst
from .models import (GoodsReceipt, Invoice, PurchaseOrder, ReconException,
                     ReconResult, Severity)

PRICE_TOLERANCE = 0.02   # 2 percent
AMOUNT_TOLERANCE = 1.00  # rupees, for rounding differences
CONFIDENCE_THRESHOLD = 0.85


class Matcher:
    def __init__(self, pos: list[PurchaseOrder], grns: list[GoodsReceipt]):
        self.pos = {po.po_number: po for po in pos}
        self.received: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for grn in grns:
            for line in grn.lines:
                self.received[grn.po_number][line.sku] += line.quantity_received
        self.seen: set[tuple[str, str]] = set()

    def reconcile(self, inv: Invoice) -> ReconResult:
        ex: list[ReconException] = []

        def add(code: str, sev: Severity, msg: str, sku: str | None = None) -> None:
            ex.append(ReconException(invoice_number=inv.invoice_number, code=code,
                                     severity=sev, message=msg, sku=sku))

        key = (inv.vendor_gstin, inv.invoice_number)
        if key in self.seen:
            add("DUPLICATE", Severity.BLOCK, "Invoice already processed for this vendor.")
        self.seen.add(key)

        for label, value in (("vendor", inv.vendor_gstin), ("buyer", inv.buyer_gstin)):
            if not gst.is_valid_gstin(value):
                add("GSTIN_INVALID", Severity.BLOCK, f"The {label} GSTIN {value} fails format or checksum.")

        po = self.pos.get(inv.po_number)
        if po is None:
            add("PO_NOT_FOUND", Severity.BLOCK, f"No purchase order {inv.po_number}.")
            return self._result(inv, ex)
        if po.vendor_gstin != inv.vendor_gstin:
            add("VENDOR_MISMATCH", Severity.BLOCK, "Vendor GSTIN differs from the purchase order.")

        po_lines = {line.sku: line for line in po.lines}
        received = self.received.get(po.po_number, {})
        taxable_by_rate: dict[float, float] = defaultdict(float)

        for item in inv.line_items:
            taxable_by_rate[item.gst_rate] += item.taxable_value
            po_line = po_lines.get(item.sku)
            if po_line is None:
                add("ITEM_NOT_ON_PO", Severity.BLOCK, f"{item.sku} is not on the purchase order.", item.sku)
                continue
            got = received.get(item.sku, 0.0)
            if item.quantity > got:
                add("QTY_EXCEEDS_RECEIPT", Severity.BLOCK,
                    f"Billed {item.quantity:g}, received {got:g}.", item.sku)
            if po_line.unit_price and abs(item.unit_price - po_line.unit_price) / po_line.unit_price > PRICE_TOLERANCE:
                add("PRICE_VARIANCE", Severity.REVIEW,
                    f"Billed ₹{item.unit_price:,.2f}, PO price ₹{po_line.unit_price:,.2f}.", item.sku)
            if item.gst_rate != po_line.gst_rate:
                add("GST_RATE_MISMATCH", Severity.BLOCK,
                    f"Invoice rate {item.gst_rate:g}%, PO rate {po_line.gst_rate:g}%.", item.sku)
            if item.gst_rate not in gst.VALID_RATES:
                add("GST_RATE_INVALID", Severity.BLOCK, f"{item.gst_rate:g}% is not a GST slab.", item.sku)

        taxable = round(sum(taxable_by_rate.values()), 2)
        if abs(taxable - inv.taxable_total) > AMOUNT_TOLERANCE:
            add("TAXABLE_TOTAL_MISMATCH", Severity.BLOCK,
                f"Lines add to ₹{taxable:,.2f}, invoice says ₹{inv.taxable_total:,.2f}.")

        if gst.is_valid_gstin(inv.vendor_gstin) and gst.is_valid_gstin(inv.buyer_gstin):
            inter = gst.is_inter_state(inv.vendor_gstin, inv.buyer_gstin)
            exp = gst.expected_tax(taxable_by_rate, inter)
            for head in ("cgst", "sgst", "igst"):
                if abs(exp[head] - getattr(inv, head)) > AMOUNT_TOLERANCE:
                    kind = "inter-state (IGST)" if inter else "intra-state (CGST + SGST)"
                    add("TAX_SPLIT_MISMATCH", Severity.BLOCK,
                        f"{head.upper()} should be ₹{exp[head]:,.2f} for an {kind} supply, invoice shows ₹{getattr(inv, head):,.2f}.")
                    break

        expected_total = round(inv.taxable_total + inv.cgst + inv.sgst + inv.igst, 2)
        if abs(expected_total - inv.grand_total) > AMOUNT_TOLERANCE:
            add("GRAND_TOTAL_MISMATCH", Severity.BLOCK,
                f"Taxable + tax = ₹{expected_total:,.2f}, invoice total ₹{inv.grand_total:,.2f}.")

        return self._result(inv, ex)

    @staticmethod
    def _result(inv: Invoice, ex: list[ReconException]) -> ReconResult:
        low = sorted(k for k, v in inv.confidence.items() if v < CONFIDENCE_THRESHOLD)
        if any(e.severity == Severity.BLOCK for e in ex):
            status = "blocked"
        elif ex or low:
            status = "needs_review"
        else:
            status = "matched"
        return ReconResult(invoice_number=inv.invoice_number, status=status,
                           exceptions=ex, low_confidence_fields=low)
