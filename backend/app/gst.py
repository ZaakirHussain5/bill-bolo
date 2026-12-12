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
    CGST = SGST = half of the GST in the price, each rounded half up, so the two
    halves are always equal. taxable = gross − CGST − SGST, so the three add back
    to gross exactly; an odd paisa sits in the taxable value, not in one tax.
    """
    gross = money(D(qty) * D(unit_price))
    rate = D(gst_rate)
    if rate == 0:
        taxable = gross
        tax = Decimal("0.00")
        half = Decimal("0.00")
    else:
        exact_taxable = gross * Decimal(100) / (Decimal(100) + rate)
        half = money(exact_taxable * rate / Decimal(200))
        tax = money(half * 2)
        taxable = money(gross - tax)
    cgst = half
    sgst = half
    return {
        "gross": gross,
        "taxable": taxable,
        "tax": tax,
        "cgst": cgst,
        "sgst": sgst,
    }


def apply_discount(amount: Decimal, kind: str, value: Decimal | int | str) -> tuple[Decimal, Decimal]:
    """Discount taken off ``amount`` before tax. Returns (net, discount), both to the paisa.

    ``kind`` is ``""``, ``"percent"`` or ``"flat"``. A flat discount cannot exceed the amount.
    A percent discount is capped at 100. Empty kind is no discount.
    """
    amount = money(amount)
    if kind == "percent":
        pct = D(value)
        if pct < 0:
            pct = Decimal(0)
        if pct > 100:
            pct = Decimal(100)
        discount = money(amount * pct / Decimal(100))
    elif kind == "flat":
        raw = D(value)
        if raw < 0:
            raw = Decimal(0)
        discount = money(min(raw, amount))
    else:
        discount = Decimal("0.00")
    return money(amount - discount), discount


def allocate(amount: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split ``amount`` across ``weights`` in proportion. The parts sum to ``amount`` exactly.

    No part exceeds its weight. An empty or zero weight list yields zeros.
    """
    amount = money(amount)
    shares = [Decimal("0.00")] * len(weights)
    total = money(sum((money(weight) for weight in weights), Decimal("0.00")))
    if amount <= 0 or total <= 0 or not weights:
        return shares
    running = Decimal("0.00")
    for index, weight in enumerate(weights):
        weight = money(weight)
        if index == len(weights) - 1:
            share = money(amount - running)
        else:
            share = money(amount * weight / total)
            running = money(running + share)
        if share > weight:
            share = weight
        if share < 0:
            share = Decimal("0.00")
        shares[index] = share
    gap = money(amount - sum(shares, Decimal("0.00")))
    if gap != 0:
        for index in range(len(shares) - 1, -1, -1):
            room = money(weights[index] - shares[index]) if gap > 0 else shares[index]
            if room <= 0:
                continue
            take = min(room, abs(gap))
            shares[index] = money(shares[index] + take if gap > 0 else shares[index] - take)
            gap = money(gap - take if gap > 0 else gap + take)
            if gap == 0:
                break
    return shares


def split_tax(amount: Decimal, gst_rate: Decimal | int | str, *, mode: str = "inclusive", tax_split: str = "cgst_sgst") -> dict[str, Decimal]:
    """Turn a post-discount amount into taxable value and GST.

    Inclusive (the catalogue default): ``amount`` already contains GST.
    Exclusive: ``amount`` is the taxable value and GST is added on top.
    ``tax_split`` ``igst`` puts the whole tax in IGST. Otherwise CGST and SGST are each half
    the rate on the taxable value, rounded half up on their own, so they are always equal.
    Inclusive keeps the price (gross) fixed and lets the taxable value absorb the odd paisa;
    exclusive keeps the taxable value fixed and the gross is taxable + CGST + SGST.
    """
    rate = D(gst_rate)
    split_halves = tax_split != "igst" and rate != 0
    if mode == "exclusive":
        taxable = money(amount)
        if not rate:
            tax = Decimal("0.00")
        elif split_halves:
            tax = money(money(taxable * rate / Decimal(200)) * 2)
        else:
            tax = money(taxable * rate / Decimal(100))
        gross = money(taxable + tax)
    else:
        gross = money(amount)
        if rate == 0:
            taxable = gross
            tax = Decimal("0.00")
        elif split_halves:
            exact_taxable = gross * Decimal(100) / (Decimal(100) + rate)
            tax = money(money(exact_taxable * rate / Decimal(200)) * 2)
            taxable = money(gross - tax)
        else:
            taxable = money(gross * Decimal(100) / (Decimal(100) + rate))
            tax = money(gross - taxable)
    if tax_split == "igst":
        cgst = Decimal("0.00")
        sgst = Decimal("0.00")
        igst = tax
    else:
        cgst = money(tax / 2)
        sgst = cgst
        igst = Decimal("0.00")
    return {"gross": gross, "taxable": taxable, "tax": tax, "cgst": cgst, "sgst": sgst, "igst": igst}


