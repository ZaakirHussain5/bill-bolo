"""Set-quantity commands: "change the quantity of Aashirvaad Atta to 10" sets the existing line.

It must never become a new item called "Quantity Of ...". English, Hinglish and Hindi (Devanagari).
Rules parser (LLM_PROVIDER is empty in tests); the model path is covered with a fake model."""

import pytest

from app.parser import parse


def say(client, text, context=None):
    res = client.post("/api/bill/utterance", json={"text": text, "context": context})
    assert res.status_code == 200, res.text
    return res.json()


def clear_bill(client):
    for line in client.get("/api/bill").json()["lines"]:
        client.delete(f"/api/bill/lines/{line['id']}")


def lines(res):
    return [(row["name"], row["qty"], row["unit"]) for row in res["bill"]["lines"]]


ATTA = "Aashirvaad Atta"

TEN_KG_PHRASES = [
    # English
    "change the quantity of Aashirvaad Atta to 10",
    "change the quantity of Ashirwad Atta to 10",  # the screenshot: spelling variant
    "Change the quantity of Ashirwad atta to ten",
    "update the quantity of atta to 10",
    "set the quantity of atta to 10",
    "make the quantity of atta 10",
    "quantity of atta 10",
    "quantity of Ashirwad atta to 10 kg",
    "update quantity of atta to 10 kilo",
    "please change atta quantity to 10",
    "set atta to 10",
    "set Ashirwad atta to 10 kg",
    "make atta 10 kilo",
    "atta 10 kilo kar do",
    "increase atta to 10",
    # Hinglish
    "atta ki quantity 10 karo",
    "atta ki quantity 10 kar do",
    "Ashirwad atta ki quantity 10 kg kar do",
    "atta ka qty 10 karo",
    "atta 10 kar do",
    "atta ko 10 karo",
    "atta ko 10 kilo kar do",
    "atta ko das kilo kar do",
    "atta ki matra 10 kar do",
    "atta ki quantity 10 kijiye",
    # Hindi
    "आटे की मात्रा 10 कर दो",
    "आटा की मात्रा 10 करो",
    "आशीर्वाद आटा की क्वांटिटी 10 करो",
    "आटे को दस किलो कर दो",
    "आटा 10 कर दो",
    "आटा को 10 करो",
]


@pytest.mark.parametrize("phrase", TEN_KG_PHRASES)
def test_set_quantity_updates_the_existing_line(client, phrase):
    clear_bill(client)
    say(client, "do kilo atta")
    res = say(client, phrase)
    assert lines(res) == [(ATTA, "10", "kg")], phrase  # one line, 10 in the line's own unit, no new item
    assert [effect["type"] for effect in res["effects"]] == ["updated"]
    assert res["parsed"]["action"] == "update"
    assert res["parser"] == "rules"
    assert res["speech"] == "Aashirvaad Atta set to 10"


def test_the_bug_report_exactly(client):
    """Atta on the bill; "change the quantity of Aashirvaad Atta to 10" used to add "Quantity Of Aashirvaad Atta"."""
    clear_bill(client)
    say(client, "2 kilo atta")
    res = say(client, "Change the quantity of Aashirvaad Atta to 10")
    names = [row["name"] for row in res["bill"]["lines"]]
    assert names == [ATTA]
    assert not any(name.lower().startswith(("quantity", "change", "set", "update")) for name in names)
    line = res["bill"]["lines"][0]
    assert (line["qty"], line["unit"]) == ("10", "kg")
    assert line["unit_price"] == "42.00"  # still the catalogue rate, no rate-required card
    assert res["clarify"] is None


@pytest.mark.parametrize(
    "phrase",
    [
        "change the quantity of Ashirwad Atta to 10",
        "quantity of atta 10",
        "atta ki quantity 10 karo",
        "set atta to 10",
        "आटे की मात्रा 10 कर दो",
    ],
)
def test_no_item_starts_with_a_command_word(phrase):
    parsed = parse(phrase)
    assert parsed["action"] == "update"
    assert len(parsed["items"]) == 1
    name = parsed["items"][0]["name"].lower()
    assert not name.startswith(("quantity", "qty", "change", "set", "update", "matra"))
    assert parsed["items"][0]["qty"] == 10


