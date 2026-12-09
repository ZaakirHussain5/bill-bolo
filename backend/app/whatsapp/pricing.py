"""Price a draft with the existing GST code. The model is not on this path."""

from __future__ import annotations

from app.billing import _totals, now_iso
from app.gst import D, line_amounts
from app.models import Bill, BillLine


def price_lines(lines: list[dict]) -> dict:
    """``line_amounts`` per line, then ``billing._totals`` (which calls ``price_bill``)."""
    kept = [line for line in lines if line.get("unit_price")]
    detailed: list[dict] = []
    objects: list[BillLine] = []
    for index, line in enumerate(kept, start=1):
        amounts = line_amounts(D(line["qty"]), D(line["unit_price"]), D(line["gst_rate"]))
        detailed.append({**line, **amounts})
        objects.append(
            BillLine(
                name=line["name"],
                name_hi=line.get("name_hi") or "",
                qty=str(line["qty"]),
                unit=line.get("unit") or "",
                unit_price=str(line["unit_price"]),
                gst_rate=str(line["gst_rate"]),
                heard=line.get("heard") or "",
                position=index,
            )
        )
    bill = Bill(created_at=now_iso(), status="open")
    bill.lines = objects
    return {"totals": _totals(bill), "lines": detailed}
