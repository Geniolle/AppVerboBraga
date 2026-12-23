"""Rastreador de presenças: lógica pura (sem câmara, rede ou BD)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from appgenesis.services.attendance_face_engine import DEFAULT_MATCH_THRESHOLD, best_match, cosine


@dataclass(frozen=True)
class FaceObs:
    vector: list[float]
    crop_jpeg: bytes
    quality: float


@dataclass(frozen=True)
class PresenceEvent:
    member_id: int
    detected_at: datetime
    score: float


@dataclass(frozen=True)
class OpenFaceEvent:
    vector: list[float]
    crop_jpeg: bytes
    capture_count: int
    first_seen_at: datetime
    last_seen_at: datetime


Event = PresenceEvent | OpenFaceEvent


@dataclass
class _Cluster:
    total: np.ndarray  # soma de vetores normalizados; a direção é a média
    count: int
    best_quality: float
    best_crop: bytes
    first_seen: datetime
    last_seen: datetime

    @property
    def vector(self) -> np.ndarray:
        return self.total / np.linalg.norm(self.total)


class PresenceTracker:
    def __init__(
        self,
        gallery: list[tuple[int, list[float]]],
        threshold: float = DEFAULT_MATCH_THRESHOLD,
        confirm_frames: int = 3,
        unknown_timeout_s: float = 10.0,
        visit_gap_s: float = 5.0,
    ):
        if threshold <= 0 or confirm_frames < 1:
            raise ValueError("threshold deve ser > 0 e confirm_frames >= 1")
        self._gallery = gallery
        self._threshold = threshold
        self._confirm = confirm_frames
        self._timeout = timedelta(seconds=unknown_timeout_s)
        self._visit_gap = timedelta(seconds=visit_gap_s)
        self.reset()

    def set_gallery(self, gallery: list[tuple[int, list[float]]]) -> None:
        self._gallery = gallery

    def reset(self) -> None:
        self._streaks: dict[int, int] = {}
        self._confirmed: set[int] = set()
        self._clusters: list[_Cluster] = []

    def feed(self, faces: list[FaceObs], now: datetime) -> list[Event]:
        events: list[Event] = []
        seen: dict[int, float] = {}
        for face in faces:
            vec = np.asarray(face.vector, dtype=np.float64)
            norm = np.linalg.norm(vec) if vec.ndim == 1 and vec.size else 0.0
            if not np.isfinite(norm) or norm == 0:
                continue
            vec = vec / norm
            try:
                match = best_match(vec, self._gallery, self._threshold)
                if match:
                    seen[match[0]] = max(seen.get(match[0], 0.0), match[1])
                else:
                    self._add_unknown(vec, face, now)
            except ValueError:  # dimensão diferente da galeria/clusters: ignora o rosto
                continue

        self._streaks = {m: self._streaks.get(m, 0) + 1 for m in seen}
        for m, score in seen.items():
            if self._streaks[m] >= self._confirm and m not in self._confirmed:
                self._confirmed.add(m)
                events.append(PresenceEvent(m, now, score))

        keep: list[_Cluster] = []
        expired: list[_Cluster] = []
        for c in self._clusters:
            (expired if now - c.last_seen >= self._timeout else keep).append(c)
        self._clusters = keep
        return events + [self._open_face(c) for c in expired]

    def flush(self, now: datetime) -> list[Event]:
        out = [self._open_face(c) for c in self._clusters]
        self._clusters = []
        return out

    def _add_unknown(self, vec: np.ndarray, face: FaceObs, now: datetime) -> None:
        target = max(
            (c for c in self._clusters if c.total.shape == vec.shape),
            key=lambda c: cosine(vec, c.vector),
            default=None,
        )
        if target is None or cosine(vec, target.vector) < self._threshold:
            self._clusters.append(_Cluster(vec.copy(), 1, face.quality, face.crop_jpeg, now, now))
            return
        target.total = target.total + vec
        # count = visitas (frames seguidas contam como uma); sem isto o contador sobe ~5 por segundo
        if now - target.last_seen >= self._visit_gap:
            target.count += 1
        target.last_seen = now
        if face.quality > target.best_quality:
            target.best_quality, target.best_crop = face.quality, face.crop_jpeg
        # a média deslocou-se para um membro conhecido: deixa de ser desconhecido
        if best_match(target.vector, self._gallery, self._threshold):
            self._clusters.remove(target)

    @staticmethod
    def _open_face(c: _Cluster) -> OpenFaceEvent:
        return OpenFaceEvent(c.vector.tolist(), c.best_crop, c.count, c.first_seen, c.last_seen)
