from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pytest

from appgenesis.services.attendance_face_engine import (
    DEFAULT_MATCH_THRESHOLD,
    FaceEngine,
    MAX_IMAGE_BYTES,
    InvalidImageError,
    NoFaceError,
    best_match,
    cosine,
)

MODELS_DIR = Path(__file__).resolve().parents[1] / "ml_models"
needs_models = pytest.mark.skipif(
    not MODELS_DIR.joinpath("face_recognition_sface_2021dec.onnx").exists(),
    reason="modelos ausentes",
)


def test_cosine_identical_and_orthogonal():
    v = [0.6, 0.8]
    assert cosine(v, v) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


def test_best_match_respects_threshold():
    gallery = [(1, [1.0, 0.0]), (2, [0.8, 0.6]), (3, [0.0, 1.0])]
    assert DEFAULT_MATCH_THRESHOLD == 0.363
    assert best_match([0.0, 1.0], [(1, [1.0, 0.0])], DEFAULT_MATCH_THRESHOLD) is None
    member_id, score = best_match([1.0, 0.0], gallery, DEFAULT_MATCH_THRESHOLD)
    assert member_id == 1 and score == pytest.approx(1.0)
    assert best_match([1.0, 0.0], [], DEFAULT_MATCH_THRESHOLD) is None


@needs_models
def test_embed_single_blank_image_raises_no_face():
    ok, buf = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8))
    with pytest.raises(NoFaceError):
        FaceEngine(MODELS_DIR).embed_single(buf.tobytes())


@needs_models
def test_embed_single_invalid_bytes():
    with pytest.raises(InvalidImageError):
        FaceEngine(MODELS_DIR).embed_single(b"nao-e-imagem")


@needs_models
def test_embed_single_rejects_oversize_bytes():
    with pytest.raises(InvalidImageError):
        FaceEngine(MODELS_DIR).embed_single(b"0" * (MAX_IMAGE_BYTES + 1))


@needs_models
def test_embed_single_large_blank_image_downscaled_no_face():
    ok, buf = cv2.imencode(".jpg", np.zeros((3000, 4000, 3), np.uint8))
    with pytest.raises(NoFaceError):
        FaceEngine(MODELS_DIR).embed_single(buf.tobytes())


@needs_models
def test_embed_single_thread_safe():
    engine = FaceEngine(MODELS_DIR)
    data = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8))[1].tobytes()

    def run(_):
        try:
            engine.embed_single(data)
        except NoFaceError:
            return True
        return False

    with ThreadPoolExecutor(8) as ex:
        assert all(ex.map(run, range(32)))
