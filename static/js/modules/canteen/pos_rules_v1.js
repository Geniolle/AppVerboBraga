// Ponto de venda da Cantina: contas, pesquisa e leitor, sem ecra. O dinheiro anda sempre em centimos inteiros.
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
  // (2) ARTIGOS
  //###################################################################################

  function fold(text) {
    return String(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  const byTitle = (a, b) => a.title.localeCompare(b.title, "pt");

  function searchProducts(products, query) {
    const words = fold(query).split(/\s+/).filter(Boolean);
    return products.filter((product) => {
      const text = fold([product.title, product.brand, product.size, product.category, ...product.codes].join(" "));
      return words.every((word) => text.includes(word));
    }).sort(byTitle);
  }

  function browseProducts(products, filters) {
    return products
      .filter((product) => ["category", "brand"].every((key) => !filters[key] || product[key] === filters[key]))
      .sort((a, b) => b.sold - a.sold || byTitle(a, b));
  }

  function findByCode(products, typed) {
    const code = typed.trim().toUpperCase();
    const plain = code.replace(/[\s-]/g, "");
    return products.find((product) => product.codes.some((own) => [code, plain].includes(own.toUpperCase())));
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
    browseProducts, centsText, createScanner, discountCents, euros, findByCode, fold, parseCents, percentText, searchProducts,
    typeMoney,
  };
  if (typeof module !== "undefined") {
    module.exports = api;
  } else {
    root.CanteenPosRulesV1 = api;
  }
})(typeof window === "undefined" ? globalThis : window);
