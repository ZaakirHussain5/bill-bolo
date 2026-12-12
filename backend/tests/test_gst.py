from decimal import Decimal

from app.gst import line_amounts, price_bill


def test_inclusive_line_adds_back():
    atta = line_amounts(Decimal("2"), Decimal("42"), Decimal("5"))
    assert atta["gross"] == Decimal("84.00")
    assert atta["taxable"] == Decimal("80.00")
    assert atta["cgst"] == Decimal("2.00")
    assert atta["sgst"] == Decimal("2.00")
    assert atta["taxable"] + atta["cgst"] + atta["sgst"] == atta["gross"]

    parle = line_amounts(Decimal("1"), Decimal("10"), Decimal("18"))
    assert parle["gross"] == Decimal("10.00")
    # CGST and SGST are equal halves, each rounded; the odd paisa stays in taxable.
    assert parle["taxable"] == Decimal("8.48")
    assert parle["tax"] == Decimal("1.52")
    assert parle["cgst"] == Decimal("0.76")
    assert parle["sgst"] == Decimal("0.76")
    assert parle["taxable"] + parle["cgst"] + parle["sgst"] == parle["gross"]

    milk = line_amounts(Decimal("2"), Decimal("28"), Decimal("5"))
    assert milk["gross"] == Decimal("56.00")
    assert milk["taxable"] == Decimal("53.34")
    assert milk["cgst"] == milk["sgst"] == Decimal("1.33")
    assert milk["cgst"] + milk["sgst"] == milk["tax"]
    assert milk["taxable"] + milk["tax"] == milk["gross"]


def test_zero_rated_and_round_off():
    eggs = line_amounts(Decimal("3"), Decimal("7"), Decimal("0"))
    assert eggs["gross"] == Decimal("21.00")
    assert eggs["tax"] == Decimal("0.00")

    down = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("10.40"), "gst_rate": Decimal("0")}]
    )
    assert down["payable"] == Decimal("10")
    assert down["round_off"] == Decimal("-0.40")

    up = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("10.50"), "gst_rate": Decimal("0")}]
    )
    assert up["payable"] == Decimal("11")
    assert up["round_off"] == Decimal("0.50")


def test_breakup_sums_match_totals():
    bill = price_bill(
        [
            {"qty": Decimal("2"), "unit_price": Decimal("42"), "gst_rate": Decimal("5")},
            {"qty": Decimal("1"), "unit_price": Decimal("10"), "gst_rate": Decimal("18")},
            {"qty": Decimal("2"), "unit_price": Decimal("28"), "gst_rate": Decimal("5")},
        ]
    )
    assert bill["gross_total"] == Decimal("150.00")
    assert bill["payable"] == Decimal("150")
    assert sum(row["cgst"] for row in bill["breakup"]) == bill["cgst_total"]
    assert sum(row["sgst"] for row in bill["breakup"]) == bill["sgst_total"]
    assert bill["taxable_total"] + bill["cgst_total"] + bill["sgst_total"] == bill["gross_total"]
    assert bill["subtotal"] == Decimal("150.00")
    assert bill["discount_total"] == Decimal("0.00")
    assert bill["igst_total"] == Decimal("0.00")


def _identity(bill):
    assert bill["taxable_total"] + bill["cgst_total"] + bill["sgst_total"] + bill["igst_total"] == bill["gross_total"]
    assert bill["subtotal"] - bill["discount_total"] >= 0
    assert sum(row["discount"] for row in bill["lines"]) == bill["discount_total"]


def test_percent_discount_comes_off_before_tax():
    """10% off the ₹178 inclusive bill (2 kg atta, 1 Parle-G, 3 milk)."""
    bill = price_bill(
        [
            {"qty": Decimal("2"), "unit_price": Decimal("42"), "gst_rate": Decimal("5")},
            {"qty": Decimal("1"), "unit_price": Decimal("10"), "gst_rate": Decimal("18")},
            {"qty": Decimal("3"), "unit_price": Decimal("28"), "gst_rate": Decimal("5")},
        ],
        discount_kind="percent",
        discount_value=Decimal("10"),
    )
    assert bill["subtotal"] == Decimal("178.00")
    assert bill["discount_total"] == Decimal("17.80")
    assert bill["gross_total"] == Decimal("160.20")
    assert bill["payable"] == Decimal("160")
    assert bill["round_off"] == Decimal("-0.20")
    assert bill["taxable_total"] == Decimal("151.62")
    assert bill["cgst_total"] == Decimal("4.29")
    assert bill["sgst_total"] == Decimal("4.29")
    _identity(bill)
    # Tax is taken from the discounted price, not the shelf price.
    atta = bill["lines"][0]
    assert atta["gross"] == Decimal("75.60")
    assert atta["taxable"] == Decimal("72.00")
    assert atta["tax"] == Decimal("3.60")


def test_flat_discount_is_shared_across_rates_and_capped():
    bill = price_bill(
        [
            {"qty": Decimal("2"), "unit_price": Decimal("42"), "gst_rate": Decimal("5")},
            {"qty": Decimal("1"), "unit_price": Decimal("10"), "gst_rate": Decimal("18")},
            {"qty": Decimal("2"), "unit_price": Decimal("28"), "gst_rate": Decimal("5")},
        ],
        discount_kind="flat",
        discount_value=Decimal("20"),
    )
    assert bill["subtotal"] == Decimal("150.00")
    assert bill["bill_discount"] == Decimal("20.00")
    assert bill["gross_total"] == Decimal("130.00")
    assert sum(row["bill_discount"] for row in bill["lines"]) == Decimal("20.00")
    _identity(bill)

    capped = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("10"), "gst_rate": Decimal("5")}],
        discount_kind="flat",
        discount_value=Decimal("500"),
    )
    assert capped["discount_total"] == Decimal("10.00")
    assert capped["gross_total"] == Decimal("0.00")
    assert capped["payable"] == Decimal("0")

    full = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("40"), "gst_rate": Decimal("12")}],
        discount_kind="percent",
        discount_value=Decimal("100"),
    )
    assert full["gross_total"] == Decimal("0.00")
    assert full["cgst_total"] == Decimal("0.00")
    assert full["sgst_total"] == Decimal("0.00")


