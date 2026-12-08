"""Contrato agente <-> servidor: o ApiClient real fala com o router real (sem mocks de HTTP)."""

from sqlalchemy import func, select

from agents.presencas.client import ApiClient
from appgenesis.models.attendance import AttendanceRecord, FaceEmbedding, OpenFace
from appgenesis.services.attendance_crypto import encode_vector
from tests.test_attendance_api_v1 import AT, DAY, _key, env  # noqa: F401  (fixtures reutilizadas)


def _count(env, model):
    with env.factory() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_agent_client_against_real_router(env):
    seen = []
    transport = env.client._transport
    original = transport.handle_request

    def spy(request):
        seen.append(request)
        return original(request)

    transport.handle_request = spy
    client = ApiClient("http://testserver", env.t1, transport=transport)

    occurrences = client.occurrences(DAY)
    assert [o["id"] for o in occurrences] == [1]
    assert occurrences[0]["capture_start_at"].endswith("+00:00")

    with env.factory() as s:
        s.add(FaceEmbedding(entity_id=1, member_id=1, vector_encrypted=encode_vector([0.5] * 128),
                            model_version="v", source="cadastro"))
        s.commit()
    assert client.embeddings() == [(1, [0.5] * 128)]

    item = {"member_id": 1, "detected_at": AT.isoformat(), "score": 0.9}
    client.post_records([item])
    client.post_records([item])  # reenvio após falha de rede: idempotente
    assert _count(env, AttendanceRecord) == 1

    client.post_open_face(
        {
            "occurrence_id": occurrences[0]["id"], "vector": [0.1] * 128, "capture_count": 3,
            "first_seen_at": AT.isoformat(), "last_seen_at": AT.isoformat(), "crop": b"\xff\xd8jpeg",
        }
    )
    assert _count(env, OpenFace) == 1
    assert seen[-1].headers["content-length"].isdigit()
