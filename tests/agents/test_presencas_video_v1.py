import time

import numpy as np

from agents.presencas.video import FrameSource


class FakeCap:
    instances = []

    def __init__(self, frames, fail_after=None):
        self.frames, self.i, self.released, self.fail_after = frames, 0, False, fail_after
        self.props = {}
        FakeCap.instances.append(self)

    def isOpened(self):
        return True

    def set(self, prop, value):
        self.props[prop] = value

    def _next(self):
        if self.fail_after is not None and self.i >= self.fail_after:
            return None
        self.i += 1
        return np.full((4, 4, 3), self.i % 255, np.uint8)

    def read(self):
        f = self._next()
        return (f is not None), f

    def grab(self):
        self._last = self._next()
        time.sleep(0.001)
        return self._last is not None

    def retrieve(self):
        return True, self._last

    def release(self):
        self.released = True


def test_file_source_reads_sequentially_and_reopens_with_backoff(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    now = [0.0]
    opened = []

    def opener(src):
        opened.append(src)
        return FakeCap(None, fail_after=2)

    fs = FrameSource(str(video), open_capture=opener, clock=lambda: now[0], backoff=2.0)
    assert [int(fs.read()[0, 0, 0]) for _ in range(2)] == [1, 2]  # nenhum frame saltado
    assert fs.read() is None  # acabou: espera antes de reabrir
    assert fs.read() is None and len(opened) == 1
    now[0] = 3.0
    assert fs.read() is not None and len(opened) == 2
    fs.close()


def test_stream_source_returns_recent_frame_and_releases_on_close():
    FakeCap.instances.clear()
    fs = FrameSource("rtsp://cam", open_capture=lambda s: FakeCap(None), idle_s=5.0)
    first = int(fs.read()[0, 0, 0])
    time.sleep(0.05)  # a câmera continua a gerar frames; o leitor descarta-os
    second = int(fs.read()[0, 0, 0])
    assert second > first + 1  # saltou o atraso acumulado em vez de ler em sequência
    fs.close()
    assert FakeCap.instances[0].released
    assert FakeCap.instances[0].props  # BUFFERSIZE definido
