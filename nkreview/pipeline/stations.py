"""The workflow chain: seven fixed stations over the study's graph (spec 003 §8, research R10,
contracts/study-file.md “Stationen ↔ Graph”). No Qt.

The study keeps its graph (runner and fingerprint stay valid); a station is a fixed group of node
types plus the study fields it sets. Whether a station is on follows from those fields alone; a
stored `enabled` on a node is left as it is (the app reads it only for the Review step's rounds).
Prerequisites (research R11): measures and rules report what they need; the chain switches
those on and refuses to switch off what something else needs (NeededError, plain words).
"""

from __future__ import annotations

import copy

KEYS = ("images", "detect", "probability", "review", "labels", "measure", "export")
LABELS = {"images": "Import", "detect": "Segmentation", "probability": "Probability",
          "review": "Review", "labels": "Labels", "measure": "Measure", "export": "Export"}
NODE_TYPES = {"images": ("import", "objective"), "detect": ("preprocess", "detect", "propose", "merge"),
              "probability": ("check",), "review": ("review",), "labels": ("classify",),
              "measure": ("i0", "measure"), "export": ("export",)}
FIELDS = {"images": ("roles", "folders"), "detect": ("models", "rounds"), "probability": ("probability",),
          "review": ("rounds", "blind"), "labels": ("label_groups", "image_quality", "blind"),
          "measure": ("measures", "rim", "myotubes_per_image", "positions_per_myotube",
                      "min_length_um"), "export": ()}


class NeededError(ValueError):
    pass


# What a line study (myotubes: nothing is segmented) does in place of the cell steps.
LINE_SUMMARY = {"detect": "Line", "probability": "not for lines", "review": "by hand, no rounds",
                "measure": "Width", "export": "Widths table"}


def is_line(study) -> bool:
    """Lines are measured instead of objects found. Takes a study or a preset key."""
    from ..presets import MYOTUBE
    return getattr(study, "object_type", study) == MYOTUBE


def _nodes(study, key: str) -> list[dict]:
    return [n for n in study.pipeline.get("nodes", []) if n["type"] in NODE_TYPES[key]]


def _enabled(study, key: str) -> bool:
    if key == "probability":                # nothing computes it yet
        return False
    if key == "labels":
        from ..labels import groups
        return bool(groups(study))
    return True


def _summary(study, key: str) -> str:
    from ..i18n import tr
    from ..labels import groups
    from ..measures import REGISTRY
    if is_line(study) and key in LINE_SUMMARY:
        return tr(LINE_SUMMARY[key])
    if key == "images":
        n = len(study.folders)
        return tr("1 folder") if n == 1 else tr("{n} folders", n=n)
    if key == "detect":
        return ", ".join(m["name"] for m in study.models if m.get("enabled", True)) or tr("none")
    if key == "probability":
        return tr("not available yet")
    if key == "review":
        n = study.rounds["n"]
        return (tr("1 round") if n == 1 else tr("{n} rounds", n=n)) + (", " + tr("blind") if study.blind else "")
    if key == "labels":
        return ", ".join(tr(g["label"]) for g in groups(study)) or tr("none")
    if key == "measure":
        keys = study.measures if "od_mean" in study.measures else ["od_mean", *study.measures]   # OD always runs
        return ", ".join(tr(REGISTRY[k].label) for k in keys if k in REGISTRY)
    return tr("3 tables")


def needs(study) -> dict[str, list[str]]:
    """What is needed, and by whom: {"i0": ["OD (mean)"], "diameter_eq": ["rule of Size"], …}."""
    from ..labels import groups
    from ..measures import REGISTRY
    out: dict[str, list[str]] = {}
    for k in study.measures:
        m = REGISTRY.get(k)
        for need in sorted(m.needs - {"contour"}) if m else ():
            out.setdefault(need, []).append(m.label)
    for g in groups(study):
        owner = _measure_of(g.get("rule", {}).get("measure", "")) if g.get("rule") else None
        if owner:
            out.setdefault(owner, []).append(f"rule of {g['label']}")
    return out


def _measure_of(column: str) -> str | None:
    """The module a column comes from: its key starts the column (area → area_um2)."""
    from ..measures import REGISTRY
    return max((k for k in REGISTRY if column.startswith(k)), key=len, default=None)


def stations(study) -> list[dict]:
    """The chain as the window shows it: key, label, enabled, applies (False: this kind of study
    has no such step), summary, node ids, needed_by."""
    need = {} if is_line(study) else needs(study)
    out = []
    for key in KEYS:
        nb = []
        if key == "measure":
            nb = sorted({who for k in study.measures for who in need.get(k, [])})
        out.append({"key": key, "label": LABELS[key], "enabled": _enabled(study, key),
                    "applies": not (key == "probability" and is_line(study)),
                    "summary": _summary(study, key), "nodes": [n["id"] for n in _nodes(study, key)],
                    "needed_by": nb})
    return out


def apply(study, key: str, values: dict) -> bool:
    """Set a station's study fields; switches prerequisites on, raises NeededError when switching
    off something that is needed. version +1 when anything changed. Returns
    whether it changed. The caller saves the study."""
    before = copy.deepcopy((study.pipeline, {f: getattr(study, f) for k in KEYS for f in FIELDS[k]}))
    for f, v in values.items():
        if f not in FIELDS[key]:
            raise KeyError(f"{LABELS[key]} has no setting “{f}”")
        setattr(study, f, copy.deepcopy(v))
    if key == "labels":                    # a rule switches its measure on
        for g in values.get("label_groups", []):
            owner = _measure_of(g["rule"]["measure"]) if g.get("rule") else None
            if owner and owner not in study.measures:
                study.measures = [*study.measures, owner]
    if key == "measure" and "measures" in values:
        need = needs(study)
        before_measures = before[1]["measures"]
        gone = [k for k in before_measures if k not in study.measures and need.get(k)]
        if gone:
            study.pipeline, fields = before
            for f, v in fields.items():
                setattr(study, f, v)
            from ..measures import REGISTRY
            what = ", ".join(REGISTRY[k].label for k in gone)
            who = ", ".join(w for k in gone for w in need[k])
            raise NeededError(f"{what} is needed by {who}; change that first.")
    after = (study.pipeline, {f: getattr(study, f) for k in KEYS for f in FIELDS[k]})
    changed = after != before
    if changed:
        study.version += 1
    return changed