def test_line_discount_then_bill_discount():
    bill = price_bill(
        [
            {
                "qty": Decimal("1"),
                "unit_price": Decimal("100"),
                "gst_rate": Decimal("18"),
                "discount_kind": "percent",
                "discount_value": Decimal("10"),
            }
        ],
        discount_kind="flat",
        discount_value=Decimal("9"),
    )
    # 10% off ₹100 leaves ₹90, then ₹9 off leaves ₹81 inclusive.
    assert bill["line_discount_total"] == Decimal("10.00")
    assert bill["bill_discount"] == Decimal("9.00")
    assert bill["discount_total"] == Decimal("19.00")
    assert bill["lines"][0]["gross"] == Decimal("81.00")
    assert bill["lines"][0]["taxable"] == Decimal("68.64")
    assert bill["lines"][0]["tax"] == Decimal("12.36")
    _identity(bill)


def test_exclusive_adds_tax_and_igst_is_the_whole_tax():
    exclusive = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("100"), "gst_rate": Decimal("18")}],
        gst_mode="exclusive",
    )
    assert exclusive["taxable_total"] == Decimal("100.00")
    assert exclusive["cgst_total"] == Decimal("9.00")
    assert exclusive["sgst_total"] == Decimal("9.00")
    assert exclusive["gross_total"] == Decimal("118.00")
    assert exclusive["payable"] == Decimal("118")
    _identity(exclusive)

    # Same shelf price, inclusive, is what the shop charges today.
    inclusive = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("100"), "gst_rate": Decimal("18")}]
    )
    assert inclusive["gross_total"] == Decimal("100.00")
    assert inclusive["taxable_total"] == Decimal("84.74")
    assert inclusive["cgst_total"] == Decimal("7.63")
    assert inclusive["sgst_total"] == Decimal("7.63")

    igst = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("100"), "gst_rate": Decimal("18")}],
        tax_split="igst",
    )
    assert igst["igst_total"] == Decimal("15.25")
    assert igst["cgst_total"] == Decimal("0.00")
    assert igst["sgst_total"] == Decimal("0.00")
    assert igst["gross_total"] == inclusive["gross_total"]
    _identity(igst)


def test_exclusive_discount_is_still_before_tax():
    bill = price_bill(
        [{"qty": Decimal("2"), "unit_price": Decimal("50"), "gst_rate": Decimal("5")}],
        discount_kind="percent",
        discount_value=Decimal("10"),
        gst_mode="exclusive",
        tax_split="igst",
    )
    # Base ₹100, 10% off leaves taxable ₹90, IGST 5% is ₹4.50, gross ₹94.50.
    assert bill["subtotal"] == Decimal("100.00")
    assert bill["discount_total"] == Decimal("10.00")
    assert bill["taxable_total"] == Decimal("90.00")
    assert bill["igst_total"] == Decimal("4.50")
    assert bill["gross_total"] == Decimal("94.50")
    assert bill["payable"] == Decimal("95")
    assert bill["round_off"] == Decimal("0.50")
    _identity(bill)


def test_round_off_can_be_left_in_paisa():
    bill = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("10.40"), "gst_rate": Decimal("0")}],
        round_rupee=False,
    )
    assert bill["payable"] == Decimal("10.40")
    assert bill["round_off"] == Decimal("0.00")


def test_zero_rate_discount_has_no_tax():
    bill = price_bill(
        [{"qty": Decimal("1"), "unit_price": Decimal("80"), "gst_rate": Decimal("0")}],
        discount_kind="flat",
        discount_value=Decimal("5"),
    )
    assert bill["gross_total"] == Decimal("75.00")
    assert bill["taxable_total"] == Decimal("75.00")
    assert bill["cgst_total"] == Decimal("0.00")
    assert bill["payable"] == Decimal("75")


def test_cgst_and_sgst_are_always_equal_halves():
    """Every rate and a spread of prices: CGST == SGST and the parts add back exactly."""
    for rate in ("0", "5", "12", "18", "28"):
        for paise in range(1, 2001, 7):
            price = Decimal(paise) / 100
            for mode in ("inclusive", "exclusive"):
                bill = price_bill(
                    [{"qty": Decimal("1"), "unit_price": price, "gst_rate": Decimal(rate)}],
                    gst_mode=mode,
                )
                line = bill["lines"][0]
                assert line["cgst"] == line["sgst"], (rate, price, mode)
                assert bill["cgst_total"] == bill["sgst_total"], (rate, price, mode)
                assert line["taxable"] + line["cgst"] + line["sgst"] == line["gross"], (rate, price, mode)
                if mode == "inclusive":
                    assert line["gross"] == price.quantize(Decimal("0.01"))
                else:
                    assert line["taxable"] == price.quantize(Decimal("0.01"))
            single = line_amounts(Decimal("1"), price, Decimal(rate))
            assert single["cgst"] == single["sgst"]
            assert single["taxable"] + single["cgst"] + single["sgst"] == single["gross"]
