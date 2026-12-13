"""Retractions remove the named item: "2 parle G, 1 packet rice, no I don't want Parle G".

Rules parser only (no LLM key in tests)."""

import pytest

DEMO = "2 parle G, 1 packet rice, no I don't want Parle G"


def say(client, text):
    res = client.post("/api/bill/utterance", json={"text": text})
    assert res.status_code == 200, res.text
    return res.json()


def fresh(client):
    client.post("/api/bill/new")


def names(res):
    return sorted(line["name"] for line in res["bill"]["lines"])


def qty(res, name):
    return next(line["qty"] for line in res["bill"]["lines"] if line["name"] == name)


@pytest.mark.parametrize("text", [DEMO, DEMO.replace("'", "\u2019")])
def test_demo_sentence_removes_parle_g(client, text):
    fresh(client)
    res = say(client, text)
    assert names(res) == ["Sona Masoori Rice"]
    assert "Removed Parle-G" in res["speech"]


@pytest.mark.parametrize(
    "text",
    [
        "no I don't want Parle G",
        "I don't want Parle G",
        "don't want Parle G",
        "I do not want Parle G",
        "don't add Parle G",
        "not Parle G",
        "no Parle G",
        "cancel Parle G",
        "Parle G cancel karo",
        "Parle G mat do",
        "Parle G nahi",
        "nahi Parle G",
        "Parle G nahi chahiye",
        "mujhe Parle G nahi chahiye",
        "\u092a\u093e\u0930\u0932\u0947 \u091c\u0940 \u0928\u0939\u0940\u0902 \u091a\u093e\u0939\u093f\u090f",
        "\u092a\u093e\u0930\u0932\u0947 \u091c\u0940 \u092e\u0924 \u0926\u094b",
        "\u092a\u093e\u0930\u094d\u0932\u0947 \u091c\u0940 \u0915\u0948\u0902\u0938\u0932 \u0915\u0930\u094b",
    ],
)
def test_standalone_retraction_removes_parle_g(client, text):
    fresh(client)
    say(client, "2 parle G, 1 packet rice")
    res = say(client, text)
    assert names(res) == ["Sona Masoori Rice"], res["speech"]


@pytest.mark.parametrize(
    "text",
    [
        "2 parle G, 1 packet rice, I don't want Parle G",
        "2 parle G, 1 packet rice, Parle G nahi chahiye",
        "2 parle G, 1 packet rice, Parle G mat do",
        "2 parle G aur 1 packet rice aur Parle G nahi chahiye",
        "2 parle G, 1 packet rice, \u092a\u093e\u0930\u0932\u0947 \u091c\u0940 \u0928\u0939\u0940\u0902 \u091a\u093e\u0939\u093f\u090f",
    ],
)
def test_later_clause_retracts_earlier_add(client, text):
    fresh(client)
    res = say(client, text)
    assert names(res) == ["Sona Masoori Rice"], res["speech"]


def test_retracting_an_item_not_on_the_bill_says_so(client):
    fresh(client)
    say(client, "two kilo atta, one Parle-G")
    res = say(client, "don't want Maggi")
    assert names(res) == ["Aashirvaad Atta", "Parle-G"]
    assert "not on the bill" in res["speech"].lower()
    assert "maggi" in res["speech"].lower()


def test_retracting_an_item_not_on_the_bill_hindi(client):
    fresh(client)
    say(client, "two kilo atta")
    res = say(client, "Maggi mat do")
    assert names(res) == ["Aashirvaad Atta"]
    assert "not on the bill" in res["speech"].lower()


@pytest.mark.parametrize("text", ["no, only 1 Parle G", "no only one parle g"])
def test_only_quantity_correction_sets_quantity(client, text):
    fresh(client)
    say(client, "2 parle G, 1 packet rice")
    res = say(client, text)
    assert names(res) == ["Parle-G", "Sona Masoori Rice"], res["speech"]
    assert qty(res, "Parle-G") == "1"


@pytest.mark.parametrize("text", ["no, two milk", "nahi, do doodh", "atta nahi besan"])
def test_existing_corrections_unchanged(client, text):
    fresh(client)
    say(client, "two kilo atta, one Parle-G, three Amul milk")
    res = say(client, text)
    if text == "atta nahi besan":
        assert "Aashirvaad Atta" not in names(res)
        assert "Besan" in names(res) or "Besan" in res["speech"]
    else:
        assert qty(res, "Amul Taaza Milk") == "2"
