import pytest

from agents.presencas.queue import OutboxQueue, QueueKeyMismatchError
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


def test_peek_drops_undecryptable_rows(tmp_path):
    import sqlite3

    path, key = tmp_path / "q.db", Fernet.generate_key()
    q = OutboxQueue(path, key)
    q.put("a", b"bom1")
    q.close()
    db = sqlite3.connect(str(path))
    db.execute("INSERT INTO outbox (kind, payload) VALUES ('x', ?)", (b"lixo-adulterado",))
    db.commit()
    db.close()
    q = OutboxQueue(path, key)
    q.put("b", b"bom2")
    assert [(k, p) for _, k, p in q.peek(10)] == [("a", b"bom1"), ("b", b"bom2")]
    assert len(q.peek(10)) == 2  # linha corrompida já removida
    q.close()
    # chave errada: recusa sem tocar nas linhas
    with pytest.raises(QueueKeyMismatchError):
        OutboxQueue(path, Fernet.generate_key())
    q = OutboxQueue(path, key)
    assert [p for _, _, p in q.peek(10)] == [b"bom1", b"bom2"]
