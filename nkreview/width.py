"""Myotube width: line studies, and the test switch in cell studies (Settings › Display).

A measurement in Review.widths is {"x0", "y0", "x1", "y1", "auto"} in image px: a line across
the myotube. Drawn by hand, or found (`edges`): the local direction of the tube from the
structure tensor, then the intensity profile across it, edge = half way down from the tube to
the dip beside it (FWHM-style). In line studies one click follows the tube (`trace`) and sets
N lines on that path (`lines_on`); those lines also carry "myotube" (number) and "path".
File › Segmentation finds tubes itself (`propose`): their lines carry "chosen": "program", and
"fixed": True once a person corrected the tube."""

from __future__ import annotations

import math

import numpy as np

STEP = 10                   # px between two points of a traced path
STORE = 40                  # … and of the stored one
SPACING = 24                # a path needs this many px per position and one more, else: nothing found
SHORT = 0.2                 # a path below this share of the image width is marked "check"
TRIES = 25                  # random points per planned tube in `propose` (16 missed some on real images)
ALL_FOUND = -1              # planned tubes: every one the program finds (an older app reads it as not set)
ALL_TRIES = 1000            # random points then; twice as many found under 2 more per image (12 real images)


def length_px(m: dict) -> float:
    return math.hypot(m["x1"] - m["x0"], m["y1"] - m["y0"])


def um_per_px(file_um: float, study_um: float = 0.0, computer_um: float | None = None) -> tuple[float, str]:
    """µm/px and where it comes from: the file, else a line study's own, else Settings › Display on
    this computer; (0.0, "") = px."""
    for um, source in ((file_um, "file"), (study_um, "study"), (computer_um, "computer")):
        if um:
            return float(um), source
    return 0.0, ""


def label(m: dict, um_per_px: float) -> str:
    n = length_px(m)
    return f"{n * um_per_px:.1f} µm" if um_per_px > 0 else f"{n:.0f} px"


def _grey(img: np.ndarray) -> np.ndarray:
    # max over the colour channels: right for a single-colour fluorescence image, fine for RGB
    return np.asarray(img[..., :3].max(axis=2) if img.ndim == 3 else img, np.float32)     # 2D float32: no copy


def direction(img: np.ndarray, x: float, y: float, r: int = 40) -> float:
    """Angle (radians) across the tube at x, y: the dominant gradient direction around the point."""
    from scipy import ndimage as ndi
    g = _grey(img)
    h, w = g.shape
    x0, y0, x1, y1 = max(0, int(x) - r), max(0, int(y) - r), min(w, int(x) + r + 1), min(h, int(y) + r + 1)
    c = ndi.gaussian_filter(g[y0:y1, x0:x1], 2.0)
    gy, gx = np.gradient(c)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    wgt = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * (r / 2.5) ** 2))
    jxx, jyy, jxy = (wgt * gx * gx).sum(), (wgt * gy * gy).sum(), (wgt * gx * gy).sum()
    return 0.5 * math.atan2(2 * jxy, jxx - jyy)


def _edge(p: np.ndarray, t: np.ndarray, top: float) -> float | None:
    """Distance from the centre to the edge along one side (p, t start at the centre)."""
    low, k_low = top, 0
    for k in range(len(p)):
        if p[k] < low:
            low, k_low = p[k], k
        elif p[k] > low + 0.3 * (top - low) and top - low > 0.08 * top:
            break                                   # rising again: the next tube, the dip is found
    if top - low < 0.08 * max(top, 1.0):
        return None                                 # no edge: flat or the dip too shallow
    half = (top + low) / 2
    for k in range(1, k_low + 1):
        if p[k] <= half:                            # linear between the two samples
            f = (p[k - 1] - half) / max(p[k - 1] - p[k], 1e-6)
            return float(t[k - 1] + f * (t[k] - t[k - 1]))
    return None


def edges(img: np.ndarray, x: float, y: float, max_px: int = 200, angle: float | None = None) -> dict | None:
    """The width line {"x0","y0","x1","y1","auto": True} of the tube at x, y, None if no edges.
    `angle` = direction across the tube, else estimated at the point."""
    from scipy import ndimage as ndi
    a = direction(img, x, y) if angle is None else angle
    n, s = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
    t = np.arange(-max_px, max_px + 0.5, 0.5)
    g = _grey(img)
    rows = []
    for o in range(-6, 7, 2):                       # 7 parallel lines along the tube against noise
        px, py = x + t * n[0] + o * s[0], y + t * n[1] + o * s[1]
        rows.append(ndi.map_coordinates(g, [py, px], order=1, mode="nearest"))
    p = ndi.gaussian_filter1d(np.mean(rows, axis=0), 3.0)
    mid = max_px * 2                                # index of t = 0
    mid += int(np.argmax(p[mid - 16:mid + 17])) - 16  # the brightest point within ±8 px: a click near the edge still works
    top = float(p[mid])
    plus = _edge(p[mid:], t[mid:] - t[mid], top)
    minus = _edge(p[mid::-1], t[mid] - t[mid::-1], top)
    if plus is None or minus is None:
        return None
    lo, hi = t[mid] - minus, t[mid] + plus
    return {"x0": round(float(x + lo * n[0]), 1), "y0": round(float(y + lo * n[1]), 1),
            "x1": round(float(x + hi * n[0]), 1), "y1": round(float(y + hi * n[1]), 1), "auto": True}


