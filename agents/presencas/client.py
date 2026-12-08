"""Cliente HTTP da API de presenças (token Bearer de dispositivo)."""

from __future__ import annotations

import json
from datetime import date

import httpx

API = "/api/attendance/v1"
RETRYABLE_4XX = {408, 429}


class DeviceRejectedError(RuntimeError):
    """Token recusado (401): o agente tem de parar."""


class TransientError(RuntimeError):
    """Rede em baixo ou erro 5xx: manter na fila e tentar mais tarde."""


class MisroutedError(TransientError):
    """403/404 num endpoint de lote: provável URL ou proxy errado; os itens não se perdem."""


class PermanentRejectionError(RuntimeError):
    """O servidor recusou este pedido de forma definitiva (4xx): reenviar não adianta."""


class ApiClient:
    def __init__(self, base_url: str, token: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(10.0, connect=3.0),
            transport=transport,
        )

    def _send(self, method: str, path: str, misrouted: bool = False, **kwargs) -> httpx.Response:
        try:
            resp = self._http.request(method, API + path, **kwargs)
        except httpx.HTTPError as exc:
            raise TransientError(str(exc)) from exc
        if resp.status_code == 401:
            raise DeviceRejectedError("Token do dispositivo recusado pelo servidor (401).")
        if misrouted and resp.status_code in (403, 404):
            raise MisroutedError(f"HTTP {resp.status_code} (URL ou proxy errado?)")
        if resp.status_code >= 500 or resp.status_code in RETRYABLE_4XX:
            raise TransientError(f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise PermanentRejectionError(f"HTTP {resp.status_code}")
        return resp

    def occurrences(self, day: date) -> list[dict]:
        return self._send("GET", "/occurrences", params={"date": day.isoformat()}).json()["items"]

    def embeddings(self) -> list[tuple[int, list[float]]]:
        items = self._send("GET", "/embeddings").json()["items"]
        return [(int(i["member_id"]), [float(v) for v in i["vector"]]) for i in items]

    def post_records(self, items: list[dict]) -> None:
        self._send("POST", "/records", misrouted=True, json={"items": items})

    def post_open_face(self, item: dict) -> None:
        """item: occurrence_id, vector, capture_count, first_seen_at/last_seen_at (ISO), crop (bytes JPEG)."""
        data = {
            "occurrence_id": str(item["occurrence_id"]),
            "capture_count": str(item["capture_count"]),
            "first_seen_at": item["first_seen_at"],
            "last_seen_at": item["last_seen_at"],
            "vector": json.dumps(item["vector"]),
        }
        self._send("POST", "/open-faces", data=data, files={"crop": ("crop.jpg", item["crop"], "image/jpeg")})
