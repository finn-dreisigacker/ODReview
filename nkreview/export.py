"""Study export into outputs/nkreview_<time>/ next to the study's first folder:

  cells.csv         one row per cell, long format for R
  summary.csv       one row per subject × group × timepoint × cell type × marker (kept cells
                    the reviewer confirmed; cells.csv lists unconfirmed ones with confirmed = False)
  images.csv        one row per exported image: meta + counts (confirmed / not a nucleus / unsure /
                    open / excluded, pale and drawn among the confirmed, OD and positive share of
                    the confirmed); an image without confirmed nuclei stays in with zeros
                    summary and images: per label group <group>_n_<class>, _share_<class> and _open,
                    from the reviewer's class, never the rule's proposal
  settings.json     the study incl. every parameter + app version
  overlays/*.png    contours, I₀ fields and the OD per image
  nk_export.xlsx    the three tables as sheets
  widths.csv        width lines, one row per line, every image that has one –
                    reviewed or not, counted or not (only written when there is one); with myotube
                    number and "check" (short path) once a line belongs to a myotube
  widths_images.csv myotube studies: one row per image and person, mean and SD over the myotube means
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Callable

import numpy as np

from . import __version__
from .classes import class_keys, effective_schema
from .analysis import STATUS_KEPT, ImageResult, analyze, count_image
from .pipeline.stations import is_line
from .state import Review, load_image
from .study import META_ROLES, ROLE_COLUMNS, ROLE_IMAGE_NUM, ImageInfo, Study, image_class, is_counted
from .width import is_proposal


def overlay_png(img: np.ndarray, res: ImageResult, path: Path, field_size: int) -> None:
    from PIL import Image, ImageDraw
    from skimage.segmentation import find_boundaries
    rgb = img[..., :3].astype(np.uint8).copy()
    colors = {"confirmed": (27, 122, 77), "kept": (255, 255, 255), "excluded": (199, 122, 18),
              "discarded": (150, 150, 150)}
    def col(r):
        return colors["confirmed" if r.get("confirmed") else r["status"]]
    for r in res.rows:
        m = res.labels == r["cell"]
        rgb[find_boundaries(m, mode="outer")] = col(r)
    im = Image.fromarray(rgb)
    d = ImageDraw.Draw(im)
    half = field_size // 2
    for r in res.rows:
        cm = res.cells.get(r["cell"])
        if cm and r["status"] != "discarded":
            for x, y in cm.fields:
                d.rectangle([x - half, y - half, x + half, y + half], outline=(151, 94, 12), width=1)
        od = "–" if r["od"] is None else f'{r["od"]:.3f}'
        state = "confirmed" if r.get("confirmed") else r["status"]
        d.text((r["x"] + 30, r["y"] - 30), f'#{r["cell"]} {od} {state}', fill=col(r))
    im.save(path)


def label_counts(rows: list[dict], groups: list[dict]) -> dict:
    """Per label group: objects per judged class, its share of the judged ones, and how many are not
    judged yet. The rule's proposal is not counted (cells.csv has it as <group>_rule)."""
    out = {}
    for g in groups:
        if g["applies_to"] != "object":
            continue
        k = g["key"]
        final = [r[f"{k}_final"] for r in rows if r.get(f"{k}_final")]
        for c in g["classes"]:
            n = final.count(c["key"])
            out[f"{k}_n_{c['key']}"] = n
            out[f"{k}_share_{c['key']}"] = round(n / len(final), 4) if final else None
        out[f"{k}_open"] = len(rows) - len(final)
    return out


def summarize(cells: list[dict], schema: dict | None = None, label_groups: list[dict] = ()) -> list[dict]:
    """Per subject × group × timepoint × cell type × marker over the kept cells the
    reviewer confirmed – an unchecked cell never enters a mean."""
    groups: dict = {}
    for c in cells:
        if c["status"] != STATUS_KEPT or not c.get("confirmed") or c["od"] is None:
            continue
        k = (c["subject"], c["group"], c["timepoint"], c["cell_type"], c["marker"])
        groups.setdefault(k, []).append(c)
    out = []
    for (prob, grp, tp, ct, mk), cs in sorted(groups.items()):
        od = np.array([c["od"] for c in cs], dtype=float)
        pos = [c["positive"] for c in cs if c.get("positive") is not None]
        out.append({
            "subject": prob, "group": grp, "timepoint": tp, "cell_type": ct, "marker": mk,
            "n_images": len({c["image"] for c in cs}), "n_cells": len(cs),
            "od_mean": round(float(od.mean()), 4),
            "od_sd": round(float(od.std(ddof=1)), 4) if len(od) > 1 else None,
            "od_median": round(float(np.median(od)), 4),
            "n_positive": sum(pos) if pos else None,
            "share_positive": round(sum(pos) / len(pos), 4) if pos else None,
            "n_pale": sum(c.get("origin") == "pale" for c in cs),
            "n_drawn": sum(c.get("origin") == "drawn" for c in cs),
        })
        for k in class_keys(schema):
            n = sum(c.get("class") == k for c in cs)
            out[-1][f"n_{k}"], out[-1][f"share_{k}"] = n, round(n / len(cs), 4)
        out[-1].update(label_counts(cs, label_groups))
    return out


