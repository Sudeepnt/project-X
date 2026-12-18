"""India's GST on an invoice: which state supplies, which receives, and so which taxes are charged.

Within one state the tax is split in two halves, CGST and SGST (UTGST in a union territory without a legislature).
Between states, and to a customer abroad, it is IGST, whole. The place of supply of a service is where the customer
is; when the customer's address is not on record it is where the supplier is (IGST Act, section 12(2)).

A GSTIN is 15 characters: the state's two-digit code, the PAN, an entity number, "Z" and a check character.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# GST state code → (name, the short code accounting apps use for the place of supply)
STATES: dict[str, tuple[str, str]] = {
    "01": ("Jammu and Kashmir", "JK"),
    "02": ("Himachal Pradesh", "HP"),
    "03": ("Punjab", "PB"),
    "04": ("Chandigarh", "CH"),
    "05": ("Uttarakhand", "UK"),
    "06": ("Haryana", "HR"),
    "07": ("Delhi", "DL"),
    "08": ("Rajasthan", "RJ"),
    "09": ("Uttar Pradesh", "UP"),
    "10": ("Bihar", "BR"),
    "11": ("Sikkim", "SK"),
    "12": ("Arunachal Pradesh", "AR"),
    "13": ("Nagaland", "NL"),
    "14": ("Manipur", "MN"),
    "15": ("Mizoram", "MZ"),
    "16": ("Tripura", "TR"),
    "17": ("Meghalaya", "ML"),
    "18": ("Assam", "AS"),
    "19": ("West Bengal", "WB"),
    "20": ("Jharkhand", "JH"),
    "21": ("Odisha", "OR"),
    "22": ("Chhattisgarh", "CG"),
    "23": ("Madhya Pradesh", "MP"),
    "24": ("Gujarat", "GJ"),
    "26": ("Dadra and Nagar Haveli and Daman and Diu", "DN"),
    "27": ("Maharashtra", "MH"),
    "29": ("Karnataka", "KA"),
    "30": ("Goa", "GA"),
    "31": ("Lakshadweep", "LD"),
    "32": ("Kerala", "KL"),
    "33": ("Tamil Nadu", "TN"),
    "34": ("Puducherry", "PY"),
    "35": ("Andaman and Nicobar Islands", "AN"),
    "36": ("Telangana", "TS"),
    "37": ("Andhra Pradesh", "AP"),
    "38": ("Ladakh", "LA"),
    "97": ("Other Territory", "OT"),
}
# Union territories without a legislature charge UTGST where a state charges SGST.
UTGST = frozenset({"04", "26", "31", "35", "38"})

_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_SHAPE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def check_char(first14: str) -> str:
    total = 0
    for i, c in enumerate(first14):
        v = _CHARS.index(c) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return _CHARS[(36 - total % 36) % 36]


def valid_gstin(gstin: str) -> bool:
    g = gstin.strip().upper()
    return bool(_SHAPE.match(g)) and g[:2] in STATES and check_char(g[:14]) == g[14]


def state_of(gstin: str | None) -> str | None:
    return gstin.strip().upper()[:2] if gstin and valid_gstin(gstin) else None


def label(state: str | None) -> str | None:
    return f"{state}-{STATES[state][0]}" if state in STATES else None


@dataclass(frozen=True)
class Supply:
    place: str | None  # the GST state code of the place of supply; None for a customer abroad
    interstate: bool
    lines: list[dict[str, object]]  # [{"name": "CGST", "rate_bp": 900, "minor": 4500}, …]


def supply(
    seller_state: str | None, buyer_country: str | None, buyer_state: str | None, rate_bp: int, tax_minor: int
) -> Supply:
    """Where the service is supplied, and the taxes that make up `tax_minor`."""
    abroad = bool(buyer_country) and buyer_country != "IN"
    place = None if abroad else (buyer_state or seller_state)
    interstate = abroad or (place is not None and seller_state is not None and place != seller_state)
    if tax_minor <= 0:
        return Supply(place, interstate, [])
    if interstate:
        return Supply(place, True, [{"name": "IGST", "rate_bp": rate_bp, "minor": tax_minor}])
    half = tax_minor // 2
    local = "UTGST" if seller_state in UTGST else "SGST"
    return Supply(
        place,
        False,
        [
            {"name": "CGST", "rate_bp": rate_bp / 2, "minor": half},
            {"name": local, "rate_bp": rate_bp / 2, "minor": tax_minor - half},
        ],
    )
