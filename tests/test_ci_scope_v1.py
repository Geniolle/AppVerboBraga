"""O CI so salta testes quando o pedido nao toca no site."""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("ci_scope", Path(__file__).resolve().parents[1] / "scripts/ci_scope.py")
ci_scope = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_scope)


@pytest.mark.parametrize(
    ("files", "test", "browser"),
    [
        ([], True, True),
        (["appgenesis/app.py"], True, True),
        (["docs/refactor-roadmap.md"], False, False),
        (["docs/refactor-roadmap.md", "static/css/a.css"], True, True),
        (["appgenesis-mobile/src/api.ts", ".github/workflows/app-mobile.yml"], False, False),
        (["AGENTS.md"], True, False),
        (["docs/specs/ocupacao-da-linha-v1.md"], True, False),
        (["docs/operations/migrations/x.sql"], True, True),
        ([".github/workflows/ci.yml"], True, True),
        (["appgenesis/notas.md"], True, False),
    ],
)
def test_needs_run(files, test, browser):
    assert ci_scope.needs_run("test", files) is test
    assert ci_scope.needs_run("browser", files) is browser


def test_na_duvida_corre(monkeypatch):
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    assert ci_scope.changed_files() == []