def judged(rv: Review) -> dict:
    """objects / labels / image_labels as the file holds them after the next save."""
    from dataclasses import asdict
    from .objects import write
    from .state import LEGACY
    d = asdict(rv)
    return write({k: d[k] for k in LEGACY}, d)


def _entry_cols(prefix: str, entry: dict | None, names: dict | None = None) -> dict:
    by = (entry or {}).get("by") or {}
    f = (entry or {}).get("final")
    out = {f"{prefix}_final": f["value"] if f else None, f"{prefix}_reviewers": len(by),
           f"{prefix}_agree": (len({j["value"] for j in by.values()}) == 1) if by else None}
    if names and len(names) > 1:                      # shared reviews: each reviewer's own judgement
        out.update({f"{prefix}_{n}": (by.get(k) or {}).get("value") for k, n in names.items()})
    return out


def agreement_rows(study: Study) -> list[dict]:
    """Kappa per label group over the study's review files (sheet 'agreement')."""
    from .agreement import study_kappa
    from .package import reviewer_names, study_files
    files, keys = study_files(study)
    names = reviewer_names(study)
    return [{"group": g, "kappa": round(k, 4), "method": "Cohen" if len(keys) == 2 else "Fleiss",
             "reviewers": ", ".join(names.get(x, x) for x in keys)} for g, k in study_kappa(files, keys).items()]


def object_values(study: Study, info: ImageInfo, img: np.ndarray, res: ImageResult, cid: int) -> dict:
    """The study's enabled measures for one object (column → value, trimmed as <column>_trim)."""
    from scipy import ndimage as ndi
    from .analysis import pixel_size
    from .measures import Ctx, run
    sl = ndi.find_objects((res.labels == cid).astype(np.uint8))
    if not sl or sl[0] is None:
        return {}
    sl = sl[0]
    cm = res.cells.get(cid)
    ctx = Ctx(rgb=img[sl] if img is not None else None, gray=res.gray[sl], i0=cm.i0 if cm else None,
              pixel_size=pixel_size(study.settings, info.path))
    return run(ctx, res.labels[sl] == cid, study.measures, study.rim if "radial_rim" in study.measures else None)


def measure_rows(study: Study, info: ImageInfo, img: np.ndarray, res: ImageResult, rv: Review) -> dict:
    """Adds the enabled measures (whole and, with a knee, trimmed) and per label group the rule
    value, final judgement and agreement to res.rows; returns the image's columns (quality,
    origin). Computed at export from contour and original, never stored (data-model.md)."""
    from scipy import ndimage as ndi
    from . import labels as lb
    from .measures import Ctx, run
    from .package import reviewer_names
    names = reviewer_names(study) if study.reviewers else None
    from .measures.rim import counted_version as rim_version
    from .analysis import pixel_size
    s = study.settings
    ps = pixel_size(s, info.path)
    rim = study.rim if "radial_rim" in study.measures else None
    groups = lb.groups(study)
    j = judged(rv)
    slices = ndi.find_objects(res.labels)
    for r in res.rows:
        cid = r["cell"]
        sl = slices[cid - 1] if cid - 1 < len(slices) else None
        if sl is None:
            continue
        cm = res.cells.get(cid)
        ctx = Ctx(rgb=img[sl], gray=res.gray[sl], i0=cm.i0 if cm else None, pixel_size=ps)
        vals = run(ctx, res.labels[sl] == cid, study.measures, rim)
        r.update({k: _r(v) for k, v in vals.items()})
        o = rv.objects.get(str(cid)) or {}
        r["contour_counted"] = rim_version(vals, study.rim, o.get("contour_choice"))
        for g in groups:
            if g["applies_to"] != "object":
                continue
            r[f"{g['key']}_rule"] = lb.rule_value(g, lb.rule_inputs(r, vals))
            r.update(_entry_cols(g["key"], j["labels"].get(g["key"], {}).get(str(cid)), names))
        r.update(_entry_cols("exists", j["labels"].get("exists", {}).get(str(cid)), names))
    q = j["image_labels"].get("quality")
    out = {"quality_reason": (q or {}).get("reason"), **_entry_cols("quality", q, names),
           "app_version": __version__, "study_version": study.version,
           "models": ", ".join(m["name"] for m in study.models if m.get("enabled", True))}
    return out


