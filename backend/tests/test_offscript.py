"""Off-script billing sentences (rubric test). Known gaps are listed, not asserted."""

import pytest

from offscript_cases import CASES


def _say(client, text, lang, ctx=None):
    response = client.post(
        "/api/bill/utterance", json={"text": text, "context": ctx}, headers={"X-Bill-Lang": lang}
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("case", [c for c in CASES if not c[5]], ids=[c[0] for c in CASES if not c[5]])
def test_offscript_sentence(client, case):
    _id, lang, setup, say, check, _known = case
    ctx = None
    for step in setup:
        step_lang = lang
        res = _say(client, step, step_lang, ctx)
        ctx = (res.get("clarify") or {}).get("context")
    res = _say(client, say, lang, ctx)
    assert check(res, res["bill"]), f"{_id}: {[(l['name'], l['qty'], l['unit_price']) for l in res['bill']['lines']]} {res['speech']!r}"


def test_clean_stt_keeps_decimals_and_drops_sentence_punctuation():
    from app.parser import clean_stt

    assert clean_stt("पाँच प्रतिशत छूट।") == "पाँच प्रतिशत छूट"
    assert clean_stt("two maggi. ") == "two maggi"
    assert clean_stt("2.5 kilo atta?!") == "2.5 kilo atta"
    assert clean_stt("2 kg. atta, 1 maggi") == "2 kg atta, 1 maggi"


def test_parser_corrections_and_fillers():
    from app.parser import apply_corrections, parse

    assert apply_corrections("3 nahi 2 doodh")[0] == "2 doodh"
    assert apply_corrections("3 doodh nahi 2 doodh")[0] == "2 doodh"
    text, replace, corrected = apply_corrections("atta nahi 2 maggi")
    assert (text, replace, corrected) == ("2 maggi", ["atta"], True)
    parsed = parse("um matlab haan do maggi uh")
    assert [item["name"] for item in parsed["items"]] == ["maggi"]
    assert parse("parle g paanch kar do")["action"] == "update"
    assert parse("add parle g paanch kar do")["action"] == "add"
    assert parse("atta hata do")["action"] == "remove"
    assert parse("doodh nahi chahiye")["action"] == "remove"


def test_merged_line_reads_as_updated_so_undo_restores_the_old_quantity(client):
    _say(client, "3 doodh", "hinglish")
    res = _say(client, "2 doodh", "hinglish")
    effect = res["effects"][0]
    assert effect["type"] == "updated" and effect["merged"] is True and effect["qty"] == "5"
    assert res["speech"] == "Ek cheez jod di"
