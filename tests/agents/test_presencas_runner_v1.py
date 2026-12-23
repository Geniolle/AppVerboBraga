import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from cryptography.fernet import Fernet

from agents.presencas.client import ApiClient, DeviceRejectedError
from agents.presencas.config import Config, ConfigError
from agents.presencas.queue import OutboxQueue
from agents.presencas.runner import Runner

T0 = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
WINDOW = {
    "id": 7,
    "service_name": "Culto",
    "capture_start_at": "2026-12-06T10:00:00+00:00",
    "capture_end_at": "2026-12-06T12:00:00+00:00",
}
VEC_A = [1.0] + [0.0] * 127
VEC_B = [0.0, 1.0] + [0.0] * 126
VEC_UNKNOWN = [0.0, 0.0, 1.0] + [0.0] * 125


class Server:
    def __init__(self):
        self.gallery = [{"member_id": 1, "vector": VEC_A}, {"member_id": 2, "vector": VEC_B}]
        self.status = 200
        self.posts = []
        self.gets = 0
        self.attempts = 0  # POSTs tentados (também os recusados)
        self.sync_status = 200
        self.sync_bad_body = None  # 2xx com corpo inválido (proxy, página HTML, formato errado)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET":
            self.gets += 1
            if self.sync_status >= 400:
                return httpx.Response(self.sync_status)
            if self.sync_bad_body is not None:
                return httpx.Response(200, content=self.sync_bad_body)
        else:
            self.attempts += 1
        if request.method == "GET" and path.endswith("/occurrences"):
            return httpx.Response(200, json={"items": [WINDOW]})
        if request.method == "GET" and path.endswith("/embeddings"):
            return httpx.Response(200, json={"model_version": "x", "items": self.gallery})
        if self.status >= 400:
            return httpx.Response(self.status)
        self.posts.append(request)
        return httpx.Response(201, json={"id": 1})


class Clock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now


TEXTURED = np.random.default_rng(0).integers(0, 256, (120, 160, 3), dtype=np.uint8)  # nítido
FLAT = np.full((120, 160, 3), 128, np.uint8)  # desfocado: variância do Laplaciano zero


class Engine:
    def __init__(self):
        self.vectors = []
        self.box = (10, 10, 100, 100)

    def detect(self, img):
        return [SimpleNamespace(box=self.box, score=0.9) for _ in self.vectors]

    def embed(self, img, face):
        return self.vectors[0]


@pytest.fixture()
def env(tmp_path):
    server, clock, engine = Server(), Clock(), Engine()
    calls = []

    def frames():
        calls.append(1)
        return TEXTURED

    cfg = Config("http://s", "tok", "0", tmp_path, tmp_path / "q.db", Fernet.generate_key(), 0.363, 5.0)
    client = ApiClient("http://s", "tok", transport=httpx.MockTransport(server))
    runner = Runner(cfg, client, engine, frames, clock)
    return SimpleNamespace(server=server, clock=clock, engine=engine, frames=calls, runner=runner, cfg=cfg)


def _cycle(e, seconds=0.2, n=1):
    for _ in range(n):
        e.clock.now += timedelta(seconds=seconds)
        e.runner.run_once()


def _paths(e):
    return [r.url.path.rsplit("/", 1)[-1] for r in e.server.posts]


def test_no_frames_read_outside_window(env):
    env.engine.vectors = [VEC_A]
    env.clock.now = T0 - timedelta(hours=1)
    _cycle(env, n=3)
    env.clock.now = T0 + timedelta(hours=3)
    _cycle(env)
    assert env.frames == []


def test_presence_posted_after_three_frames(env):
    env.engine.vectors = [VEC_A]
    _cycle(env, n=3)
    (req,) = env.server.posts
    assert req.url.path.endswith("/records")
    item = json.loads(req.content)["items"][0]
    assert item["member_id"] == 1 and datetime.fromisoformat(item["detected_at"]).tzinfo
    assert env.runner._queue.peek(10) == []


def test_gallery_replaced_on_sync_removes_revoked(env):
    env.engine.vectors = [VEC_B]
    _cycle(env, n=1)
    env.server.gallery = [{"member_id": 1, "vector": VEC_A}]  # membro 2 revogou
    _cycle(env, seconds=601)  # nova sincronização
    _cycle(env, n=4)
    assert "records" not in _paths(env)  # B deixou de ser reconhecido


def test_events_queued_when_server_down_then_sent(env):
    env.server.status = 503
    env.engine.vectors = [VEC_A]
    _cycle(env, n=3)
    assert env.server.posts == []
    assert len(env.runner._queue.peek(10)) == 1
    env.server.status = 200
    _cycle(env, seconds=31)  # passou o recuo do envio
    assert _paths(env) == ["records"] and env.runner._queue.peek(10) == []