def _centre(m: dict) -> tuple[float, float]:
    return (m["x0"] + m["x1"]) / 2, (m["y0"] + m["y1"]) / 2


def trace(img: np.ndarray, x: float, y: float) -> list | None:
    """Follow the tube at x, y both ways: its centre line [(x, y), …] every STEP px, None if no tube
    there (noise has "edges" too, but nothing to follow). A click on a nucleus or a hole, dark in
    these images, gets a second try from the brightest spot within 15 px."""
    from scipy import ndimage as ndi
    g = _grey(img)
    path = _follow(g, x, y)
    if path is None:
        x0, y0 = max(0, int(x) - 15), max(0, int(y) - 15)
        near = ndi.gaussian_filter(g[y0:int(y) + 16, x0:int(x) + 16], 4)
        if near.size:
            dy, dx = np.unravel_index(near.argmax(), near.shape)
            path = _follow(g, x0 + int(dx), y0 + int(dy))
    return path


def _follow(g: np.ndarray, x: float, y: float) -> list | None:
    m = edges(g, x, y)
    if not m:
        return None
    cx, cy = _centre(m)
    a, w = direction(g, cx, cy), length_px(m)
    ahead, back = (_walk(g, cx, cy, -math.sin(a) * sign, math.cos(a) * sign, w) for sign in (1, -1))
    path = back[::-1] + [(cx, cy)] + ahead
    return path if len(path) > 1 and path_length(path) >= 2 * SPACING - 1 else None


def _walk(g: np.ndarray, x: float, y: float, tx: float, ty: float, width: float) -> list:
    h, w = g.shape
    out, widths, miss = [], [width], 0
    for _ in range(300):
        x2, y2 = x + STEP * tx, y + STEP * ty
        if not (25 < x2 < w - 25 and 25 < y2 < h - 25):
            break
        a = direction(g, x2, y2)
        ux, uy = -math.sin(a), math.cos(a)
        d = ux * tx + uy * ty
        if d < 0:
            ux, uy, d = -ux, -uy, -d
        m = edges(g, x2, y2, angle=a) if d > math.cos(math.radians(20)) else None
        ok = False
        if m:
            (cx, cy), width, typical = _centre(m), length_px(m), float(np.median(widths[-15:]))
            off = math.hypot(cx - x2, cy - y2)
            ok = 0.6 * typical < width < 1.6 * typical and off < 0.3 * typical
        if ok:
            x, y = x2 + 0.5 * (cx - x2), y2 + 0.5 * (cy - y2)
            tx, ty = 0.6 * tx + 0.4 * ux, 0.6 * ty + 0.4 * uy
            n = math.hypot(tx, ty)
            tx, ty = tx / n, ty / n
            widths.append(width)
            out.append((x, y))
            miss = 0
        else:                                   # a crossing or a gap: straight on for a few steps
            if not miss and len(out) > 8:       # the last points may already bend into the other tube
                (ax, ay), (bx, by) = out[-9], out[-4]
                n = math.hypot(bx - ax, by - ay)
                tx, ty = (bx - ax) / n, (by - ay) / n
                x2, y2 = x + STEP * tx, y + STEP * ty
            miss, x, y = miss + 1, x2, y2
            if miss > 6:
                break
    return out


def _arc(path) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(np.asarray(path, float), axis=0).T))])


def path_length(path) -> float:
    return float(_arc(path)[-1])


def _resample(path, step: float) -> np.ndarray:
    """Points at equal distances of about `step` px along the path, both ends kept."""
    p, s = np.asarray(path, float), _arc(path)
    at = np.linspace(0, s[-1], max(1, math.ceil(s[-1] / step - 1e-6)) + 1)
    return np.stack([np.interp(at, s, p[:, 0]), np.interp(at, s, p[:, 1])], axis=1)


def simplify(path) -> list:
    """The path as it is stored: a point about every STORE px, whole px."""
    return [[int(round(x)), int(round(y))] for x, y in _resample(path, STORE)]


