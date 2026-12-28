"""What "New study" offers: one preset per application, with everything the study needs (what is
found, measured and which classes are judged). No Qt.

The class cut-offs are starting values, not calibrated: Ki67 waits for the negative control (T031),
FoxP3 has no single-stain control. Only the reviewer's class counts in the summary."""

from __future__ import annotations

import json
from pathlib import Path

from .classes import template
from .labels import from_schema
from .state import Settings
from .study import MYOTUBES_PER_IMAGE, TARGET_CELL, TARGET_NUCLEUS, Study

MYOTUBE = "myotube"             # Study.object_type: nothing to segment, widths are measured
FOXP3_BOUND = 0.15

# icon: a name in qt/icons.py; next: what happens after "Find and review"
PRESETS = (
    {"key": "nk", "title": "NK cells", "sub": "Staining strength per cell", "icon": "outline",
     "next": "The app finds the cells. You keep or discard each one. You get the staining strength per cell and subject."},
    {"key": "treg", "title": "Tregs", "sub": "FoxP3 and staining strength", "icon": "contrast",
     "next": "The app finds the cells and suggests FoxP3 positive or negative. You decide. "
             "You get the staining strength and your FoxP3 classes per subject."},
    {"key": "ki67", "title": "Ki67 nuclei", "sub": "Share of nuclei per grade", "icon": "cell",
     "next": "The app finds the nuclei and suggests 0, 1+, 2+ or 3+. You decide. "
             "You get the share of each grade per subject."},
    {"key": MYOTUBE, "title": "Myotubes", "sub": "Width in µm", "icon": "width",
     "next": "The app looks for {n} myotubes in every image and measures them. You delete wrong ones, "
             "click missing ones and finish each image. You get a table of all widths."},
)


def _ki67() -> dict:
    g = {**from_schema(template("ki67_4")), "key": "ki67", "label": "Ki67"}
    for c, k in zip(g["classes"], "5678"):          # 1–4 are the tools
        c["hotkey"] = k
    return g


def _foxp3() -> dict:
    return {"key": "foxp3", "label": "FoxP3", "applies_to": "object",
            "classes": [{"key": "neg", "label": "Negative", "hotkey": "6"},
                        {"key": "pos", "label": "Positive", "hotkey": "5"}],
            "rule": {"measure": "od_foxp3", "bounds": [{"class": "neg"}, {"class": "pos", "min": FOXP3_BOUND}]}}


def apply(study: Study, key: str) -> None:
    """Target, settings and classes of a preset; name, folders and file names stay."""
    study.settings, study.label_groups = Settings(), []
    study.target = TARGET_CELL if key in ("nk", "treg") else TARGET_NUCLEUS
    study.object_type = {"ki67": "nucleus", MYOTUBE: MYOTUBE}.get(key, "cell")
    if key == "treg":                               # the lab's own Treg settings, as in the bundled study
        d = json.loads((Path(__file__).parent / "default_studies" / "Treg_FoxP3.json").read_text("utf-8"))
        study.settings, study.label_groups = Settings.from_dict(d["settings"]), [_foxp3()]
        return
    study.apply_target()
    if key == "ki67":
        study.label_groups = [_ki67()]
    if key == MYOTUBE:
        study.settings.cellpose.pixel_size = 0.0    # the nucleus preset's estimate would give wrong µm
