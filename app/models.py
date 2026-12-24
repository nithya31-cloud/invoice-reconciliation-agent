"""Domain models shared by the extractor, matcher and API."""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    sku: str = Field(description="Item code as printed on the document")
    description: str = ""
    quantity: float
    unit_price: float
    gst_rate: float = Field(description="GST rate in percent, e.g. 18")

    @property
    def taxable_value(self) -> float:
        return round(self.quantity * self.unit_price, 2)


class Invoice(BaseModel):
    invoice_number: str
    invoice_date: date
    vendor_name: str
    vendor_gstin: str
    buyer_gstin: str
    po_number: str
    line_items: list[LineItem]
    taxable_total: float
    cgst: float = 0.0
    sgst: float = 0.0
    igst: float = 0.0
    grand_total: float
    # Confidence (0 to 1) per field, filled in by the extractor.
    confidence: dict[str, float] = Field(default_factory=dict)


class POLine(BaseModel):
    sku: str
    quantity: float
    unit_price: float
    gst_rate: float


class PurchaseOrder(BaseModel):
    po_number: str
    vendor_gstin: str
    lines: list[POLine]


class GRNLine(BaseModel):
    sku: str
    quantity_received: float


class GoodsReceipt(BaseModel):
    grn_number: str
    po_number: str
    lines: list[GRNLine]


class Severity(str, Enum):
    BLOCK = "block"      # must be fixed before posting
    REVIEW = "review"    # a person should look at it


class ReconException(BaseModel):
    invoice_number: str
    code: str
    severity: Severity
    message: str
    sku: Optional[str] = None


class ReconResult(BaseModel):
    invoice_number: str
    status: str  # "matched", "needs_review" or "blocked"
    exceptions: list[ReconException] = Field(default_factory=list)
    low_confidence_fields: list[str] = Field(default_factory=list)
