"""Review packages `.odrpkg` (spec 003 §6, contracts/package.md).

Out (owner → reviewer): study + signature, the reviewer's key, the caches (no model or GPU needed),
review files (blind: without anyone's judgements), images optional. Back (reviewer → owner): only
the reviewer's own judgements, drawn objects and notes. Merging adds them per key_id and never
overwrites anyone else's; a drawn object overlapping an existing one (IoU ≥ 0.5) is a vote for it.

A reviewer's study keeps its cache in app_support_dir()/review-packages/, never in the image folder,
so opening a package on the owner's own computer touches none of the owner's files."""

from __future__ import annotations

import copy
import datetime as _dt
import json
import shutil
import zipfile
from pathlib import Path

import numpy as np

from . import __version__
from . import objects as ob
from . import signing as sg
from .agreement import CONFLICT, disputed
from .segment import cache_dir, set_cache_roots
from .width import is_proposal

SUFFIXES = ("_cellpose.npz", "_cellpose.json", "_contrast.jpg", "_pale.json", "_found_by.json")
REVIEW = "_review.json"
JUDGED = ("labels", "image_labels")
PRIVATE = ("notes", "marks", "note")        # blind: someone's remarks may give their judgement away
IOU_MATCH = 0.5


def _stem(folder: Path, image: Path) -> str:
    return "__".join(Path(image).relative_to(folder).with_suffix("").parts)


