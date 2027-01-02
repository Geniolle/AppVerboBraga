"""As contas, a pesquisa e o leitor do ponto de venda, corridos em Node. docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

RULES = Path(__file__).resolve().parents[1] / "static/js/modules/bookstore/pos_rules_v1.js"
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

const book = (number, title, author, sold, codes) => ({ number, title, author, publisher: "", category: "", sold, codes });
const books = [
  book(1, "Oração Eficaz", "Autor Um", 0, ["9788573438208"]), book(2, "Zelo", "Autor Dois", 9, []),
  book(3, "Alegria", "Autor Um", 0, ["ART-55"]),
];
const numbers = (list) => list.map((row) => row.number);
assert.deepEqual(numbers(r.searchBooks(books, "oracao UM")), [1]);
assert.deepEqual(numbers(r.searchBooks(books, "autor um")), [3, 1]);
assert.deepEqual(numbers(r.browseBooks(books, {})), [2, 3, 1]);
assert.deepEqual(numbers(r.browseBooks(books, { author: "Autor Um" })), [3, 1]);
// Os esgotados ficam no fim, mesmo os mais vendidos.
assert.deepEqual(numbers(r.browseBooks(books.map((row) => ({ ...row, stock: row.number === 2 ? 0 : 1 })), {})), [3, 1, 2]);
for (const code of ["9788573438208", "978-85-7343-820-8", "8573438207"]) {
  assert.equal(r.findByCode(books, code).number, 1, code);
}
assert.equal(r.findByCode(books, "art-55").number, 3);
assert.equal(r.findByCode(books, "978857343820"), undefined);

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
