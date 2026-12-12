"""Bill totals from the GST code, and a PDF that actually shapes Devanagari."""

from decimal import Decimal

from PIL import ImageChops

from app.gst import D, line_amounts, price_bill
from app.whatsapp.machine import new_conversation, step
from app.whatsapp.pdf import build_pdf
from app.whatsapp.pricing import price_lines


def _priced_demo():
    conv = new_conversation("919800011122", "hi")
    numbers = {"n": 0}

    def nxt():
        numbers["n"] += 1
        return numbers["n"]

    outcome = step(conv, "दो किलो आटा, एक पारले-जी, तीन अमूल दूध", "hi", nxt)
    return outcome


def test_pipeline_totals_match_price_bill_and_line_amounts(client):
    lines = [
        {"name": "Aashirvaad Atta", "name_hi": "आटा", "qty": "2", "unit": "kg", "unit_price": "42.00", "gst_rate": "5"},
        {"name": "Parle-G", "name_hi": "पारले जी", "qty": "1", "unit": "packet", "unit_price": "10.00", "gst_rate": "18"},
        {"name": "Amul Taaza Milk", "name_hi": "अमूल दूध", "qty": "3", "unit": "packet", "unit_price": "28.00", "gst_rate": "5"},
    ]
    view = price_lines(lines)
    direct = price_bill(
        [
            {"qty": D(line["qty"]), "unit_price": D(line["unit_price"]), "gst_rate": D(line["gst_rate"])}
            for line in lines
        ]
    )
    assert view["totals"]["payable"] == direct["payable"] == Decimal("178")
    assert view["totals"]["gross_total"] == Decimal("178.00")
    atta = line_amounts(D("2"), D("42"), D("5"))
    assert atta["gross"] == Decimal("84.00")
    assert atta["taxable"] == Decimal("80.00")
    assert atta["cgst"] == Decimal("2.00")
    assert atta["sgst"] == Decimal("2.00")
    assert atta["taxable"] + atta["cgst"] + atta["sgst"] == atta["gross"]
    parle = next(line for line in view["lines"] if line["name"] == "Parle-G")
    assert parle["gross"] == Decimal("10.00")
    assert parle["cgst"] == parle["sgst"]
    assert (parle["cgst"] + parle["sgst"]) == Decimal("1.52")

    outcome = _priced_demo()
    text = outcome.messages[0].body
    assert "₹178.00" in text
    assert "₹8.00" in text
    assert "₹1.52" in text


def test_pdf_embeds_devanagari_font_and_shaping_changes_pixels(client):
    import pypdfium2 as pdfium

    outcome = _priced_demo()
    pdf = outcome.messages[1].pdf
    assert pdf.startswith(b"%PDF")
    assert b"/FontFile2" in pdf
    assert b"NotoSansDevanagari" in pdf
    assert b"NotoSans" in pdf

    lines = [
        {
            "name": "Aashirvaad Atta",
            "name_hi": "आटा",
            "qty": "2",
            "unit": "kg",
            "unit_price": "42.00",
            "gst_rate": "5",
            "gross": Decimal("84.00"),
        }
    ]
    totals = price_lines(lines)["totals"]
    # price_lines already attached line_amounts onto a copy; reuse its detailed rows.
    detailed = price_lines(lines)["lines"]
    shaped = build_pdf(
        number=3,
        created_at="2026-12-09T14:56:00+05:30",
        detailed=detailed,
        totals=totals,
        unpriced=[],
        lang="hi",
        shape=True,
    )
    plain = build_pdf(
        number=3,
        created_at="2026-12-09T14:56:00+05:30",
        detailed=detailed,
        totals=totals,
        unpriced=[],
        lang="hi",
        shape=False,
    )

    def render(blob: bytes):
        doc = pdfium.PdfDocument(blob)
        return doc[0].render(scale=2).to_pil().convert("RGB")

    shaped_img = render(shaped)
    plain_img = render(plain)
    assert shaped_img.convert("L").getextrema()[0] < 200
    delta = ImageChops.difference(shaped_img, plain_img)
    # Unshaped Devanagari puts the इ matra on the wrong side of बिल. Shaping does not.
    assert delta.getbbox() is not None
    assert sum(delta.convert("L").histogram()[1:]) > 200
