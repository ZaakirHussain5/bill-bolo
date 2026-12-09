"""Follow-up questions, then a priced bill. No network, no Meta."""

from decimal import Decimal

from app.gst import D
from app.whatsapp.machine import is_skip, new_conversation, parse_rate, step


def _step(text, lang="en", conv=None):
    conv = conv or new_conversation("919800011122", lang)
    numbers = {"n": 0}

    def nxt():
        numbers["n"] += 1
        return numbers["n"]

    return conv, step(conv, text, lang, nxt)


def _texts(outcome):
    return [message.body for message in outcome.messages if message.kind == "text"]


def _pdf(outcome):
    docs = [message for message in outcome.messages if message.kind == "document"]
    assert len(docs) == 1
    assert docs[0].pdf.startswith(b"%PDF")
    return docs[0]


def test_complete_order_finishes_without_a_question(client):
    conv, outcome = _step("do kilo atta, ek Parle-G, teen Amul doodh", lang="hinglish")
    assert conv["phase"] == "ready"
    assert (conv.get("customer") or {}).get("name", "") == ""
    assert conv["asked"] == 0
    body = _texts(outcome)[0]
    assert "?" not in body
    assert "ग्राहक" not in body
    assert "customer" not in body.lower()
    assert "Aashirvaad Atta" in body
    assert "Parle-G" in body
    assert "Amul Taaza Milk" in body
    assert "₹178.00" in body
    assert "₹1.53" in body
    assert "₹8.00" in body
    pdf = _pdf(outcome)
    assert pdf.filename == "Bill-1.pdf"
    assert "178.00" in pdf.caption


def test_hindi_order_uses_devanagari(client):
    _conv, outcome = _step("दो किलो आटा, एक पारले-जी, तीन अमूल दूध", lang="hi")
    body = _texts(outcome)[0]
    assert "बिल बोलो" in body
    assert "आटा" in body
    assert "पारले जी" in body
    assert "अमूल दूध" in body
    assert "कुल" in body
    assert "₹178.00" in body
    assert "?" not in body
    assert _pdf(outcome).pdf.startswith(b"%PDF")


