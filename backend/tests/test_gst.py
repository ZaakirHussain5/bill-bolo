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
    assert parle["taxable"] == Decimal("8.47")
    assert parle["tax"] == Decimal("1.53")
    assert parle["cgst"] == Decimal("0.77")
    assert parle["sgst"] == Decimal("0.76")
    assert parle["taxable"] + parle["cgst"] + parle["sgst"] == parle["gross"]

    milk = line_amounts(Decimal("2"), Decimal("28"), Decimal("5"))
    assert milk["gross"] == Decimal("56.00")
    assert milk["taxable"] == Decimal("53.33")
    assert milk["cgst"] + milk["sgst"] == milk["tax"]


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
