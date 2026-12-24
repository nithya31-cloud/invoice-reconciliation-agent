"""Persistence: invoices, exceptions and posted ledger entries.

Uses SQLAlchemy, so DATABASE_URL can point at PostgreSQL in production
(see docker-compose.yml) and defaults to a local SQLite file for development.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import (Column, DateTime, Float, Integer, String, Text,
                        create_engine, select)
from sqlalchemy.orm import Session, declarative_base
from sqlalchemy.pool import StaticPool

from .models import Invoice, ReconResult

Base = declarative_base()


class InvoiceRow(Base):
    __tablename__ = "invoices"
    id = Column(Integer, primary_key=True)
    invoice_number = Column(String(64), index=True)
    vendor_gstin = Column(String(15), index=True)
    po_number = Column(String(64))
    grand_total = Column(Float)
    status = Column(String(20), index=True)
    payload = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ExceptionRow(Base):
    __tablename__ = "exceptions"
    id = Column(Integer, primary_key=True)
    invoice_number = Column(String(64), index=True)
    code = Column(String(40))
    severity = Column(String(10))
    sku = Column(String(64), nullable=True)
    message = Column(Text)


class LedgerEntry(Base):
    """A simple accounts payable journal: debit purchases and GST input, credit the vendor."""
    __tablename__ = "ledger"
    id = Column(Integer, primary_key=True)
    invoice_number = Column(String(64), index=True)
    account = Column(String(40))
    debit = Column(Float, default=0.0)
    credit = Column(Float, default=0.0)


class Ledger:
    def __init__(self, url: str | None = None):
        url = url or os.getenv("DATABASE_URL", "sqlite:///recon.db")
        if url.endswith(":memory:"):
            # one shared connection, so every thread sees the same in-memory database
            self.engine = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
        else:
            self.engine = create_engine(url)
        Base.metadata.create_all(self.engine)

    def save(self, inv: Invoice, result: ReconResult) -> None:
        with Session(self.engine) as s:
            s.add(InvoiceRow(invoice_number=inv.invoice_number, vendor_gstin=inv.vendor_gstin,
                             po_number=inv.po_number, grand_total=inv.grand_total,
                             status=result.status, payload=inv.model_dump_json()))
            for e in result.exceptions:
                s.add(ExceptionRow(invoice_number=e.invoice_number, code=e.code,
                                   severity=e.severity.value, sku=e.sku, message=e.message))
            if result.status == "matched":
                tax = round(inv.cgst + inv.sgst + inv.igst, 2)
                s.add_all([
                    LedgerEntry(invoice_number=inv.invoice_number, account="Purchases", debit=inv.taxable_total),
                    LedgerEntry(invoice_number=inv.invoice_number, account="GST Input Credit", debit=tax),
                    LedgerEntry(invoice_number=inv.invoice_number, account=f"Vendor {inv.vendor_gstin}", credit=inv.grand_total),
                ])
            s.commit()

    def exceptions(self) -> list[dict]:
        with Session(self.engine) as s:
            rows = s.scalars(select(ExceptionRow)).all()
            return [{"invoice_number": r.invoice_number, "code": r.code, "severity": r.severity,
                     "sku": r.sku, "message": r.message} for r in rows]

    def trial_balance(self) -> dict[str, float]:
        with Session(self.engine) as s:
            rows = s.scalars(select(LedgerEntry)).all()
            return {"debit": round(sum(r.debit for r in rows), 2),
                    "credit": round(sum(r.credit for r in rows), 2)}
