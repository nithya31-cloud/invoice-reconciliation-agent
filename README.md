# Invoice Reconciliation Agent

An AI agent for **accounts payable**. It reads supplier tax invoices, extracts every field into structured JSON with Claude, runs a **3-way match** against purchase orders and goods receipts, checks **GST**, and posts clean invoices to a ledger. Anything doubtful goes to a person with a clear reason, never straight to payment.

![CI](https://github.com/nithya31-cloud/invoice-reconciliation-agent/actions/workflows/ci.yml/badge.svg)

## Why

Finance teams still key invoices in by hand and match them line by line against POs and warehouse receipts. Mistakes cost money: paying for goods that never arrived, paying the wrong price, or claiming input tax credit on a wrongly split invoice. This project automates the boring 80% and makes the other 20% easy to review.

## How it works

```
 invoice (PDF / text)
        │
        ▼
 ┌──────────────┐   forced tool call, JSON schema = Invoice model
 │  Extractor   │── Claude ──► structured invoice + confidence per field
 └──────┬───────┘   (offline rule parser when no API key)
        ▼
 ┌──────────────┐   PO lines  ◄── purchase_orders.json
 │   Matcher    │   received  ◄── goods_receipts.json
 └──────┬───────┘   GSTIN checksum, GST slab, CGST+SGST vs IGST, totals, duplicates
        ▼
  matched ──► ledger entries (Dr Purchases, Dr GST Input Credit, Cr Vendor)
  needs_review / blocked ──► exception queue with the reason
```

## Checks

| Code | What it catches | Severity |
|---|---|---|
| `DUPLICATE` | Same vendor and invoice number seen before | block |
| `GSTIN_INVALID` | GSTIN fails format, state code or checksum | block |
| `PO_NOT_FOUND`, `VENDOR_MISMATCH`, `ITEM_NOT_ON_PO` | Invoice does not belong to a valid PO | block |
| `QTY_EXCEEDS_RECEIPT` | Billed for more than the warehouse received | block |
| `PRICE_VARIANCE` | Unit price more than 2% away from the PO | review |
| `GST_RATE_MISMATCH`, `GST_RATE_INVALID` | Wrong rate, or not a GST slab | block |
| `TAX_SPLIT_MISMATCH` | CGST + SGST charged on an inter-state supply, or the reverse | block |
| `TAXABLE_TOTAL_MISMATCH`, `GRAND_TOTAL_MISMATCH` | Lines or totals do not add up | block |
| low confidence | Claude was unsure about a field (below 0.85) | review |

## Run it

```bash
pip install -r requirements.txt
python scripts/make_sample_data.py        # sample POs, goods receipts and 8 invoices
python -m app.cli data/invoices           # reconcile the folder
python eval/evaluate.py                   # field-level extraction accuracy
pytest -q                                 # 13 tests
uvicorn app.api:app --reload              # API docs at http://localhost:8000/docs
```

Set `ANTHROPIC_API_KEY` (see `.env.example`) to extract with Claude, including from PDFs. Without a key it uses a rule parser for the sample layout, so tests and CI run offline.

With PostgreSQL: `docker compose up --build`.

### Sample output

```
[OK    ] SMS/26/0412    01_SMS-26-0412.txt
[OK    ] BPC-7781       02_BPC-7781.txt
[OK    ] DE/INV/2290    03_DE-INV-2290.txt
[REVIEW] SMS/26/0419    04_SMS-26-0419.txt
          - PRICE_VARIANCE (STL-SHT-02): Billed ₹2,290.00, PO price ₹2,150.00.
[BLOCK ] DE/INV/2301    05_DE-INV-2301.txt
          - QTY_EXCEEDS_RECEIPT (MCB-32A): Billed 40, received 25.
[BLOCK ] BPC-7790       06_BPC-7790.txt
          - GST_RATE_MISMATCH (TAPE-48): Invoice rate 12%, PO rate 18%.
[BLOCK ] DE/INV/2290    07_DE-INV-2290.txt
          - DUPLICATE: Invoice already processed for this vendor.
[BLOCK ] SMS/26/0425    08_SMS-26-0425.txt
          - TAX_SPLIT_MISMATCH: CGST should be ₹0.00 for an inter-state (IGST) supply, invoice shows ₹5,760.00.

8 invoices: 3 matched, 1 need review, 4 blocked
Ledger posted: debit ₹265,668.00 = credit ₹265,668.00
```

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/invoices` | Upload a PDF or text invoice, get the reconciliation result |
| `GET` | `/exceptions` | Exception queue for the finance team |
| `GET` | `/ledger/trial-balance` | Debit and credit totals of posted entries |
| `GET` | `/health` | Status and which extractor is active |

## Project layout

```
app/
  models.py      Pydantic models: Invoice, PurchaseOrder, GoodsReceipt, results
  extractor.py   Claude tool-calling extractor and offline rule parser
  gst.py         GSTIN checksum, state codes, CGST/SGST vs IGST
  matcher.py     3-way match and all checks
  ledger.py      SQLAlchemy storage and journal entries (SQLite or PostgreSQL)
  pipeline.py    extract → match → save
  api.py         FastAPI endpoints
  cli.py         folder report
eval/evaluate.py   extraction accuracy against labelled invoices
scripts/           sample data generator
tests/             pytest suite
```

## What I would add next

- Vendor master and payment terms, so the agent can also schedule payments
- GSTR-2B reconciliation: compare booked input credit with what vendors filed
- A small review UI for the exception queue
- Connectors for Tally, Zoho Books and SAP

## Tech

Python · FastAPI · Pydantic · Claude API (tool calling, structured outputs) · SQLAlchemy · PostgreSQL · pypdf · pytest · Docker · GitHub Actions
