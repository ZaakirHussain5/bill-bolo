from decimal import Decimal

from app.parser import parse


def _items(text):
    parsed = parse(text)
    return parsed["action"], [(item["name"], item["qty"], item["unit"]) for item in parsed["items"]]


def test_demo_phrases():
    action, items = _items("do kilo atta, ek Parle-G, teen Amul doodh")
    assert action == "add"
    assert items == [
        ("atta", Decimal(2), "kg"),
        ("parle g", Decimal(1), None),
        ("amul doodh", Decimal(3), None),
    ]

    action, items = _items("nahi, do doodh")
    assert action == "update"
    assert items == [("doodh", Decimal(2), None)]

    action, items = _items("aur ek soap")
    assert action == "add"
    assert items == [("soap", Decimal(1), None)]

    assert parse("kitna hua?")["action"] == "query"
    assert parse("kitna hua?")["items"] == []
    assert parse("bill bhejo")["action"] == "share"
    assert parse("atta hatao")["action"] == "remove"
    assert parse("naya bill")["action"] == "clear"


def test_quantities_units_and_scripts():
    assert _items("aadha kilo chini")[1] == [("chini", Decimal("0.5"), "kg")]
    assert _items("dhai kilo aata")[1] == [("atta", Decimal("2.5"), "kg")]
    assert _items("sawa kilo sugar")[1] == [("sugar", Decimal("1.25"), "kg")]
    assert _items("paune do kilo chawal")[1] == [("chawal", Decimal("1.75"), "kg")]
    assert _items("saade teen kilo aloo")[1] == [("aloo", Decimal("3.5"), "kg")]
    assert _items("ek darjan anda")[1] == [("anda", Decimal(1), "dozen")]
    assert _items("2kg atta")[1] == [("atta", Decimal(2), "kg")]
    assert _items("500 gram besan")[1] == [("besan", Decimal(500), "g")]
    assert _items("atta do kilo")[1] == [("atta", Decimal(2), "kg")]
    assert _items("half kilo sugar and two packets of maggi")[1] == [
        ("sugar", Decimal("0.5"), "kg"),
        ("maggi", Decimal(2), "packet"),
    ]
    assert _items("one parle g and three eggs")[1] == [
        ("parle g", Decimal(1), None),
        ("eggs", Decimal(3), None),
    ]
    assert _items("mujhe ek packet maggi chahiye")[1] == [("maggi", Decimal(1), "packet")]
    assert _items("दो किलो आटा")[1] == [("atta", Decimal(2), "kg")]
    assert _items("तीन अमूल दूध")[1] == [("amul doodh", Decimal(3), None)]
    assert _items("एक दर्जन अंडे")[1] == [("ande", Decimal(1), "dozen")]
    assert _items("कितना हुआ")[0] == "query"
    assert _items("बिल भेजो")[0] == "share"


def test_speech_to_text_output_without_commas():
    # Speech-to-text often drops punctuation and varies spellings.
    assert _items("two kilo atta one parle g three amul milk")[1] == [
        ("atta", Decimal(2), "kg"),
        ("parle g", Decimal(1), None),
        ("amul milk", Decimal(3), None),
    ]
    assert [n for n, _, _ in _items("Do kilo aata ek parley ji teen amul dudh")[1]] == ["atta", "parle", "amul doodh"]
    # A trailing quantity stays with its item.
    assert _items("atta 2 kilo")[1] == [("atta", Decimal(2), "kg")]
    assert _items("five hundred grams sugar")[1] == [("sugar", Decimal(500), "g")]
