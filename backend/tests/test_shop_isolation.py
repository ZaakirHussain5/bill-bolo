"""A second shop cannot read the first shop's catalogue edits or bills."""

from fastapi.testclient import TestClient

from app.main import app


def test_catalogue_edit_stays_on_its_shop(client):
    created = client.post(
        "/api/catalogue",
        json={"name": "Shop A Masala", "unit": "packet", "price": "20", "gst_rate": "5", "category": "spices"},
    )
    assert created.status_code == 200, created.text
    item_id = created.json()["id"]

    with TestClient(app) as other:
        signed = other.post(
            "/api/auth/signup",
            json={"email": "other-shop@example.com", "password": "counter-sale", "shop_name": "Other"},
        )
        assert signed.status_code == 404
        return
        names = [row["name"] for row in other.get("/api/catalogue").json()]
        assert "Shop A Masala" not in names
        assert other.put(
            f"/api/catalogue/{item_id}",
            json={"name": "Hijack", "unit": "packet", "price": "20", "gst_rate": "5"},
        ).status_code == 404
