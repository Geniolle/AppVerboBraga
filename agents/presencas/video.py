"""Fonte de vídeo. Frames só em memória.

Webcam/RTSP: um fio lê continuamente (grab) e só descodifica o último frame quando pedido, para
nunca acumular atraso. Ficheiro: leitura sequencial a pedido (nenhum frame é saltado).
Fora das janelas ninguém pede frames e, após `idle_s`, o fio liberta a câmera.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

log = logging.getLogger(__name__)


class FrameSource:
    def __init__(
        self,
        source: str,
        open_capture: Callable[[object], object] = cv2.VideoCapture,
        clock: Callable[[], float] = time.monotonic,
        backoff: float = 2.0,
        idle_s: float = 5.0,
    ):
        self._target = int(source) if source.isdigit() else source
        self._is_file = not source.isdigit() and Path(source).is_file()
        self._open, self._clock, self._backoff, self._idle = open_capture, clock, backoff, idle_s
        self._cap = None
        self._retry_at = 0.0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._want = threading.Event()
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._last_read = 0.0

    def _new_capture(self):
        cap = self._open(self._target)
        if hasattr(cap, "isOpened") and not cap.isOpened():
            cap.release()
            return None
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def read(self) -> np.ndarray | None:
        return self._read_file() if self._is_file else self._read_latest()

    def _read_file(self) -> np.ndarray | None:
        if self._cap is None:
            if self._clock() < self._retry_at:
                return None
            self._cap = self._new_capture()
        ok, frame = self._cap.read() if self._cap is not None else (False, None)
        if not ok:  # fim do ficheiro ou falha: reabre com recuo
            if self._cap is not None:
                self._cap.release()
            self._cap, self._retry_at = None, self._clock() + self._backoff
            return None
        return frame

    def _read_latest(self) -> np.ndarray | None:
        self._last_read = self._clock()
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._reader, name="presencas-video", daemon=True)
            self._thread.start()
        self._ready.clear()
        self._want.set()
        if not self._ready.wait(1.0):
            return None
        with self._lock:
            frame, self._frame = self._frame, None
        return frame

    def _reader(self) -> None:
        cap = None
        try:
            while not self._stop.is_set() and self._clock() - self._last_read <= self._idle:
                if cap is None:
                    cap = self._new_capture()
                    if cap is None:
                        self._stop.wait(self._backoff)
                        continue
                if not cap.grab():
                    log.warning("Câmera sem frames; a reabrir em %.0f s.", self._backoff)
                    cap.release()
                    cap = None
                    self._stop.wait(self._backoff)
                    continue
                if self._want.is_set():
                    ok, frame = cap.retrieve()
                    if ok:
                        with self._lock:
                            self._frame = frame
                        self._want.clear()
                        self._ready.set()
        finally:
            if cap is not None:
                cap.release()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        if self._cap is not None:
            self._cap.release()
            self._cap = None
