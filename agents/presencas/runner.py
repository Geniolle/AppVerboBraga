"""Ciclo do agente: janelas de captura, reconhecimento, fila e envio. Nada vai para disco exceto a fila cifrada."""

from __future__ import annotations

import base64
import json
import logging
import time
from datetime import date, datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

import cv2
import numpy as np

from agents.presencas.client import (
    ApiClient,
    DeviceRejectedError,
    MisroutedError,
    PermanentRejectionError,
    TransientError,
)
from agents.presencas.config import Config
from agents.presencas.queue import OutboxQueue
from agents.presencas.tracker import Event, FaceObs, OpenFaceEvent, PresenceEvent, PresenceTracker

log = logging.getLogger(__name__)

LOCAL_TZ = ZoneInfo("Europe/Lisbon")
SYNC_EVERY = timedelta(minutes=10)
SYNC_RETRY = timedelta(seconds=30)
DRAIN_RETRY = timedelta(seconds=30)
DRAIN_BATCH = 50
CROP_SIDE = 256  # mantém o recorte bem abaixo do limite de 200 KB do servidor
MIN_FACE_PX = 80  # lado mínimo do rosto no frame: abaixo disto a embedding não é confiável
MIN_SHARPNESS = 30.0  # variância do Laplaciano do recorte: abaixo disto a imagem está desfocada


def _crop_array(frame: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray | None:
    x, y, w, h = box
    h_img, w_img = frame.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, w_img), min(y + h, h_img)
    if x1 <= x0 or y1 <= y0:
        return None
    crop = frame[y0:y1, x0:x1]
    scale = CROP_SIDE / max(crop.shape[:2])
    if scale < 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return crop


def _sharpness(crop: np.ndarray) -> float:
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _encode_jpeg(crop: np.ndarray) -> bytes | None:
    ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return buf.tobytes() if ok else None


