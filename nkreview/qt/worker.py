"""Segmentation in the background: one thread works through the images chosen in
File › Segmentation …. Per image: contours, the enhanced view and round 2's pale candidates,
all into the .nk_cache, so opening an image computes nothing. The window is told per image."""

from __future__ import annotations

import json
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from ..segment import (CellposeParams, cached_contrast, cached_pale, cellpose_for_image, has_cellpose_cache,
                       image_pixel_size, is_prepared, save_contrast, save_pale, segment_image, is_stale, cached_cellpose,
                       cached_labels_any)
from .. import width as W
from ..state import Review, _sha256, _write_json, backup_review, carry_over_review, load_image, tubes_path


class CellposeWorker(QObject):
    started = Signal(str)              # image path
    finished = Signal(str)
    failed = Signal(str, str)
    stopped = Signal(str)              # myotubes only: given up in the middle of an image
    idle = Signal()

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._queue: list[tuple[Path, Path, CellposeParams, bool]] = []
        self.stain_vectors: list | None = None
        self.settings = None               # the study's Settings: needed for round 2's candidates
        self.pale = False                  # the study has round 2 (pale nuclei)
        self.models, self.rounds = [], {}   # the study's ranked models (used when params.models_key)
        self.lines: tuple | None = None    # myotube study: the arguments of _find_tubes, else None
        self._abort = threading.Event()
        self._stop = False
        self._thread = QThread()
        self.moveToThread(self._thread)
        self._thread.started.connect(self._run)
        self._thread.start()

    # Called from the GUI thread ─────────────────────────────
    def set_queue(self, items: list[tuple[Path, Path]], params: CellposeParams, force: bool = False) -> None:
        """items: (folder, image) — a study's images span several folders. force: run again
        even if cached (the Segmentation window's "re-segment")."""
        with self._lock:
            self._queue = [(folder, p, params, force) for folder, p in items]
            if not items:
                self._abort.set()
        self._wake.set()

    def prioritize(self, image: Path) -> None:
        with self._lock:
            for i, item in enumerate(self._queue):
                if item[1] == image:
                    self._queue.insert(0, self._queue.pop(i))
                    break

    def force(self, folder: Path, image: Path, params: CellposeParams) -> None:
        with self._lock:
            self._queue = [q for q in self._queue if q[1] != image]
            self._queue.insert(0, (folder, image, params, True))
        self._wake.set()

    def pending(self) -> int:
        with self._lock:
            return len(self._queue)

    def queued(self, image: Path) -> bool:
        with self._lock:
            return any(item[1] == image for item in self._queue)

    def shutdown(self) -> None:
        self._stop = True
        self._wake.set()
        self._thread.quit()
        self._thread.wait(3000)

    # Worker thread ──────────────────────────────────────────
    def _prepare(self, folder: Path, image: Path, params: CellposeParams, force: bool, pale: bool) -> None:
        img = load_image(image)
        if params.models_key:                         # ranked models: round 2 comes with the split
            redo = force or is_stale(folder, image, params) or cached_cellpose(folder, image, params) is None
            old = cached_labels_any(folder, image) if redo else None
            if old is not None:
                backup_review(folder, image)          # before anything is overwritten
            new = segment_image(folder, image, img, params, self.models, self.rounds, pale,
                                self.stain_vectors, force=redo)
            if old is not None:                       # judgements move to the new objects
                # two rounds search nothing new: an empty list would delete the candidates the review holds
                # shortcut: a kept open candidate may lie on a nucleus that is in round 1 by now; drop candidates
                # that overlap a new object if a study goes back to 3 rounds without re-segmenting
                carry_over_review(folder, image, old, new, cached_pale(folder, image) if pale else None,
                                  backed_up=True)
            if cached_contrast(folder, image) is None:
                save_contrast(folder, image, img)
            return
        new = force or not has_cellpose_cache(folder, image, params)
        cp = cellpose_for_image(folder, image, img, params, force=force, stain_vectors=self.stain_vectors)
        if cached_contrast(folder, image) is None:
            save_contrast(folder, image, img)
        if new:
            save_pale(folder, image, None)            # new contours: search round 2 again
        if pale and cached_pale(folder, image) is None and Review.load(folder, image).proposals is None:
            from ..analysis import analyze
            from ..review import pale as pale_mod
            labels = analyze(folder, image, img, self.settings, Review.load(folder, image), cp).labels
            save_pale(folder, image, pale_mod.find(img, image_pixel_size(image), labels.copy(), self.stain_vectors))


    def _key(self, image: Path, planned: int, positions: int, min_um: float = 0.0, study_um: float = 0.0,
             computer_um: float | None = None) -> tuple[str, float]:
        um = W.um_per_px(image_pixel_size(image), study_um, computer_um)[0]
        return W.proposal_key(planned, positions, min_um, um), um

    def _cached(self, folder: Path, image: Path, lines: tuple) -> bool:
        try:
            found = json.loads(tubes_path(folder, image).read_text("utf-8"))
            return found.get("key") == self._key(image, *lines)[0]
        except (OSError, ValueError):
            return False

    def _find_tubes(self, folder: Path, image: Path, planned: int, positions: int, min_um: float = 0.0,
                    study_um: float = 0.0, computer_um: float | None = None) -> bool:
        """False when stopped. Only the cache is written: reviews belong to the window."""
        key, um = self._key(image, planned, positions, min_um, study_um, computer_um)
        rv = Review.load(folder, image)
        keep = [m for m in rv.widths if not m.get("by") and not W.is_proposal(m)]
        tubes = W.propose(load_image(image), planned, positions, int(_sha256(image)[:16] or "0", 16), keep, rv.removed,
                          stop=lambda: self._stop or self._abort.is_set(), min_um=min_um, um=um)
        if tubes is None:
            return False
        _write_json(tubes_path(folder, image), {"tubes": tubes, "key": key})
        return True

    def _run(self) -> None:
        while not self._stop:
            with self._lock:
                item = self._queue.pop(0) if self._queue else None
                lines = self.lines
                self._abort.clear()
            if item is None:
                self.idle.emit()
                self._wake.wait()
                self._wake.clear()
                continue
            folder, image, params, force = item
            if lines:
                if not force and self._cached(folder, image, lines):
                    self.finished.emit(str(image))
                    continue
                self.started.emit(str(image))
                try:
                    done = self._find_tubes(folder, image, *lines)
                    (self.finished if done else self.stopped).emit(str(image))
                except Exception as e:  # noqa: BLE001 — one bad image must not stop the batch
                    traceback.print_exc()
                    self.failed.emit(str(image), f"{type(e).__name__}: {e}")
                continue
            pale = self.pale and self.settings is not None
            if not force and is_prepared(folder, image, params, pale):
                self.finished.emit(str(image))
                continue
            self.started.emit(str(image))
            try:
                self._prepare(folder, image, params, force, pale)
                self.finished.emit(str(image))
            except Exception as e:  # noqa: BLE001 — one bad image must not stop the batch
                traceback.print_exc()
                self.failed.emit(str(image), f"{type(e).__name__}: {e}")
