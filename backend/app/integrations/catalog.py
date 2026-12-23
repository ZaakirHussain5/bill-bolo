"""What each platform can do, and whether this build can talk to it."""

from __future__ import annotations

PROVIDERS = [
    {
        "id": "csv",
        "name": "CSV export",
        "status": "ready",
        "method": "File",
        "summary": "Download bills, customers and catalogue as CSV. Works with any books that import a spreadsheet.",
        "needs": [],
    },
    {
        "id": "tally_xml",
        "name": "Tally XML file",
        "status": "ready",
        "method": "File",
        "summary": "Download sales vouchers as Tally XML. Import the file in TallyPrime. A live link needs Tally running on the shop PC.",
        "needs": [],
    },
    {
        "id": "zoho_books",
        "name": "Zoho Books",
        "status": "credentials",
        "method": "API",
        "summary": "Push invoices, customers and items with a Zoho Books OAuth token.",
        "needs": ["organization_id", "access_token"],
    },
    {
        "id": "quickbooks",
        "name": "QuickBooks Online",
        "status": "credentials",
        "method": "API",
        "summary": "Push invoices after the shop connects an Intuit app.",
        "needs": ["realm_id", "access_token"],
    },
    {
        "id": "xero",
        "name": "Xero",
        "status": "credentials",
        "method": "API",
        "summary": "Push invoices after the shop connects a Xero app.",
        "needs": ["tenant_id", "access_token"],
    },
    {
        "id": "odoo",
        "name": "Odoo",
        "status": "credentials",
        "method": "API",
        "summary": "Push invoices on an Odoo Custom plan, which is the plan that allows the external API.",
        "needs": ["base_url", "database", "api_key"],
    },
    {
        "id": "vyapar",
        "name": "Vyapar",
        "status": "soon",
        "method": "Export",
        "summary": "Vyapar has no public API. Use the CSV export until Vyapar offers partner access.",
        "needs": [],
    },
    {
        "id": "mybillbook",
        "name": "myBillBook",
        "status": "soon",
        "method": "Export",
        "summary": "myBillBook has no public API. Use the CSV export.",
        "needs": [],
    },
    {
        "id": "busy",
        "name": "Busy",
        "status": "soon",
        "method": "Partner",
        "summary": "Busy API access is through a channel partner, on a chargeable basis.",
        "needs": [],
    },
    {
        "id": "marg",
        "name": "Marg ERP",
        "status": "soon",
        "method": "Paid API",
        "summary": "Marg sells API access per branch. A connector can follow once the owner buys a plan.",
        "needs": [],
    },
    {
        "id": "sap_b1",
        "name": "SAP Business One",
        "status": "soon",
        "method": "API",
        "summary": "Needs the shop's Service Layer host and a dedicated API user.",
        "needs": [],
    },
    {
        "id": "dynamics",
        "name": "Dynamics 365 Business Central",
        "status": "soon",
        "method": "API / MCP",
        "summary": "Needs a Microsoft Entra app and the shop's Business Central tenant.",
        "needs": [],
    },
]


def provider(provider_id: str) -> dict | None:
    return next((row for row in PROVIDERS if row["id"] == provider_id), None)
