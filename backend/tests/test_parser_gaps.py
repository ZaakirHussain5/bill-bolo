"""Voice-parsing gaps closed for the finale: rates said aloud, generic "tel", fractions,
add and remove in one sentence, and long rants. Rules parser only (no LLM key in tests)."""

from decimal import Decimal

import pytest

from app import llm
from app.billing import apply_parsed, parsed_for_json
from app.parser import parse


def say(client, text, context=None, lang=None):
    headers = {"X-Bill-Lang": lang} if lang else {}
    res = client.post("/api/bill/utterance", json={"text": text, "context": context}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def fresh(client):
    bill = client.get("/api/bill").json()
    for line in bill["lines"]:
        client.delete(f"/api/bill/lines/{line['id']}")


def lines(res):
    return {row["name"]: (row["qty"], row["unit"], row["unit_price"]) for row in res["bill"]["lines"]}


def kinds(res):
    return [effect["type"] for effect in res["effects"]]


ATTA, MILK, MAGGI, PARLE, SUGAR, LUX = (
    "Aashirvaad Atta",
    "Amul Taaza Milk",
    "Maggi",
    "Parle-G",
    "Sugar",
    "Lux Soap",
)


# ---------------------------------------------------------------- 1. rate by voice


@pytest.mark.parametrize(
    "text, name, qty, price",
    [
        ("doodh 30 rupaye", MILK, "1", "30.00"),
        ("2 kilo atta 45 rupaye kilo", ATTA, "2", "45.00"),
        ("2 kilo atta 45 rupaye per kilo", ATTA, "2", "45.00"),
        ("do kilo atta 45 rs/kg", ATTA, "2", "45.00"),
        ("2 kilo atta ₹45/kg", ATTA, "2", "45.00"),
        ("maggi 14 ka", MAGGI, "1", "14.00"),
        ("milk at 30", MILK, "1", "30.00"),
        ("milk @30", MILK, "1", "30.00"),
        ("2 milk at ₹30", MILK, "2", "30.00"),
        ("ek lux soap 40 wala", LUX, "1", "40.00"),
        ("10 ka parle g", PARLE, "1", "10.00"),
        ("2 parle g 12 ka", PARLE, "2", "12.00"),
        ("do doodh pachas rupaye", MILK, "2", "50.00"),
        ("milk rate 31", MILK, "1", "31.00"),
        ("2 milk for 60 rupees", MILK, "2", "30.00"),
        ("2 kilo atta 90 ka", ATTA, "2", "45.00"),
    ],
)
def test_rate_said_aloud_overrides_catalogue(client, text, name, qty, price):
    res = say(client, text)
    assert lines(res) == {name: (qty, lines(res)[name][1], price)}, res["speech"]
    assert "rate set to" in res["speech"]


def test_rate_total_is_amount_of_the_bill(client):
    res = say(client, "2 kilo atta 45 rupaye kilo")
    assert res["bill"]["payable"] == "90.00"


def test_ka_on_loose_goods_is_rupees_worth(client):
    res = say(client, "100 ka atta")
    (qty, unit, price), = lines(res).values()
    assert (unit, price) == ("kg", "42.00") and qty == "2.381"
    assert res["bill"]["payable"] == "100.00"
    fresh(client)
    assert lines(say(client, "100 rupees worth of atta")) == {ATTA: ("2.381", "kg", "42.00")}


def test_ka_on_packed_goods_is_the_pack_price(client):
    assert lines(say(client, "50 ka maggi")) == {MAGGI: ("1", "packet", "50.00")}


def test_rate_on_a_line_already_on_the_bill_keeps_its_quantity(client):
    say(client, "3 doodh")
    res = say(client, "doodh 30 rupaye")
    assert lines(res) == {MILK: ("3", "packet", "30.00")}
    assert kinds(res) == ["rate_set"]
    res = say(client, "doodh 32 rupaye kar do")
    assert lines(res) == {MILK: ("3", "packet", "32.00")}


def test_update_rate_and_quantity_together(client):
    say(client, "2 kilo atta")
    res = say(client, "atta 5 kilo 50 rupaye kilo kar do")
    assert lines(res) == {ATTA: ("5", "kg", "50.00")}


def test_unknown_item_with_a_rate_is_complete(client):
    res = say(client, "add one kilo quinoa at 300 rupees")
    assert lines(res) == {"Quinoa": ("1", "kg", "300.00")}
    assert res["bill"]["missing_rates"] == 0 and res["bill"]["ready"]


def test_same_item_rate_override_merges_and_latest_rate_wins(client):
    say(client, "2 kilo atta 45 rupaye kilo")
    res = say(client, "1 kilo atta 50 rupaye kilo")
    assert lines(res) == {ATTA: ("3", "kg", "50.00")}


def test_rate_per_gram_and_per_100_gram_convert_to_the_catalogue_unit(client):
    assert lines(say(client, "2 kilo atta 0.05 rupaye per gram")) == {ATTA: ("2", "kg", "50.00")}
    fresh(client)
    assert lines(say(client, "2 kilo atta 5 rupaye per 100 gram")) == {ATTA: ("2", "kg", "50.00")}


def test_price_said_with_a_dozen_is_per_dozen(client):
    res = say(client, "ek dozen anda 84 rupaye")
    assert lines(res) == {"Eggs": ("12", "piece", "7.00")}
    assert res["bill"]["payable"] == "84.00"


def test_rate_word_after_the_price_is_not_an_item(client):
    res = say(client, "ek kilo atta 40 ka rate")
    assert lines(res) == {ATTA: ("1", "kg", "40.00")} and res["clarify"] is None


@pytest.mark.parametrize("text", ["doodh 0 rupaye", "2 milk at 9999999", "milk for 0 rupees"])
def test_silly_rates_are_refused_and_the_catalogue_rate_kept(client, text):
    res = say(client, text)
    assert "rate_error" in kinds(res)
    assert all(row["unit_price"] != "0.00" for row in res["bill"]["lines"])
    assert "doesn't look right" in res["speech"]


def test_ambiguous_item_with_rate_keeps_the_rate_through_choose(client):
    res = say(client, "ek soap 40 wala")
    assert "ambiguous" in kinds(res)
    effect = next(e for e in res["effects"] if e["type"] == "ambiguous")
    lux = next(c for c in effect["candidates"] if c["name"] == LUX)
    chosen = client.post(
        "/api/bill/choose",
        json={"item_id": lux["item_id"], "qty": effect["qty"], "unit": effect["unit"], "heard": effect["heard"]},
    ).json()
    assert [(row["name"], row["qty"], row["unit_price"]) for row in chosen["lines"]] == [(LUX, "1", "40.00")]


def test_ambiguous_item_whose_price_matches_one_candidate_resolves(client):
    res = say(client, "ek soap 35 wala")
    assert lines(res) == {"Santoor Soap": ("1", "piece", "35.00")}


def test_rate_phrases_do_not_change_plain_quantities(client):
    assert lines(say(client, "do kilo atta, ek parle g, teen amul milk")) == {
        ATTA: ("2", "kg", "42.00"),
        PARLE: ("1", "packet", "10.00"),
        MILK: ("3", "packet", "28.00"),
    }


def test_parser_rate_fields():
    item = parse("2 kilo atta 45 rupaye kilo")["items"][0]
    assert (item["name"], item["qty"], item["unit"], item["rate"], item["rate_unit"]) == ("atta", Decimal(2), "kg", Decimal(45), "kg")
    item = parse("100 ka atta")["items"][0]
    assert (item["name"], item["amount"], item["amount_kind"], item["qty_given"]) == ("atta", Decimal(100), "ka", False)
    item = parse("2 milk for 60 rupees")["items"][0]
    assert (item["amount"], item["amount_kind"], item["qty"]) == (Decimal(60), "total", Decimal(2))
    assert "rate" not in parse("2 kilo atta")["items"][0]


def test_two_priced_items_in_one_sentence(client):
    res = say(client, "maggi 14 ka doodh 30 rupaye")
    assert lines(res) == {MAGGI: ("1", "packet", "14.00"), MILK: ("1", "packet", "30.00")}
    fresh(client)
    res = say(client, "100 ka atta, 50 ka doodh")
    assert set(lines(res)) == {ATTA, MILK}


# ---------------------------------------------------------------- 2. generic "tel"


@pytest.mark.parametrize("text", ["tel", "oil", "2 oil", "do litre tel", "ek litre cooking oil", "तेल"])
def test_generic_oil_asks_which_one(client, text):
    res = say(client, text)
    assert res["bill"]["lines"] == []
    effect = next(e for e in res["effects"] if e["type"] == "ambiguous")
    assert {c["name"] for c in effect["candidates"]} == {"Fortune Sunflower Oil", "Mustard Oil"}
    assert res["speech"] == "Which one?"


def test_choosing_an_oil_finishes_the_order(client):
    res = say(client, "do litre tel")
    effect = next(e for e in res["effects"] if e["type"] == "ambiguous")
    pick = next(c for c in effect["candidates"] if c["name"] == "Mustard Oil")
    done = client.post(
        "/api/bill/choose",
        json={"item_id": pick["item_id"], "qty": effect["qty"], "unit": effect["unit"], "heard": effect["heard"]},
    ).json()
    assert [(row["name"], row["qty"], row["unit"]) for row in done["lines"]] == [("Mustard Oil", "2", "l")]


@pytest.mark.parametrize(
    "text, name",
    [
        ("sarson tel 1 litre", "Mustard Oil"),
        ("mustard oil ek litre", "Mustard Oil"),
        ("ek litre fortune oil", "Fortune Sunflower Oil"),
        ("2 litre sunflower oil", "Fortune Sunflower Oil"),
    ],
)
def test_named_oils_still_resolve(client, text, name):
    assert list(lines(say(client, text))) == [name]


def test_generic_oil_does_not_hijack_other_words(client):
    assert list(lines(say(client, "2 kilo atta"))) == [ATTA]


# ---------------------------------------------------------------- 3. fractions


@pytest.mark.parametrize(
    "text, qty, unit",
    [
        ("pav kilo atta", "0.25", "kg"),
        ("pav kilo chini", "0.25", "kg"),
        ("pao kilo atta", "0.25", "kg"),
        ("aadha kilo atta", "0.5", "kg"),
        ("adha kilo atta", "0.5", "kg"),
        ("dedh kilo atta", "1.5", "kg"),
        ("dhai kilo atta", "2.5", "kg"),
        ("sawa kilo atta", "1.25", "kg"),
        ("paune do kilo atta", "1.75", "kg"),
        ("paune kilo atta", "0.75", "kg"),
        ("pauna kilo atta", "0.75", "kg"),
        ("saade teen kilo atta", "3.5", "kg"),
        ("पाव किलो आटा", "0.25", "kg"),
        ("डेढ़ किलो आटा", "1.5", "kg"),
    ],
)
def test_fractions_by_voice(text, qty, unit):
    item = parse(text)["items"][0]
    assert (str(item["qty"]), item["unit"]) == (qty, unit)
    assert item["name"] in {"atta", "chini"}


def test_pav_kilo_chai_patti_parses_a_quarter_kilo():
    item = parse("pav kilo chai patti")["items"][0]
    assert (item["name"], item["qty"], item["unit"], item["qty_given"]) == ("chai patti", Decimal("0.25"), "kg", True)


def test_pav_kilo_on_loose_goods_bills_a_quarter(client):
    assert lines(say(client, "pav kilo chini")) == {SUGAR: ("0.25", "kg", "46.00")}
    both = say(client, "dedh kilo atta")  # 0.25 kg sugar 11.50 + 1.5 kg atta 63.00 = 74.50
    assert both["bill"]["gross_total"] == "74.50"


def test_pav_kilo_on_a_packet_item_asks_for_packets(client):
    res = say(client, "pav kilo chai patti")
    assert res["bill"]["lines"] == []
    assert res["clarify"]["context"]["name"] == "Tata Tea Gold"
    assert res["speech"] == "How many Tata Tea Gold?"
    again = say(client, "2", context=res["clarify"]["context"])
    assert lines(again) == {"Tata Tea Gold": ("2", "packet", "145.00")}


def test_pav_alone_is_not_a_quarter():
    item = parse("do pav")["items"][0]
    assert item["qty"] == Decimal(2) and item["name"] == "pav"


def test_runon_with_pav_splits_items():
    names = [i["name"] for i in parse("do kilo atta pav kilo chini")["items"]]
    assert names == ["atta", "chini"]


# ---------------------------------------------------------------- 4. add and remove in one sentence


@pytest.mark.parametrize(
    "text",
    [
        "2 maggi daalo, atta hatao",
        "add 2 maggi and remove atta",
        "atta hatao aur 2 maggi daalo",
        "2 maggi jod do aur atta nikaal do",
        "remove atta and add 2 maggi",
    ],
)
def test_add_and_remove_in_one_sentence(client, text):
    say(client, "do kilo atta, ek parle g")
    res = say(client, text)
    assert lines(res) == {PARLE: ("1", "packet", "10.00"), MAGGI: ("2", "packet", "14.00")}
    assert kinds(res).count("removed") == 1
    assert "Added one item" in res["speech"] and "Removed Aashirvaad Atta" in res["speech"]


def test_remove_target_not_on_the_bill_is_said(client):
    say(client, "ek parle g")
    res = say(client, "2 maggi daalo, atta hatao")
    assert lines(res) == {PARLE: ("1", "packet", "10.00"), MAGGI: ("2", "packet", "14.00")}
    assert "Aashirvaad Atta is not on the bill" in res["speech"] or "Atta is not on the bill" in res["speech"]


def test_two_removals_and_an_add(client):
    say(client, "do kilo atta, ek parle g, teen milk")
    res = say(client, "2 maggi daalo aur atta aur parle g hatao")
    assert lines(res) == {MILK: ("3", "packet", "28.00"), MAGGI: ("2", "packet", "14.00")}
    assert "Removed 2 items" in res["speech"]


def test_a_plain_remove_list_is_still_only_a_remove(client):
    say(client, "do kilo atta, ek parle g, teen milk")
    res = say(client, "atta aur parle g hatao")
    assert lines(res) == {MILK: ("3", "packet", "28.00")}
    assert parse("atta aur besan hatao")["action"] == "remove"
    assert parse("remove atta and besan")["action"] == "remove"
    assert "remove" not in parse("atta hatao")


def test_parser_add_and_remove_shape():
    out = parse("2 maggi daalo, atta hatao")
    assert out["action"] == "add" and out["remove"] == ["atta"]
    assert [(i["name"], i["qty"]) for i in out["items"]] == [("maggi", Decimal(2))]
    assert parsed_for_json(out)["remove"] == ["atta"]


def test_add_and_remove_in_hindi_script(client):
    say(client, "do kilo atta")
    res = say(client, "दो मैगी जोड़ दो और आटा हटाओ")
    assert lines(res) == {MAGGI: ("2", "packet", "14.00")}


# ---------------------------------------------------------------- 5. long input

RANT = (
    "bhaiya suno na, kal main aaya tha aur tumne mujhe bola tha ki aaj tak ka hisaab clear kar dunga, "
    "par aaj mera mood theek nahi hai, bahut garmi hai, bijli bhi nahi aa rahi, mere ghar mein mehmaan "
    "aaye hue hain isliye do kilo atta chahiye, aur ek packet maggi, teen amul doodh, paanch kilo chawal, "
    "aadha kilo cheeni, ek litre sarson tel, arre haan do sabun lux wala bhi daal dena, aur haan mera naam "
    "Ramesh hai jo gali ke us paar rehta hai, bas itna hi hai bhaiya jaldi karo mujhe der ho rahi hai "
    "kyunki meri biwi wait kar rahi hai ghar par aur bacche school se aane wale hain isliye please jaldi "
    "karo bhaiya sunte ho na main kya keh raha hoon"
)
ENGLISH_RANT = (
    "um so basically I was telling my wife that we need a lot of things today you know like two kilo atta "
    "and then one Parle-G and three Amul milk and also some sugar maybe one kilo and uh my mother in law is "
    "coming tomorrow so we need good tea like Tata tea two packets and then the kids want maggi so four maggi "
    "and I was thinking about the festival which is coming next week and all the guests so please make it "
    "fast because I am running late for work and the traffic is horrible these days and everything is so "
    "expensive now compared to last year when we used to pay half of this much for the same things honestly it is crazy"
)


def test_long_rant_gets_a_short_summary_not_an_echo(client):
    assert len(RANT) > 600
    res = say(client, RANT)
    assert len(res["speech"]) < 160 and len(res["spoken"]) < 160
    assert "bhaiya" not in res["speech"].lower() and "biwi" not in res["speech"].lower()
    assert res["speech"].startswith("Added 7 items, bill total ")
    assert "and 4 more" in res["speech"]
    assert set(lines(res)) == {ATTA, MAGGI, MILK, "Sona Masoori Rice", SUGAR, "Mustard Oil", LUX}
    assert lines(res)[ATTA][:2] == ("2", "kg") and lines(res)[SUGAR][:2] == ("0.5", "kg")
    assert all(len(row["heard"]) <= 120 for row in res["bill"]["lines"])
    assert all(len(effect.get("heard", "")) <= 120 for effect in res["effects"])
    assert not any(row["needs_rate"] for row in res["bill"]["lines"])  # no junk lines waiting for a rate


def test_long_english_rant_parses_the_items(client):
    res = say(client, ENGLISH_RANT)
    assert len(res["speech"]) < 200
    assert lines(res)[ATTA][:2] == ("2", "kg") and lines(res)["Tata Tea Gold"][:2] == ("2", "packet")
    assert lines(res)[MAGGI][:2] == ("4", "packet") and lines(res)[SUGAR][:2] == ("1", "kg")
    assert set(lines(res)) == {ATTA, PARLE, MILK, SUGAR, "Tata Tea Gold", MAGGI}
    assert not any(row["needs_rate"] for row in res["bill"]["lines"])


def test_long_rant_in_hinglish_and_hindi_replies_short(client):
    for lang in ("hinglish", "hi"):
        fresh(client)
        res = say(client, RANT, lang=lang)
        assert len(res["speech"]) < 200, lang
        assert "RANT" not in res["speech"]


def test_over_a_thousand_characters_is_accepted(client):
    text = RANT + ", " + RANT
    assert len(text) > 1000
    res = say(client, text)
    assert len(res["speech"]) < 200
    assert lines(res)[ATTA][:2] == ("4", "kg")


def test_rant_with_nothing_to_bill_says_so_briefly(client):
    res = say(client, "mera mood bahut kharab hai " * 20)
    assert res["bill"]["lines"] == []
    assert len(res["speech"]) < 160


def test_a_normal_utterance_is_not_summarised(client):
    res = say(client, "do kilo atta, ek parle g, teen amul milk")
    assert res["speech"] == "Added 3 items"
    assert "long_input" not in kinds(res)


def test_unknown_item_in_a_long_rant_needs_a_unit_or_a_rate(client):
    text = "bhaiya ek baat sunna kal raat ko bahut baarish hui thi aur hamare ghar mein pani bhar gaya tha " * 3
    res = say(client, text + ", do kilo quinoa, teen din pehle wahi baat")
    assert [row["name"] for row in res["bill"]["lines"]] == ["Quinoa"]


# ---------------------------------------------------------------- the existing fixes, and the demo


def test_scripted_demo_still_bills_178_then_150(client):
    res = say(client, "two kilo atta, one Parle-G, three Amul milk")
    assert res["bill"]["payable"] == "178.00"
    res = say(client, "no, two milk")
    assert res["bill"]["payable"] == "150.00"


@pytest.mark.parametrize(
    "setup, text, expected",
    [
        (["do kilo atta, ek parle g, teen amul milk"], "3 nahi 2 doodh", {ATTA: "2", PARLE: "1", MILK: "2"}),
        (["do kilo atta, ek parle g, teen amul milk"], "atta nahi 2 maggi", {PARLE: "1", MILK: "3", MAGGI: "2"}),
        (["do kilo atta, ek parle g, teen amul milk"], "doodh nahi chahiye", {ATTA: "2", PARLE: "1"}),
        ([], "um, two maggi. uh, one milk.", {MAGGI: "2", MILK: "1"}),
        ([], "1 maggi, 1 maggi, 1 maggi", {MAGGI: "3"}),
    ],
)
def test_earlier_fixes_still_work(client, setup, text, expected):
    for step in setup:
        say(client, step)
    res = say(client, text)
    assert {name: qty for name, (qty, _unit, _price) in lines(res).items()} == expected


# ---------------------------------------------------------------- the LLM path matches the rules path


def test_llm_schema_is_strict_and_carries_rates_and_removals():
    props = llm.SCHEMA["properties"]["items"]["items"]
    assert set(props["required"]) == set(props["properties"])
    assert set(llm.SCHEMA["required"]) == set(llm.SCHEMA["properties"])
    assert {"rate", "rate_unit", "amount", "amount_kind"} <= set(props["properties"])
    assert "remove" in llm.SCHEMA["properties"]


def _item(name, qty=None, unit=None, rate=None, rate_unit=None, amount=None, amount_kind=None):
    return {"name": name, "qty": qty, "unit": unit, "rate": rate, "rate_unit": rate_unit, "amount": amount, "amount_kind": amount_kind}


@pytest.fixture()
def model(client, monkeypatch):
    """Switch the app to the model path with a canned model answer. No network."""
    answer = {}

    def fake_request(text, hint, provider):
        return llm._coerce(answer["data"], text.strip())

    monkeypatch.setattr(llm, "llm_provider", lambda: "openai")
    monkeypatch.setattr(llm, "_llm_request", fake_request)

    def reply(data):
        answer["data"] = data

    return reply


def test_llm_rate_and_amount_behave_like_the_rules(client, model):
    model({"action": "add", "remove": [], "items": [_item("atta", 2, "kilo", rate=45, rate_unit="kilo")]})
    res = say(client, "2 kilo atta 45 rupaye kilo")
    assert res["parser"] == "openai"
    assert lines(res) == {ATTA: ("2", "kg", "45.00")}
    fresh(client)
    model({"action": "add", "remove": [], "items": [_item("atta", None, None, amount=100, amount_kind="ka")]})
    assert lines(say(client, "100 ka atta")) == {ATTA: ("2.381", "kg", "42.00")}
    fresh(client)
    model({"action": "add", "remove": [], "items": [_item("maggi", None, None, amount=14, amount_kind="ka")]})
    assert lines(say(client, "maggi 14 ka")) == {MAGGI: ("1", "packet", "14.00")}
    fresh(client)
    model({"action": "add", "remove": [], "items": [_item("milk", 2, None, amount=60, amount_kind="total")]})
    assert lines(say(client, "2 milk for 60 rupees")) == {MILK: ("2", "packet", "30.00")}


def test_llm_add_and_remove_and_plain_items_unchanged(client, model):
    say(client, "do kilo atta")
    model({"action": "add", "remove": ["atta"], "items": [_item("maggi", 2)]})
    res = say(client, "2 maggi daalo, atta hatao")
    assert lines(res) == {MAGGI: ("2", "packet", "14.00")}
    assert "Added one item" in res["speech"] and "Removed Aashirvaad Atta" in res["speech"]
    fresh(client)
    # no quantity said and no price: the old behaviour, one of it
    model({"action": "add", "remove": [], "items": [_item("doodh")]})
    assert lines(say(client, "doodh")) == {MILK: ("1", "packet", "28.00")}


def test_llm_long_rant_gets_the_short_summary(client, model):
    model({"action": "add", "remove": [], "items": [_item("atta", 2, "kilo"), _item("maggi", 1, "packet")]})
    res = say(client, RANT)
    assert res["speech"].startswith("Added 2 items, bill total ")
    assert len(res["speech"]) < 120
    assert all(len(row["heard"]) <= 120 for row in res["bill"]["lines"])


def test_llm_long_input_flag_and_short_heard():
    parsed = llm._coerce({"action": "add", "remove": [], "items": [_item("atta", 2, "kilo")]}, RANT)
    assert parsed["long_input"] is True
    assert len(parsed["items"][0]["heard"]) <= 120
    assert "long_input" not in llm._coerce({"action": "add", "remove": [], "items": [_item("atta", 2, "kilo")]}, "do kilo atta")


def test_rules_parse_sets_the_long_flag():
    assert parse(RANT).get("long_input") is True
    assert "long_input" not in parse("do kilo atta")
