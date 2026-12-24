"""GST helpers: GSTIN validation and tax split checks.

A GSTIN has 15 characters:
  2-digit state code + 10-character PAN + entity number + 'Z' + check character.
The check character is computed with a base-36 weighted checksum.
"""
from __future__ import annotations

import re

CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
VALID_RATES = {0.0, 0.25, 3.0, 5.0, 12.0, 18.0, 28.0}


def checksum_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        factor = 1 if i % 2 == 0 else 2
        product = CHARSET.index(ch) * factor
        total += product // 36 + product % 36
    return CHARSET[(36 - total % 36) % 36]


def is_valid_gstin(gstin: str) -> bool:
    gstin = (gstin or "").strip().upper()
    if not GSTIN_PATTERN.match(gstin):
        return False
    if not 1 <= int(gstin[:2]) <= 38:
        return False
    return checksum_char(gstin[:14]) == gstin[14]


def state_code(gstin: str) -> str:
    return gstin[:2]


def is_inter_state(vendor_gstin: str, buyer_gstin: str) -> bool:
    """Inter-state supplies carry IGST; intra-state supplies carry CGST + SGST."""
    return state_code(vendor_gstin) != state_code(buyer_gstin)


def expected_tax(taxable_by_rate: dict[float, float], inter_state: bool) -> dict[str, float]:
    tax = sum(value * rate / 100 for rate, value in taxable_by_rate.items())
    tax = round(tax, 2)
    if inter_state:
        return {"cgst": 0.0, "sgst": 0.0, "igst": tax}
    half = round(tax / 2, 2)
    return {"cgst": half, "sgst": half, "igst": 0.0}