def test_missing_quantity_then_an_answer(client):
    conv, asked = _step("atta", lang="en")
    assert conv["phase"] == "asking"
    assert conv["pending"]["kind"] == "need_qty"
    question = _texts(asked)[0]
    assert "How many kilos of Aashirvaad Atta?" in question
    assert "skip" in question.lower()
    assert asked.messages[-1].kind == "text"

    conv, done = _step("2", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "₹84.00" in body
    assert conv["phase"] == "ready"
    assert (conv.get("customer") or {}).get("name", "") == ""
    _pdf(done)


def test_hindi_quantity_question(client):
    _conv, asked = _step("आटा", lang="hi")
    assert "कितने किलो" in _texts(asked)[0]
    assert "skip" in _texts(asked)[0]


def test_unknown_price_then_a_rate(client):
    conv, asked = _step("ek kilo quinoa", lang="en")
    assert conv["pending"]["kind"] == "price"
    assert "Quinoa" in _texts(asked)[0]

    _conv, done = _step("90 gst 12", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "Quinoa" in body
    assert "₹90.00" in body
    assert "GST 12%" in body


def test_unknown_price_line_is_on_the_bill(client):
    conv, asked = _step("ek kilo quinoa", lang="hinglish")
    assert "rate" in _texts(asked)[0].lower()
    _conv, done = _step("₹90", lang="hinglish", conv=conv)
    body = _texts(done)[0]
    assert "₹90.00" in body
    # 90 inclusive of the default 5% until a slab is given.
    assert "GST 5%" in body
    gross = D("90")
    assert gross == Decimal("90")


def test_skip_drops_the_unpriced_item(client):
    conv, _asked = _step("ek kilo quinoa, do kilo atta", lang="en")
    assert conv["pending"]["kind"] == "price"
    _conv, done = _step("skip", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "Aashirvaad Atta" in body
    assert "Quinoa" not in body
    assert "₹84.00" in body


def test_ambiguous_item_then_a_choice(client):
    conv, asked = _step("ek soap", lang="en")
    assert conv["pending"]["kind"] == "which"
    question = _texts(asked)[0]
    assert "Which one?" in question
    assert "Lifebuoy" in question
    assert "Santoor" in question
    names = [candidate["name"] for candidate in conv["pending"]["candidates"]]
    _conv, done = _step("Santoor", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "Santoor Soap" in body
    assert "₹35.00" in body
    assert names[0]


def test_choice_by_number(client):
    conv, asked = _step("ek soap", lang="hi")
    assert "कौन सा" in _texts(asked)[0]
    first = conv["pending"]["candidates"][0]["name"]
    _conv, done = _step("1", lang="hi", conv=conv)
    assert first in _texts(done)[0]


def test_at_most_two_questions_then_the_bill(client):
    conv, first = _step("ek kilo quinoa, ek kilo dragonfruit, atta", lang="en")
    assert conv["asked"] == 1
    assert "Aashirvaad Atta" in _texts(first)[0]

    conv, second = _step("2", lang="en", conv=conv)
    assert conv["asked"] == 2
    assert "Quinoa" in _texts(second)[0]
    assert second.messages[-1].kind == "text"

    conv, done = _step("100", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "Aashirvaad Atta" in body
    assert "Quinoa" in body
    assert "Dragonfruit" in body
    assert "Left off" in body
    assert "₹184.00" in body or "₹184" in body
    # Atta 2×42 = 84, quinoa 1×100 = 100, dragonfruit excluded.
    assert conv["phase"] == "ready"
    assert conv["pending"] is None
    _pdf(done)


def test_two_useless_answers_stop_asking(client):
    conv, _first = _step("hello", lang="en")
    assert conv["pending"]["kind"] == "no_item"
    conv, second = _step("hello", lang="en", conv=conv)
    assert "?" in _texts(second)[0]
    _conv, done = _step("hello", lang="en", conv=conv)
    assert "couldn't make a bill" in _texts(done)[0].lower()
    assert all(message.kind == "text" for message in done.messages)


def test_voice_or_text_is_the_same_step(client):
    """The handler turns a voice note into text before this step. Both enter here as text."""
    _, spoken = _step("दो किलो आटा", lang="hi")
    _, typed = _step("दो किलो आटा", lang="hi")
    assert "₹84.00" in _texts(spoken)[0]
    assert _texts(spoken)[0].split("\n")[2:] == _texts(typed)[0].split("\n")[2:]


def test_parse_rate_and_skip_words():
    assert parse_rate("80") == ("80.00", "")
    assert parse_rate("₹90") == ("90.00", "")
    assert parse_rate("80 gst 5") == ("80.00", "5")
    assert parse_rate("१२०") == ("120.00", "")
    assert parse_rate("hello") is None
    assert is_skip("skip")
    assert is_skip("छोड़ो")
    assert is_skip("Chhod do")
    assert not is_skip("two kilo atta")


def test_volunteered_customer_is_printed(client):
    conv, asked = _step("customer name Ramesh phone 9876543210", lang="en")
    assert "Ramesh" in _texts(asked)[0]
    assert "?" in _texts(asked)[0]
    _conv, done = _step("do kilo atta", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "Ramesh" in body
    assert "9876543210" in body
    assert "₹84.00" in body


def test_discount_comes_off_before_tax(client):
    conv, asked = _step("10 percent discount", lang="en")
    assert "10" in _texts(asked)[0]
    _conv, done = _step("do kilo atta, ek Parle-G, teen Amul doodh", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "Discount ₹17.80" in body
    assert "₹160.00" in body
    assert "₹178.00" not in body.split("Total", 1)[-1]


def test_business_name_heads_the_bill(client):
    from app.db import SessionLocal
    from app.layout_settings import default_layout, dumps_layout
    from app.models import Setting

    db = SessionLocal()
    layout = default_layout()
    layout["businessName"] = "Sharma Kirana"
    db.merge(Setting(key="layout", value=dumps_layout(layout)))
    db.commit()
    db.close()
    _conv, outcome = _step("do kilo atta", lang="en")
    assert _texts(outcome)[0].startswith("Sharma Kirana")


def test_other_state_uses_igst(client):
    from app.db import SessionLocal
    from app.models import Setting

    db = SessionLocal()
    db.merge(Setting(key="shop_state", value="Maharashtra"))
    db.commit()
    db.close()
    conv, _asked = _step("customer name Ramesh state Karnataka", lang="en")
    _conv, done = _step("do kilo atta", lang="en", conv=conv)
    body = _texts(done)[0]
    assert "Karnataka" in body
    assert "IGST" in body
    assert "CGST" not in body
