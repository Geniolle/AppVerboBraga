"""Configuração do agente por variáveis de ambiente."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from cryptography.fernet import Fernet

REPO_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    server_url: str
    device_token: str
    video_source: str  # URL RTSP, índice de webcam ou caminho de ficheiro
    models_dir: Path
    queue_path: Path
    queue_key: bytes
    match_threshold: float
    fps: float

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env

        def need(name: str) -> str:
            value = env.get(name, "").strip()
            if not value:
                raise ConfigError(f"Variável obrigatória em falta: {name}")
            return value

        def number(name: str, default: str) -> float:
            try:
                value = float(env.get(name, "").strip() or default)
            except ValueError:
                raise ConfigError(f"{name} tem de ser um número.") from None
            if not 0 < value < float("inf"):
                raise ConfigError(f"{name} tem de ser um número maior que zero.")
            return value

        server_url, token, source, key = (
            need("PRESENCAS_SERVER_URL"),
            need("PRESENCAS_DEVICE_TOKEN"),
            need("PRESENCAS_VIDEO_SOURCE"),
            need("PRESENCAS_QUEUE_KEY"),
        )
        try:
            Fernet(key.encode())
        except ValueError:
            raise ConfigError("PRESENCAS_QUEUE_KEY inválida: use Fernet.generate_key().") from None
        return cls(
            server_url=server_url,
            device_token=token,
            video_source=source,
            models_dir=Path(env.get("PRESENCAS_MODELS_DIR", "").strip() or REPO_ROOT / "ml_models"),
            queue_path=Path(env.get("PRESENCAS_QUEUE_PATH", "").strip() or "presencas_queue.db"),
            queue_key=key.encode(),
            match_threshold=number("PRESENCAS_MATCH_THRESHOLD", "0.363"),
            fps=number("PRESENCAS_FPS", "5"),
        )