def nearest(path, x: float, y: float) -> tuple[float, float]:
    """(distance of x, y from the path, length along the path at the closest point)."""
    p, s, q = np.asarray(path, float), _arc(path), np.array([x, y], float)
    d = np.diff(p, axis=0)
    u = np.clip(((q - p[:-1]) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-9), 0, 1)
    far = np.hypot(*(p[:-1] + d * u[:, None] - q).T)
    i = int(np.argmin(far))
    return float(far[i]), float(s[i] + u[i] * (s[i + 1] - s[i]))


def _across(g: np.ndarray, p: np.ndarray, k: int, max_px: int = 150) -> dict | None:
    """The width line at path point k, square to the path smoothed over ±60 px."""
    i, j = max(0, k - 6), min(len(p) - 1, k + 6)
    dx, dy = p[j] - p[i]
    x, y = p[i:j + 1].mean(axis=0) if 6 <= k < len(p) - 6 else p[k]
    return edges(g, x, y, max_px, angle=math.atan2(dx, -dy))


def across(img: np.ndarray, path, s: float) -> dict | None:
    """The width line square to the path at length `s` along it."""
    p = _resample(path, STEP)
    k = int(round(s / max(path_length(p), 1e-9) * (len(p) - 1)))
    return _across(_grey(img), p, min(max(k, 0), len(p) - 1))


