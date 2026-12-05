"""Arranque: PYTHONPATH=. python -m agents.presencas"""

from __future__ import annotations

import logging
import signal
import sys
import threading
from datetime import datetime, timezone

from agents.presencas.client import ApiClient
from agents.presencas.config import Config, ConfigError
from agents.presencas.queue import QueueKeyMismatchError
from agents.presencas.runner import Runner
from agents.presencas.video import FrameSource
from appgenesis.services.attendance_face_engine import FaceEngine


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        config = Config.from_env()
        engine = FaceEngine(config.models_dir)
        source = FrameSource(config.video_source)
        runner = Runner(
            config,
            ApiClient(config.server_url, config.device_token),
            engine,
            source.read,
            lambda: datetime.now(timezone.utc),
        )
    except (ConfigError, FileNotFoundError, QueueKeyMismatchError) as exc:
        print(f"Erro de configuração: {exc}", file=sys.stderr)
        return 2
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    try:
        accepted = runner.run_forever(stop.is_set)
    finally:
        runner.close()  # passa o que está em memória para a fila cifrada
        source.close()
    return 0 if accepted else 1


if __name__ == "__main__":
    sys.exit(main())