def price_bill(
    lines: list[dict],
    *,
    discount_kind: str = "",
    discount_value: Decimal | int | str = 0,
    gst_mode: str = "inclusive",
    tax_split: str = "cgst_sgst",
    round_rupee: bool = True,
) -> dict:
    """Price a bill.

    Line discounts, then the bill discount, come off before tax.
    With no discount, inclusive GST and a CGST/SGST split, the figures match
    the original ``line_amounts`` rules. ``round_rupee`` (the default) rounds
    the payable half-up to the rupee.
    """
    mode = gst_mode if gst_mode in {"inclusive", "exclusive"} else "inclusive"
    split = tax_split if tax_split in {"cgst_sgst", "igst"} else "cgst_sgst"
    bases: list[Decimal] = []
    nets: list[Decimal] = []
    line_discounts: list[Decimal] = []
    for line in lines:
        base = money(D(line["qty"]) * D(line["unit_price"]))
        net, discount = apply_discount(base, str(line.get("discount_kind") or ""), line.get("discount_value") or 0)
        bases.append(base)
        nets.append(net)
        line_discounts.append(discount)

    subtotal = money(sum(bases, Decimal("0.00")))
    after_lines = money(sum(nets, Decimal("0.00")))
    _, bill_discount = apply_discount(after_lines, discount_kind, discount_value)
    shares = allocate(bill_discount, nets)

    priced = []
    for line, base, net, line_discount, share in zip(lines, bases, nets, line_discounts, shares):
        discounted = money(net - share)
        amounts = split_tax(discounted, line["gst_rate"], mode=mode, tax_split=split)
        priced.append(
            {
                **line,
                **amounts,
                "base": base,
                "line_discount": line_discount,
                "bill_discount": share,
                "discount": money(line_discount + share),
            }
        )

    def _sum(key: str) -> Decimal:
        return money(sum((row[key] for row in priced), Decimal("0.00")))

    gross_total = _sum("gross")
    taxable_total = _sum("taxable")
    cgst_total = _sum("cgst")
    sgst_total = _sum("sgst")
    igst_total = _sum("igst")
    line_discount_total = money(sum(line_discounts, Decimal("0.00")))
    bill_discount_total = money(sum(shares, Decimal("0.00")))
    discount_total = money(line_discount_total + bill_discount_total)
    if round_rupee:
        payable = gross_total.quantize(RUPEE, rounding=ROUND_HALF_UP)
        round_off = money(payable - gross_total)
    else:
        payable = gross_total
        round_off = Decimal("0.00")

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
                "igst": Decimal("0.00"),
                "gross": Decimal("0.00"),
            },
        )
        for field in ("taxable", "cgst", "sgst", "igst", "gross"):
            bucket[field] = money(bucket[field] + row[field])

    breakup = [by_rate[k] for k in sorted(by_rate, key=lambda s: D(s))]
    return {
        "lines": priced,
        "subtotal": subtotal,
        "line_discount_total": line_discount_total,
        "bill_discount": bill_discount_total,
        "discount_total": discount_total,
        "taxable_total": taxable_total,
        "cgst_total": cgst_total,
        "sgst_total": sgst_total,
        "igst_total": igst_total,
        "gross_total": gross_total,
        "round_off": round_off,
        "payable": payable,
        "gst_mode": mode,
        "tax_split": split,
        "breakup": breakup,
    }


def rupee_speech(payable: Decimal, lang: str | None = None) -> str:
    from app.i18n import t

    n = int(D(payable).quantize(RUPEE, rounding=ROUND_HALF_UP))
    return t("total", lang, n=n)
