"""Lista de processo: a célula de data mostra o dia da semana (qua, dom...), para o líder ver o culto."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_data_da_lista_leva_o_dia_da_semana():
    source = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    weekdays = re.search(r"const DYNAMIC_PROCESS_WEEKDAYS_PT_V1 = .*?;\n", source).group(0)
    fmt = re.search(r"function formatIsoDatePtV1\(.*?\n}\n", source, re.S).group(0)
    weekday_fn = re.search(r"function formatIsoDateWithWeekdayPtV1\(.*?\n}\n", source, re.S).group(0)
    script = weekdays + fmt + weekday_fn + """
console.log(JSON.stringify({
  quarta: formatIsoDateWithWeekdayPtV1("2027-02-17"),
  domingo: formatIsoDateWithWeekdayPtV1("2027-02-21"),
  vazio: formatIsoDateWithWeekdayPtV1(""),
  texto: formatIsoDateWithWeekdayPtV1("sem data"),
}));
"""
    result = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True)
    out = json.loads(result.stdout)
    assert out["quarta"] == "17/02/2027 · qua"
    assert out["domingo"] == "21/02/2027 · dom"
    assert out["vazio"] == "" and out["texto"] == "sem data"
