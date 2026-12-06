"""Descarrega os modelos YuNet e SFace (opencv_zoo) e verifica o SHA-256.

Uso: python scripts/operations/download_face_models.py [pasta]
Pasta: argumento, env ATTENDANCE_MODELS_DIR ou <repo>/ml_models.
"""

import hashlib
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://github.com/opencv/opencv_zoo/raw/main/models"
MODELS = {
    "face_detection_yunet_2023mar.onnx": (
        f"{BASE}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "face_recognition_sface_2021dec.onnx": (
        f"{BASE}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv: list[str]) -> int:
    target = Path(
        argv[1] if len(argv) > 1 else os.environ.get("ATTENDANCE_MODELS_DIR")
        or Path(__file__).resolve().parents[2] / "ml_models"
    )
    target.mkdir(parents=True, exist_ok=True)
    for name, (url, expected) in MODELS.items():
        dest = target / name
        if dest.is_file() and _sha256(dest) == expected:
            print(f"ok (já existe): {dest}")
            continue
        print(f"a descarregar {url}")
        part = dest.with_name(dest.name + ".part")
        try:
            with urllib.request.urlopen(url, timeout=60) as resp, part.open("wb") as out:
                while chunk := resp.read(1 << 20):
                    out.write(chunk)
            actual = _sha256(part)
            if actual != expected:
                part.unlink(missing_ok=True)
                print(f"ERRO: hash de {name} não confere ({actual})", file=sys.stderr)
                return 1
            os.replace(part, dest)
        except (urllib.error.URLError, OSError) as exc:  # inclui timeout
            part.unlink(missing_ok=True)
            print(f"ERRO: falha ao descarregar {name}: {exc}", file=sys.stderr)
            return 1
        print(f"ok: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
