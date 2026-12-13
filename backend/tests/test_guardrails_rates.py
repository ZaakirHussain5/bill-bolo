"""Guardrails and rates said aloud work together (merge of PR #22 and PR #25)."""

from tests.test_guardrails import ctx_of, say


def line(bill, name):
    return next((row for row in bill["lines"] if row["name"] == name), None)


def test_rate_said_aloud_still_works(client):
    res = say(client, "doodh 30 rupaye")
    assert res.get("clarify") is None or res["clarify"]["kind"] != "confirm_qty"


def test_rupees_worth_normal_amount_does_not_ask(client):
    res = say(client, "100 ka atta")
    assert (res.get("clarify") or {}).get("kind") != "confirm_qty"
    row = line(res["bill"], "Aashirvaad Atta")
    assert row is not None and row["qty"] == "2.381"


def test_huge_rupees_worth_asks_first(client):
    res = say(client, "3000 ka atta")
    assert res["clarify"]["kind"] == "confirm_qty"
    assert line(res["bill"], "Aashirvaad Atta") is None
    done = say(client, "haan", ctx_of(res))
    row = line(done["bill"], "Aashirvaad Atta")
    assert row is not None and float(row["qty"]) > 50


def test_absurd_rupees_worth_is_refused(client):
    res = say(client, "90000 ka atta")
    kinds = {e["type"] for e in res["effects"]}
    assert line(res["bill"], "Aashirvaad Atta") is None
    assert "qty_too_big" in kinds


def test_huge_quantity_with_rate_asks_then_keeps_rate(client):
    res = say(client, "500 kilo atta 45 rupaye kilo")
    assert res["clarify"]["kind"] == "confirm_qty"
    assert line(res["bill"], "Aashirvaad Atta") is None
    done = say(client, "haan", ctx_of(res))
    row = line(done["bill"], "Aashirvaad Atta")
    assert row is not None and row["qty"] == "500"
    assert row["unit_price"] in {"45.00", "45"}


def test_negative_quantity_with_rate_is_refused(client):
    res = say(client, "-2 maggi 14 rupaye")
    assert line(res["bill"], "Maggi") is None
