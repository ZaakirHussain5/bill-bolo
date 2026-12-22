"""File exports and credential-gated connectors. No live third-party calls."""

import httpx

from app.integrations.files import bills_csv, tally_sales_xml
from app.integrations.remote import ConnectorError, push_zoho_invoice


BILL = {
    "id": 12,
    "created_at": "2026-12-22T10:00:00+05:30",
    "payable": "178.00",
    "customer": {"name": "Ramesh", "phone": "9845012345"},
    "lines": [{"name": "Aashirvaad Atta", "qty": "2", "unit": "kg", "unit_price": "42.00", "gst_rate": "5", "gross": "84.00"}],
}


def test_csv_and_tally_xml_need_no_account():
    csv_text = bills_csv([BILL])
    assert "Aashirvaad Atta" in csv_text
    assert "Ramesh" in csv_text
    xml = tally_sales_xml([BILL], "Asha Kirana")
    assert "<TALLYREQUEST>Import Data</TALLYREQUEST>" in xml
    assert "Aashirvaad Atta" in xml
    assert "Asha Kirana" in xml


def test_zoho_push_uses_the_shop_token_and_does_not_need_a_live_account():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Zoho-oauthtoken shop-token"
        assert "organization_id=org-1" in str(request.url)
        return httpx.Response(200, json={"invoice": {"invoice_id": "inv-9"}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    remote = push_zoho_invoice({"organization_id": "org-1", "access_token": "shop-token"}, BILL, client=client)
    assert remote == "inv-9"


def test_zoho_push_refuses_missing_credentials():
    try:
        push_zoho_invoice({}, BILL)
    except ConnectorError as exc:
        assert "organization" in str(exc)
    else:
        raise AssertionError("missing credentials should fail")


def test_integrations_list_and_csv_export(client):
    listed = client.get("/api/integrations")
    assert listed.status_code == 200, listed.text
    ids = {row["id"]: row for row in listed.json()["providers"]}
    assert ids["csv"]["status"] == "ready"
    assert ids["vyapar"]["status"] == "soon"
    exported = client.get("/api/integrations/csv/export?kind=catalogue")
    assert exported.status_code == 200
    assert "Aashirvaad Atta" in exported.text
    blocked = client.post("/api/integrations/vyapar/connect", json={})
    assert blocked.status_code == 400
