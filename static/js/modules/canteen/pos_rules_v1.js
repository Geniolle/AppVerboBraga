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
      const text = fold([product.title, product.brand, product.size, product.category, product.group, product.pack ? "combo" : "", ...product.codes].join(" "));
      return words.every((word) => text.includes(word));
    }).sort(byTitle);
  }

  // Nos filtros, no lugar de uma categoria: uma categoria mostra so artigos e este valor so os combos.
  const COMBOS = "*combos";

  function browseProducts(products, filters) {
    return products
      .filter((product) => !filters.category || Boolean(product.pack) === (filters.category === COMBOS))
      .filter((product) => ["category", "brand"].every((key) => !filters[key] || filters[key] === COMBOS || product[key] === filters[key]))
      .sort((a, b) => b.sold - a.sold || byTitle(a, b));
  }

  // Os artigos do mesmo grupo ficam num so lugar, { group, products }. Um grupo com um so artigo a vista nao se junta.
  function groupProducts(products) {
    const groups = new Map();
    products.forEach((product) => {
      if (product.group) {
        groups.set(product.group, [...(groups.get(product.group) || []), product]);
      }
    });
    const sold = (own) => own.reduce((sum, product) => sum + product.sold, 0);
    const entries = products.filter((product) => !product.group || groups.get(product.group).length < 2)
      .map((product) => ({ title: product.title, sold: product.sold, product }));
    groups.forEach((own, group) => {
      if (own.length > 1) {
        entries.push({ title: group, sold: sold(own), group, products: own });
      }
    });
    return entries.sort((a, b) => b.sold - a.sold || byTitle(a, b));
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
    COMBOS, browseProducts, centsText, createScanner, discountCents, euros, findByCode, fold, groupProducts, parseCents, percentText, searchProducts,
    typeMoney,
  };
  if (typeof module !== "undefined") {
    module.exports = api;
  } else {
    root.CanteenPosRulesV1 = api;
  }
})(typeof window === "undefined" ? globalThis : window);