def test_unit_in_the_command_converts(client):
    clear_bill(client)
    say(client, "do kilo atta")
    res = say(client, "set atta to 500 gram")
    assert lines(res) == [(ATTA, "0.5", "kg")]
    res = say(client, "atta ki quantity 1500 gram karo")
    assert lines(res) == [(ATTA, "1.5", "kg")]
    # A unit that does not fit the item (packets of loose atta) keeps the line's own unit.
    res = say(client, "set atta to 4 packet")
    assert lines(res) == [(ATTA, "4", "kg")]


def test_fractions_and_hindi_number_words(client):
    clear_bill(client)
    say(client, "do kilo atta")
    assert lines(say(client, "set atta to dedh kilo")) == [(ATTA, "1.5", "kg")]
    assert lines(say(client, "atta ko paanch kilo kar do")) == [(ATTA, "5", "kg")]
    assert lines(say(client, "आटे को दस किलो कर दो")) == [(ATTA, "10", "kg")]


def test_other_lines_are_left_alone(client):
    clear_bill(client)
    say(client, "do kilo atta")
    say(client, "teen maggi")
    res = say(client, "set the quantity of atta to 10")
    rows = {name: (qty, unit) for name, qty, unit in lines(res)}
    assert rows[ATTA] == ("10", "kg")
    assert rows["Maggi"] == ("3", "packet")
    assert len(rows) == 2


def test_several_items_in_one_command(client):
    clear_bill(client)
    say(client, "do kilo atta")
    say(client, "ek besan")
    res = say(client, "set atta to 7 and besan to 3")
    assert set(lines(res)) == {("Besan", "3", "kg"), (ATTA, "7", "kg")}
    assert res["speech"] == "Updated 2 items"
    res = say(client, "atta ki quantity 4 karo aur besan 2 kar do")
    assert set(lines(res)) == {("Besan", "2", "kg"), (ATTA, "4", "kg")}


def test_it_and_this_set_the_last_line(client):
    clear_bill(client)
    say(client, "do kilo atta")
    say(client, "ek besan")
    res = say(client, "make it 6")
    assert set(lines(res)) == {("Besan", "6", "kg"), (ATTA, "2", "kg")}


def test_item_not_on_the_bill_is_added_at_that_quantity(client):
    """Documented call: setting an item that is not on the bill adds it at that quantity and its catalogue rate."""
    clear_bill(client)
    say(client, "do kilo atta")
    res = say(client, "set the quantity of maggi to 5")
    rows = {row["name"]: row for row in res["bill"]["lines"]}
    assert rows["Maggi"]["qty"] == "5" and rows["Maggi"]["unit"] == "packet" and rows["Maggi"]["unit_price"] == "14.00"
    assert rows[ATTA]["qty"] == "2"
    assert [effect["type"] for effect in res["effects"]] == ["added"]
    clear_bill(client)
    res = say(client, "change the quantity of atta to 10")  # empty bill
    assert lines(res) == [(ATTA, "10", "kg")]


def test_unknown_product_is_a_normal_unknown_item_not_a_command_name(client):
    clear_bill(client)
    res = say(client, "set quinoa to 5")
    assert [row["name"] for row in res["bill"]["lines"]] == ["Quinoa"]
    assert [effect["type"] for effect in res["effects"]] == ["unknown"]


def test_no_number_asks_how_many(client):
    clear_bill(client)
    say(client, "do kilo atta")
    for phrase in ("change the quantity of atta", "quantity of atta", "atta ki quantity"):
        res = say(client, phrase)
        assert lines(res) == [(ATTA, "2", "kg")], phrase  # never set to 1
        assert res["clarify"] is not None
        assert "Quantity" not in [name for name, _, _ in lines(res)]


def test_zero_removes_the_line(client):
    clear_bill(client)
    say(client, "do kilo atta")
    res = say(client, "set the quantity of atta to 0")
    assert lines(res) == []
    assert [effect["type"] for effect in res["effects"]] == ["removed"]


