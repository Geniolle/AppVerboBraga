"""As contas, a pesquisa e o leitor do ponto de venda, corridos em Node. docs/specs/cantina-pos-v1.md"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

RULES = Path(__file__).resolve().parents[1] / "static/js/modules/canteen/pos_rules_v1.js"
SCRIPT = """
const assert = require("assert");
const r = require(process.argv[1]);

assert.equal(r.euros(123456), "1 234,56 €");
assert.equal(r.euros(-5), "−0,05 €");
assert.deepEqual(["", "12", "12,", "12,5", "12,50", "0,07"].map(r.parseCents), [0, 1200, 1200, 1250, 1250, 7]);
const type = (keys) => [...keys].reduce((text, key) => r.typeMoney(text, key === "<" ? "back" : key), "");
assert.deepEqual(["7,89", ",5", "05", "7,899", "1,,2", "123456", "12<", "<"].map(type),
  ["7,89", "0,5", "5", "7,89", "1,2", "12345", "1", ""]);

// Os mesmos casos correm no servidor, em tests/test_livraria_pos_v1.py.
for (const [price, quantity, percent, expected] of [
  [789, 1, 1000, 79], [789, 3, 1000, 237], [5, 1, 1000, 1], [4, 1, 1000, 0], [1250, 1, 500, 63], [999, 1, 3333, 333],
  [492, 2, 1250, 123], [2000, 1, 0, 0],
]) {
  assert.equal(r.discountCents(price, quantity, percent), expected, `${price} x ${quantity} a ${percent}`);
}
assert.deepEqual([0, 500, 1000, 1250, 1205, 10000].map(r.percentText), ["0 %", "5 %", "10 %", "12,5 %", "12,05 %", "100 %"]);

const item = (number, title, brand, sold, codes) => ({ number, title, brand, size: "1 l", category: "Bebidas", sold, codes });
const items = [
  item(1, "Café", "Marca Um", 0, ["2990000000017"]), item(2, "Chá", "Marca Dois", 9, []),
  item(3, "Água", "Marca Um", 0, ["ART-55"]),
];
const numbers = (list) => list.map((row) => row.number);
assert.deepEqual(numbers(r.searchProducts(items, "cafe UM")), [1]);
assert.deepEqual(numbers(r.searchProducts(items, "marca um")), [3, 1]);
assert.deepEqual(numbers(r.browseProducts(items, {})), [2, 3, 1]);
assert.deepEqual(numbers(r.browseProducts(items, { brand: "Marca Um" })), [3, 1]);
// Os combos tem o seu botao: nas categorias so ha artigos, e sem filtro ve-se tudo.
const shelf = [...items, { ...item(4, "Chá e café", "", 5, []), pack: true }];
assert.deepEqual(numbers(r.browseProducts(shelf, {})), [2, 4, 3, 1]);
assert.deepEqual(numbers(r.browseProducts(shelf, { category: r.COMBOS })), [4]);
assert.deepEqual(numbers(r.browseProducts(shelf, { category: "Bebidas" })), [2, 3, 1]);
assert.deepEqual(numbers(r.searchProducts(shelf, "combo")), [4]);

// Um grupo junta os seus artigos num lugar, pela soma do que vendeu. Com um so artigo, fica solto.
const grouped = [
  { ...item(1, "Bolo simples", "", 4, []), group: "Bolo" }, { ...item(2, "Bolo tapioca", "", 3, []), group: "Bolo" },
  { ...item(3, "Torta", "", 1, []), group: "Torta" }, { ...item(4, "Café", "", 5, []), group: "" },
];
const entries = r.groupProducts(grouped);
assert.deepEqual(entries.map((row) => row.title), ["Bolo", "Café", "Torta"]);
assert.deepEqual(numbers(entries[0].products), [1, 2]);
assert.equal(entries[2].product.number, 3);
assert.deepEqual(numbers(r.searchProducts(grouped, "bolo")), [1, 2]);
assert.equal(r.findByCode(items, "2990000000017").number, 1);
assert.equal(r.findByCode(items, "art-55").number, 3);
assert.equal(r.findByCode(items, "299000000001"), undefined);

const read = (text, gap) => {
  const scanner = r.createScanner();
  let now = 1000;
  return [...text, "Enter"].map((key) => scanner.press(key, now += gap)).at(-1);
};
assert.equal(read("9788573438208", 10), "9788573438208");
assert.equal(read("9788573438208", 300), "");
assert.equal(read("50", 10), "");
const scanner = r.createScanner();
assert.deepEqual([scanner.press("5", 0), scanner.press("9", 900), scanner.press("7", 910)], ["start", "start", ""]);
"""


def test_regras_do_ponto_de_venda():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node não está instalado.")
    result = subprocess.run([node, "-e", SCRIPT, str(RULES)], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
