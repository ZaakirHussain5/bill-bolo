"""Price a WhatsApp draft with the counter's GST code. The model is not on this path.

Totals come from ``billing._totals``, which calls ``price_bill``: line and bill
discounts come off before tax, and GST is inclusive unless the draft says otherwise.
"""

from __future__ import annotations

from sqlalchemy import select

from app.billing import _totals, now_iso
from app.layout_settings import default_layout, loads_layout
from app.models import Bill, BillLine, Setting


def shop_layout(db) -> dict:
    """The saved bill layout. Prefer the anonymous shop, then any shop that set a name."""
    found: list[tuple[str, dict]] = []
    for row in db.scalars(select(Setting)).all():
        key = row.key or ""
        if key == "layout" or key.startswith("layout:"):
            found.append((key, loads_layout(row.value)))
    chosen = default_layout()
    for key, layout in found:
        if key == "layout":
            chosen = layout
            break
    else:
        if found:
            chosen = found[0][1]
    if not (chosen.get("businessName") or "").strip():
        for _key, layout in found:
            if (layout.get("businessName") or "").strip():
                chosen = layout
                break
    return chosen


def shop_state_value(db) -> str:
    """Shop state for IGST. The anonymous key, or the first signed-in shop that set one."""
    row = db.get(Setting, "shop_state")
    if row is not None and (row.value or "").strip():
        return row.value.strip()
    for row in db.scalars(select(Setting)).all():
        key = row.key or ""
        if key.startswith("shop_state:") and (row.value or "").strip():
            return row.value.strip()
    return ""


def tax_split_for(customer: dict | None, shop: str) -> str:
    """Same rule as ``resolved_tax_split``: another state means IGST."""
    buyer = (customer or {}).get("state") or ""
    if shop and buyer and shop != buyer:
        return "igst"
    return "cgst_sgst"


def price_lines(
    lines: list[dict],
    *,
    customer: dict | None = None,
    discount_kind: str = "",
    discount_value: str = "0",
    gst_mode: str = "inclusive",
) -> dict:
    """Price with ``billing._totals``. Discounts come off before tax. GST stays inclusive by default."""
    from app.db import SessionLocal

    kept = [line for line in lines if line.get("unit_price")]
    db = SessionLocal()
    try:
        split = tax_split_for(customer, shop_state_value(db))
    finally:
        db.close()
    bill = Bill(
        created_at=now_iso(),
        status="open",
        gst_mode=gst_mode or "inclusive",
        tax_split=split,
        discount_kind=discount_kind or "",
        discount_value=str(discount_value or "0"),
        customer_name=(customer or {}).get("name") or "",
        customer_phone=(customer or {}).get("phone") or "",
        customer_gstin=(customer or {}).get("gstin") or "",
        customer_state=(customer or {}).get("state") or "",
    )
    bill.lines = [
        BillLine(
            name=line["name"],
            name_hi=line.get("name_hi") or "",
            qty=str(line["qty"]),
            unit=line.get("unit") or "",
            unit_price=str(line["unit_price"]),
            gst_rate=str(line["gst_rate"]),
            heard=line.get("heard") or "",
            discount_kind=line.get("discount_kind") or "",
            discount_value=str(line.get("discount_value") or "0"),
            position=index,
        )
        for index, line in enumerate(kept, start=1)
    ]
    totals = _totals(bill)
    detailed = [{**line, **priced} for line, priced in zip(kept, totals["lines"])]
    return {"totals": totals, "lines": detailed}
