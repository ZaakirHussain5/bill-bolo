"""CSV and Tally XML. These need no third-party account."""

from __future__ import annotations

import csv
import io
from xml.sax.saxutils import escape


def bills_csv(bills: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["bill_number", "date", "customer", "phone", "item", "qty", "unit", "rate", "gst", "amount", "payable"])
    for bill in bills:
        for line in bill.get("lines") or []:
            writer.writerow(
                [
                    bill.get("id") or "",
                    bill.get("created_at") or "",
                    (bill.get("customer") or {}).get("name") or "",
                    (bill.get("customer") or {}).get("phone") or "",
                    line.get("name") or "",
                    line.get("qty") or "",
                    line.get("unit") or "",
                    line.get("unit_price") or "",
                    line.get("gst_rate") or "",
                    line.get("gross") or "",
                    bill.get("payable") or "",
                ]
            )
    return buf.getvalue()


def catalogue_csv(items: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["name", "name_hi", "unit", "price", "gst_rate", "category", "aliases"])
    for item in items:
        writer.writerow(
            [
                item.get("name") or "",
                item.get("name_hi") or "",
                item.get("unit") or "",
                item.get("price") or "",
                item.get("gst_rate") or "",
                item.get("category") or "",
                "|".join(item.get("aliases") or []),
            ]
        )
    return buf.getvalue()


def customers_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["name", "phone", "gstin", "state"])
    for row in rows:
        writer.writerow([row.get("name") or "", row.get("phone") or "", row.get("gstin") or "", row.get("state") or ""])
    return buf.getvalue()


def tally_sales_xml(bills: list[dict], company: str = "") -> str:
    """A TallyPrime Import Data envelope of sales vouchers. The shop imports the file."""
    parts = [
        "<ENVELOPE>",
        "<HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>",
        "<BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME>",
    ]
    if company:
        parts.append(f"<STATICVARIABLES><SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY></STATICVARIABLES>")
    parts.append("</REQUESTDESC><REQUESTDATA>")
    for bill in bills:
        party = escape(((bill.get("customer") or {}).get("name") or "Cash")[:160])
        number = escape(str(bill.get("id") or ""))
        date = _tally_date(str(bill.get("created_at") or ""))
        amount = escape(str(bill.get("payable") or bill.get("gross_total") or "0"))
        parts.append("<TALLYMESSAGE><VOUCHER VCHTYPE=\"Sales\" ACTION=\"Create\">")
        parts.append(f"<DATE>{date}</DATE><VOUCHERNUMBER>{number}</VOUCHERNUMBER>")
        parts.append(f"<PARTYLEDGERNAME>{party}</PARTYLEDGERNAME><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>")
        parts.append(f"<NARRATION>Bill Bolo bill {number}</NARRATION>")
        parts.append("<ALLLEDGERENTRIES.LIST>")
        parts.append(f"<LEDGERNAME>{party}</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-{amount}</AMOUNT>")
        parts.append("</ALLLEDGERENTRIES.LIST>")
        parts.append("<ALLLEDGERENTRIES.LIST>")
        parts.append(f"<LEDGERNAME>Sales</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>{amount}</AMOUNT>")
        parts.append("</ALLLEDGERENTRIES.LIST>")
        for line in bill.get("lines") or []:
            name = escape(str(line.get("name") or "Item"))
            qty = escape(str(line.get("qty") or "1"))
            unit = escape(str(line.get("unit") or "piece"))
            rate = escape(str(line.get("unit_price") or "0"))
            gross = escape(str(line.get("gross") or "0"))
            parts.append("<ALLINVENTORYENTRIES.LIST>")
            parts.append(f"<STOCKITEMNAME>{name}</STOCKITEMNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>")
            parts.append(f"<RATE>{rate}/{unit}</RATE><AMOUNT>{gross}</AMOUNT>")
            parts.append(f"<ACTUALQTY>{qty} {unit}</ACTUALQTY><BILLEDQTY>{qty} {unit}</BILLEDQTY>")
            parts.append("</ALLINVENTORYENTRIES.LIST>")
        parts.append("</VOUCHER></TALLYMESSAGE>")
    parts.append("</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")
    return "".join(parts)


def _tally_date(iso: str) -> str:
    digits = "".join(ch for ch in iso[:10] if ch.isdigit())
    return digits if len(digits) == 8 else "20260101"