def _read(p: Path) -> dict | None:
    try:
        return json.loads(Path(p).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _write(p: Path, d: dict) -> None:
    from .state import _write_json
    p.parent.mkdir(parents=True, exist_ok=True)
    _write_json(p, d)


def activate(study) -> None:
    """Whose judgements and which cache: call on opening any study."""
    r = study.review_of
    ob.set_me(study.my_key["key_id"] if r and study.my_key else None)
    set_cache_roots({f: r["cache"] for f in study.folders} if r else {})


# ── out ──────────────────────────────────────────────────────────────
def _outgoing_review(d: dict | None, blind: bool) -> dict | None:
    if d is None:
        return None
    d = copy.deepcopy(d)
    for o in (d.get("objects") or {}).values():
        if o.get("origin") == "drawn":
            o.setdefault("drawn_by", ob.OWNER)     # older files: the owner drew it, not the reviewer
    if not d.get("reviewed"):                  # myotubes the program chose and nobody stands for
        if "widths" in d:
            d["widths"] = [m for m in d["widths"] if not is_proposal(m)]
    d.pop("removed", None); d.pop("computed", None)
    if blind:
        for k in JUDGED:
            d[k] = {}
        for k in (*PRIVATE, "widths"):
            d.pop(k, None)
    return d


def send(study, reviewer: str, out: Path, images: list, with_images: bool = False) -> dict:
    """Write the package for `reviewer` (a name; a new signed key the first time) and return the key.
    shortcut: runs in the caller's thread, move into a worker when packages with images get slow."""
    from .comments import whoami
    from .state import _sha256
    if not study.owner:
        study.owner = {"name": whoami()[0], "key_id": sg.OWNER_KEY_ID, "public_key": sg.owner_public()}
    key = next((k for k in study.reviewers if k.get("name") == reviewer and k.get("version") == study.version), None)
    if key is None:
        key = sg.reviewer_key(reviewer, study.name, study.version, {k["key_id"] for k in study.reviewers})
        study.reviewers = [k for k in study.reviewers if k.get("name") != reviewer] + [key]
    study.save()
    d = study.to_dict()
    entries = []
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in images:
            stem = _stem(info.folder, info.path)
            cdir = cache_dir(info.folder)
            rev = _outgoing_review(_read(cdir / f"{stem}{REVIEW}"), study.blind)
            sha = ((rev or {}).get("image_id") or {}).get("sha256") or _sha256(info.path)
            entries.append({"name": info.path.name, "sha256": sha, "stem": stem,
                            "rel": Path(info.path).relative_to(info.folder).as_posix()})
            for suf in SUFFIXES:
                if (cdir / f"{stem}{suf}").is_file():
                    z.write(cdir / f"{stem}{suf}", f"cache/{stem}{suf}")
            if rev is not None:
                z.writestr(f"reviews/{stem}{REVIEW}", json.dumps(rev, ensure_ascii=False))
            if with_images:
                z.write(info.path, f"images/{entries[-1]['rel']}", compress_type=zipfile.ZIP_STORED)
        manifest = {"kind": "out", "app_version": __version__, "schema": 2, "study": study.name,
                    "study_version": study.version, "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
                    "images": entries, "with_images": with_images, "blind": study.blind}
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        z.writestr("study.json", json.dumps(d, ensure_ascii=False, indent=1))
        z.writestr("study.sig", json.dumps(sg.sign_study(d)))
        z.writestr("review_key.json", json.dumps(key, ensure_ascii=False))
    return key


# ── reviewer side ────────────────────────────────────────────────────
def _find_images(root: Path, entries: list) -> dict:
    """name → path for the package's images under `root`, checked by SHA-256 (research R13)."""
    from .state import _sha256
    want = {e["name"]: e for e in entries}
    found = {}
    for p in Path(root).rglob("*"):
        if p.name in want and p.name not in found and not any(x.startswith(".") for x in p.relative_to(root).parts):
            sha = want[p.name].get("sha256")
            if not sha or _sha256(p) == sha:
                found[p.name] = p
    return found


def _existing_review_study(name: str, key_id: str):
    from .study import Study, studies_dir
    for f in studies_dir().glob("*.json"):
        d = _read(f) or {}
        if d.get("name") == name and (d.get("my_key") or {}).get("key_id") == key_id:
            return Study.load(f)
    return None


def open_package(pkg: Path, image_root: Path | None):
    """Open an outgoing package as a review study: (study, {status, found, missing, outdated_from})."""
    from .paths import app_support_dir
    from .study import Study, _slug
    with zipfile.ZipFile(pkg) as z:
        man = json.loads(z.read("manifest.json"))
        d = json.loads(z.read("study.json"))
        sig = json.loads(z.read("study.sig"))
        key = json.loads(z.read("review_key.json"))
        status = sg.verify_study(d, sig, (d.get("owner") or {}).get("public_key"))
        work = app_support_dir() / "review-packages" / f"{_slug(d.get('name', 'study'))}-{key['key_id']}"
        cache = work / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        if man.get("with_images"):
            root = work / "images"
            for n in z.namelist():
                if n.startswith("images/") and not n.endswith("/"):
                    dst = root / n[len("images/"):]
                    if not dst.resolve().is_relative_to(root.resolve()):
                        continue                                   # no paths out of the folder
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(n) as src, open(dst, "wb") as f:
                        shutil.copyfileobj(src, f)
            image_root = root
        found = _find_images(Path(image_root), man["images"]) if image_root else {}
        old = _existing_review_study(d.get("name", ""), key["key_id"])
        stems = {}
        for e in man["images"]:
            p = found.get(e["name"])
            if p is None:
                continue
            local = _stem(Path(image_root), p)
            stems[e["name"]] = {"owner": e["stem"], "local": local, "sha256": e["sha256"]}
            for suf in SUFFIXES:
                n = f"cache/{e['stem']}{suf}"
                if n in z.namelist():
                    (cache / f"{local}{suf}").write_bytes(z.read(n))
            n = f"reviews/{e['stem']}{REVIEW}"
            incoming = json.loads(z.read(n)) if n in z.namelist() else {"schema": 2, "objects": {}, "labels": {}, "image_labels": {}}
            incoming["study_version"] = man["study_version"]
            mine = _read(cache / f"{local}{REVIEW}")
            if mine:                                          # a newer package: keep what I judged
                _merge(incoming, _own(mine, key["key_id"]), key["key_id"], p, cache / f"{local}_cellpose.npz")
            _write(cache / f"{local}{REVIEW}", incoming)
    d.update(folders=[str(Path(image_root).resolve())] if image_root else [], my_key=key,
             review_of={"owner": (d.get("owner") or {}).get("name", ""), "owner_public": (d.get("owner") or {}).get("public_key"),
                        "study_version": man["study_version"], "signature": status, "cache": str(cache),
                        "images": stems, "with_images": bool(man.get("with_images"))})
    s = Study.from_dict(d, file=old.file if old else "")
    s.save()
    missing = [e["name"] for e in man["images"] if e["name"] not in stems]
    return s, {"status": status, "found": len(stems), "missing": missing,
               "outdated_from": old.version if old and old.version != s.version else None}


def _own(d: dict, key_id: str) -> dict:
    """Only this reviewer's part of a review file."""
    out = {"schema": 2, "image_id": d.get("image_id"), "study_version": d.get("study_version"),
           "objects": {k: copy.deepcopy(o) for k, o in (d.get("objects") or {}).items()
                       if o.get("origin") == "drawn" and o.get("drawn_by") == key_id},
           "labels": {}, "image_labels": {},
           "widths": [copy.deepcopy(w) for w in d.get("widths") or [] if w.get("by") == key_id]}
    for g, entries in (d.get("labels") or {}).items():
        for sid, e in entries.items():
            j = ((e or {}).get("by") or {}).get(key_id)
            if j:
                out["labels"].setdefault(g, {})[sid] = {"by": {key_id: copy.deepcopy(j)}}
    for g, e in (d.get("image_labels") or {}).items():
        j = ((e or {}).get("by") or {}).get(key_id)
        if j:
            out["image_labels"][g] = {"by": {key_id: copy.deepcopy(j)}}
    for k in PRIVATE:
        if d.get(k):
            out[k] = copy.deepcopy(d[k])
    return out


def make_return(study, out: Path) -> Path:
    """The reviewer's own judgements, drawn objects and notes, for the owner. No images, no cache."""
    me = study.my_key["key_id"]
    cache = Path(study.review_of["cache"])
    entries = []
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, st in study.review_of["images"].items():
            d = _read(cache / f"{st['local']}{REVIEW}")
            if not d:
                continue
            z.writestr(f"reviews/{st['owner']}{REVIEW}", json.dumps(_own(d, me), ensure_ascii=False))
            entries.append({"name": name, "sha256": st["sha256"], "stem": st["owner"]})
        z.writestr("manifest.json", json.dumps({
            "kind": "back", "app_version": __version__, "schema": 2, "study": study.name,
            "study_version": study.review_of["study_version"], "key_id": me,
            "created_at": _dt.datetime.now().isoformat(timespec="seconds"), "images": entries}, indent=1))
        z.writestr("review_key.json", json.dumps(study.my_key, ensure_ascii=False))
    return out


# ── owner side ───────────────────────────────────────────────────────
def _masks(npz: Path, image: Path) -> np.ndarray:
    try:
        with np.load(npz) as zz:
            return zz["masks"].astype(np.int32)
    except (OSError, ValueError, KeyError):
        from PIL import Image
        with Image.open(image) as im:
            return np.zeros((im.height, im.width), np.int32)


def _merge(target: dict, incoming: dict, key: str, image: Path, npz: Path) -> dict:
    """Put one reviewer's part (`incoming`, from _own) into `target`, replacing only that reviewer's
    earlier judgements. Returns counts."""
    from .segment import polygon_mask
    for g in JUDGED:
        target.setdefault(g, {})
    if "widths" in incoming:                # a package from before lines went back changes none
        target["widths"] = [w for w in target.get("widths") or [] if w.get("by") != key] + [
            {**{c: float(w[c]) for c in ("x0", "y0", "x1", "y1")}, "auto": bool(w.get("auto")), "by": key,
             **({"myotube": int(w["myotube"])} if w.get("myotube") else {}),
             **({"path": [[int(x), int(y)] for x, y in w["path"]]} if w.get("path") else {}),
             **({"chosen": "program"} if w.get("chosen") == "program" else {}),
             **({"fixed": True} if w.get("fixed") else {})}
            for w in incoming["widths"]]
    for entries in target["labels"].values():
        for sid in list(entries):
            if key in (entries[sid].get("by") or {}):
                ob._set(entries, sid, key, None)
    for g in list(target["image_labels"]):
        if key in (target["image_labels"][g].get("by") or {}):
            ob._set(target["image_labels"], g, key, None)
    objects = target.setdefault("objects", {})
    masks = _masks(npz, image)
    counts = {"judgements": 0, "drawn_matched": 0, "drawn_new": 0}
    ids = {}
    if incoming.get("objects"):
        areas = np.bincount(masks.ravel())
        drawn = {k: polygon_mask(masks.shape, [tuple(p) for p in o["contour"]])
                 for k, o in objects.items() if o.get("contour")}
        for k, o in sorted(incoming["objects"].items(), key=lambda kv: int(kv[0])):
            pm = polygon_mask(masks.shape, [tuple(p) for p in o["contour"]])
            best, best_iou = None, 0.0
            over = np.bincount(masks[pm], minlength=len(areas))
            for lab in np.nonzero(over[1:])[0] + 1:
                iou = over[lab] / (areas[lab] + pm.sum() - over[lab])
                if iou > best_iou:
                    best, best_iou = str(lab), iou
            for dk, dm in drawn.items():
                inter = np.logical_and(pm, dm).sum()
                iou = inter / max(1, np.logical_or(pm, dm).sum())
                if iou > best_iou:
                    best, best_iou = dk, iou
            if best is not None and best_iou >= IOU_MATCH:
                ids[k] = best; counts["drawn_matched"] += 1
            else:
                nk = str(ob.MANUAL_ID_BASE + sum(1 for x in objects if int(x) >= ob.MANUAL_ID_BASE))
                objects[nk] = {**copy.deepcopy(o), "drawn_by": key}
                drawn[nk] = pm
                ids[k] = nk; counts["drawn_new"] += 1
    for g, entries in incoming.get("labels", {}).items():
        for sid, e in entries.items():
            ob._set(target["labels"].setdefault(g, {}), ids.get(sid, sid), key, e["by"][key])
            counts["judgements"] += 1
    for g, e in incoming.get("image_labels", {}).items():
        ob._set(target["image_labels"], g, key, e["by"][key])
        counts["judgements"] += 1
    return counts


def _owner_images(study) -> dict:
    return {_stem(i.folder, i.path): i for i in study.images()}


def import_review(study, pkg: Path) -> dict:
    """Take a returned package back into the owner's review files."""
    with zipfile.ZipFile(pkg) as z:
        man = json.loads(z.read("manifest.json"))
        key = json.loads(z.read("review_key.json"))
        kid = key["key_id"]
        known = {k["key_id"] for k in study.reviewers}
        rep = {"key_id": kid, "name": key.get("name", ""), "version": man.get("study_version"),
               "outdated": int(man.get("study_version") or 0) < study.version,
               "key_ok": kid in known and sg.verify_reviewer_key(key, (study.owner or {}).get("public_key") or sg.owner_public()),
               "judgements": 0, "drawn_matched": 0, "drawn_new": 0, "missing": []}
        if man.get("kind") != "back" or kid == sg.OWNER_KEY_ID:
            raise ValueError("not a returned review package")
        imgs = _owner_images(study)
        by_name = {i.path.name: (s, i) for s, i in imgs.items()}
        for e in man["images"]:
            hit = (e["stem"], imgs[e["stem"]]) if e["stem"] in imgs else by_name.get(e["name"])
            if hit is None:
                rep["missing"].append(e["name"]); continue
            stem, info = hit
            cdir = cache_dir(info.folder)
            target = _read(cdir / f"{stem}{REVIEW}") or {"schema": 2, "objects": {}, "labels": {}, "image_labels": {}}
            incoming = json.loads(z.read(f"reviews/{e['stem']}{REVIEW}"))
            c = _merge(target, incoming, kid, info.path, cdir / f"{stem}_cellpose.npz")
            for note_key in ("notes",):
                for oid, text in (incoming.get(note_key) or {}).items():
                    own = target.setdefault(note_key, {}).get(oid, "")
                    if text and text not in own:
                        target[note_key][oid] = (own + "\n" if own else "") + f"{rep['name']}: {text}"
            for k in c:
                rep[k] += c[k]
            _write(cdir / f"{stem}{REVIEW}", target)
    return rep


def reviewer_names(study) -> dict:
    """key_id → name, the owner included."""
    names = {ob.OWNER: (study.owner or {}).get("name") or "owner"}
    names.update({k["key_id"]: k.get("name", k["key_id"]) for k in study.reviewers})
    return names


def study_files(study) -> tuple[list[dict], list[str]]:
    """The study's review files and every reviewer key judged in them (for kappa)."""
    files, keys = [], []
    for stem, info in _owner_images(study).items():
        d = _read(cache_dir(info.folder) / f"{stem}{REVIEW}")
        if d:
            files.append(d)
            for e in ((d.get("labels") or {}).get(ob.EXISTS) or {}).values():
                keys += [k for k in (e.get("by") or {}) if k not in keys]
    return files, keys


def disputes(study) -> dict:
    """Objects reviewers disagree on that the conflict round has not decided: {n, items[(info, id)]}."""
    items = []
    for stem, info in _owner_images(study).items():
        d = _read(cache_dir(info.folder) / f"{stem}{REVIEW}") or {}
        for sid, e in ((d.get("labels") or {}).get(ob.EXISTS) or {}).items():
            if disputed(e) and ((e.get("final") or {}).get("via") != CONFLICT):
                items.append((info, sid))
    return {"n": len(items), "items": items}
