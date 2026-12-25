"""Abrir um registo pelo endereço vale uma vez: Guardar não o volta a abrir."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "static/js/new_user/04_dynamic_process_lists.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")
def test_open_record_sai_do_endereco_depois_de_lido():
    function = re.search(r"function takeOpenRecordParamV1.*?\n}", SOURCE.read_text(encoding="utf-8"), re.S).group(0)
    script = """
const window = { location: { href: "http://x/users/new?menu=a&open_record=abc#card" }, history: { state: null,
  replaceState(_s, _t, url) { window.location.href = "http://x" + url; } } };
%s
console.log([takeOpenRecordParamV1(), takeOpenRecordParamV1(), window.location.href].join("|"));
""" % function
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "abc||http://x/users/new?menu=a#card"


@pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")
@pytest.mark.parametrize("row, shown", [(0, 5), (4, 5), (5, 10), (12, 15), (21, 22), (99, 5)])
def test_a_lista_mostra_a_linha_do_registo_aberto(row, shown):
    shell = SOURCE.parents[1] / "modules/process_shell_runtime_v1.js"
    function = re.search(r"    function revealRow.*?\n    }", shell.read_text(encoding="utf-8"), re.S).group(0)
    script = """
let visibleCount = 5; const pageSize = 5, destroyed = false, filteredRows = [...Array(22).keys()], render = () => {};
%s
revealRow(%d);
console.log(visibleCount);
""" % (function, row)
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == str(shown)
    assert "revealTableRow(rowEl)" in SOURCE.read_text(encoding="utf-8")
