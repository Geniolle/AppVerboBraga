"""Diz ao CI se um job tem de correr, pelos ficheiros que mudaram. Uso: python3 scripts/ci_scope.py test|browser

Na duvida corre: lista vazia, erro do git ou execucao que nao e de um pedido nem de um push.
"""
import os
import subprocess
import sys

APP = ("appgenesis-mobile/", ".github/workflows/app-mobile.yml")


def needs_run(job: str, files: list[str]) -> bool:
    def ignored(path: str) -> bool:
        if path.startswith(APP):
            return True
        if not path.endswith(".md"):
            return False
        # O job "test" le o AGENTS.md e docs/specs; o "browser" nao le documentacao.
        return job == "browser" or (path.startswith("docs/") and not path.startswith("docs/specs/"))

    return not files or not all(ignored(path) for path in files)


def changed_files() -> list[str]:
    if os.environ.get("GITHUB_EVENT_NAME") not in {"pull_request", "push"}:
        return []
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"], capture_output=True, text=True, check=False
    )
    return [path for path in result.stdout.split("\0") if path] if result.returncode == 0 else []


if __name__ == "__main__":
    files = changed_files()
    run = "true" if needs_run(sys.argv[1], files) else "false"
    print(f"{len(files)} ficheiros mudados; correr {sys.argv[1]}: {run}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"run={run}\n")
