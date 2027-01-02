// Ponto de venda da Livraria: contas, pesquisa e leitor, sem ecra. O dinheiro anda sempre em centimos inteiros.
(function (root) {
  "use strict";

  //###################################################################################
  // (1) DINHEIRO
  //###################################################################################

  const MAX_CENTS = 9999999;

  function centsText(cents) {
    const value = Math.abs(cents);
    return `${Math.floor(value / 100)},${String(value % 100).padStart(2, "0")}`;
  }

  function euros(cents) {
    const [whole, part] = centsText(cents).split(",");
    return `${cents < 0 ? "−" : ""}${whole.replace(/\B(?=(\d{3})+$)/g, " ")},${part} €`;
  }

  // "12", "12,5" e "12,50" valem; vazio vale zero.
  function parseCents(text) {
    const [whole, part = ""] = text.split(",");
    return Number(whole || 0) * 100 + Number(part.padEnd(2, "0"));
  }

  // O valor escrito depois de uma tecla. Uma tecla que nao cabe nao muda nada.
  function typeMoney(text, key) {
    if (key === "back") {
      return text.slice(0, -1);
    }
    if (key === ",") {
      return text.includes(",") ? text : `${text || "0"},`;
    }
    const next = text === "0" ? key : text + key;
    return /^\d{1,5}(,\d{0,2})?$/.test(next) && parseCents(next) <= MAX_CENTS ? next : text;
  }

  // Desconto de uma linha, com a percentagem em centesimos (10 % sao 1000). Meio centimo arredonda para cima, como em
  // discount_amount de sales.py: o servidor recusa a venda se as duas contas derem totais diferentes.
  function discountCents(price, quantity, percent) {
    return Math.floor((price * quantity * percent + 5000) / 10000);
  }

  // 1000 e "10 %", 1250 e "12,5 %".
  function percentText(percent) {
    return `${centsText(percent).replace(/,?0+$/, "")} %`;
  }

  //###################################################################################
  // (2) LIVROS
  //###################################################################################

  function fold(text) {
    return String(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  const byTitle = (a, b) => a.title.localeCompare(b.title, "pt");

  function searchBooks(books, query) {
    const words = fold(query).split(/\s+/).filter(Boolean);
    return books.filter((book) => {
      const text = fold([book.title, book.author, book.publisher, ...book.codes].join(" "));
      return words.every((word) => text.includes(word));
    }).sort(byTitle);
  }

  function browseBooks(books, filters) {
    return books
      .filter((book) => ["category", "author", "publisher"].every((key) => !filters[key] || book[key] === filters[key]))
      // Os esgotados ficam no fim.
      .sort((a, b) => (b.stock > 0) - (a.stock > 0) || b.sold - a.sold || byTitle(a, b));
  }

  // O ISBN antigo, de 10 algarismos, e o de 13 sao o mesmo livro. O catalogo guarda o de 13.
  function isbn13(code) {
    if (!/^\d{9}[\dX]$/.test(code)) {
      return code;
    }
    const base = `978${code.slice(0, 9)}`;
    const sum = [...base].reduce((total, digit, index) => total + Number(digit) * (index % 2 ? 3 : 1), 0);
    return base + ((10 - (sum % 10)) % 10);
  }

  function findByCode(books, typed) {
    const code = typed.trim().toUpperCase();
    const plain = code.replace(/[\s-]/g, "");
    return books.find((book) => book.codes.some((own) => [code, plain, isbn13(plain)].includes(own.toUpperCase())));
  }

  //###################################################################################
  // (3) LEITOR DE CODIGO DE BARRAS: ESCREVE DEPRESSA E ACABA COM ENTER
  //###################################################################################

  const SCAN_GAP_MS = 100;
  const SCAN_MIN_LENGTH = 6;

  // press(tecla, momento) devolve "start" na primeira tecla de uma sequencia, o codigo lido no Enter, ou "".
  function createScanner() {
    let buffer = "";
    let last = -Infinity;
    return {
      press(key, now) {
        const quick = now - last <= SCAN_GAP_MS;
        last = now;
        if (key === "Enter") {
          const code = quick && buffer.length >= SCAN_MIN_LENGTH ? buffer : "";
          buffer = "";
          return code;
        }
        if (key.length !== 1) {
          return "";
        }
        buffer = quick ? buffer + key : key;
        return buffer.length === 1 ? "start" : "";
      },
    };
  }

  const api = {
    browseBooks, centsText, createScanner, discountCents, euros, findByCode, fold, parseCents, percentText, searchBooks,
    typeMoney,
  };
  if (typeof module !== "undefined") {
    module.exports = api;
  } else {
    root.BookstorePosRulesV1 = api;
  }
})(typeof window === "undefined" ? globalThis : window);
