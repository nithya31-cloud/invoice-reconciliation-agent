"""REST API.

Run:  uvicorn app.api:app --reload
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import io

from fastapi import FastAPI, File, HTTPException, UploadFile
from pypdf import PdfReader

from .models import ReconResult
from .pipeline import Pipeline

app = FastAPI(title="Invoice Reconciliation Agent", version="1.0.0")
pipeline = Pipeline()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "extractor": type(pipeline.extractor).__name__}


@app.post("/invoices", response_model=ReconResult)
async def upload_invoice(file: UploadFile = File(...)) -> ReconResult:
    raw = await file.read()
    name = (file.filename or "").lower()
    try:
        if name.endswith(".pdf"):
            text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)
        else:
            text = raw.decode("utf-8")
        return pipeline.process_text(text)
    except Exception as exc:  # surface extraction problems as a clean 422
        raise HTTPException(status_code=422, detail=f"Could not process invoice: {exc}") from exc


@app.get("/exceptions")
def list_exceptions() -> list[dict]:
    return pipeline.ledger.exceptions()


@app.get("/ledger/trial-balance")
def trial_balance() -> dict:
    return pipeline.ledger.trial_balance()
