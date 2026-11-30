"""GST maths. Catalogue prices are GST-inclusive. The model never does this."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

TWOPLACES = Decimal("0.01")
RUPEE = Decimal("1")
QTY_PLACES = Decimal("0.001")


def D(value: Decimal | int | str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def money(value: Decimal) -> Decimal:
    return D(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def qty_dec(value: Decimal) -> Decimal:
    return D(value).quantize(QTY_PLACES, rounding=ROUND_HALF_UP)


def money_str(value: Decimal) -> str:
    return f"{money(value):.2f}"


def qty_str(value: Decimal) -> str:
    q = qty_dec(value)
    text = f"{q:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def line_amounts(qty: Decimal, unit_price: Decimal, gst_rate: Decimal) -> dict[str, Decimal]:
    """Split one GST-inclusive line.

    gross = qty × price, rounded to the paisa.
    taxable = gross × 100 / (100 + rate), rounded half up.
    tax = gross − taxable, so taxable + tax = gross exactly.
    CGST is half the tax (half up); SGST is the remainder, so CGST + SGST = tax.
    """
    gross = money(D(qty) * D(unit_price))
    rate = D(gst_rate)
    if rate == 0:
        taxable = gross
        tax = Decimal("0.00")
    else:
        taxable = money(gross * Decimal(100) / (Decimal(100) + rate))
        tax = money(gross - taxable)
    cgst = money(tax / 2)
    sgst = money(tax - cgst)
    return {
        "gross": gross,
        "taxable": taxable,
        "tax": tax,
        "cgst": cgst,
        "sgst": sgst,
    }


def price_bill(lines: list[dict]) -> dict:
    """lines: qty, unit_price, gst_rate as Decimal. Returns bill totals."""
    priced = []
    for line in lines:
        amounts = line_amounts(line["qty"], line["unit_price"], line["gst_rate"])
        priced.append({**line, **amounts})

    def _sum(key: str) -> Decimal:
        return money(sum((row[key] for row in priced), Decimal("0.00")))

    gross_total = _sum("gross")
    taxable_total = _sum("taxable")
    cgst_total = _sum("cgst")
    sgst_total = _sum("sgst")
    payable = gross_total.quantize(RUPEE, rounding=ROUND_HALF_UP)
    round_off = money(payable - gross_total)

    by_rate: dict[str, dict[str, Decimal]] = {}
    for row in priced:
        key = money_str(D(row["gst_rate"]))
        bucket = by_rate.setdefault(
            key,
            {
                "rate": money(D(row["gst_rate"])),
                "taxable": Decimal("0.00"),
                "cgst": Decimal("0.00"),
                "sgst": Decimal("0.00"),
                "gross": Decimal("0.00"),
            },
        )
        for field in ("taxable", "cgst", "sgst", "gross"):
            bucket[field] = money(bucket[field] + row[field])

    breakup = [by_rate[k] for k in sorted(by_rate, key=lambda s: D(s))]
    return {
        "lines": priced,
        "taxable_total": taxable_total,
        "cgst_total": cgst_total,
        "sgst_total": sgst_total,
        "gross_total": gross_total,
        "round_off": round_off,
        "payable": payable,
        "breakup": breakup,
    }


def rupee_speech(payable: Decimal, lang: str | None = None) -> str:
    from app.i18n import t

    n = int(D(payable).quantize(RUPEE, rounding=ROUND_HALF_UP))
    return t("total", lang, n=n)