def test_guardrails_still_apply(client):
    clear_bill(client)
    say(client, "do kilo atta")
    too_big = say(client, "set the quantity of atta to 100000")
    assert lines(too_big) == [(ATTA, "2", "kg")]
    assert [effect["type"] for effect in too_big["effects"]] == ["qty_too_big"]
    negative = say(client, "set atta to minus 5")
    assert lines(negative) == [(ATTA, "2", "kg")]
    big = say(client, "set the quantity of atta to 500")
    assert lines(big) == [(ATTA, "2", "kg")]  # held for a yes
    assert big["clarify"]["context"]["kind"] == "confirm_qty"
    assert lines(say(client, "no", context=big["clarify"]["context"])) == [(ATTA, "2", "kg")]
    big = say(client, "set the quantity of atta to 500")
    assert lines(say(client, "yes", context=big["clarify"]["context"])) == [(ATTA, "500", "kg")]


def test_a_rate_said_with_it_changes_only_that_line_rate(client):
    clear_bill(client)
    say(client, "do kilo atta")
    res = say(client, "set atta to 10 kilo at 45 rupaye kilo")
    row = res["bill"]["lines"][0]
    assert (row["name"], row["qty"], row["unit"]) == (ATTA, "10", "kg")
    assert row["unit_price"] == "45.00"
    assert len(res["bill"]["lines"]) == 1


def test_plain_adds_and_older_phrases_are_unchanged():
    assert parse("add parle g paanch kar do")["action"] == "add"
    assert parse("parle g paanch kar do")["action"] == "update"
    assert parse("do kilo atta")["action"] == "add"
    assert parse("atta 2 kilo")["action"] == "add"
    assert parse("add 2 kilo atta")["action"] == "add"
    assert parse("nahi, make it two lux soap")["action"] == "update"
    assert parse("nahi do doodh")["action"] == "update"
    assert parse("make atta 10 kilo")["action"] == "update"
    assert "set_qty" not in parse("do kilo atta")
    assert parse("atta ka total kitna hua")["action"] == "query"


def test_add_still_adds_to_the_line(client):
    clear_bill(client)
    say(client, "do kilo atta")
    res = say(client, "add 3 kilo atta")
    assert lines(res) == [(ATTA, "5", "kg")]


def test_hinglish_and_hindi_replies(client):
    clear_bill(client)
    say(client, "do kilo atta")
    res = client.post("/api/bill/utterance", json={"text": "आटा 10 कर दो"}, headers={"X-Bill-Lang": "hi"}).json()
    assert lines(res) == [(ATTA, "10", "kg")]
    assert "10" in res["speech"]


# ---- the model path (LLM_PROVIDER=openai) ---------------------------------------------------


def test_model_is_skipped_for_set_quantity(client, monkeypatch):
    from app.db import SessionLocal
    from app.llm import start_parse

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    called = []
    monkeypatch.setattr("app.llm._llm_request", lambda *a: called.append(a) or {"action": "add", "items": []})
    db = SessionLocal()
    try:
        parsed, provider = start_parse("change the quantity of Ashirwad Atta to 10", db).result()
    finally:
        db.close()
    assert provider == "rules" and called == []
    assert parsed["action"] == "update" and parsed["items"][0]["name"] == "aashirvaad atta"


def test_model_names_never_keep_command_words():
    from app.llm import _coerce

    data = {
        "action": "add",
        "items": [{"name": "Quantity of Aashirvaad Atta", "qty": 10, "unit": None, "rate": None, "rate_unit": None, "amount": None, "amount_kind": None}],
        "remove": [],
    }
    out = _coerce(data, "change the quantity of Aashirvaad Atta to 10")
    assert out["action"] == "update"
    assert [item["name"] for item in out["items"]] == ["Aashirvaad Atta"]
    plain = _coerce(
        {"action": "add", "items": [{"name": "Atta", "qty": 2, "unit": "kilo", "rate": None, "rate_unit": None, "amount": None, "amount_kind": None}], "remove": []},
        "do kilo atta",
    )
    assert plain["action"] == "add"
