"""Agreement between reviewers (spec 003 §6, research R14): disputes, majority, Cohen kappa for two
reviewers, Fleiss kappa from three, per label group. No Qt."""

from __future__ import annotations

import datetime as _dt
from collections import Counter

CONFLICT = "conflict"            # Judgement.via of a final set in the conflict round


def _values(entry: dict | None) -> list[str]:
    return [j["value"] for j in ((entry or {}).get("by") or {}).values() if j and j.get("value")]


def disputed(entry: dict | None) -> bool:
    """Two reviewers gave different values."""
    return len(set(_values(entry))) > 1


def majority(entry: dict | None) -> str | None:
    """The value most reviewers gave; None on a tie (the owner has to choose)."""
    c = Counter(_values(entry)).most_common()
    if not c or (len(c) > 1 and c[0][1] == c[1][1]):
        return None
    return c[0][0]


def resolve(judgement: dict, by: str = "R-OWNR") -> dict:
    """A final set in the conflict round (objects.final_of keeps it while reviewers disagree)."""
    return {**judgement, "via": CONFLICT, "by": by, "at": _dt.datetime.now().isoformat(timespec="seconds")}


def cohen_kappa(a: list, b: list) -> float | None:
    n = len(a)
    if n == 0 or n != len(b):
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def fleiss_kappa(ratings: list[list]) -> float | None:
    """`ratings`: per item the values of all raters (same number of raters per item)."""
    if not ratings or len({len(r) for r in ratings}) != 1 or len(ratings[0]) < 2:
        return None
    m = len(ratings[0])
    cats = sorted({v for r in ratings for v in r})
    total = len(ratings) * m
    p = {c: sum(r.count(c) for r in ratings) / total for c in cats}
    pbar = sum((sum(r.count(c) ** 2 for c in cats) - m) / (m * (m - 1)) for r in ratings) / len(ratings)
    pe = sum(v * v for v in p.values())
    return 1.0 if pe == 1 else (pbar - pe) / (1 - pe)


def study_kappa(files: list[dict], keys: list[str]) -> dict[str, float]:
    """Kappa per label group over review files (schema 2 dicts), from the objects (and image labels)
    every reviewer in `keys` judged. Groups without such an object are left out."""
    if len(keys) < 2:
        return {}
    items: dict[str, list[list]] = {}
    for d in files:
        tables = [(g, e) for g, entries in (d.get("labels") or {}).items() for e in entries.values()]
        tables += list((d.get("image_labels") or {}).items())
        for g, e in tables:
            by = (e or {}).get("by") or {}
            if all(k in by and by[k].get("value") for k in keys):
                items.setdefault(g, []).append([by[k]["value"] for k in keys])
    out = {}
    for g, rows in items.items():
        k = cohen_kappa([r[0] for r in rows], [r[1] for r in rows]) if len(keys) == 2 else fleiss_kappa(rows)
        if k is not None:
            out[g] = k
    return out
