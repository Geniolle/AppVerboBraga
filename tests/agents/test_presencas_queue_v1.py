from agents.presencas.queue import OutboxQueue
from cryptography.fernet import Fernet


def test_queue_survives_restart_and_is_encrypted(tmp_path):
    path, key = tmp_path / "q.db", Fernet.generate_key()
    q = OutboxQueue(path, key)
    q.put("presence", b"SEGREDO-123")
    q.put("open_face", b"outro")
    q.close()
    assert b"SEGREDO-123" not in path.read_bytes()
    q = OutboxQueue(path, key)
    items = q.peek(10)
    assert [(k, p) for _, k, p in items] == [("presence", b"SEGREDO-123"), ("open_face", b"outro")]
    q.ack([items[0][0], 9999])  # id desconhecido: sem efeito
    assert [k for _, k, _ in q.peek(10)] == ["open_face"]
    assert len(q.peek(0)) == 0
