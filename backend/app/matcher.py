"""Deterministic catalogue match. Never invents an item or a price."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from app.models import Item
from app.textnorm import compact, normalize

# Fuzzy acceptance. Exact alias hits return before this runs.
FUZZY_THRESHOLD = 86
AMBIGUITY_MARGIN = 6


@dataclass
class Match:
    status: str  # match | ambiguous | unknown
    item: Item | None = None
    candidates: list[Item] = field(default_factory=list)
    score: float = 0.0


def alias_list(item: Item) -> list[str]:
    try:
        stored = json.loads(item.aliases or "[]")
    except json.JSONDecodeError:
        stored = []
    names = [item.name, item.name_hi, *stored]
    seen: list[str] = []
    for name in names:
        if name and name not in seen:
            seen.append(name)
    return seen


def _unique(items: list[Item]) -> list[Item]:
    out: list[Item] = []
    seen: set[int] = set()
    for item in items:
        if item.id not in seen:
            seen.add(item.id)
            out.append(item)
    return out


def _fuzzy_score(query: str, query_compact: str, alias: str) -> float:
    """Sort/ratio, not token-set. A short alias like "soap" must not score 100
    against "lifebuoy soap", or every soap ties and a typo never resolves.
    """
    alias_compact = alias.replace(" ", "")
    return float(
        max(
            fuzz.token_sort_ratio(query, alias),
            fuzz.ratio(query_compact, alias_compact),
        )
    )


def match_item(query: str, items: list[Item]) -> Match:
    nq = normalize(query)
    cq = nq.replace(" ", "")
    if not nq:
        return Match(status="unknown")

    exact: list[Item] = []
    for item in items:
        for alias in alias_list(item):
            na = normalize(alias)
            if not na:
                continue
            if na == nq or na.replace(" ", "") == cq:
                exact.append(item)
                break
    exact = _unique(exact)
    if len(exact) == 1:
        return Match(status="match", item=exact[0], candidates=exact, score=100.0)
    if len(exact) > 1:
        exact.sort(key=lambda item: item.name)
        return Match(status="ambiguous", candidates=exact, score=100.0)

    scored: list[tuple[float, Item]] = []
    for item in items:
        best = 0.0
        for alias in alias_list(item):
            na = normalize(alias)
            if not na:
                continue
            score = _fuzzy_score(nq, cq, na)
            if score > best:
                best = score
        scored.append((best, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].name))
    if not scored or scored[0][0] < FUZZY_THRESHOLD:
        return Match(status="unknown", score=scored[0][0] if scored else 0.0)

    best_score = scored[0][0]
    contenders = [item for score, item in scored if score >= best_score - AMBIGUITY_MARGIN and score >= FUZZY_THRESHOLD]
    if len(contenders) > 1:
        return Match(status="ambiguous", candidates=contenders[:4], score=best_score)
    return Match(status="match", item=contenders[0], candidates=contenders, score=best_score)


def find_bill_line(query: str, lines: list, items_by_id: dict[int, Item]):
    """Pick the open-bill line a correction refers to. Prefer an exact alias."""
    nq = normalize(query)
    cq = nq.replace(" ", "")
    if not nq:
        return None
    exact = []
    fuzzy: list[tuple[float, object]] = []
    for line in lines:
        item = items_by_id.get(line.item_id) if line.item_id else None
        names = [line.name, line.name_hi]
        if item:
            names.extend(alias_list(item))
        norms = [normalize(name) for name in names if name]
        if any(na == nq or na.replace(" ", "") == cq for na in norms):
            exact.append(line)
            continue
        if not norms:
            continue
        score = max(_fuzzy_score(nq, cq, na) for na in norms)
        if score >= FUZZY_THRESHOLD:
            fuzzy.append((score, line))
    if exact:
        return exact[-1]
    if not fuzzy:
        return None
    fuzzy.sort(key=lambda pair: -pair[0])
    return fuzzy[0][1]
