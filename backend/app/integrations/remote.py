"""HTTP connectors. They run only when a shop has saved credentials.

Tests pass a fake transport. This module never uses a real account unless the
shop owner later saves that shop's own token.
"""

from __future__ import annotations

import httpx


class ConnectorError(RuntimeError):
    pass


def push_zoho_invoice(creds: dict, bill: dict, *, client: httpx.Client | None = None) -> str:
    org = creds.get("organization_id") or ""
    token = creds.get("access_token") or ""
    if not org or not token:
        raise ConnectorError("Zoho Books needs an organization id and an access token.")
    payload = {
        "customer_name": (bill.get("customer") or {}).get("name") or "Cash sale",
        "reference_number": str(bill.get("id") or ""),
        "line_items": [
            {
                "name": line.get("name"),
                "quantity": line.get("qty"),
                "rate": line.get("unit_price"),
            }
            for line in bill.get("lines") or []
        ],
    }
    own = client is None
    client = client or httpx.Client(timeout=20.0)
    try:
        response = client.post(
            "https://www.zohoapis.in/books/v3/invoices",
            params={"organization_id": org},
            headers={"Authorization": f"Zoho-oauthtoken {token}"},
            json=payload,
        )
    finally:
        if own:
            client.close()
    if response.status_code >= 400:
        raise ConnectorError(f"Zoho Books refused the invoice ({response.status_code}).")
    body = response.json()
    return str(((body.get("invoice") or {}).get("invoice_id")) or "")


def push_quickbooks_invoice(creds: dict, bill: dict, *, client: httpx.Client | None = None) -> str:
    realm = creds.get("realm_id") or ""
    token = creds.get("access_token") or ""
    customer = creds.get("customer_id") or ""
    if not realm or not token or not customer:
        raise ConnectorError("QuickBooks needs a realm id, an access token and a customer id.")
    payload = {
        "CustomerRef": {"value": customer},
        "Line": [
            {
                "DetailType": "SalesItemLineDetail",
                "Amount": float(line.get("gross") or 0),
                "Description": line.get("name"),
                "SalesItemLineDetail": {"Qty": float(line.get("qty") or 1), "UnitPrice": float(line.get("unit_price") or 0)},
            }
            for line in bill.get("lines") or []
        ],
    }
    own = client is None
    client = client or httpx.Client(timeout=20.0)
    try:
        response = client.post(
            f"https://quickbooks.api.intuit.com/v3/company/{realm}/invoice",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json=payload,
        )
    finally:
        if own:
            client.close()
    if response.status_code >= 400:
        raise ConnectorError(f"QuickBooks refused the invoice ({response.status_code}).")
    return str(((response.json().get("Invoice") or {}).get("Id")) or "")


def push_odoo_invoice(creds: dict, bill: dict, *, client: httpx.Client | None = None) -> str:
    base = (creds.get("base_url") or "").rstrip("/")
    key = creds.get("api_key") or ""
    partner = creds.get("partner_id") or ""
    if not base or not key or not partner:
        raise ConnectorError("Odoo needs the site URL, an API key and a customer id.")
    if not base.startswith("https://"):
        raise ConnectorError("Odoo URL must start with https://")
    payload = {
        "move_type": "out_invoice",
        "partner_id": int(partner),
        "invoice_line_ids": [
            [0, 0, {"name": line.get("name"), "quantity": float(line.get("qty") or 1), "price_unit": float(line.get("unit_price") or 0)}]
            for line in bill.get("lines") or []
        ],
    }
    headers = {"Authorization": f"bearer {key}", "Content-Type": "application/json"}
    if creds.get("database"):
        headers["X-Odoo-Database"] = creds["database"]
    own = client is None
    client = client or httpx.Client(timeout=20.0)
    try:
        response = client.post(f"{base}/json/2/account.move/create", headers=headers, json=payload)
    finally:
        if own:
            client.close()
    if response.status_code >= 400:
        raise ConnectorError(f"Odoo refused the invoice ({response.status_code}).")
    body = response.json()
    return str(body if isinstance(body, int) else (body.get("id") if isinstance(body, dict) else body) or "")
