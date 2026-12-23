"""O observador das Sessoes le a pagina uma vez por lote, nao por no acrescentado.

Por no, uma lista com centenas de registos bloqueava o browser (o tempo crescia com o quadrado das linhas).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "static" / "js" / "modules" / "sidebar_sections_layout_v1.js"
START = "// APPGENESIS_SESSOES_SEM_PISCAR_V26_START"
END = "// APPGENESIS_SESSOES_SEM_PISCAR_V26_END"

HARNESS = """
let leituras = 0, callback = null;
const eventos = {};
const classes = {};
global.window = { location: { href: "https://exemplo.test/users/new" }, setTimeout() {}, addEventListener() {}, history: {} };
global.Element = class {};
global.document = {
  readyState: "loading",
  documentElement: { classList: { toggle(nome, valor) { classes[nome] = valor; } } },
  querySelectorAll(seletor) { if (seletor.includes("[role='tab']")) leituras += 1; return []; },
  addEventListener(nome, fn) { (eventos[nome] = eventos[nome] || []).push(fn); },
};
global.MutationObserver = class { constructor(fn) { callback = fn; } observe() {} };
const no = (titulo) => ({
  nodeType: 1, id: "", attrs: {}, estilo: {},
  classList: { contains: () => false },
  matches: () => Boolean(titulo),
  querySelectorAll: (s) => (titulo && s.includes("h1") ? [{ textContent: titulo }] : []),
  getAttribute(n) { return this.attrs[n] ?? null; },
  setAttribute(n, v) { this.attrs[n] = v; },
  removeAttribute(n) { delete this.attrs[n]; },
  style: { setProperty() {}, removeProperty() {} },
});
__BLOCO__
(eventos.DOMContentLoaded || []).forEach((fn) => fn());
leituras = 0;
const card = no("Sess\\u00f5es ativas"), outro = no("Escala de trabalho");
const linhas = Array.from({ length: 1000 }, () => no(""));
callback([...linhas, card, outro].map((n) => ({ addedNodes: [n] })));
const lote = leituras;
callback([{ addedNodes: [] }, { addedNodes: [{ nodeType: 3 }] }]);
console.log(JSON.stringify({ lote, semNos: leituras - lote, card: card.attrs, outro: outro.attrs,
  naoSessoes: classes["appgenesis-subprocesso-nao-sessoes-v26"] }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node indisponivel")
def test_observador_le_a_aba_ativa_uma_vez_por_lote() -> None:
    source = SOURCE.read_text(encoding="utf-8-sig")
    assert START in source and END in source
    block = source.split(START, 1)[1].split(END, 1)[0]
    run = subprocess.run(
        ["node", "-"], input=HARNESS.replace("__BLOCO__", block), capture_output=True, text=True,
        encoding="utf-8", timeout=30, check=False,
    )
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout)
    assert result["lote"] == 1
    assert result["semNos"] == 0
    # O cartao das Sessoes continua escondido fora das Sessoes; os outros cartoes nao mudam.
    assert result["card"] == {"data-appgenesis-sessoes-card-v26": "1", "hidden": "hidden"}
    assert result["outro"] == {}
    assert result["naoSessoes"] is True
