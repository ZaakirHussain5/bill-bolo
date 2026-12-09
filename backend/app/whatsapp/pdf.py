"""One-page bill PDF. Devanagari is shaped with HarfBuzz and a bundled font.

Noto Sans covers Latin. Noto Sans Devanagari covers Hindi and the rupee sign.
Both are SIL Open Font License (see ``fonts/OFL.txt``). fpdf2 embeds a subset.
Shaping is on so matras and conjuncts (पक्का, बिल) land on the right glyphs.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

from app.gst import D
from app.whatsapp.copy import labels, line_title, qty_label, rupee

# Subsetting prints a page of INFO per bill. Keep the app log readable.
logging.getLogger("fontTools").setLevel(logging.WARNING)

FONT_DIR = Path(__file__).resolve().parent / "fonts"
SANS_PATH = FONT_DIR / "NotoSans-Regular.ttf"
DEVA_PATH = FONT_DIR / "NotoSansDevanagari-Regular.ttf"

NAVY = (27, 39, 74)
MUTED = (90, 98, 112)
RULE = (214, 218, 226)


def format_when(iso: str) -> str:
    when = datetime.fromisoformat(iso)
    hour = when.strftime("%I").lstrip("0") or "12"
    return f"{when.day} {when.strftime('%b')}, {hour}:{when.strftime('%M %p')}"


def _devanagari(ch: str) -> bool:
    code = ord(ch)
    return 0x0900 <= code <= 0x097F or 0xA8E0 <= code <= 0xA8FF or ch == "₹"


def split_runs(text: str) -> list[tuple[str, str]]:
    """Split into (font family, chunk) so each font only draws glyphs it has."""
    runs: list[tuple[str, str]] = []
    for ch in text:
        family = "Deva" if _devanagari(ch) else "Sans"
        if runs and runs[-1][0] == family:
            runs[-1] = (family, runs[-1][1] + ch)
        else:
            runs.append((family, ch))
    return runs


class _BillPDF(FPDF):
    def __init__(self, shape: bool) -> None:
        super().__init__(format="A4", unit="mm")
        self.set_auto_page_break(auto=True, margin=16)
        self.set_margins(16, 16, 16)
        self.add_page()
        self.add_font("Sans", "", str(SANS_PATH))
        self.add_font("Deva", "", str(DEVA_PATH))
        if shape:
            self.set_text_shaping(use_shaping_engine=True, direction="ltr", script="deva", language="hin")

    def width_of(self, text: str, size: float) -> float:
        total = 0.0
        for family, chunk in split_runs(text):
            self.set_font(family, size=size)
            total += self.get_string_width(chunk)
        return total

    def draw(self, text: str, size: float, x: float, y: float, height: float) -> None:
        self.set_xy(x, y)
        for family, chunk in split_runs(text):
            self.set_font(family, size=size)
            self.write(height, chunk)

    def row(self, left: str, right: str, size: float, height: float) -> None:
        y = self.get_y()
        self.draw(left, size, self.l_margin, y, height)
        if right:
            width = self.width_of(right, size)
            self.draw(right, size, self.w - self.r_margin - width, y, height)
        self.set_xy(self.l_margin, y + height)

    def rule(self) -> None:
        y = self.get_y() + 1.5
        self.set_draw_color(*RULE)
        self.set_line_width(0.25)
        self.line(self.l_margin, y, self.w - self.r_margin, y)
        self.set_xy(self.l_margin, y + 3.5)


def build_pdf(
    *,
    number: int,
    created_at: str,
    detailed: list[dict],
    totals: dict,
    unpriced: list[str],
    lang: str,
    shape: bool = True,
    business_name: str = "",
    customer: dict | None = None,
    layout: dict | None = None,
) -> bytes:
    from app.whatsapp.copy import customer_rows

    lab = labels(lang)
    shop = layout or {}
    pdf = _BillPDF(shape)
    pdf.set_text_color(*NAVY)
    pdf.row((business_name or shop.get("businessName") or "").strip() or lab["brand"], "", 22, 10)
    pdf.set_text_color(*MUTED)
    extras: list[str] = []
    if shop.get("showAddress", True) and (shop.get("address") or "").strip():
        extras.append(shop["address"].strip())
    if shop.get("showPhone", True) and (shop.get("phone") or "").strip():
        extras.append(shop["phone"].strip())
    if shop.get("showGstin", True) and (shop.get("gstin") or "").strip():
        extras.append(f"GSTIN {shop['gstin'].strip()}")
    for extra in extras:
        pdf.row(extra, "", 10, 5)
    pdf.row(f"{lab['bill']} #{number}  ·  {format_when(created_at)}", "", 11, 6)
    for line in customer_rows(customer):
        pdf.row(line, "", 11, 5.5)
    pdf.rule()

    for line in detailed:
        pdf.set_text_color(*NAVY)
        pdf.row(line_title(line, lang), rupee(line["gross"]), 12, 7)
        pdf.set_text_color(*MUTED)
        qty = f"{qty_label(line, lang)}  ×  {rupee(line['unit_price'])}"
        pdf.row(qty, "", 10, 5.5)
        pdf.ln(1.5)

    pdf.rule()
    pdf.set_text_color(*NAVY)
    igst = totals.get("tax_split") == "igst"
    if D(totals.get("discount_total") or 0) != 0:
        pdf.row("Discount", rupee(totals["discount_total"]), 12, 7)
    for bucket in totals["breakup"]:
        rate = str(int(bucket["rate"]))
        if igst:
            pdf.row(f"{lab['gst']} {rate}%", rupee(bucket["igst"]), 12, 7)
            pdf.set_text_color(*MUTED)
            pdf.row(f"{lab['taxable']} {rupee(bucket['taxable'])}    IGST {rupee(bucket['igst'])}", "", 10, 5.5)
        else:
            tax = bucket["cgst"] + bucket["sgst"]
            pdf.row(f"{lab['gst']} {rate}%", rupee(tax), 12, 7)
            pdf.set_text_color(*MUTED)
            detail = (
                f"{lab['taxable']} {rupee(bucket['taxable'])}"
                f"    CGST {rupee(bucket['cgst'])}    SGST {rupee(bucket['sgst'])}"
            )
            pdf.row(detail, "", 10, 5.5)
        pdf.set_text_color(*NAVY)
        pdf.ln(1)

    if D(totals["round_off"]) != 0:
        pdf.set_text_color(*MUTED)
        pdf.row(lab["round"], rupee(totals["round_off"]), 11, 6)

    pdf.rule()
    pdf.set_text_color(*NAVY)
    pdf.row(lab["total"], rupee(totals["payable"]), 18, 10)

    if unpriced:
        pdf.set_text_color(*MUTED)
        pdf.ln(2)
        pdf.row(f"{lab['left']}: {', '.join(unpriced)}", "", 10, 6)

    from app.config import upi_vpa

    vpa = upi_vpa()
    pdf.set_text_color(*MUTED)
    pdf.ln(4)
    if vpa:
        pdf.row(f"{lab['upi']}: {vpa}", "", 11, 6)
    custom_footer = (shop.get("footer") or "").strip()
    if shop.get("showFooter", True) and custom_footer and custom_footer != "Thank you, visit again":
        pdf.row(custom_footer, "", 11, 6)
    pdf.row(lab["footer"], "", 11, 6)
    return bytes(pdf.output())