def width_rows(info: ImageInfo, rv: Review, study_um: float = 0.0, min_um: float = 0.0) -> list[dict]:
    """study_um: a myotube study's own µm/px, for files that carry none; min_um: its minimum length."""
    from .segment import image_pixel_size
    from .width import is_short, length_px, um_per_px
    if not rv.widths:
        return []
    image_width = load_image(info.path).shape[1] if any(m.get("path") for m in rv.widths) else 0
    um = um_per_px(image_pixel_size(info.path), study_um, _recall_um())[0]
    meta = {ROLE_COLUMNS[r]: info.meta.get(r, "") for r in META_ROLES if r != ROLE_IMAGE_NUM}
    rows = []
    for k, m in enumerate(rv.widths, start=1):
        n = length_px(m)
        rows.append({**meta, "image_no": info.meta.get(ROLE_IMAGE_NUM, ""),
                     "image": info.path.relative_to(info.folder).as_posix(), "line": k,
                     "myotube": m.get("myotube") or "",
                     "chosen_by": "program" if m.get("chosen") == "program" else "person",
                     "x0": m["x0"], "y0": m["y0"], "x1": m["x1"], "y1": m["y1"], "auto": bool(m.get("auto")),
                     "check": bool(m.get("path")) and is_short(m["path"], image_width, min_um, um),
                     "width_px": round(n, 2), "um_per_px": um or None,
                     "width_um": round(n * um, 2) if um else None, **({"by": m["by"]} if m.get("by") else {})})
    return rows


def width_image_rows(info: ImageInfo, rv: Review, rows: list[dict], study: Study) -> list[dict]:
    """widths_images.csv: one row per person who measured this image; `rows` are width_rows of it."""
    from .width import summary
    if not rows:
        return []
    um = rows[0]["um_per_px"]
    out = []
    for by in dict.fromkeys(m.get("by") for m in rv.widths):
        mine = [m for m in rv.widths if m.get("by") == by]
        px = summary(mine)
        sd = px["sd"]
        out.append({**{k: rows[0][k] for k in (*(ROLE_COLUMNS[r] for r in META_ROLES if r != ROLE_IMAGE_NUM), "image_no", "image")},
                    "reviewed": rv.reviewed, "counted": is_counted(info, rv, study.settings), "mean_over": px["over"],
                    "n_myotubes": px["n"] if px["over"] == "myotubes" else 0,
                    "n_program": len({m["myotube"] for m in mine if m.get("myotube") and m.get("chosen") == "program"}),
                    "n_lines": len(mine),
                    "n_unassigned": px["unassigned"],
                    "n_check": len({r["myotube"] for r in rows if r["check"] and r.get("by") == by}),
                    "width_um": round(px["mean"] * um, 2) if um else None,
                    "width_um_sd": round(sd * um, 2) if um and sd is not None else None,
                    "width_px": round(px["mean"], 2), "um_per_px": um, **({"by": by} if by else {})})
    return out


def _recall_um():
    """Settings › Display: pixel size for files without one (app.json), as the review uses it."""
    from .paths import app_support_dir
    try:
        return json.loads((app_support_dir() / "app.json").read_text("utf-8")).get("width_um_px")
    except (OSError, ValueError):
        return None


def _r(v):
    return round(float(v), 4) if isinstance(v, (int, float, np.floating, np.integer)) and v is not None else v


