"""Arranque: PYTHONPATH=. python -m agents.presencas"""

from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone

import cv2

from agents.presencas.client import ApiClient
from agents.presencas.config import Config, ConfigError
from agents.presencas.queue import QueueKeyMismatchError
from agents.presencas.runner import Runner
from appgenesis.services.attendance_face_engine import FaceEngine


def _frame_source(source: str):
    target = int(source) if source.isdigit() else source
    cap = None

    def read():
        nonlocal cap
        if cap is None:
            cap = cv2.VideoCapture(target)
        ok, frame = cap.read()
        if not ok:  # ficheiro terminou ou RTSP caiu: reabre no próximo ciclo
            cap.release()
            cap = None
            return None
        return frame

    return read


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        config = Config.from_env()
        engine = FaceEngine(config.models_dir)
        runner = Runner(
            config,
            ApiClient(config.server_url, config.device_token),
            engine,
            _frame_source(config.video_source),
            lambda: datetime.now(timezone.utc),
        )
    except (ConfigError, FileNotFoundError, QueueKeyMismatchError) as exc:
        print(f"Erro de configuração: {exc}", file=sys.stderr)
        return 2
    try:
        runner.run_forever(lambda: False)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
