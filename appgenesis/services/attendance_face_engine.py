"""Motor facial YuNet + SFace. Só cv2/numpy/stdlib: o agente local importa-o sem o app."""

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

MODEL_VERSION = "yunet2023mar+sface2021dec"
DEFAULT_MATCH_THRESHOLD = 0.363
DETECTOR_MODEL = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_MODEL = "face_recognition_sface_2021dec.onnx"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_SIDE = 1280


class FaceEngineError(Exception):
    pass


class InvalidImageError(FaceEngineError):
    pass


class NoFaceError(FaceEngineError):
    pass


class MultipleFacesError(FaceEngineError):
    pass


@dataclass(frozen=True)
class DetectedFace:
    box: tuple[int, int, int, int]
    score: float
    landmarks: np.ndarray
    row: np.ndarray  # linha 15 colunas original, exigida por alignCrop


class FaceEngine:
    def __init__(self, models_dir: Path, det_score: float = 0.8):
        models_dir = Path(models_dir)
        det_path = models_dir / DETECTOR_MODEL
        rec_path = models_dir / RECOGNIZER_MODEL
        for p in (det_path, rec_path):
            if not p.is_file():
                raise FileNotFoundError(f"Modelo facial em falta: {p}")
        self._detector = cv2.FaceDetectorYN.create(str(det_path), "", (320, 320), det_score, 0.3, 5000)
        self._recognizer = cv2.FaceRecognizerSF.create(str(rec_path), "")
        # detector/recognizer nativos não são thread-safe (setInputSize partilhado)
        self._lock = threading.Lock()

    def detect(self, image_bgr: np.ndarray) -> list[DetectedFace]:
        h, w = image_bgr.shape[:2]
        with self._lock:
            self._detector.setInputSize((w, h))
            _, rows = self._detector.detect(image_bgr)
        if rows is None:
            return []
        return [
            DetectedFace(
                box=tuple(int(v) for v in r[:4]),
                score=float(r[14]),
                landmarks=r[4:14].reshape(5, 2).copy(),
                row=r.copy(),
            )
            for r in rows
        ]

    def embed(self, image_bgr: np.ndarray, face: DetectedFace) -> list[float]:
        with self._lock:
            aligned = self._recognizer.alignCrop(image_bgr, face.row)
            vec = self._recognizer.feature(aligned).flatten().astype(np.float64)
        norm = np.linalg.norm(vec)
        if norm == 0:
            raise FaceEngineError("Embedding nulo")
        return (vec / norm).tolist()

    def embed_single(self, image_bytes: bytes) -> list[float]:
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise InvalidImageError("Imagem demasiado grande")
        img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise InvalidImageError("Imagem inválida")
        longest = max(img.shape[:2])
        if longest > MAX_IMAGE_SIDE:
            scale = MAX_IMAGE_SIDE / longest
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        faces = self.detect(img)
        if not faces:
            raise NoFaceError("Nenhum rosto detetado")
        if len(faces) > 1:
            raise MultipleFacesError("Mais do que um rosto detetado")
        return self.embed(img, faces[0])


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosseno completo (robusto a vetores não normalizados)."""
    va, vb = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    return float(va @ vb / denom) if denom else 0.0


def best_match(
    vec: Sequence[float], gallery: list[tuple[int, list[float]]], threshold: float
) -> tuple[int, float] | None:
    best: tuple[int, float] | None = None
    for member_id, emb in gallery:
        score = cosine(vec, emb)
        if score >= threshold and (best is None or score > best[1]):
            best = (member_id, score)
    return best
