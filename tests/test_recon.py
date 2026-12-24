import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import gst
from app.extractor import RuleExtractor, read_text
from app.ledger import Ledger
from app.pipeline import Pipeline

ROOT = Path(__file__).resolve().parent.parent
LABELS = json.loads((ROOT / "data" / "labels.json").read_text())


# ------------------------------------------------------------------ GST
def test_valid_gstins_pass_checksum():
    for truth in LABELS.values():
        assert gst.is_valid_gstin(truth["vendor_gstin"])
        assert gst.is_valid_gstin(truth["buyer_gstin"])


@pytest.mark.parametrize("bad", ["", "29AABCN1234F1Z", "99AABCN1234F1Z5", "29aabcn1234f1zX"])
def test_invalid_gstins_fail(bad):
    assert not gst.is_valid_gstin(bad)


def test_one_wrong_character_breaks_checksum():
    good = next(iter(LABELS.values()))["buyer_gstin"]
    bad = good[:14] + ("A" if good[14] != "A" else "B")
    assert not gst.is_valid_gstin(bad)


def test_tax_split_intra_vs_inter_state():
    assert gst.expected_tax({18.0: 1000}, inter_state=True) == {"cgst": 0.0, "sgst": 0.0, "igst": 180.0}
    assert gst.expected_tax({18.0: 1000}, inter_state=False) == {"cgst": 90.0, "sgst": 90.0, "igst": 0.0}


# ------------------------------------------------------------ extraction
def test_rule_extractor_reads_every_labelled_field():
    ex = RuleExtractor()
    for fname, truth in LABELS.items():
        inv = ex.extract(read_text(ROOT / "data" / "invoices" / fname))
        assert inv.invoice_number == truth["invoice_number"]
        assert inv.vendor_gstin == truth["vendor_gstin"]
        assert inv.grand_total == pytest.approx(truth["grand_total"])


# ------------------------------------------------------------ 3-way match
@pytest.fixture()
def results():
    p = Pipeline(extractor=RuleExtractor(), ledger=Ledger("sqlite:///:memory:"))
    out = {}
    for fname in sorted(LABELS):
        out[fname] = p.process_file(ROOT / "data" / "invoices" / fname)
    return out, p


EXPECTED_CODE = {"price": "PRICE_VARIANCE", "qty": "QTY_EXCEEDS_RECEIPT", "rate": "GST_RATE_MISMATCH",
                 "duplicate": "DUPLICATE", "split": "TAX_SPLIT_MISMATCH"}


def test_clean_invoices_match_and_problems_are_caught(results):
    out, _ = results
    for fname, truth in LABELS.items():
        codes = {e.code for e in out[fname].exceptions}
        problem = truth["expected_problem"]
        if problem is None:
            assert out[fname].status == "matched", (fname, codes)
        else:
            assert EXPECTED_CODE[problem] in codes, (fname, codes)


def test_price_variance_is_review_not_block(results):
    out, _ = results
    price = next(f for f, t in LABELS.items() if t["expected_problem"] == "price")
    assert out[price].status == "needs_review"


def test_ledger_balances(results):
    _, p = results
    tb = p.ledger.trial_balance()
    assert tb["debit"] == pytest.approx(tb["credit"])
    assert tb["debit"] > 0


def test_low_confidence_goes_to_review():
    p = Pipeline(extractor=RuleExtractor(), ledger=Ledger("sqlite:///:memory:"))
    fname = next(f for f, t in LABELS.items() if t["expected_problem"] is None)
    inv = RuleExtractor().extract(read_text(ROOT / "data" / "invoices" / fname))
    inv.confidence["grand_total"] = 0.4
    result = p.matcher.reconcile(inv)
    assert result.status == "needs_review"
    assert result.low_confidence_fields == ["grand_total"]


# ------------------------------------------------------------------- API
def test_api_upload_and_exceptions():
    from app import api
    api.pipeline = Pipeline(extractor=RuleExtractor(), ledger=Ledger("sqlite:///:memory:"))
    client = TestClient(api.app)
    assert client.get("/health").json()["status"] == "ok"
    fname = next(f for f, t in LABELS.items() if t["expected_problem"] == "qty")
    with open(ROOT / "data" / "invoices" / fname, "rb") as fh:
        r = client.post("/invoices", files={"file": (fname, fh, "text/plain")})
    assert r.status_code == 200
    assert r.json()["status"] == "blocked"
    assert any(e["code"] == "QTY_EXCEEDS_RECEIPT" for e in client.get("/exceptions").json())
