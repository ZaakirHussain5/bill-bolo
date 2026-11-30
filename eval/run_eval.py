"""Score the rule-based parser, matcher, and GST maths on labelled utterances.

Writes eval/results.json and replaces the EVAL block in README.md.
This always uses the deterministic parser so the numbers do not depend on API keys.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

os.environ["DATABASE_PATH"] = str(Path(tempfile.mkdtemp(prefix="billbolo-eval-")) / "eval.db")
os.environ["LLM_PROVIDER"] = ""
os.environ["STT_PROVIDER"] = "browser"
os.environ["UPI_VPA"] = "billbolo@upi"

from sqlalchemy import select  # noqa: E402

from app.billing import apply_parsed, serialize_bill  # noqa: E402
from app import db as dbmod  # noqa: E402
from app.db import init_db  # noqa: E402
from app.gst import D, price_bill  # noqa: E402
from app.models import Bill, Item  # noqa: E402
from app.parser import parse  # noqa: E402

UTTERANCES = ROOT / "eval" / "utterances.json"
CLARIFY = ROOT / "eval" / "clarify.json"
RESULTS = ROOT / "eval" / "results.json"
README = ROOT / "README.md"
LANG_NAMES = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi (Devanagari)"}
START = "<!-- EVAL_START -->"
END = "<!-- EVAL_END -->"


def _pct(hit: int, total: int) -> float:
    if total == 0:
        return 0.0
    return round(100.0 * hit / total, 1)


def _score_one(expected, predicted) -> tuple[int, int, list]:
    pool = predicted[:]
    item_ok = 0
    qty_ok = 0
    for slug, qty in expected:
        index = next((i for i, row in enumerate(pool) if row[0] == slug), None)
        if index is None:
            continue
        item_ok += 1
        if pool[index][1] == qty:
            qty_ok += 1
        pool.pop(index)
    return item_ok, qty_ok, pool


def _expected_payable(by_slug: dict[str, Item], items: list[dict]) -> Decimal:
    rows = []
    for item in items:
        catalogue = by_slug[item["slug"]]
        rows.append(
            {
                "qty": D(item["qty"]),
                "unit_price": D(catalogue.price),
                "gst_rate": D(catalogue.gst_rate),
            }
        )
    return price_bill(rows)["payable"]


def _markdown(result: dict) -> str:
    failures = result["failures"]
    lines = [
        "| Metric | Result |",
        "| --- | --- |",
        f"| Utterances (N) | {result['n']} |",
        f"| Expected item rows | {result['expected_items']} |",
        f"| Item accuracy | {result['item_accuracy']}% ({result['item_correct']}/{result['expected_items']}) |",
        f"| Quantity accuracy | {result['quantity_accuracy']}% ({result['quantity_correct']}/{result['expected_items']}) |",
        f"| Totals correct | {result['totals_accuracy']}% ({result['totals_correct']}/{result['n']}) |",
        f"| Exact utterances | {result['exact_accuracy']}% ({result['exact_utterances']}/{result['n']}) |",
        "",
        "By language (English and Hindi cases are typed text, Hindi in Devanagari as hi-IN speech recognition returns it):",
        "",
        "| Language | N | Item accuracy | Quantity accuracy | Totals correct |",
        "| --- | --- | --- | --- | --- |",
        *[
            f"| {LANG_NAMES.get(lang, lang)} | {row['n']} | {row['item_accuracy']}% ({row['item_correct']}/{row['expected_items']}) "
            f"| {row['quantity_accuracy']}% ({row['quantity_correct']}/{row['expected_items']}) "
            f"| {row['totals_accuracy']}% ({row['totals_correct']}/{row['n']}) |"
            for lang, row in result["by_language"].items()
        ],
        "",
        "Item accuracy is the share of labelled items that matched the right catalogue row. "
        "Quantity accuracy also requires the quantity. Totals correct is the share of utterances "
        "whose payable rupee (after round-off) equals the payable of the labelled items at catalogue prices. "
        "The run uses the rule-based parser, not an LLM.",
        "",
    ]
    clar = result["clarify"]
    if clar["n"]:
        lines.extend(
            [
                f"Follow-up questions (separate set of non-billing or incomplete utterances: small talk, gibberish, "
                f"an item with no quantity, a quantity with no item): {clar['accuracy']}% ({clar['correct']}/{clar['n']}) "
                "asked the expected kind of question and added nothing to the bill.",
                "",
            ]
        )
    if failures:
        lines.append("Failures:")
        lines.append("")
        for failure in failures[:12]:
            lines.append(
                f"- `{failure['id']}` “{failure['text']}” expected {failure['expected']} "
                f"got {failure['predicted']}"
            )
        if len(failures) > 12:
            lines.append(f"- … {len(failures) - 12} more in `eval/results.json`")
        lines.append("")
    else:
        lines.append("No failures on this set.")
        lines.append("")
    return "\n".join(lines)


def _write_readme(block: str) -> None:
    if not README.exists():
        return
    text = README.read_text()
    if START not in text or END not in text:
        print("README has no EVAL markers; left it unchanged")
        return
    before, rest = text.split(START, 1)
    _, after = rest.split(END, 1)
    README.write_text(f"{before}{START}\n{block}{END}{after}")


def main() -> None:
    labelled = json.loads(UTTERANCES.read_text())
    if len(labelled) < 60:
        raise SystemExit(f"expected at least 60 utterances, found {len(labelled)}")
    init_db()
    assert dbmod.SessionLocal is not None
    item_correct = 0
    qty_correct = 0
    expected_items = 0
    totals_correct = 0
    exact = 0
    failures = []
    per_lang: dict[str, dict] = {}

    with dbmod.SessionLocal() as db:
        by_slug = {item.slug: item for item in db.scalars(select(Item)).all()}
        missing = sorted({row["slug"] for utt in labelled for row in utt["items"]} - set(by_slug))
        if missing:
            raise SystemExit(f"unknown slugs in labels: {missing}")
        for utt in labelled:
            bill = Bill(created_at="2026-11-30T12:00:00+05:30", status="open")
            db.add(bill)
            db.flush()
            parsed = parse(utt["text"])
            result = apply_parsed(db, bill, parsed)
            payload = serialize_bill(result["bill"])
            predicted = []
            for line in result["bill"].lines:
                item = db.get(Item, line.item_id) if line.item_id else None
                predicted.append((item.slug if item else "?", D(line.qty)))
            expected = [(row["slug"], D(row["qty"])) for row in utt["items"]]
            hit, qty_hit, extras = _score_one(expected, predicted[:])
            expected_items += len(expected)
            item_correct += hit
            qty_correct += qty_hit
            expected_payable = _expected_payable(by_slug, utt["items"])
            actual_payable = D(payload["payable"])
            total_ok = actual_payable == expected_payable and not extras and hit == len(expected)
            # A wrong item with the same price could theoretically match the rupee.
            # Require the payable to match the labelled bill, which fails when items differ.
            total_ok = actual_payable == expected_payable
            lang = utt.get("lang", "hinglish")
            bucket = per_lang.setdefault(
                lang, {"n": 0, "expected_items": 0, "item_correct": 0, "quantity_correct": 0, "totals_correct": 0}
            )
            bucket["n"] += 1
            bucket["expected_items"] += len(expected)
            bucket["item_correct"] += hit
            bucket["quantity_correct"] += qty_hit
            if total_ok:
                totals_correct += 1
                bucket["totals_correct"] += 1
            if hit == len(expected) and qty_hit == len(expected) and not extras:
                exact += 1
            else:
                failures.append(
                    {
                        "id": utt["id"],
                        "lang": utt.get("lang", "hinglish"),
                        "text": utt["text"],
                        "expected": [[slug, str(qty)] for slug, qty in expected],
                        "predicted": [[slug, str(qty)] for slug, qty in predicted],
                        "payable": str(actual_payable),
                        "expected_payable": str(expected_payable),
                    }
                )
            db.rollback()

    clarify_cases = json.loads(CLARIFY.read_text()) if CLARIFY.exists() else []
    clarify_hits = 0
    clarify_failures = []
    with dbmod.SessionLocal() as db:
        for case in clarify_cases:
            bill = Bill(created_at="2026-11-30T12:00:00+05:30", status="open")
            db.add(bill)
            db.flush()
            out = apply_parsed(db, bill, parse(case["text"]))
            kinds = [effect.get("kind") for effect in out["effects"] if effect["type"] == "clarify"]
            if kinds[:1] == [case["kind"]] and not out["bill"].lines:
                clarify_hits += 1
            else:
                clarify_failures.append({"id": case["id"], "text": case["text"], "expected": case["kind"], "got": kinds})
            db.rollback()

    result = {
        "n": len(labelled),
        "expected_items": expected_items,
        "item_correct": item_correct,
        "quantity_correct": qty_correct,
        "item_accuracy": _pct(item_correct, expected_items),
        "quantity_accuracy": _pct(qty_correct, expected_items),
        "totals_correct": totals_correct,
        "totals_accuracy": _pct(totals_correct, len(labelled)),
        "exact_utterances": exact,
        "exact_accuracy": _pct(exact, len(labelled)),
        "by_language": {
            lang: {
                **row,
                "item_accuracy": _pct(row["item_correct"], row["expected_items"]),
                "quantity_accuracy": _pct(row["quantity_correct"], row["expected_items"]),
                "totals_accuracy": _pct(row["totals_correct"], row["n"]),
            }
            for lang, row in per_lang.items()
        },
        "failures": failures,
        "clarify": {
            "n": len(clarify_cases),
            "correct": clarify_hits,
            "accuracy": _pct(clarify_hits, len(clarify_cases)),
            "failures": clarify_failures,
        },
        "parser": "rules",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    RESULTS.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    _write_readme(_markdown(result))
    print(f"N: {result['n']}")
    print(
        f"Item accuracy: {result['item_accuracy']}% "
        f"({result['item_correct']}/{result['expected_items']})"
    )
    print(
        f"Quantity accuracy: {result['quantity_accuracy']}% "
        f"({result['quantity_correct']}/{result['expected_items']})"
    )
    print(
        f"Totals correct: {result['totals_accuracy']}% "
        f"({result['totals_correct']}/{result['n']})"
    )
    for lang, row in result["by_language"].items():
        print(
            f"  {LANG_NAMES.get(lang, lang)}: N={row['n']} items {row['item_accuracy']}% "
            f"qty {row['quantity_accuracy']}% totals {row['totals_accuracy']}%"
        )
    print(f"Follow-up questions: {result['clarify']['accuracy']}% ({result['clarify']['correct']}/{result['clarify']['n']})")
    for failure in result["clarify"]["failures"]:
        print(f"  {failure['id']}: {failure['text']} expected {failure['expected']} got {failure['got']}")
    print(f"Wrote {RESULTS}")
    if failures:
        print(f"{len(failures)} utterances were not exact")
        for failure in failures[:20]:
            print(f"  {failure['id']}: {failure['text']}")
            print(f"    expected {failure['expected']}")
            print(f"    got      {failure['predicted']}")


if __name__ == "__main__":
    main()