class Runner:
    def __init__(
        self,
        config: Config,
        client: ApiClient,
        engine,
        frame_source: Callable[[], np.ndarray | None],
        clock: Callable[[], datetime],
    ):
        self._client, self._engine, self._frames, self._clock = client, engine, frame_source, clock
        self._queue = OutboxQueue(config.queue_path, config.queue_key)  # QueueKeyMismatchError sobe ao arranque
        self._tracker = PresenceTracker([], threshold=config.match_threshold)
        self._fps = config.fps
        self._windows: list[tuple[int, datetime, datetime]] = []
        self._windows_day: date | None = None
        self._gallery_ready = False
        self._next_sync: datetime | None = None
        self._retry_sync_at: datetime | None = None  # recuo após falha: vale também para a mudança de dia
        self._next_drain: datetime | None = None
        self._active: int | None = None  # id da ocorrência com captura a decorrer

    def run_once(self) -> None:
        now = self._clock()
        self._sync_if_due(now)
        window = self._active_window(now)
        if self._active is not None and window != self._active:
            self._enqueue(self._tracker.flush(now), self._active)
            self._tracker.reset()
            self._active = None
        if window is not None and self._gallery_ready:
            if self._active is None:
                self._active = window
                self._sync(now)  # galeria fresca no início de cada janela
            self._process_frame(now, window)
        self._drain(now)

    def close(self) -> None:
        """Paragem limpa: o que o tracker tem em memória passa para a fila cifrada."""
        if self._active is not None:
            self._enqueue(self._tracker.flush(self._clock()), self._active)
            self._tracker.reset()
            self._active = None
        self._queue.close()

    def run_forever(self, should_stop: Callable[[], bool], sleep: Callable[[float], None] = time.sleep) -> bool:
        """False se parou por token recusado (não adianta reiniciar)."""
        period = 1.0 / self._fps
        while not should_stop():
            started = time.monotonic()
            try:
                self.run_once()
            except DeviceRejectedError as exc:
                log.error("%s Agente parado; gere um novo token no servidor.", exc)
                return False
            except Exception:
                log.exception("Erro no ciclo; a tentar de novo.")
                sleep(1.0)
            sleep(max(0.0, period - (time.monotonic() - started)))
        return True

    def _active_window(self, now: datetime) -> int | None:
        return next((i for i, start, end in self._windows if start <= now < end), None)

    def _sync_if_due(self, now: datetime) -> None:
        if self._retry_sync_at is not None and now < self._retry_sync_at:
            return
        if self._next_sync is None or now >= self._next_sync or now.astimezone(LOCAL_TZ).date() != self._windows_day:
            self._sync(now)

    def _sync(self, now: datetime) -> None:
        day = now.astimezone(LOCAL_TZ).date()
        try:
            windows = [
                (int(o["id"]), datetime.fromisoformat(o["capture_start_at"]), datetime.fromisoformat(o["capture_end_at"]))
                for o in self._client.occurrences(day)
            ]
            gallery = self._client.embeddings()
        except (TransientError, PermanentRejectionError, ValueError, KeyError, TypeError) as exc:
            # ValueError/KeyError/TypeError: 2xx com corpo inválido (proxy, página HTML): transitório, com recuo.
            log.warning("Sincronização falhou (%r); mantém dados anteriores.", exc)
            self._next_sync = self._retry_sync_at = now + SYNC_RETRY
            return
        self._retry_sync_at = None
        self._windows, self._windows_day = windows, day
        self._tracker.set_gallery(gallery)  # substitui a galeria inteira (revogações incluídas)
        self._gallery_ready = True
        self._next_sync = now + SYNC_EVERY

    def _process_frame(self, now: datetime, occurrence_id: int) -> None:
        frame = self._frames()
        if frame is None:
            return
        faces = []
        for det in self._engine.detect(frame):
            if min(det.box[2], det.box[3]) < MIN_FACE_PX:
                continue
            crop = _crop_array(frame, det.box)
            if crop is None or _sharpness(crop) < MIN_SHARPNESS:
                continue
            jpeg = _encode_jpeg(crop)
            if jpeg is None:
                continue
            area = max(det.box[2], 1) * max(det.box[3], 1)
            faces.append(FaceObs(self._engine.embed(frame, det), jpeg, float(det.score) * area))
        self._enqueue(self._tracker.feed(faces, now), occurrence_id)

    def _enqueue(self, events: list[Event], occurrence_id: int) -> None:
        for ev in events:
            if isinstance(ev, PresenceEvent):
                item = {"member_id": ev.member_id, "detected_at": ev.detected_at.isoformat(), "score": ev.score}
                self._queue.put("presence", json.dumps(item).encode())
            elif isinstance(ev, OpenFaceEvent):
                item = {
                    "occurrence_id": occurrence_id,
                    "vector": ev.vector,
                    "capture_count": ev.capture_count,
                    "first_seen_at": ev.first_seen_at.isoformat(),
                    "last_seen_at": ev.last_seen_at.isoformat(),
                    "crop": base64.b64encode(ev.crop_jpeg).decode(),
                }
                self._queue.put("open_face", json.dumps(item).encode())

    def _drain(self, now: datetime) -> None:
        """Esvazia a fila; ack só após 2xx. 4xx definitivo descarta; 5xx/rede recua e o vídeo continua."""
        if self._next_drain is not None and now < self._next_drain:
            return
        while batch := self._queue.peek(DRAIN_BATCH):
            presences = []
            for i, k, p in batch:
                if k == "presence":
                    try:
                        presences.append((i, json.loads(p)))
                    except ValueError:
                        self._drop_malformed(i)
            try:
                if presences:
                    self._send(lambda: self._client.post_records([p for _, p in presences]), [i for i, _ in presences])
                for i, k, p in batch:
                    if k == "open_face":
                        try:
                            item = json.loads(p)
                            item["crop"] = base64.b64decode(item["crop"])
                        except (ValueError, KeyError, TypeError):
                            self._drop_malformed(i)
                            continue
                        self._send(lambda item=item: self._client.post_open_face(item), [i])
            except TransientError as exc:
                (log.error if isinstance(exc, MisroutedError) else log.warning)(
                    "Envio falhou (%s); fila mantida, nova tentativa em %d s.", exc, DRAIN_RETRY.seconds
                )
                self._next_drain = now + DRAIN_RETRY
                return
        self._next_drain = None

    def _drop_malformed(self, item_id: int) -> None:
        log.warning("Fila: item %d com conteúdo inválido descartado.", item_id)
        self._queue.ack([item_id])

    def _send(self, call: Callable[[], None], ids: list[int]) -> None:
        try:
            call()
        except PermanentRejectionError as exc:
            log.warning("Item(ns) %s recusado(s) definitivamente (%s); descartado(s).", ids, exc)
        self._queue.ack(ids)
