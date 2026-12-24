"""Generate the sample purchase orders, goods receipts and invoices in data/.

Each invoice is built from a clean template, then some get one deliberate problem
so the matcher has realistic exceptions to catch. data/labels.json stores the true
field values, used by eval/evaluate.py to measure extraction accuracy.

Run: python scripts/make_sample_data.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.gst import checksum_char  # noqa: E402

DATA = ROOT / "data"


def gstin(state: str, pan: str) -> str:
    first14 = f"{state}{pan}1Z"
    return first14 + checksum_char(first14)


BUYER = gstin("29", "AABCN1234F")  # Karnataka
VENDORS = {
    "Sri Murugan Steel Traders": gstin("33", "AAFCS4321K"),   # Tamil Nadu, inter-state
    "Bengaluru Packaging Co": gstin("29", "AAGCB7788L"),      # Karnataka, intra-state
    "Deccan Electricals": gstin("36", "AAHCD5566M"),          # Telangana, inter-state
}

POS = [
    {"po_number": "PO-2026-101", "vendor": "Sri Murugan Steel Traders",
     "lines": [("STL-ROD-12", 200, 640.0, 18), ("STL-SHT-02", 50, 2150.0, 18)]},
    {"po_number": "PO-2026-102", "vendor": "Bengaluru Packaging Co",
     "lines": [("BOX-CRG-L", 1000, 38.5, 12), ("TAPE-48", 300, 42.0, 18)]},
    {"po_number": "PO-2026-103", "vendor": "Deccan Electricals",
     "lines": [("CBL-4SQ", 500, 96.0, 18), ("MCB-32A", 40, 410.0, 18)]},
]

# (invoice no, po, date, lines [(sku, qty, price, rate)], problem)
INVOICES = [
    ("SMS/26/0412", "PO-2026-101", "2026-11-04", [("STL-ROD-12", 200, 640.0, 18)], None),
    ("BPC-7781", "PO-2026-102", "2026-11-06", [("BOX-CRG-L", 1000, 38.5, 12), ("TAPE-48", 300, 42.0, 18)], None),
    ("DE/INV/2290", "PO-2026-103", "2026-11-08", [("CBL-4SQ", 500, 96.0, 18)], None),
    ("SMS/26/0419", "PO-2026-101", "2026-11-12", [("STL-SHT-02", 50, 2290.0, 18)], "price"),
    ("DE/INV/2301", "PO-2026-103", "2026-11-14", [("MCB-32A", 40, 410.0, 18)], "qty"),
    ("BPC-7790", "PO-2026-102", "2026-11-15", [("TAPE-48", 120, 42.0, 12)], "rate"),
    ("DE/INV/2290", "PO-2026-103", "2026-11-16", [("CBL-4SQ", 500, 96.0, 18)], "duplicate"),
    ("SMS/26/0425", "PO-2026-101", "2026-11-20", [("STL-ROD-12", 100, 640.0, 18)], "split"),
]

# What actually arrived at the warehouse.
GRNS = [
    {"grn_number": "GRN-5501", "po_number": "PO-2026-101", "lines": [("STL-ROD-12", 300), ("STL-SHT-02", 50)]},
    {"grn_number": "GRN-5502", "po_number": "PO-2026-102", "lines": [("BOX-CRG-L", 1000), ("TAPE-48", 300)]},
    {"grn_number": "GRN-5503", "po_number": "PO-2026-103", "lines": [("CBL-4SQ", 500), ("MCB-32A", 25)]},
]


def main() -> None:
    (DATA / "invoices").mkdir(parents=True, exist_ok=True)
    po_vendor = {}
    pos_json = []
    for po in POS:
        g = VENDORS[po["vendor"]]
        po_vendor[po["po_number"]] = po["vendor"]
        pos_json.append({"po_number": po["po_number"], "vendor_gstin": g,
                         "lines": [{"sku": s, "quantity": q, "unit_price": p, "gst_rate": r}
                                   for s, q, p, r in po["lines"]]})
    (DATA / "purchase_orders.json").write_text(json.dumps(pos_json, indent=2))
    (DATA / "goods_receipts.json").write_text(json.dumps(
        [{"grn_number": g["grn_number"], "po_number": g["po_number"],
          "lines": [{"sku": s, "quantity_received": q} for s, q in g["lines"]]} for g in GRNS], indent=2))

    labels = {}
    for idx, (no, po, dt, lines, problem) in enumerate(INVOICES, 1):
        vendor = po_vendor[po]
        vg = VENDORS[vendor]
        taxable = round(sum(q * p for _, q, p, _ in lines), 2)
        tax = round(sum(q * p * r / 100 for _, q, p, r in lines), 2)
        inter = vg[:2] != BUYER[:2]
        cgst = sgst = igst = 0.0
        if inter:
            igst = tax
        else:
            cgst = sgst = round(tax / 2, 2)
        if problem == "split":  # vendor wrongly charged CGST + SGST on an inter-state supply
            cgst = sgst = round(tax / 2, 2)
            igst = 0.0
        total = round(taxable + cgst + sgst + igst, 2)

        rows = "\n".join(f"{s} | {d} | {q} | {p:,.2f} | {r}%"
                         for (s, q, p, r), d in zip(lines, [s.replace("-", " ").title() for s, *_ in lines]))
        text = f"""TAX INVOICE
Vendor: {vendor}
Vendor GSTIN: {vg}
Buyer: Nova Components Pvt Ltd
Buyer GSTIN: {BUYER}
Invoice No: {no}
Invoice Date: {dt}
PO No: {po}

SKU | Description | Qty | Unit Price | GST
{rows}

Taxable Total: {taxable:,.2f}
CGST: {cgst:,.2f}
SGST: {sgst:,.2f}
IGST: {igst:,.2f}
Grand Total: {total:,.2f}
"""
        fname = f"{idx:02d}_{no.replace('/', '-')}.txt"
        (DATA / "invoices" / fname).write_text(text)
        labels[fname] = {"invoice_number": no, "invoice_date": dt, "vendor_gstin": vg,
                         "buyer_gstin": BUYER, "po_number": po, "taxable_total": taxable,
                         "cgst": cgst, "sgst": sgst, "igst": igst, "grand_total": total,
                         "expected_problem": problem}
    (DATA / "labels.json").write_text(json.dumps(labels, indent=2))
    print(f"Wrote {len(INVOICES)} invoices, {len(POS)} POs and {len(GRNS)} goods receipts to {DATA}")


if __name__ == "__main__":
    main()
