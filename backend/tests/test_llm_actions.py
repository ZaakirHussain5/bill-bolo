"""LLM-first action parser with a mocked model: validation, execution through the billing functions,
guardrails on model output, and the rules fallback on timeout, HTTP error or invalid JSON."""

import json

import httpx
import pytest

from app import llm_actions


@pytest.fixture()
def llm(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    seen: list[dict] = []
    replies: list = []

    def fake(payload, *args, **kwargs):
        seen.append(payload)
        reply = replies.pop(0) if replies else []
        if isinstance(reply, Exception):
            raise reply
        return reply(payload) if callable(reply) else reply

    monkeypatch.setattr(llm_actions, "call_model", fake)
    return client, seen, replies


def rules(client, monkeypatch, text):
    monkeypatch.setenv("LLM_PROVIDER", "")
    res = client.post("/api/bill/utterance", json={"text": text}).json()
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    return res


def say(client, text, context=None):
    res = client.post("/api/bill/utterance", json={"text": text, "context": context})
    assert res.status_code == 200, res.text
    return res.json()


def lines(res):
    return [(row["name"], row["qty"], row["unit"]) for row in res["bill"]["lines"]]


def line_id(res, name):
    return next(row["id"] for row in res["bill"]["lines"] if row["name"] == name)


def item_id(client, name):
    return next(row["id"] for row in client.get("/api/catalogue").json() if row["name"] == name)


ATTA = "Aashirvaad Atta"


def test_set_qty_on_the_existing_line(llm, monkeypatch):
    client, seen, replies = llm
    start = rules(client, monkeypatch, "do kilo atta")
    lid = line_id(start, ATTA)
    replies.append([{"type": "set_qty", "line_id": lid, "qty": 10, "unit": None}])
    res = say(client, "change the quantity of Aashirvaad Atta to 10")
    assert res["parser"] == "llm-actions"
    assert lines(res) == [(ATTA, "10", "kg")]
    assert res["speech"] == "Aashirvaad Atta set to 10"
    payload = seen[-1]
    assert payload["utterance"] == "change the quantity of Aashirvaad Atta to 10"
    assert payload["bill"] == [{"line_id": lid, "name": ATTA, "qty": 2.0, "unit": "kg", "rate": 42.0}]
    assert any(row["name"] == ATTA and row["unit"] == "kg" for row in payload["catalogue"])
    assert payload["language"] == "en"
    assert res["parsed"]["actions"][0]["type"] == "set_qty"


def test_relative_changes_and_remove_at_zero(llm, monkeypatch):
    client, _seen, replies = llm
    lid = line_id(rules(client, monkeypatch, "do kilo atta"), ATTA)
    replies.append([{"type": "change_qty_by", "line_id": lid, "delta": 2, "unit": None}])
    assert lines(say(client, "increase atta by 2")) == [(ATTA, "4", "kg")]
    replies.append([{"type": "change_qty_by", "line_id": lid, "delta": -500, "unit": "g"}])
    assert lines(say(client, "aadha kilo kam karo")) == [(ATTA, "3.5", "kg")]
    replies.append([{"type": "change_qty_by", "line_id": lid, "delta": -10, "unit": None}])
    res = say(client, "atta 10 kam")
    assert lines(res) == []
    assert [e["type"] for e in res["effects"]] == ["removed"]


def test_change_by_on_an_item_not_on_the_bill_adds_it(llm, monkeypatch):
    client, _seen, replies = llm
    replies.append([{"type": "change_qty_by", "line_id": None, "item_id": item_id(client, "Maggi"), "delta": 2, "unit": None}])
    assert lines(say(client, "2 aur maggi")) == [("Maggi", "2", "packet")]


def test_swap_keeps_the_quantity(llm, monkeypatch):
    client, _seen, replies = llm
    lid = line_id(rules(client, monkeypatch, "do kilo atta"), ATTA)
    replies.append([{"type": "swap", "line_id": lid, "to_item_id": item_id(client, "Besan"), "to_name": None, "qty": None, "unit": None}])
    assert lines(say(client, "change atta to besan")) == [("Besan", "2", "kg")]


def test_ordered_mixed_actions(llm, monkeypatch):
    client, _seen, replies = llm
    lid = line_id(rules(client, monkeypatch, "do kilo atta"), ATTA)
    replies.append([
        {"type": "set_qty", "line_id": lid, "qty": 5, "unit": None},
        {"type": "add", "item_id": item_id(client, "Maggi"), "qty": 2, "unit": None, "rate": None, "rate_unit": None, "amount": None, "amount_kind": None},
    ])
    res = say(client, "set atta to 5 and add 2 maggi")
    assert set(lines(res)) == {(ATTA, "5", "kg"), ("Maggi", "2", "packet")}
    replies.append([{"type": "remove", "line_id": lid, "item_id": None}])
    res = say(client, "atta hatao")
    assert lines(res) == [("Maggi", "2", "packet")]


def test_invented_ids_rates_and_items_are_dropped(llm, monkeypatch):
    client, _seen, replies = llm
    lid = line_id(rules(client, monkeypatch, "do kilo atta"), ATTA)
    replies.append([
        {"type": "add", "item_id": 99999, "qty": 1, "unit": None},  # not in the catalogue
        {"type": "set_qty", "line_id": 424242, "qty": 3},  # not on the bill, no name: nothing to set
        {"type": "unknown_item", "name": "caviar", "qty": 1, "unit": "kg", "rate": None},  # never said
        {"type": "set_rate", "line_id": lid, "rate": 39},  # 39 was never said
    ])
    res = say(client, "do kilo atta theek hai")
    assert lines(res) == [(ATTA, "2", "kg")]
    assert res["bill"]["lines"][0]["unit_price"] == "42.00"
    assert not any(row["name"] == "Caviar" for row in res["bill"]["lines"])


def test_rate_said_aloud_and_unknown_item(llm, monkeypatch):
    client, _seen, replies = llm
    lid = line_id(rules(client, monkeypatch, "do kilo atta"), ATTA)
    replies.append([{"type": "set_rate", "line_id": lid, "item_id": None, "rate": 45, "rate_unit": "kg"}])
    res = say(client, "atta 45 rupaye kilo")
    assert res["bill"]["lines"][0]["unit_price"] == "45.00" and lines(res) == [(ATTA, "2", "kg")]
    replies.append([{"type": "unknown_item", "name": "quinoa", "qty": 1, "unit": "kg", "rate": 300, "rate_unit": None}])
    res = say(client, "ek kilo quinoa 300 rupaye")
    rows = {row["name"]: row for row in res["bill"]["lines"]}
    assert rows["Quinoa"]["unit_price"] == "300.00" and rows["Quinoa"]["qty"] == "1"


def test_amount_ka_decides_the_quantity(llm, monkeypatch):
    client, _seen, replies = llm
    replies.append([{"type": "add", "item_id": item_id(client, "Potato"), "qty": 1, "unit": "kg", "rate": None, "rate_unit": None, "amount": 50, "amount_kind": "ka"}])
    res = say(client, "50 ka aloo")
    assert lines(res) == [("Potato", "1.786", "kg")]


def test_guardrails_hold_on_model_output(llm, monkeypatch):
    client, _seen, replies = llm
    lid = line_id(rules(client, monkeypatch, "do kilo atta"), ATTA)
    replies.append([{"type": "set_qty", "line_id": lid, "qty": 100000}])
    res = say(client, "set atta to one lakh")
    assert lines(res) == [(ATTA, "2", "kg")] and "qty_too_big" in [e["type"] for e in res["effects"]]
    replies.append([{"type": "set_qty", "line_id": lid, "qty": 500}])
    res = say(client, "set atta to 500")
    assert lines(res) == [(ATTA, "2", "kg")]
    assert res["clarify"]["context"]["kind"] == "confirm_qty"
    calls = len(_seen)
    yes = say(client, "haan", context=res["clarify"]["context"])  # the app's own question: answered on the rules
    assert yes["parser"] == "rules" and len(_seen) == calls
    assert lines(yes) == [(ATTA, "500", "kg")]
    replies.append([{"type": "set_qty", "line_id": lid, "qty": -5}])
    assert lines(say(client, "set atta to minus 5")) == [(ATTA, "500", "kg")]


def test_big_discount_still_asks(llm, monkeypatch):
    client, _seen, replies = llm
    rules(client, monkeypatch, "do kilo atta")
    replies.append([{"type": "set_discount", "discount_kind": "percent", "discount_value": 80}])
    res = say(client, "80 percent discount")
    assert res["clarify"]["context"]["kind"] == "confirm_discount"
    assert client.get("/api/bill").json()["discount_value"] in ("0", "", "0.00")
    replies.append([{"type": "set_discount", "discount_kind": "percent", "discount_value": 10}])
    res = say(client, "10 percent discount")
    assert client.get("/api/bill").json()["discount_kind"] == "percent"
    replies.append([{"type": "set_discount", "discount_kind": "percent", "discount_value": 15}])  # 15 never said
    say(client, "thoda discount do")
    assert client.get("/api/bill").json()["discount_value"].startswith("10")


def test_gst_customer_query_share(llm, monkeypatch):
    client, _seen, replies = llm
    rules(client, monkeypatch, "do kilo atta")
    replies.append([{"type": "set_gst", "gst_mode": "exclusive", "tax_split": None}])
    res = say(client, "GST alag se lagao")
    assert res["bill"]["gst_mode"] == "exclusive" and res["speech"] == "GST added on top"
    replies.append([{"type": "set_customer", "customer_name": "Ramesh", "customer_phone": None, "customer_gstin": None, "customer_state": None}])
    say(client, "customer ka naam Ramesh")
    assert client.get("/api/bill").json()["customer"]["name"] == "Ramesh"
    replies.append([{"type": "query"}])
    assert "rupees" in say(client, "kitna hua")["speech"].lower()


def test_clarify_with_catalogue_options_offers_choices(llm, monkeypatch):
    client, _seen, replies = llm
    replies.append([{"type": "clarify", "question": "Which oil?", "options": ["Fortune Sunflower Oil", "Mustard Oil"]}])
    res = say(client, "tel do")
    amb = [e for e in res["effects"] if e["type"] == "ambiguous"]
    assert amb and {c["name"] for c in amb[0]["candidates"]} == {"Fortune Sunflower Oil", "Mustard Oil"}
    assert lines(res) == []


def test_free_question_and_its_follow_up_go_back_to_the_model(llm, monkeypatch):
    client, seen, replies = llm
    replies.append([{"type": "clarify", "question": "Kitne packet?", "options": []}])
    res = say(client, "maggi chahiye")
    assert res["clarify"]["context"]["kind"] == "llm_question"
    replies.append([{"type": "add", "item_id": item_id(client, "Maggi"), "qty": 3, "unit": None}])
    res = say(client, "teen", context=res["clarify"]["context"])
    assert seen[-1]["previous_question"] == "Kitne packet?"
    assert lines(res) == [("Maggi", "3", "packet")]


@pytest.mark.parametrize(
    "failure",
    [llm_actions.ActionParseError("ReadTimeout"), llm_actions.ActionParseError("JSONDecodeError"), RuntimeError("bug")],
)
def test_falls_back_to_rules(llm, monkeypatch, failure):
    client, _seen, replies = llm
    replies.append(failure)
    res = say(client, "do kilo atta")
    assert res["parser"] == "rules"
    assert lines(res) == [(ATTA, "2", "kg")]


class _Resp:
    def __init__(self, content, status=200):
        self._content, self.status_code = content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("bad", request=None, response=None)

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def test_call_model_errors_become_action_parse_errors(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    seen = {}

    def timeout(*a, **k):
        seen.update(k)
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(llm_actions.httpx, "post", timeout)
    with pytest.raises(llm_actions.ActionParseError):
        llm_actions.call_model({"utterance": "x", "catalogue": []})
    assert seen["timeout"] == 2.5  # LLM_TIMEOUT_S default
    monkeypatch.setenv("LLM_TIMEOUT_S", "1.2")
    with pytest.raises(llm_actions.ActionParseError):
        llm_actions.call_model({"utterance": "x", "catalogue": []})
    assert seen["timeout"] == 1.2
    for bad in (_Resp("not json"), _Resp(json.dumps({"nope": 1})), _Resp("{}", status=500)):
        monkeypatch.setattr(llm_actions.httpx, "post", lambda *a, _b=bad, **k: _b)
        with pytest.raises(llm_actions.ActionParseError):
            llm_actions.call_model({"utterance": "x", "catalogue": []})
    monkeypatch.setattr(llm_actions.httpx, "post", lambda *a, **k: _Resp(json.dumps({"actions": [{"type": "query"}]})))
    assert llm_actions.call_model({"utterance": "x", "catalogue": []}) == [{"type": "query"}]


def test_http_timeout_end_to_end_falls_back(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")

    def slow(*a, **k):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(llm_actions.httpx, "post", slow)
    res = say(client, "change the quantity of atta to 3")
    assert res["parser"] == "rules"


def test_llm_actions_off_keeps_the_older_model_path(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    monkeypatch.setenv("LLM_ACTIONS", "0")
    monkeypatch.setattr("app.llm._llm_request", lambda text, hint, provider: {"action": "add", "items": [{"name": "Maggi", "qty": 1, "unit": None, "heard": text}]})
    res = say(client, "ek maggi")
    assert res["parser"] == "openai"


def test_rules_only_when_provider_unset(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "")
    called = []
    monkeypatch.setattr(llm_actions, "call_model", lambda *a, **k: called.append(1) or [])
    assert say(client, "do kilo atta")["parser"] == "rules" and called == []


def test_catalogue_is_trimmed_for_big_shops(client):
    from app.db import SessionLocal
    from app.models import Bill, Item

    db = SessionLocal()
    try:
        items = list(db.query(Item).filter(Item.active == 1).all())
        bill = Bill()
        bill.lines = []
        chosen = llm_actions.catalogue_context("do kilo atta aur maggi", items, bill, limit=5)
        names = [item.name for item in chosen]
        assert len(chosen) == 5 and ATTA in names and "Maggi" in names
        assert llm_actions.catalogue_context("x", items, bill, limit=100) == items
    finally:
        db.close()


def test_schema_is_strict_compatible():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert sorted(node["required"]) == sorted(node["properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(llm_actions.SCHEMA)
    kinds = {variant["properties"]["type"]["enum"][0] for variant in llm_actions.SCHEMA["properties"]["actions"]["items"]["anyOf"]}
    assert kinds == set(llm_actions.ACTION_TYPES)


def test_long_input_is_summarised(llm, monkeypatch):
    client, _seen, replies = llm
    ids = [item_id(client, name) for name in ("Maggi", "Sugar", "Besan", "Poha")]
    replies.append([{"type": "add", "item_id": i, "qty": 1, "unit": None} for i in ids])
    rant = "aaj bahut bheed hai bhaiya, mehmaan aane wale hain " * 6 + " ek maggi ek chini ek besan ek poha"
    res = say(client, rant)
    assert len(res["bill"]["lines"]) == 4
    assert res["speech"].startswith("Added 4 items")