def export_study(study: Study, only_reviewed: bool = True, with_excluded: bool = False,
                 progress: Callable[[int, int, str], None] | None = None,
                 images: list[ImageInfo] | None = None) -> dict:
    import pandas as pd
    images = images if images is not None else study.images()
    base = Path(study.folders[0]) if study.folders else Path.home()
    out = base / "outputs" / f"nkreview_{_dt.datetime.now().strftime('%Y-%m-%d_%H%M%S')}"
    myotubes = is_line(study)
    (out if myotubes else out / "overlays").mkdir(parents=True, exist_ok=True)
    cells, per_image, notes, widths, width_images = [], [], [], [], []
    schema = effective_schema(study.settings)
    skipped = 0
    for i, info in enumerate(images):
        if progress:
            progress(i, len(images), info.path.name)
        rv = Review.load(info.folder, info.path)
        if myotubes and only_reviewed and not rv.reviewed:      # what the program chose counts once
            rv.widths = [m for m in rv.widths if not is_proposal(m)]     # someone stands for it (never saved)
        lines = width_rows(info, rv, study.settings.cellpose.pixel_size if myotubes else 0.0,
                           study.min_length_um if myotubes else 0.0)
        widths += lines
        if myotubes:
            width_images += width_image_rows(info, rv, lines, study)
            continue                                        # nothing segmented: no cells to measure
        if (only_reviewed and not rv.reviewed) or not is_counted(info, rv, study.settings):
            skipped += 1                                    # ⊘ (E / objective default) never exported
            continue
        img = load_image(info.path)
        res = analyze(info.folder, info.path, img, study.settings, rv)
        if res.pins_changed:
            rv.save(info.folder, info.path)
        if res.note:
            notes.append(f"{info.path.name}: {res.note}")
        rel = info.path.relative_to(info.folder).as_posix()
        meta = {ROLE_COLUMNS[r]: info.meta.get(r, "") for r in META_ROLES if r != ROLE_IMAGE_NUM}
        if study.settings.classify_folders:
            meta["classification"] = image_class(info, rv, study.settings)
        img_cols = measure_rows(study, info, img, res, rv)
        per_image.append({**meta, "image_no": info.meta.get(ROLE_IMAGE_NUM, ""), "image": rel,
                          "folder": str(info.folder), "reviewed": rv.reviewed, **count_image(res.rows, schema),
                          **label_counts([r for r in res.rows if r.get("decision") == "confirmed"], study.label_groups),
                          **img_cols})
        for r in res.rows:
            if r["status"] != STATUS_KEPT and not with_excluded:
                continue
            cells.append({**meta, "image_no": info.meta.get(ROLE_IMAGE_NUM, ""), "image": rel,
                          "folder": str(info.folder), "reviewed": rv.reviewed, **r})
        stem = "__".join(info.path.relative_to(info.folder).with_suffix("").parts)
        overlay_png(img, res, out / "overlays" / f"{info.folder.name}__{stem}.png",
                    study.settings.i0_field_size)
    if progress:
        progress(len(images), len(images), "")
    if any("by" in r for r in widths):                      # reviewers' lines: say whose each one is
        from . import objects as ob
        from .package import reviewer_names
        names = reviewer_names(study)
        for r in (*widths, *width_images):
            by = r.pop("by", ob.OWNER)
            r["reviewer"] = names.get(by, by)
    if not any(r["myotube"] for r in widths):               # no myotubes (cell studies, older lines): as before
        width_images = []
        for r in widths:
            del r["myotube"], r["chosen_by"], r["check"]
    if widths:
        pd.DataFrame(widths).to_csv(out / "widths.csv", index=False)
    if width_images:
        pd.DataFrame(width_images).to_csv(out / "widths_images.csv", index=False)
    if not myotubes:                                        # lines: nothing was segmented
        df = pd.DataFrame(cells)
        summary = pd.DataFrame(summarize(cells, schema, study.label_groups))
        imgs = pd.DataFrame(per_image)
        agree = pd.DataFrame(agreement_rows(study))
        df.to_csv(out / "cells.csv", index=False)
        if len(agree):
            agree.to_csv(out / "agreement.csv", index=False)
        imgs.to_csv(out / "images.csv", index=False)
        summary.to_csv(out / "summary.csv", index=False)
        try:
            with pd.ExcelWriter(out / "nk_export.xlsx") as xw:
                df.to_excel(xw, sheet_name="cells", index=False)
                summary.to_excel(xw, sheet_name="summary", index=False)
                imgs.to_excel(xw, sheet_name="images", index=False)
                if len(agree):
                    agree.to_excel(xw, sheet_name="agreement", index=False)
        except Exception as e:      # openpyxl missing: the CSVs are the record anyway
            notes.append(f"XLSX not written: {e}")
    info = study.to_dict()
    info.update({"exported_at": _dt.datetime.now().isoformat(timespec="seconds"),
                 "app_version": __version__, "only_reviewed": only_reviewed,
                 "with_excluded": with_excluded})
    (out / "settings.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), "utf-8")
    kept = sum(c["status"] == STATUS_KEPT for c in cells)
    confirmed = sum(bool(c.get("confirmed")) for c in cells)
    return {"folder": out, "n_cells": kept, "n_confirmed": confirmed, "n_rows": len(cells), "n_widths": len(widths),
            "n_images": len(images) - skipped,
            "skipped": skipped, "notes": notes}