def test_permanent_rejection_drops_item(env):
    env.server.status = 422
    env.engine.vectors = [VEC_A]
    _cycle(env, n=3)
    assert env.runner._queue.peek(10) == []


def test_unauthorized_stops_runner(env):
    env.server.status = 401
    env.engine.vectors = [VEC_A]
    with pytest.raises(DeviceRejectedError):
        _cycle(env, n=3)
    assert len(env.runner._queue.peek(10)) == 1  # nada perdido
    assert env.runner.run_forever(lambda: False, sleep=lambda s: None) is False  # termina sozinho


def test_window_end_flushes_open_faces(env):
    env.engine.vectors = [VEC_UNKNOWN]
    _cycle(env, n=2)
    assert env.server.posts == []
    env.clock.now = T0 + timedelta(hours=2, seconds=1)
    env.runner.run_once()
    (req,) = env.server.posts
    assert req.url.path.endswith("/open-faces")
    assert req.headers["content-length"].isdigit()
    assert b'name="occurrence_id"' in req.content and b"\r\n\r\n7\r\n" in req.content
    assert b'name="crop"' in req.content


def test_config_requires_mandatory():
    with pytest.raises(ConfigError, match="PRESENCAS_SERVER_URL"):
        Config.from_env({})
    ok = {
        "PRESENCAS_SERVER_URL": "http://s",
        "PRESENCAS_DEVICE_TOKEN": "t",
        "PRESENCAS_VIDEO_SOURCE": "0",
        "PRESENCAS_QUEUE_KEY": Fernet.generate_key().decode(),
    }
    cfg = Config.from_env(ok)
    assert cfg.match_threshold == 0.363 and cfg.fps == 5
    with pytest.raises(ConfigError, match="PRESENCAS_QUEUE_KEY"):
        Config.from_env({**ok, "PRESENCAS_QUEUE_KEY": "lixo"})


def test_sync_backs_off_when_server_down_at_startup(env):
    env.server.sync_status = 503
    env.engine.vectors = [VEC_A]
    _cycle(env, n=100)  # 20 s de ciclos
    assert env.server.gets == 1  # occurrences falha logo; um só pedido por recuo
    _cycle(env, seconds=31)
    assert env.server.gets == 2


@pytest.mark.parametrize(
    "body", [b"<html>proxy</html>", b'{"x": 1}', b'{"items": [{"id": 1}]}', b'{"items": 5}']
)
def test_sync_bad_2xx_body_is_transient_with_backoff(env, body):
    env.server.sync_bad_body = body
    env.engine.vectors = [VEC_A]
    _cycle(env, n=100)  # 20 s de ciclos
    assert env.server.gets == 1
    assert env.runner._gallery_ready is False
    env.server.sync_bad_body = None
    _cycle(env, seconds=31)
    assert env.runner._gallery_ready is True
    assert env.server.gets == 5  # sync retomada (2 GET) + sync no início da janela (2 GET)


def test_drain_backs_off_after_transient_failure(env):
    env.server.status = 503
    env.engine.vectors = [VEC_A]
    _cycle(env, n=3)
    assert env.server.attempts == 1
    _cycle(env, n=50)  # 10 s dentro do recuo
    assert env.server.attempts == 1
    _cycle(env, seconds=31)
    assert env.server.attempts == 2


def test_small_face_is_ignored(env):
    env.engine.vectors = [VEC_A]
    env.engine.box = (10, 10, 40, 40)  # abaixo de MIN_FACE_PX
    _cycle(env, n=3)
    assert env.server.posts == []


def test_blurry_face_is_ignored(env):
    env.engine.vectors = [VEC_UNKNOWN]
    env.runner._frames = lambda: FLAT  # sem nitidez: não entra como desconhecido
    _cycle(env, n=2)
    env.clock.now = T0 + timedelta(hours=2, seconds=1)
    env.runner.run_once()
    assert env.server.posts == []


@pytest.mark.parametrize("status", [403, 404])
def test_records_403_404_keep_items(env, status):
    env.server.status = status
    env.engine.vectors = [VEC_A]
    _cycle(env, n=3)
    assert len(env.runner._queue.peek(10)) == 1


def test_malformed_payload_is_acked(env):
    env.runner._queue.put("open_face", b"{nao e json")
    env.runner._queue.put("presence", b"[1")
    _cycle(env)
    assert env.runner._queue.peek(10) == []


def test_close_flushes_active_window(env):
    env.engine.vectors = [VEC_UNKNOWN]
    _cycle(env, n=2)
    env.server.status = 503
    env.runner.close()
    left = OutboxQueue(env.cfg.queue_path, env.cfg.queue_key).peek(10)
    assert [k for _, k, _ in left] == ["open_face"]