def lines_on(img: np.ndarray, path, n: int) -> list[dict]:
    """N width lines evenly along the path, [] if it is too short for N."""
    if path_length(path) < SPACING * (n + 1) - 1:
        return []
    g, p = _grey(img), _resample(path, STEP)
    count = len(p)
    near = max(0, min(max(1, int(0.06 * count)), (count // (n + 1) - 1) // 2))     # never into the next position
    out = []
    for i in range(1, n + 1):
        c = int(i / (n + 1) * (count - 1))
        found = [m for k in range(max(0, c - near), min(count, c + near + 1)) if (m := _across(g, p, k))]
        if found:                               # the typical one nearby, not a bulge or a nucleus
            typical = float(np.median([length_px(m) for m in found]))
            out.append(min(found, key=lambda m: abs(length_px(m) - typical)))
    return out


def cap(planned: int) -> float:
    """How many tubes are wanted at most."""
    return math.inf if planned == ALL_FOUND else planned


def is_short(path, image_width: int, min_um: float = 0.0, um: float = 0.0) -> bool:
    """Below the study's minimum length in µm; 20 % of the image width without one or without a pixel size."""
    return path_length(path) < (min_um / um if min_um and um else SHORT * image_width)


def proposal_key(planned: int, positions: int, min_um: float, um: float) -> str:
    """What the proposals of an image depend on; kept with them, so old ones do not look current."""
    return f"{planned}/{positions}" + (f"/{min_um:g}/{um:.6g}" if min_um and um else "")


def outdated(computed, key: str) -> bool:
    """`computed`: a review's. True (before the settings were recorded) counts as current."""
    return isinstance(computed, str) and computed != key


def band(path, lines: list[dict], step: float = 12.0) -> list[tuple[float, float]]:
    """Outline of the found layer: from the first to the last line along `path`, its two edges running
    straight from the one measured line to the next. [] with fewer than two lines."""
    p = _resample(path, STEP)
    along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    tangent = np.gradient(p, axis=0)
    tangent /= np.maximum(np.hypot(*tangent.T), 1e-9)[:, None]
    normal = np.c_[-tangent[:, 1], tangent[:, 0]]
    at = []                                             # (length along the path, offset of each edge)
    for m in lines:
        k = int(np.argmin(np.hypot(p[:, 0] - (m["x0"] + m["x1"]) / 2, p[:, 1] - (m["y0"] + m["y1"]) / 2)))
        ends = [float(np.dot((m[f"x{e}"] - p[k, 0], m[f"y{e}"] - p[k, 1]), normal[k])) for e in (0, 1)]
        at.append((float(along[k]), max(ends), min(ends)))
    at.sort()
    if len(at) < 2 or at[-1][0] - at[0][0] < 1:
        return []
    s_at, left, right = map(np.array, zip(*at))
    s = np.union1d(np.arange(s_at[0], s_at[-1], step), s_at)
    base = np.c_[np.interp(s, along, p[:, 0]), np.interp(s, along, p[:, 1])]
    n = np.c_[np.interp(s, along, normal[:, 0]), np.interp(s, along, normal[:, 1])]
    one = base + n * np.interp(s, s_at, left)[:, None]
    two = base + n * np.interp(s, s_at, right)[:, None]
    return [(float(x), float(y)) for x, y in np.r_[one, two[::-1]]]


def free_number(widths: list[dict]) -> int:
    used = {m.get("myotube") for m in widths}
    return next(n for n in range(1, len(used) + 2) if n not in used)


def summary(widths: list[dict], um_per_px: float = 0.0) -> dict:
    """One person's lines of one image: mean and SD over the myotube means; over the lines when
    none belongs to a myotube. In µm with a pixel size, else px."""
    tubes: dict = {}
    loose = []
    for m in widths:
        value = length_px(m) * (um_per_px or 1)
        (tubes.setdefault(m["myotube"], []) if m.get("myotube") else loose).append(value)
    v = [float(np.mean(t)) for t in tubes.values()] or loose
    return {"over": "myotubes" if tubes else "lines", "n": len(v), "mean": float(np.mean(v)) if v else None,
            "sd": float(np.std(v, ddof=1)) if len(v) > 1 else None, "unassigned": len(loose)}


# ── tubes found by the program ────────────────────────────
def is_proposal(m: dict) -> bool:
    """A line of a tube the program chose and nobody corrected (finishing its image confirms it)."""
    return m.get("chosen") == "program" and not m.get("fixed")


def _known(lines: list[dict], removed: list) -> tuple[list, list]:
    """(paths, centres of lines that have none) of what is measured or deleted on an image."""
    paths = [m["path"] for m in lines if m.get("path")] + list(removed)
    return paths, [_centre(m) for m in lines if not m.get("path")]


def _taken(path, width: float, paths: list, centres: list) -> bool:
    """A third of `path` runs along one of `paths`, or a line without a path lies on it."""
    return any(np.mean([nearest(o, *p)[0] < width / 2 for p in path]) > 0.3 for o in paths) \
        or any(nearest(path, *c)[0] < width / 2 for c in centres)


def propose(img: np.ndarray, planned: int, positions: int, seed: int, keep: list = (), removed: list = (),
            stop=lambda: False, min_um: float = 0.0, um: float = 0.0) -> list | None:
    """Up to `planned` tubes (ALL_FOUND: no limit), the ones in `keep` (lines) counted: [{"path", "lines"}]; None when
    `stop()` said so. Random points; a tube is taken when it is traced long enough, has a width at
    every position, the widths agree and two other places on it give the same tube again."""
    g = _grey(img)
    h, w = g.shape
    want = cap(planned) - len({m.get("myotube") for m in keep if m.get("myotube")})
    paths, centres = _known(list(keep), removed)
    out, rng, bright = [], np.random.default_rng(seed), float(np.median(g))

    def measured(path):
        found = lines_on(g, path, positions) if path else []
        return found if len(found) == positions else None

    tries = ALL_TRIES if planned == ALL_FOUND else TRIES * planned
    for _ in range(tries if min(h, w) > 120 else 0):
        if len(out) >= want:
            break
        if stop():
            return None
        x, y = int(rng.integers(60, w - 60)), int(rng.integers(60, h - 60))
        if g[y, x] < bright or any(nearest(p, x, y)[0] < 40 for p in paths):
            continue
        path = trace(g, x, y)
        if not path or is_short(path, w, min_um, um):
            continue
        lines = measured(path)
        if not lines:
            continue
        widths = np.array([length_px(m) for m in lines])
        mean = float(widths.mean())
        if widths.std() / mean > 0.25:
            continue
        for t in (0.25, 0.75):                  # the same tube has to come back from two other places
            again = measured(trace(g, *path[int(t * (len(path) - 1))]))
            if not again or abs(np.mean([length_px(m) for m in again]) / mean - 1) > 0.1:
                break
        else:
            if not _taken(path, mean, paths, centres):
                paths.append(path)              # the traced one: the next candidates are compared with it
                out.append({"path": simplify(path), "lines": lines})
    return out


def take_proposals(widths: list, removed: list, tubes: list, planned: int) -> list:
    """`widths` with the untouched proposals replaced by `tubes`. Checked again here, because the
    image may have been edited since they were computed."""
    out = [m for m in widths if m.get("by") or not is_proposal(m)]
    own = [m for m in out if not m.get("by")]
    paths, centres = _known(own, removed)
    for t in tubes:
        if len({m.get("myotube") for m in own if m.get("myotube")}) >= cap(planned):
            break
        if _taken(t["path"], float(np.mean([length_px(m) for m in t["lines"]])), paths, centres):
            continue
        n = free_number(own)
        new = [{**m, "myotube": n, "path": t["path"], "chosen": "program"} for m in t["lines"]]
        own += new
        out += new
        paths.append(t["path"])
    return out
