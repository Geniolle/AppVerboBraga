from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_umami_so_em_loopback_e_segredos_vem_do_env():
    compose = (RAIZ / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert '"127.0.0.1:3001:3000"' in compose
    assert "${UMAMI_APP_SECRET:?" in compose
    assert "${UMAMI_DB_PASSWORD:?" in compose
    assert "umami_db_prod:/var/lib/postgresql/data" in compose
    assert "umami_db_prod:\n" in compose
