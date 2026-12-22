"""Mede as sugestões da IA de semelhança com frases que não estão nos exemplos.

Uso: ADAM_SIMILARITY_MODEL_DIR=/opt/adam-model python scripts/adam/avaliar_sugestoes.py
Não usa base de dados nem internet: os nomes são fictícios.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from appgenesis.domains.adam import names, similarity  # noqa: E402
from appgenesis.domains.adam.catalog import CAPABILITIES, REGISTRY  # noqa: E402

LEADER = {"knowledge.explain", "department.memberships", "department.leader", "team.list", "collaborator.count",
          "authorization.diagnose", "menu.list", "session.list", "menu.check_visibility", "field.diagnose_record",
          "transport.list", "process.guide"}
NAMES = {
    "user": ["Pedro Santos", "Rui Costa", "Marta Dias", "Joana Reis", "Tiago Lima"],
    "department": ["Louvor", "Receção", "Jovens", "Crianças", "Teatro"],
    "menu": ["Agenda", "Reporte Infantil", "Administrativo", "Ausências"],
    "function": ["Porteiro"], "profile": ["Consulta"],
}


def main():
    start = time.perf_counter()
    similarity.load()
    if not similarity.ready():
        sys.exit("Modelo indisponível.")
    print(f"preparar: {time.perf_counter() - start:.1f} s")
    names._options = lambda session, ctx, field, writes: [(name, name, name) for name in NAMES.get(field, [])]
    cases = json.loads((ROOT / "tests/adam/data/frases_a2.json").read_text(encoding="utf-8"))
    for role, allowed in (("administrador", {item.key for item in CAPABILITIES}), ("lider", LEADER)):
        fields = {field for key in allowed for field in (*REGISTRY[key].inputs, *REGISTRY[key].optional)}
        first = three = total = 0
        times = []
        for case in cases:
            if case["capacidade"] not in allowed:
                continue
            began = time.perf_counter()
            found = similarity.suggest(names.mask(None, None, case["frase"], fields), allowed)
            times.append((time.perf_counter() - began) * 1000)
            total += 1
            first += found[:1] == [case["capacidade"]]
            three += case["capacidade"] in found
        times.sort()
        print(f"{role}: primeira {first}/{total}, entre três {three}/{total}, "
              f"mediana {times[len(times) // 2]:.0f} ms, máximo {times[-1]:.0f} ms")
    status = Path("/proc/self/status")
    if status.exists():
        print(next(line for line in status.read_text().splitlines() if line.startswith("VmHWM")))


if __name__ == "__main__":
    main()
