"""Live eval of the LLM-first action parser against the real model.

Usage (needs OPENAI_API_KEY in the environment; never printed):
    PYTHONPATH=backend python eval/llm_actions_eval.py gpt-4.1-mini [gpt-4.1-nano ...]

Each case starts from a bill built with the rules parser, sends one utterance through /api/bill/utterance with
LLM_PROVIDER=openai, and compares the final bill lines. Latency is the model call alone (parsed.ms).
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
from decimal import Decimal

ATTA, BESAN, MAGGI, SUGAR, PARLE = "Aashirvaad Atta", "Besan", "Maggi", "Sugar", "Parle-G"
A2 = ["do kilo atta"]
A2M3 = ["do kilo atta", "teen maggi"]

# (setup utterances via rules, utterance, expected lines {name: (qty, unit[, rate])} or a special check)
CASES = [
    (A2, "change the quantity of Ashirwad Atta to 10", {ATTA: ("10", "kg")}),
    (A2, "atta ki quantity 10 karo", {ATTA: ("10", "kg")}),
    (A2, "आटे की मात्रा 10 कर दो", {ATTA: ("10", "kg")}),
    (A2, "set atta to 10", {ATTA: ("10", "kg")}),
    (A2, "make atta 10 kilo", {ATTA: ("10", "kg")}),
    (A2, "increase atta by 2", {ATTA: ("4", "kg")}),
    (A2, "atta 2 kilo aur badhao", {ATTA: ("4", "kg")}),
    (A2, "ek kilo atta kam karo", {ATTA: ("1", "kg")}),
    (A2, "change atta to besan", {BESAN: ("2", "kg")}),
    (A2, "atta nahi besan", {BESAN: ("2", "kg")}),
    (A2, "atta hatao", {}),
    (A2, "atta hatao, 2 maggi daalo", {MAGGI: ("2", "packet")}),
    (A2, "set atta to 5 and add 2 maggi", {ATTA: ("5", "kg"), MAGGI: ("2", "packet")}),
    (A2M3, "maggi 2 aur", {ATTA: ("2", "kg"), MAGGI: ("5", "packet")}),
    (A2M3, "nahi, do maggi", {ATTA: ("2", "kg"), MAGGI: ("2", "packet")}),
    (["teen maggi"], "no, make it five", {MAGGI: ("5", "packet")}),
    ([], "do kilo chini aur ek parle g", {SUGAR: ("2", "kg"), PARLE: ("1", "packet")}),
    ([], "dedh kilo sona masoori chawal", {"Sona Masoori Rice": ("1.5", "kg")}),
    ([], "pav kilo besan", {BESAN: ("0.25", "kg")}),
    ([], "dhai kilo aloo", {"Potato": ("2.5", "kg")}),
    ([], "50 ka aloo", {"Potato": ("1.786", "kg")}),
    ([], "maggi 14 ka", {MAGGI: ("1", "packet")}),
    ([], "2 kilo atta 45 rupaye kilo", {ATTA: ("2", "kg", "45.00")}),
    (A2, "atta 45 rupaye kilo", {ATTA: ("2", "kg", "45.00")}),
    ([], "tel do", "clarify"),
    ([], "ek kilo quinoa 300 rupaye", {"Quinoa": ("1", "kg", "300.00")}),
    ([], "hello bhaiya kaise ho", {}),
    (A2, "kitna hua", {ATTA: ("2", "kg")}),
    (A2, "10 percent discount", "discount"),
    ([], "teen amul taaza milk aur do britannia bread", {"Amul Taaza Milk": ("3", "packet"), "Britannia Bread": ("2", "packet")}),
    ([], "एक किलो चीनी और दो मैगी", {SUGAR: ("1", "kg"), MAGGI: ("2", "packet")}),
    ([], "ek darjan eggs", {"Eggs": ("12", "piece")}),
    (A2, "set atta to 0", {}),
    (A2, "set atta to 100000", {ATTA: ("2", "kg")}),
    (["do kilo atta", "ek kilo besan"], "make it 3", {ATTA: ("2", "kg"), BESAN: ("3", "kg")}),
    (A2, "atta ko 500 gram kar do", {ATTA: ("0.5", "kg")}),
    (A2, "two more kilo atta", {ATTA: ("4", "kg")}),
    (A2M3, "maggi ki jagah good day", {ATTA: ("2", "kg"), "Britannia Good Day": ("3", "packet")}),
    ([], "do lux soap aur ek colgate", {"Lux Soap": ("2", "piece"), "Colgate": ("1", "piece")}),
    (A2, "add 2 kilo atta", {ATTA: ("4", "kg")}),
    (A2, "दो किलो आटा और बढ़ाओ", {ATTA: ("4", "kg")}),
    ([], "do kilo pyaaz aur ek kilo tamatar", {"Onion": ("2", "kg"), "Tomato": ("1", "kg")}),
    ([], "2 parle G, 1 packet rice, no I don\'t want Parle G", {"Sona Masoori Rice": ("1", "kg")}),
    ([], "2 parle G, 1 packet rice, Parle G nahi chahiye", {"Sona Masoori Rice": ("1", "kg")}),
    (["2 parle G", "1 packet rice"], "no I don\'t want Parle G", {"Sona Masoori Rice": ("1", "kg")}),
    (["2 parle G", "1 packet rice"], "Parle G mat do", {"Sona Masoori Rice": ("1", "kg")}),
]

# Held out: written after the prompt was tuned, none of these are prompt examples.
HOLDOUT = [
    (A2, "atta ko 7 kilo karo", {ATTA: ("7", "kg")}),
    (A2, "reduce atta to 1 kilo", {ATTA: ("1", "kg")}),
    (A2M3, "maggi ek kam karo", {ATTA: ("2", "kg"), MAGGI: ("2", "packet")}),
    (A2M3, "maggi cancel", {ATTA: ("2", "kg")}),
    (A2, "atta ke badle sugar de do", {SUGAR: ("2", "kg")}),
    ([], "ek packet tata salt aur do kilo toor dal", {"Tata Salt": ("1", "packet"), "Toor Dal": ("2", "kg")}),
    ([], "saade teen kilo pyaz", {"Onion": ("3.5", "kg")}),
    ([], "paune do kilo chana dal", {"Chana Dal": ("1.75", "kg")}),
    ([], "chaar bisleri aur do coca cola", {"Bisleri": ("4", "piece"), "Coca-Cola": ("2", "piece")}),
    ([], "मुझे तीन पैकेट पारले जी चाहिए", {PARLE: ("3", "packet")}),
    (A2, "आटा हटा दो", {}),
    (A2, "आटा तीन किलो और डालो", {ATTA: ("5", "kg")}),
    (["teen maggi"], "ek aur maggi", {MAGGI: ("4", "packet")}),
    (A2M3, "sab theek hai, maggi ko 6 kar do aur atta hatao", {MAGGI: ("6", "packet")}),
    ([], "do amul butter 55 rupaye wala", {"Amul Butter": ("2", "piece", "55.00")}),
    ([], "100 rupees worth of onion", {"Onion": ("2.778", "kg")}),
    (A2, "GST alag se lagao", "gst"),
    ([], "500 gram besan", {BESAN: ("0.5", "kg")}),
    ([], "ek kilo dragon fruit 250 rupaye", {"Dragon Fruit": ("1", "kg", "250.00")}),
    (A2, "customer ka naam Ramesh hai", "customer"),
    (A2M3, "atta 3 kilo kar do aur maggi do aur", {ATTA: ("3", "kg"), MAGGI: ("5", "packet")}),
    ([], "2 Parle G, 1 packet rice, I don\'t want Parle G", {"Sona Masoori Rice": ("1", "kg")}),
    (["2 parle G", "1 packet rice"], "पारले जी मत दो", {"Sona Masoori Rice": ("1", "kg")}),
    (["2 parle G", "1 packet rice"], "no, only 1 Parle G", {PARLE: ("1", "packet"), "Sona Masoori Rice": ("1", "kg")}),
]


def _same(qty: str, want: str) -> bool:
    return abs(Decimal(qty) - Decimal(want)) < Decimal("0.01")


def check(res: dict, want) -> bool:
    lines = res["bill"]["lines"]
    if want == "clarify":
        return not lines and (res.get("clarify") is not None or any(e["type"] == "ambiguous" for e in res["effects"]))
    if isinstance(want, str) and want in {"gst", "customer"}:
        return any(e["type"] == want for e in res["effects"]) and len(lines) == 1
    if want == "discount":
        return any(e["type"] in {"discount", "clarify"} for e in res["effects"]) and len(lines) == 1
    got = {row["name"]: row for row in lines}
    if set(got) != set(want) or len(lines) != len(want):
        return False
    for name, spec in want.items():
        row = got[name]
        if not _same(row["qty"], spec[0]) or row["unit"] != spec[1]:
            return False
        if len(spec) > 2 and row["unit_price"] != spec[2]:
            return False
    return True


def main(models: list[str], cases=None) -> None:
    cases = cases or CASES
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set")
    root = tempfile.mkdtemp(prefix="bb-eval-")
    os.environ.update({"DATABASE_PATH": f"{root}/eval.db", "DEMO_REPORTS": "0", "STT_PROVIDER": "browser", "LLM_TIMEOUT_S": "10"})
    os.environ.pop("DATABASE_URL", None)
    os.environ.pop("POSTGRES_URL", None)
    from fastapi.testclient import TestClient

    from app.db import init_db
    from app.main import app

    init_db()
    client = TestClient(app)
    summary = {}
    for model in models:
        os.environ["LLM_MODEL"] = model
        passed, times, fails, fallbacks = 0, [], [], 0
        for setup, text, want in cases:
            os.environ["LLM_PROVIDER"] = ""
            client.post("/api/bill/new")
            for line in client.get("/api/bill").json()["lines"]:
                client.delete(f"/api/bill/lines/{line['id']}")
            for step in setup:
                client.post("/api/bill/utterance", json={"text": step})
            os.environ["LLM_PROVIDER"] = "openai"
            res = client.post("/api/bill/utterance", json={"text": text}).json()
            if res["parser"] != "llm-actions":
                fallbacks += 1
            else:
                times.append(res["parsed"]["ms"])
            ok = res["parser"] == "llm-actions" and check(res, want)
            passed += ok
            if not ok:
                fails.append({"text": text, "parser": res["parser"], "got": [(r["name"], r["qty"], r["unit"], r["unit_price"]) for r in res["bill"]["lines"]],
                              "actions": (res.get("parsed") or {}).get("actions")})
        times.sort()
        p95 = times[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))] if times else None
        summary[model] = {"passed": passed, "total": len(cases), "p50_ms": statistics.median(times) if times else None, "p95_ms": p95,
                          "over_2500ms": sum(1 for x in times if x > 2500), "fallbacks": fallbacks, "fails": fails}
        print(model, json.dumps({k: v for k, v in summary[model].items() if k != "fails"}), flush=True)
        for fail in fails:
            print("   FAIL", json.dumps(fail, ensure_ascii=False)[:400], flush=True)
    os.environ["LLM_PROVIDER"] = ""
    with open(os.path.join(os.path.dirname(__file__), "llm_actions_results_holdout.json" if cases is HOLDOUT else "llm_actions_results.json"), "w") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    args = sys.argv[1:]
    holdout = "--holdout" in args
    args = [a for a in args if a != "--holdout"]
    main(args or ["gpt-4.1-mini"], HOLDOUT if holdout else CASES)
