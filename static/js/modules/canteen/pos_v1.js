// Ponto de venda da Cantina: desenha o ecra e fala com o servidor. As contas estao em pos_rules_v1.js.
(function (window, document) {
  "use strict";

  const rules = window.CanteenPosRulesV1;
  const { euros } = rules;
  const data = JSON.parse(document.getElementById("pos-data").textContent);
  const $ = (selector) => document.querySelector(selector);
  const screenBox = $("#pos-screen");
  const layerBox = $("#pos-layer");
  const noticeBox = $("#pos-notice");
  const header = $(".pos-top");
  const cashPill = $("[data-pos-cash]");
  const checkinPill = $("[data-pos-checkin]");
  const searchBox = $("[data-pos-search-box]");
  const STORAGE_KEY = `appgenesis:cantina-pos-v1:${data.storage_key}`;
  const HELD_KEY = `appgenesis:cantina-pos-v1:espera:${data.held_key}`;
  const REQUEST_TIMEOUT_MS = 20000;
  const NOTES = [5, 10, 20, 50];
  // Centesimos de percentagem.
  const DISCOUNTS = [500, 1000];

  let state = data.state;
  // cart: [{product, quantity, percent}]. Um artigo sem percent usa o desconto da venda, percent: nunca se somam.
  // pending: a venda enviada de que ainda nao se sabe o resultado.
  let cart = [];
  let percent = 0;
  let pending = null;
  // guest: quem fez check-in para esta venda. Anda sempre com os artigos: em espera, ao limpar e no fim, para nunca
  // passar para a pessoa seguinte.
  let guest = null;
  let busy = false;
  let turn = 0;
  const ui = {
    screen: "venda", layer: "", query: "", filters: {}, product: null, quantity: 1, typed: "", fresh: false,
    method: null, kind: "handover", notes: "", mustCheck: false, counts: {}, countedCash: 0, seenExpected: 0, sale: null, closed: null,
    problem: "",
    // target: o artigo que recebe o desconto, ou 0 para toda a venda. first: o primeiro de dois pagamentos.
    target: 0, split: false, first: null, sales: [], chosen: 0, saleNumber: "", voiding: false, returned: false,
    // customer: quem fica a dever nesta venda. debt: a venda de que se recebe a divida. thenCredit: o resto fica a dever.
    customer: null, clients: [], clientText: "", newName: "", newPhone: "", debt: null, received: false, thenCredit: false,
    // checkin: o QR que esta no ecra. checkinEnd: porque ja nao serve.
    checkin: null, checkinEnd: "",
    // mail: o envio do comprovativo de uma venda, { number, stage: "sending" | "sent" | "failed", text }.
    mail: null, email: "",
  };

  //###################################################################################
  // (1) PECAS
  //###################################################################################

  const ICONS = {
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    keyboard: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>', minus: '<path d="M5 12h14"/>', plus: '<path d="M12 5v14M5 12h14"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 4-7 8-7s7 2 8 7"/>',
    check: '<path d="m5 13 5 5L20 7"/>', back: '<path d="m15 5-7 7 7 7"/>',
    card: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 10h18M7 15h4"/>',
    cash: '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M6 12h.01M18 12h.01"/>',
    cup: '<path d="M4 9h13v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM17 10h2a2.5 2.5 0 0 1 0 5h-2M8 3v3M12 3v3"/>',
    gift: '<path d="M4 11h16v10H4zM3 7h18v4H3zM12 7v14M12 7C8 7 7 3 9.5 3S12 7 12 7zM12 7c4 0 5-4 2.5-4S12 7 12 7z"/>',
    mail: '<path d="M3 5h18v14H3zM3 6l9 7 9-7"/>',
    pause: '<path d="M9 5v14M15 5v14"/>', percent: '<path d="M19 5 5 19"/><circle cx="7.5" cy="7.5" r="2.5"/><circle cx="16.5" cy="16.5" r="2.5"/>',
    print: '<path d="M7 9V3h10v6M7 17H4v-8h16v8h-3M7 14h10v7H7z"/>',
    erase: '<path d="M20 5H9l-6 7 6 7h11zM12 9l5 6M17 9l-5 6"/>', alert: '<path d="M12 4 2 20h20zM12 10v4M12 17h.01"/>',
  };
  const icon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;
  const h = (text) => String(text).replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
  const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;

  function button(action, value, label, options = {}) {
    const { css = "", name = "", off = false, on = null } = options;
    return `<button type="button" class="${css}" data-action="${action}" data-value="${h(value)}"` +
      `${name ? ` aria-label="${h(name)}"` : ""}${on === null ? "" : ` aria-pressed="${on}"`}${off ? " disabled" : ""}>${label}</button>`;
  }

  const about = (product) => (product.pack ? contents(product) : [product.brand, product.size].filter(Boolean).join(" "));
  const contents = (product) => product.parts.map((part) => `${part.quantity > 1 ? `${part.quantity} × ` : ""}${part.title}`).join(" + ");

  function cover(product) {
    return product.cover
      ? `<img src="${h(product.cover)}" alt="" loading="lazy" draggable="false">`
      : `<span class="pos-cover pos-cover-${product.number % 6}" aria-hidden="true"><b>${h(product.title)}</b><small>${h(about(product))}</small></span>`;
  }

  let noticeTimer = 0;
  function notice(text) {
    noticeBox.textContent = text;
    noticeBox.hidden = !text;
    window.clearTimeout(noticeTimer);
    noticeTimer = window.setTimeout(() => { noticeBox.hidden = true; }, 6000);
  }

  //###################################################################################
  // (2) VENDA GUARDADA NO EQUIPAMENTO E VENDAS EM ESPERA
  //###################################################################################

  function save() {
    try {
      if (cart.length || pending || guest) {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ cart, percent, pending, guest }));
      } else {
        window.localStorage.removeItem(STORAGE_KEY);
      }
    } catch (error) {
      // Sem armazenamento no browser, a venda so se perde se a pagina recarregar.
    }
  }

  function restore() {
    try {
      const saved = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || "{}");
      cart = Array.isArray(saved.cart) ? saved.cart : [];
      percent = saved.percent || 0;
      pending = saved.pending || null;
      guest = saved.guest || null;
    } catch (error) {
      cart = [];
      pending = null;
    }
  }

  const productOf = (number) => state.products.find((product) => product.number === number);
  const inCart = (number) => (cart.find((line) => line.product === number) || { quantity: 0 }).quantity;
  const percentOf = (line) => (line.percent === undefined ? percent : line.percent);
  const lineFull = (line) => productOf(line.product).price * line.quantity;
  const lineDiscount = (line) => rules.discountCents(productOf(line.product).price, line.quantity, percentOf(line));
  const cartDiscount = () => cart.reduce((sum, line) => sum + lineDiscount(line), 0);
  const cartFull = () => cart.reduce((sum, line) => sum + lineFull(line), 0);
  const cartTotal = () => cartFull() - cartDiscount();
  const cartItems = (lines) => lines.reduce((sum, line) => sum + line.quantity, 0);
  // Quantos se fazem com o stock que ha. Um menu vale o que derem os artigos que leva.
  const stockOf = (product) => Math.min(...product.parts.map((part) => Math.floor(state.stock[part.number] / part.quantity)));
  // O que as outras linhas da venda ja tiram de um artigo: o mesmo cafe pode sair avulso e em dois menus.
  const takenByOthers = (product, number) => cart.reduce((sum, line) => (line.product === product.number || !productOf(line.product) ? sum
    : sum + productOf(line.product).parts.reduce((total, part) => total + (part.number === number ? part.quantity * line.quantity : 0), 0)), 0);
  const limitOf = (product) => (state.sell_without_stock ? 9999 : Math.max(0, Math.min(...product.parts.map((part) =>
    Math.floor((state.stock[part.number] - takenByOthers(product, part.number)) / part.quantity)))));

  function setQuantity(number, quantity) {
    const product = productOf(number);
    const allowed = Math.max(0, Math.min(quantity, limitOf(product)));
    if (allowed < quantity) {
      notice(`${product.title}: o stock só dá para ${limitOf(product)} nesta venda.`);
    }
    const line = cart.find((row) => row.product === number);
    if (!allowed) {
      cart = cart.filter((row) => row.product !== number);
    } else if (line) {
      line.quantity = allowed;
    } else {
      cart.push({ product: number, quantity: allowed });
    }
    if (!cart.length) {
      percent = 0;
    }
    save();
  }

  function emptyCart() {
    cart = [];
    guest = null;
    percent = 0;
    save();
  }

  // Um artigo inativado ou vendido noutro equipamento sai da venda, e um desconto acima do limite desce. Devolve o aviso.
  function reconcile() {
    const limit = state.discount_limit;
    // Linha a linha, para o stock que chega ficar nas primeiras.
    const before = cart;
    cart = [];
    let removed = false;
    before.forEach((line) => {
      const quantity = productOf(line.product) ? Math.min(line.quantity, limitOf(productOf(line.product))) : 0;
      removed = removed || quantity < line.quantity;
      if (quantity > 0) {
        cart.push({ ...line, quantity });
      }
    });
    const lowered = cart.some((line) => percentOf(line) > limit);
    percent = cart.length ? Math.min(percent, limit) : 0;
    cart.forEach((line) => {
      if (line.percent > limit) {
        line.percent = limit;
      }
    });
    save();
    return removed ? "O stock mudou. Confirme os artigos da venda."
      : lowered ? `O desconto vai até ${rules.percentText(limit)}. Confirme o total.` : "";
  }

  // As vendas em espera leem-se sempre do equipamento: outro separador do browser pode te-las mudado.
  function heldSales() {
    try {
      const saved = JSON.parse(window.localStorage.getItem(HELD_KEY) || "[]");
      return Array.isArray(saved) ? saved : [];
    } catch (error) {
      return [];
    }
  }

  // false: nao ficou guardado, e a venda tem de continuar no ecra.
  function keepHeld(rows) {
    try {
      window.localStorage.setItem(HELD_KEY, JSON.stringify(rows));
      return true;
    } catch (error) {
      notice("Este equipamento não consegue guardar vendas em espera.");
      return false;
    }
  }

  const currentAsHeld = (name) => ({ id: window.crypto.randomUUID(), name, at: Date.now(), cart, percent, guest });

  //###################################################################################
  // (3) SERVIDOR
  //###################################################################################

  // null: nao se sabe se o servidor gravou. quiet: um pedido que nao traz o estado nem atrasa os outros.
  async function call(path, body, quiet) {
    const control = new AbortController();
    const timer = window.setTimeout(() => control.abort(), REQUEST_TIMEOUT_MS);
    turn += quiet ? 0 : 1;
    try {
      const response = await window.fetch(`${data.route}/${path}`, {
        method: body ? "POST" : "GET", credentials: "same-origin", cache: "no-store", signal: control.signal,
        headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined,
      });
      if (response.status === 422) {
        return { ok: false, status: 422, error: "O pedido não foi aceite. Confirme os valores." };
      }
      const answer = await response.json();
      return typeof answer.ok === "boolean" ? { ...answer, status: response.status } : null;
    } catch (error) {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  }

  // O ecra que o estado da caixa permite.
  function settle() {
    if (pending) {
      ui.screen = "pendente";
    } else if (["fim", "fechado"].includes(ui.screen) || !state.can_sell) {
      return;
    } else if (!state.cash) {
      if (ui.screen !== "abrir") {
        open("abrir");
      }
    } else if (ui.screen === "entregar") {
      if (ui.countedCash !== state.cash.number) {
        ui.screen = "venda";
      } else if (ui.seenExpected !== state.cash.expected) {
        ui.screen = "fechar";
        notice("Houve vendas ou movimentos enquanto contava. Confirme a gaveta outra vez.");
      }
    } else if (state.cash.stale) {
      open("fechar");
    } else if (ui.screen === "pagar" && ui.first && (ui.first.amount >= cartTotal() || !methodOf(ui.first.method))) {
      startPayment();
      notice("O total mudou. Divida o pagamento outra vez.");
    } else if (ui.screen === "abrir" || (ui.screen === "pagar" && !cart.length && !ui.debt) || (ui.screen === "oferta" && !cart.length)
      || (ui.screen === "fechar" && ui.countedCash !== state.cash.number)) {
      ui.screen = "venda";
    }
  }

  function take(answer) {
    if (answer && answer.state) {
      state = answer.state;
      const warning = reconcile();
      if (warning && !pending) {
        notice(warning);
      }
    }
  }

  async function refresh() {
    const own = turn + 1;
    const answer = await call("estado");
    if (own === turn && !busy && answer && answer.ok) {
      take(answer);
      settle();
      render();
    }
  }

  async function work(task) {
    if (busy) {
      return;
    }
    busy = true;
    document.body.classList.add("pos-busy");
    render();
    try {
      await task();
    } finally {
      busy = false;
      document.body.classList.remove("pos-busy");
      settle();
      render();
    }
  }

  const sendSale = () => work(async () => {
    const answer = await call("venda", pending.body);
    if (!answer || answer.status === 401 || answer.status === 403) {
      // A venda pode ter ficado gravada: so se repete o mesmo pedido, nunca outro.
      ui.problem = answer ? answer.error : "O servidor não respondeu.";
      return;
    }
    pending = null;
    if (answer.ok) {
      emptyCart();
      ui.sale = answer.sale;
      ui.received = false;
      ui.screen = "fim";
      // A venda seguinte comeca com a lista inteira.
      setQuery("");
      autoReceipt(ui.sale);
    } else {
      ui.screen = "venda";
    }
    save();
    take(answer);
    if (!answer.ok) {
      notice(answer.error);
    }
  });

  // O comprovativo vai por email, sem prender o ecra: a venda ja esta gravada.
  async function sendReceipt(sale, email) {
    const mail = { number: sale.number, stage: "sending", text: "" };
    ui.mail = mail;
    notice("");
    render();
    const answer = await call("comprovativo", { number: sale.number, email }, true);
    mail.stage = answer && answer.ok ? "sent" : "failed";
    mail.text = answer ? answer.sent_to || answer.error : "O servidor não respondeu a tempo. O email pode ter seguido.";
    const visible = ui.mail === mail && (ui.screen === "fim" ? ui.sale.number === sale.number
      : ["vendas", "dividas"].includes(ui.screen) && ui.chosen === sale.number);
    if (visible) {
      if (mail.stage === "sent") {
        ui.email = "";
      }
      render();
    } else if (mail.stage === "failed") {
      notice(`Comprovativo ${sale.document}: ${mail.text}`);
    }
  }

  // Com uma pessoa na venda, segue sozinho para o email dela.
  function autoReceipt(sale) {
    ui.mail = null;
    ui.email = "";
    if (sale.person) {
      sendReceipt(sale, "");
    }
  }

  // Com o credito no fim, para nunca ser a forma de pagamento sugerida.
  const allMethods = () => [...state.methods, ...(state.credit ? [{ ...state.credit, cash: false, credit: true }] : [])];
  const methodOf = (id) => allMethods().find((row) => row.id === id);
  // O que falta pagar depois do primeiro de dois pagamentos.
  const due = () => (ui.debt ? ui.debt.due : cartTotal() - (ui.first ? ui.first.amount : 0));
  const payment = (id, amount, tendered) => ({ method: id, amount, tendered: methodOf(id).cash ? tendered : null });

  // Cada venda comeca na primeira forma de pagamento: a da venda anterior fazia confirmar a errada.
  function startPayment() {
    ui.first = null;
    ui.split = false;
    ui.thenCredit = false;
    ui.typed = "";
    ui.method = state.methods.length ? state.methods[0].id : null;
  }

  // Quem fica a dever: com check-in e sempre essa pessoa.
  const debtor = () => guest || ui.customer;

  function pay() {
    const method = methodOf(ui.method);
    const tendered = rules.parseCents(ui.typed);
    if (busy || pending || ui.split || !method || !cart.length || due() <= 0 || (method.cash && tendered < due())
      || (method.credit && !debtor())) {
      return;
    }
    const { entity, member, name, phone } = ui.customer || {};
    pending = {
      total: cartTotal(),
      body: {
        request_id: window.crypto.randomUUID(),
        // So o ultimo pagamento da troco: o primeiro e o valor certo.
        payments: [
          ...(ui.first ? [payment(ui.first.method, ui.first.amount, ui.first.amount)] : []),
          payment(method.id, due(), tendered),
        ],
        lines: cart.map((line) => ({
          product: line.product, quantity: line.quantity, price: productOf(line.product).price, percent: percentOf(line),
        })),
        ...(guest ? { checkin: guest.id } : {}),
        ...(method.credit && !guest ? { customer: member ? { entity, member } : { name, phone } } : {}),
      },
    };
    save();
    sendSale();
  }

  // Uma oferta e uma venda sem pagamento, com o motivo.
  function giveAway() {
    if (busy || pending || !cart.length) {
      return;
    }
    if (!ui.notes.trim()) {
      notice("Escreva para quem é e porquê.");
      $("#pos-notes").focus();
      return;
    }
    pending = {
      total: 0,
      body: {
        request_id: window.crypto.randomUUID(), payments: [], gift: ui.notes,
        lines: cart.map((line) => ({ product: line.product, quantity: line.quantity, price: productOf(line.product).price })),
      },
    };
    save();
    sendSale();
  }

  // Um so valor: o que passa da divida e troco. Repetir nunca recebe duas vezes, porque o servidor confirma a divida que se via.
  function payDebt() {
    const method = methodOf(ui.method);
    const typed = rules.parseCents(ui.typed);
    if (!method || !typed || (!method.cash && typed > due())) {
      return;
    }
    const paid = { method: method.id, amount: Math.min(typed, due()), tendered: method.cash ? typed : null };
    work(async () => {
      const { number, due: seen } = ui.debt;
      const answer = await call("receber", { number, due: seen, payment: paid });
      const current = answer && answer.ok ? { ...answer, sales: [answer.sale] } : await call(`vendas?numero=${number}`);
      take(current);
      const sale = current && current.ok ? current.sales[0] : null;
      const last = sale ? sale.payments[sale.payments.length - 1] : null;
      // Sem resposta, a venda diz se ficou registado.
      if (sale && ((answer && answer.ok) || (!answer && sale.due === seen - paid.amount && last.at && last.amount === paid.amount))) {
        ui.debt = null;
        ui.sale = sale;
        ui.received = true;
        ui.screen = "fim";
        autoReceipt(sale);
        return;
      }
      if (sale && sale.due) {
        ui.debt = sale;
      } else if (sale) {
        ui.debt = null;
        ui.sales = [sale];
        chooseSale(number);
        ui.screen = "vendas";
      }
      notice(answer ? answer.error : sale ? "O servidor não respondeu e nada ficou registado. Tente outra vez."
        : "Sem ligação ao servidor. Tente outra vez: não se recebe duas vezes.");
    });
  }

  const CHECKIN_POLL_MS = 1500;

  // O QR fica no ecra ate a pessoa confirmar no telemovel, ou ate o codigo acabar.
  async function startCheckin() {
    ui.layer = "checkin";
    ui.checkin = null;
    ui.checkinEnd = "";
    render();
    const answer = await call("checkin", {}, true);
    if (ui.layer !== "checkin" || ui.checkin) {
      return;
    }
    if (!answer || !answer.ok) {
      ui.checkinEnd = answer ? answer.error : "Sem ligação ao servidor.";
    } else {
      ui.checkin = answer.checkin;
      window.setTimeout(pollCheckin, CHECKIN_POLL_MS, answer.checkin);
    }
    render();
  }

  async function pollCheckin(own) {
    const watching = () => ui.layer === "checkin" && ui.checkin === own;
    if (!watching()) {
      return;
    }
    const answer = await call(`checkin?numero=${own.id}`, null, true);
    if (!watching()) {
      return;
    }
    if (answer && answer.status === 401) {
      ui.checkinEnd = answer.error;
    } else if (answer && answer.ok && answer.guest) {
      guest = answer.guest;
      save();
      ui.layer = "";
      notice(`Check-in de ${guest.name}.`);
    } else if (answer && answer.ok && answer.stage === "expired") {
      ui.checkinEnd = "Este código acabou.";
    } else {
      window.setTimeout(pollCheckin, CHECKIN_POLL_MS, own);
      return;
    }
    ui.checkin = null;
    render();
  }

  const loadDebts = () => work(async () => {
    const answer = await call("dividas");
    if (!answer || !answer.ok) {
      notice(answer ? answer.error : "Sem ligação ao servidor. Tente outra vez.");
      return;
    }
    take(answer);
    ui.sales = answer.debts;
    chooseSale(0);
  });

  let clientTurn = 0;
  let clientTimer = 0;
  // Os nomes procuram-se no servidor: o equipamento nunca recebe a lista de pessoas.
  async function searchClients() {
    clientTurn += 1;
    const own = clientTurn;
    const text = ui.clientText.trim();
    const answer = text.length > 1 ? await call("clientes", { text }) : { ok: true, customers: [] };
    if (own !== clientTurn) {
      return;
    }
    ui.clients = answer && answer.ok ? answer.customers : [];
    if (!answer || !answer.ok) {
      notice(answer ? answer.error : "Sem ligação ao servidor. Tente outra vez.");
    }
    const box = screenBox.querySelector("[data-clients]");
    if (box) {
      box.innerHTML = clientRows();
    }
  }

  // Antes de vender, ve-se se quem tem este telefone ja deve.
  const useNewClient = () => work(async () => {
    const name = ui.newName.trim();
    const phone = ui.newPhone.trim();
    const answer = await call("clientes", { text: phone });
    if (!answer || !answer.ok) {
      notice(answer ? answer.error : "Sem ligação ao servidor. Tente outra vez.");
      return;
    }
    const contact = answer.customers.find((row) => row.member);
    const known = answer.customers.find((row) => !row.member);
    ui.clients = answer.customers;
    ui.customer = { member: null, name, phone, due: known ? known.due : 0, contact };
  });

  // Abrir, movimentar e fechar nunca se repetem sozinhos: sem resposta, le-se primeiro o que ficou gravado.
  const sendCash = (path, body, done) => work(async () => {
    const answer = await call(path, body);
    if (answer) {
      take(answer);
      if (answer.ok) {
        done(answer);
      } else {
        notice(answer.error);
      }
      return;
    }
    const current = await call("estado");
    take(current);
    ui.mustCheck = !(current && current.ok);
    notice(ui.mustCheck
      ? "Sem ligação ao servidor. Verifique antes de repetir."
      : "O servidor não respondeu a tempo. Veja se ficou registado antes de repetir.");
  });

  // Sem numero, as ultimas vendas.
  const loadSales = (number) => work(async () => {
    const answer = await call(`vendas${number ? `?numero=${number}` : ""}`);
    if (!answer || !answer.ok) {
      notice(answer ? answer.error : "Sem ligação ao servidor. Tente outra vez.");
      return;
    }
    take(answer);
    ui.sales = answer.sales;
    chooseSale(number && answer.sales.length ? number : 0);
  });

  function chooseSale(number) {
    ui.chosen = number;
    ui.voiding = false;
    ui.returned = false;
    ui.notes = "";
    ui.mail = null;
    ui.email = "";
  }

  // Repetir nao anula duas vezes: o servidor recusa. Sem resposta, le-se a venda para dizer o que ficou.
  const sendVoid = () => work(async () => {
    const number = ui.chosen;
    const answer = await call("anular", { number, reason: ui.notes, returned: ui.returned });
    const current = answer && answer.ok ? { ...answer, sales: [answer.sale] } : await call(`vendas?numero=${number}`);
    take(current);
    const sale = current && current.ok ? current.sales[0] : null;
    if (sale) {
      ui.sales = ui.sales.map((row) => (row.number === number ? sale : row));
    }
    if (sale && sale.voided) {
      chooseSale(number);
    }
    notice(answer && answer.ok ? `${sale.document} anulada.`
      : answer ? answer.error
        : !sale ? "Sem ligação ao servidor. Procure a venda antes de repetir."
          : sale.voided ? `${sale.document} anulada.` : "O servidor não respondeu. A venda não está anulada. Tente outra vez.");
  });

  //###################################################################################
  // (4) VENDA
  //###################################################################################

  function shelves() {
    const products = ui.query ? rules.searchProducts(state.products, ui.query) : rules.browseProducts(state.products, ui.filters);
    if (!products.length) {
      return `<div class="pos-empty">${icon("cup")}<p>Nenhum artigo encontrado.</p></div>`;
    }
    // A procurar, cada artigo aparece por si: ja se sabe o que se quer.
    const entries = ui.query ? products.map((product) => ({ product })) : rules.groupProducts(products);
    return `<div class="pos-shelf">${entries.map((entry) => (entry.group ? groupTile(entry) : tile(entry.product))).join("")}</div>`;
  }

  function groupTile({ group, products }) {
    const prices = products.map((product) => product.price);
    const lowest = Math.min(...prices);
    const left = state.sell_without_stock || products.some((product) => stockOf(product) > 0);
    const shown = products.find((product) => product.cover) || { ...products[0], title: group };
    const count = products.reduce((sum, product) => sum + inCart(product.number), 0);
    return `<button type="button" class="pos-book is-group${left ? "" : " is-out"}${shown.cover ? "" : " is-plain"}" data-action="group" data-value="${h(group)}" aria-haspopup="dialog">` +
      `<span class="pos-badge" data-badge${count ? "" : " hidden"}>${count}</span>${left ? "" : '<span class="pos-flag">Sem stock</span>'}` +
      `<span class="pos-art">${cover(shown)}</span><span class="pos-tag">${lowest < Math.max(...prices) ? "desde " : ""}${euros(lowest)}</span>` +
      `<span class="pos-title">${h(group)}</span><small>${products.length} tipos</small></button>`;
  }

  function tile(product) {
    // So o stock decide se esta na lista a cinzento; o que ja esta na venda trata-se ao tocar.
    const stock = stockOf(product);
    const left = state.sell_without_stock || stock > 0;
    // A vender sem stock, a falta nao impede nada: o aviso so enchia o ecra.
    const label = state.sell_without_stock ? "" : stock <= 0 ? "Sem stock" : stock === 1 ? "Último" : "";
    return `<button type="button" class="pos-book${left ? "" : " is-out"}${product.cover ? "" : " is-plain"}${product.pack ? " is-combo" : ""}" data-action="${left && state.can_sell ? "take" : "detail"}" data-value="${product.number}" data-product="${product.number}">` +
      `<span class="pos-badge" data-badge${inCart(product.number) ? "" : " hidden"}>${inCart(product.number)}</span>${product.pack ? '<span class="pos-combo">Combo</span>' : ""}${label ? `<span class="pos-flag">${label}</span>` : ""}` +
      `<span class="pos-art">${cover(product)}</span><span class="pos-tag">${euros(product.price)}</span>` +
      `<span class="pos-title">${h(product.title)}</span><small>${h(about(product))}</small></button>`;
  }

  function chips() {
    const categories = [...new Set(state.products.filter((product) => !product.pack).map((product) => product.category).filter(Boolean))]
      .sort((a, b) => a.localeCompare(b, "pt"));
    const chip = (key, value, label) =>
      button("filter", `${key}:${value}`, h(label), { css: "pos-chip", on: (ui.filters[key] || "") === value });
    const pick = (key, label, name) =>
      button("pick", key, `${icon(name)}${h(ui.filters[key] || label)}`, { css: "pos-chip", on: Boolean(ui.filters[key]) });
    return `<div class="pos-chips"><div>${chip("category", "", "Mais vendidos")}${state.products.some((product) => product.pack) ? chip("category", rules.COMBOS, "Combos") : ""}${categories.map((name) => chip("category", name, name)).join("")}</div>` +
      `${state.products.some((product) => product.brand) ? pick("brand", "Marca", "cup") : ""}</div>`;
  }

  function guestPanel() {
    return !guest ? "" : `<div class="pos-guest"><div>${icon("user")}<span>${h(guest.name)}<small>${guest.due ? `Deve ${euros(guest.due)}` : "Check-in feito"}</small></span>` +
      `${button("guest-out", "", icon("close"), { css: "pos-icon", name: `Tirar o check-in de ${guest.name}` })}</div></div>`;
  }

  function cartPanel() {
    if (!state.can_sell) {
      return `<div class="pos-empty">${icon("cup")}<p>Pode consultar os artigos.<br>Para vender, peça acesso ao administrador.</p></div>`;
    }
    const held = heldSales().length;
    if (!cart.length) {
      return `<h2>Venda</h2>${guestPanel()}<div class="pos-empty">${icon("cup")}<p>Toque num artigo<br>para começar a venda.</p></div>` +
        (held ? button("held", "", `${icon("pause")}${plural(held, "venda", "vendas")} em espera`, { css: "pos-big pos-plain pos-held-open" }) : "");
    }
    const lines = cart.map((line) => {
      const product = productOf(line.product);
      return `<li>${button("detail", product.number, cover(product), { css: "pos-thumb", name: `Ver ${product.title}` })}<h3>${h(product.title)}</h3>` +
        `<div class="pos-step">${button("less", product.number, icon(line.quantity > 1 ? "minus" : "trash"), { name: `Tirar um: ${product.title}` })}` +
        `<b>${line.quantity}</b>${button("add", product.number, icon("plus"), { name: `Juntar um: ${product.title}` })}</div>` +
        `<strong>${percentOf(line) ? `<small>−${rules.percentText(percentOf(line))}</small>` : ""}${euros(lineFull(line) - lineDiscount(line))}</strong></li>`;
    }).join("");
    const discount = cartDiscount();
    return `<div class="pos-cart-head"><h2>Venda</h2><span>${plural(cartItems(cart), "artigo", "artigos")}</span>` +
      `${button("held", "", `${icon("pause")}Espera${held ? `<i class="pos-count-badge">${held}</i>` : ""}`, { css: "pos-hold" })}` +
      `${button("clear", "", icon("trash"), { css: "pos-icon", name: "Limpar a venda" })}</div><div class="pos-lines">${guestPanel()}<ul>${lines}</ul></div>` +
      (state.discount_limit || discount
        ? button("discount", "", `${icon("percent")}<span>Desconto</span>${discount ? `<b>${euros(-discount)}</b>` : ""}`, { css: "pos-discount" }) : "") +
      (state.can_gift ? button("gift", "", `${icon("gift")}<span>Registar como oferta</span>`, { css: "pos-discount" }) : "") +
      button("charge", "", `<span>Cobrar</span><b>${euros(cartTotal())}</b>`, { css: "pos-pay" });
  }

  const groupOf = (group) => state.products.filter((product) => product.group === group);

  function updateBadges() {
    screenBox.querySelectorAll("[data-product]").forEach((tile) => {
      const badge = tile.querySelector("[data-badge]");
      const quantity = inCart(Number(tile.dataset.product));
      badge.textContent = quantity;
      badge.hidden = !quantity;
    });
    screenBox.querySelectorAll('[data-action="group"]').forEach((card) => {
      const badge = card.querySelector("[data-badge]");
      const quantity = groupOf(card.dataset.value).reduce((sum, product) => sum + inCart(product.number), 0);
      badge.textContent = quantity;
      badge.hidden = !quantity;
    });
  }

  function drawCart() {
    const box = screenBox.querySelector("[data-cart]");
    if (box) {
      const scroll = (box.querySelector(".pos-lines") || {}).scrollTop || 0;
      const focused = box.contains(document.activeElement) ? focusKey(document.activeElement) : "";
      box.innerHTML = cartPanel();
      const target = focused && box.querySelector(focused);
      if (target) {
        target.focus({ preventScroll: true });
      }
      const lines = box.querySelector(".pos-lines");
      if (lines) {
        lines.scrollTop = scroll;
      }
      updateBadges();
    }
  }

  function drawShelves() {
    const box = screenBox.querySelector("[data-shelves]");
    if (box) {
      box.innerHTML = `${ui.query ? "" : chips()}<div class="pos-shelves">${shelves()}</div>`;
      updateBadges();
    }
  }

  function addProduct(number, quantity = 1) {
    setQuantity(number, inCart(number) + quantity);
    drawCart();
  }

  //###################################################################################
  // (5) PAGAR, ESPERA, ANULAR, ABRIR, MOVIMENTAR E FECHAR
  //###################################################################################

  const pageHead = (title, extra = "", back = true, backName = "Voltar à venda") =>
    `<header>${back ? button("back", "", icon("back"), { css: "pos-icon", name: backName }) : ""}<h2>${h(title)}</h2><span class="pos-space"></span>${extra}` +
    `${back ? "" : `<a class="pos-icon" href="/users/new" aria-label="Sair do ponto de venda">${icon("close")}</a>`}</header>`;

  function choices(action, rows, chosen) {
    return `<div class="pos-choices">${rows.map((row) =>
      button(action, row.value, `${icon(row.icon)}<span>${h(row.label)}<small>${h(row.hint)}</small></span>`, { on: row.value === chosen })).join("")}</div>`;
  }

  // Notas, teclas e o botao de confirmar. boxes: [titulo, valor, classe].
  function moneyPanel(boxes, extra, confirm) {
    const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", ",", "0"];
    return `<div class="pos-money"><div class="pos-boxes">${boxes.map(([label, value, css]) =>
      `<div class="pos-box ${css || ""}">${label}<b>${value}</b></div>`).join("")}</div>` +
      `<div class="pos-notes">${NOTES.map((note) => button("note", note, `${note} €`, { css: `pos-note pos-note-${note}` })).join("")}` +
      `${button("exact", "", extra, { css: "pos-plain" })}${button("wipe", "", "Limpar", { css: "pos-plain" })}</div>` +
      `<div class="pos-pad">${keys.map((key) => button("digit", key, key)).join("")}${button("digit", "back", icon("erase"), { name: "Apagar" })}</div>${confirm}</div>`;
  }

  const confirmButton = (action, label, off) =>
    button(action, "", busy ? "A registar…" : label, { css: "pos-big pos-primary pos-confirm", off: off || busy });

  const MOVES = { handover: "Retirada", refund: "Devolução", expense: "Compra", reinforcement: "Reforço" };

  function movementList() {
    const rows = (state.cash ? state.cash.movements : []).map((row) =>
      `<li><span>${MOVES[row.kind] || "Reforço"}<small>${h(row.at)}, ${h(row.by)}: ${h(row.notes)}</small></span><b>${euros(row.kind === "reinforcement" ? row.amount : -row.amount)}</b></li>`);
    return `<h3>Movimentos desta caixa</h3>${rows.length ? `<ul class="pos-moves">${rows.join("")}</ul>` : '<p class="pos-muted">Ainda não há reforços, retiradas nem compras.</p>'}`;
  }

  function textField(id, label, value, length = 500, keys = "text") {
    return `<label class="pos-field" for="${id}">${label}<input id="${id}" type="text" maxlength="${length}" autocomplete="off" inputmode="none" data-keys="${keys}" value="${h(value)}"></label>`;
  }

  const sumRow = (label, value, css = "") => `<div class="pos-sum ${css}"><span>${h(label)}</span><b>${euros(value)}</b></div>`;

  function clientRows() {
    if (!ui.clients.length) {
      return ui.clientText.trim().length > 1 ? '<p class="pos-muted">Ninguém encontrado.</p>' : "";
    }
    return `<ul>${ui.clients.map((row, index) => `<li>${button("client", index,
      `<span><b>${h(row.name)}</b><small>${h([row.member ? row.place : "Já comprou a crédito", row.phone].filter(Boolean).join(", "))}</small></span>${row.due ? `<em>Deve ${euros(row.due)}</em>` : ""}`)}</li>`).join("")}</ul>`;
  }

  function creditPanel(total) {
    const customer = debtor();
    if (!customer) {
      return `<div class="pos-list">${textField("pos-client", "Quem fica a dever? Nome ou telefone", ui.clientText, 120)}<div data-clients>${clientRows()}</div>` +
        `<h3>Não está nos Contactos</h3><div class="pos-find">${textField("pos-name", "Nome", ui.newName, 150)}${textField("pos-phone", "Telefone", ui.newPhone, 20, "number")}` +
        `${button("use-client", "", "Usar", { css: "pos-big pos-plain" })}</div></div>`;
    }
    return `<div class="pos-wait">${icon("user")}<p><b>${h(customer.name)}</b> fica a dever <b>${euros(total)}</b>.</p>` +
      (customer.contact ? `<p class="pos-warning">Este telefone é de ${h(customer.contact.name)} (${h(customer.contact.place)})${customer.contact.due ? `, que já deve ${euros(customer.contact.due)}` : ""}.</p>` : "") +
      (customer.due ? `<p class="pos-warning">Já deve ${euros(customer.due)}. Passa a dever ${euros(customer.due + total)}.</p>` : customer.contact ? "" : '<p class="pos-muted">Não tem outras dívidas.</p>') +
      confirmButton("pay", "Registar a crédito", false) +
      (ui.first || total < 2 || !state.methods.length ? "" : button("pay-part", "", "Receber já uma parte", { css: "pos-big pos-plain" })) +
      `${guest ? "" : button("other-client", "", "Escolher outra pessoa", { css: "pos-big pos-plain" })}</div>`;
  }

  // O dinheiro sai da gaveta aberta agora; o resto devolve-se no terminal ou na aplicacao, antes de anular.
  function voidPanel(sale) {
    const paid = sale.payments.filter((row) => !row.credit);
    const total = (drawer) => paid.filter((row) => row.drawer === drawer).reduce((sum, row) => sum + row.amount, 0);
    const missing = total(true) > (state.cash ? state.cash.expected : 0);
    const others = paid.filter((row) => !row.drawer).map((row) => `${euros(row.amount)} em ${row.name}`).join(" e ");
    return (paid.length ? `<h3>Devolver</h3><div>${paid.map((row) => sumRow(row.name, row.amount)).join("")}</div>` : `<p>${sale.gift ? "Foi uma oferta" : "Nada foi pago"}: não há dinheiro a devolver.</p>`) +
      (sale.due ? `<p>${h(sale.customer)} deixa de dever ${euros(sale.due)}.</p>` : "") +
      (missing ? '<p class="pos-warning">Não há dinheiro na gaveta para devolver. Reforce a caixa primeiro.</p>' : "") +
      (others ? button("returned", "", `<i>${ui.returned ? icon("check") : ""}</i><span>Já devolvi ${h(others)}</span>`, { css: "pos-tickbox", on: ui.returned }) : "") +
      `${textField("pos-notes", "Motivo *", ui.notes)}<p class="pos-muted">Os artigos voltam ao stock. Não é possível desfazer.</p>` +
      confirmButton("void", "Anular venda", missing || (others && !ui.returned)) + button("void-stop", "", "Voltar", { css: "pos-big pos-plain" });
  }

  // Enviar o comprovativo por email: no fim da venda e na lista de vendas.
  function receiptPanel(sale, label, css) {
    const mail = ui.mail && ui.mail.number === sale.number ? ui.mail : { stage: "", text: "" };
    if (mail.stage === "sending") {
      return '<p class="pos-mailed" role="status">A enviar o comprovativo…</p>';
    }
    if (mail.stage === "sent") {
      return `<p class="pos-mailed" role="status">${icon("check")}<span>Enviado para ${h(mail.text)}</span></p>`;
    }
    return `<div class="pos-mail">${mail.text ? `<p class="pos-warning" role="alert">${h(mail.text)}</p>` : ""}` +
      `<label class="pos-field" for="pos-email">${label}<input id="pos-email" type="text" maxlength="254" autocomplete="off" autocapitalize="off" spellcheck="false" inputmode="none" data-keys="email" value="${h(ui.email)}"></label>` +
      `${button("mail", sale.number, `${icon("mail")}Enviar comprovativo`, { css: `pos-big ${css} pos-print` })}</div>`;
  }

  function salePanel() {
    const sale = ui.sales.find((row) => row.number === ui.chosen);
    if (!sale) {
      return `<div class="pos-empty">${icon("cup")}<p>Toque numa venda para a ver.</p></div>`;
    }
    const head = `<div><h2>${sale.document}</h2><p class="pos-muted">${h(sale.at)}, ${h(sale.by)}</p>${sale.customer ? `<p>Cliente: <b>${h(sale.customer)}</b>${sale.phone ? `, ${h(sale.phone)}` : ""}</p>` : ""}</div>`;
    const payments = sale.payments.filter((row) => !sale.voided || !row.credit);
    if (ui.voiding) {
      return head + voidPanel(sale);
    }
    return head + (sale.voided ? `<p class="pos-warning">Anulada em ${h(sale.voided.at)} por ${h(sale.voided.by)}: ${h(sale.voided.reason)}</p>` : "") +
      `<ul class="pos-moves">${sale.lines.map((line) => `<li><span>${line.quantity} × ${h(line.title)}${line.discount && !sale.gift ? `<small>Desconto ${euros(line.discount)}</small>` : ""}</span><b>${euros(line.total)}</b></li>`).join("")}</ul>` +
      `<div>${sale.gift ? `<p>Oferta: ${h(sale.gift)}</p>${sumRow("Valor oferecido", sale.value, "pos-muted")}` : sale.discount ? sumRow("Desconto incluído", sale.discount, "pos-muted") : ""}${sumRow("Total", sale.total)}${payments.map((row) => sumRow(sale.voided ? `Devolvido em ${row.name}` : row.name + (row.at ? `, ${row.at}` : ""), sale.voided ? -row.amount : row.amount, "pos-muted")).join("")}` +
      `${sale.due ? sumRow("Falta pagar", sale.due) : ""}${sale.customer_due > sale.due ? sumRow("Deve em todas as vendas", sale.customer_due, "pos-muted") : ""}</div>` +
      (state.can_sell && sale.due ? button("receive", sale.number, "Receber dívida", { css: "pos-big pos-primary" }) : "") +
      (state.can_sell ? receiptPanel(sale, sale.person ? "Outro email (opcional)" : "Email do cliente", "pos-plain") : "") +
      (state.receipt.printing ? button("print", sale.number, `${icon("print")}Imprimir`, { css: "pos-big pos-plain pos-print" }) : "") +
      (state.can_void && !sale.voided ? button("void-start", "", "Anular venda", { css: "pos-big pos-plain pos-danger" }) : "");
  }

  function saleRow(sale, title, details, value) {
    return `<li>${button("choose", sale.number,
      `<span><b>${h(title)}</b><small>${h(details)}</small></span>${sale.voided ? "<em>Anulada</em>" : ""}<strong>${euros(value)}</strong>`,
      { on: sale.number === ui.chosen })}</li>`;
  }

  function heldRow(row) {
    const lines = row.cart.filter((line) => productOf(line.product));
    const names = lines.map((line) => `${line.quantity} × ${productOf(line.product).title}`).join(", ");
    const at = new Date(row.at).toLocaleString("pt-PT", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    return `<li>${button("resume", row.id, `<span><b>${h(row.name || "Sem nome")}</b><small>${h(at)}, ${plural(cartItems(row.cart), "artigo", "artigos")}: ${h(names)}</small></span><strong>Retomar</strong>`)}` +
      `${button("drop-held", row.id, icon("trash"), { css: "pos-icon", name: `Apagar da espera: ${row.name || "Sem nome"}` })}</li>`;
  }

  const countedTotal = () => Object.entries(ui.counts).reduce((sum, [value, count]) => sum + Number(value) * count, 0);
  const pieceText = (cents) => (cents >= 100 ? `${cents / 100} €` : `${cents} c`);

  function closeSums() {
    const cash = state.cash;
    const difference = countedTotal() - cash.expected;
    const row = sumRow;
    return row("Fundo de abertura", cash.opening) + row("Vendas em dinheiro", cash.drawer_sales) +
      (cash.drawer_debts ? row("Dívidas em dinheiro", cash.drawer_debts) : "") +
      (cash.reinforcement ? row("Reforços", cash.reinforcement) : "") +
      (cash.handover ? row("Retirado para a Tesouraria", -cash.handover) : "") +
      (cash.refund ? row("Devoluções", -cash.refund) : "") +
      (cash.expense ? row("Compras pagas da gaveta", -cash.expense) : "") +
      row("Deve haver", cash.expected) + row("Contado", countedTotal()) +
      `<div class="pos-box ${difference ? "is-wrong" : "is-good"}">Diferença<b>${euros(difference)}</b></div>` +
      cash.other_methods.map((method) => row(method.name, method.amount, "pos-muted")).join("") +
      (cash.credit ? row("Vendido a crédito", cash.credit, "pos-muted") : "") +
      cash.other_refunds.map((method) => row(`Devolvido em ${method.name}`, -method.amount, "pos-muted")).join("");
  }

  const MOVE_LABELS = {
    handover: ["Registar retirada", "Retirada registada."], reinforcement: ["Registar reforço", "Reforço registado."],
    expense: ["Registar compra", "Compra registada na caixa. Registe os artigos em Compras e stock."],
  };

  const VIEWS = {
    venda: () => `<div class="pos-sale"><section class="pos-wall" aria-label="Artigos" data-shelves></section><section class="pos-cart" aria-label="Venda" data-cart></section></div>`,

    pagar() {
      const total = due();
      const method = methodOf(ui.method);
      const tendered = rules.parseCents(ui.typed);
      const first = ui.first && `${euros(ui.first.amount)} em ${h(methodOf(ui.first.method).name)}`;
      // Uma divida nao se paga a credito, e o primeiro de dois pagamentos e sempre dinheiro recebido.
      const offered = ui.debt || ui.split ? state.methods : allMethods().filter((row) => !ui.first || row.id !== ui.first.method);
      const methods = offered.map((row) => ({
        value: row.id, label: row.name, icon: row.credit ? "user" : row.cash ? "cash" : "card",
        hint: row.credit ? "Paga depois" : ui.split ? "Valor certo" : row.cash ? "Calcula o troco" : "Sem troco",
      }));
      const divide = ui.debt || (method && method.credit && !ui.first) ? "" : ui.first || ui.split ? button("unsplit", "", "Um só pagamento", { css: "pos-big pos-plain" })
        : methods.length > 1 && total > 1 ? button("split", "", "Dividir em dois pagamentos", { css: "pos-big pos-plain" }) : "";
      const side = `<aside><p class="pos-due">${ui.debt ? `Dívida de ${h(ui.debt.customer)}` : first ? "Falta pagar" : "A pagar"}<b>${euros(total)}</b></p>${first ? `<p class="pos-first">Mais ${first}</p>` : ""}` +
        `${methods.length ? choices("method", methods, ui.method) : '<p class="pos-muted">Não há formas de pagamento ativas. Ative uma no menu Caixa.</p>'}${divide}</aside>`;
      if (method && ui.debt) {
        const over = tendered - total;
        return `<div class="pos-page">${pageHead(`Receber dívida da venda ${ui.debt.document}`)}${side}${moneyPanel(
          [["Recebido", euros(tendered)], over > 0 ? (method.cash ? ["Troco", euros(over), "is-good"] : ["Acima da dívida", euros(over), "is-wrong"]) : ["Fica a dever", euros(-over)]],
          "Tudo", confirmButton("pay-debt", "Confirmar pagamento", !tendered || (over > 0 && !method.cash)))}</div>`;
      }
      if (method && method.credit) {
        return `<div class="pos-page">${pageHead("Pagamento")}${side}${creditPanel(total)}</div>`;
      }
      if (method && ui.split) {
        return `<div class="pos-page">${pageHead("Primeiro pagamento")}${side}${moneyPanel(
          [[`Em ${h(method.name)}`, euros(tendered)], [ui.thenCredit ? "Fica a dever" : "Fica por pagar", euros(Math.max(0, total - tendered))]],
          "Metade", confirmButton("split-next", "Continuar", !tendered || tendered >= total))}</div>`;
      }
      if (method && method.cash) {
        return `<div class="pos-page">${pageHead("Pagamento")}${side}${moneyPanel(
          [["Recebido", euros(tendered)], ["Troco", euros(Math.max(0, tendered - total)), "is-good"]],
          "Valor certo", confirmButton("pay", "Confirmar pagamento", tendered < total))}</div>`;
      }
      return `<div class="pos-page">${pageHead("Pagamento")}${side}<div class="pos-wait">${method
        ? `${icon("card")}<p>Receba <b>${euros(total)}</b> em ${h(method.name)}${first ? `<br>e <b>${first}</b>` : ""}.</p><p class="pos-muted">Confirme só depois de o pagamento entrar.</p>${confirmButton("pay", "Confirmar pagamento", false)}` : ""}</div></div>`;
    },

    oferta: () => `<div class="pos-page">${pageHead("Registar oferta")}<aside><p class="pos-due">Valor oferecido<b>${euros(cartFull())}</b></p>` +
      `<ul class="pos-moves">${cart.map((line) => `<li><span>${line.quantity} × ${h(productOf(line.product).title)}</span><b>${euros(lineFull(line))}</b></li>`).join("")}</ul>` +
      `<p class="pos-muted">Sai do stock e não conta como venda nem entra na caixa.</p></aside>` +
      `<div class="pos-list">${state.gift_reasons.length ? `<h3>Motivo</h3><div class="pos-pick">${state.gift_reasons.map((name) => button("gift-reason", name, h(name), { on: ui.notes === name })).join("")}</div>` : ""}` +
      `${textField("pos-notes", "Para quem é e porquê *", ui.notes)}${confirmButton("give-away", "Registar oferta", false)}</div></div>`,

    pendente: () => `<div class="pos-page pos-page-one">${pageHead("Venda por confirmar", "", false)}<div class="pos-wait">${icon("alert")}` +
      `<p>${h(ui.problem || "A última venda ficou sem resposta.")}</p><p class="pos-muted">${pending.body.gift ? "A oferta" : `A venda de ${euros(pending.total)}`} pode já estar registada. Ao tentar outra vez, não se repete.</p>` +
      `${confirmButton("retry", "Tentar outra vez", false)}<a class="pos-big pos-plain" href="/login">Entrar de novo</a></div></div>`,

    fim() {
      const sale = ui.sale;
      if (sale.gift) {
        return `<div class="pos-done"><div class="pos-tick">${icon("check")}</div><p>Oferta registada</p><b>${euros(sale.value)}</b>` +
          `<p>${sale.document}, ${plural(sale.items, "artigo", "artigos")}: ${h(sale.gift)}</p>${button("next", "", "Nova venda", { css: "pos-big pos-plain" })}</div>`;
      }
      const last = sale.payments[sale.payments.length - 1];
      const names = h((ui.received ? [last] : sale.payments).map((row) => row.name).join(" e "));
      const cash = (ui.received ? [last] : sale.payments).filter((row) => row.tendered !== null);
      const change = cash.reduce((sum, row) => sum + row.change, 0);
      const mail = receiptPanel(sale, "Email do cliente (opcional)", "pos-ghost");
      const mailing = ui.mail && ui.mail.stage !== "failed";
      const main = !ui.received && sale.due ? ["Fica a dever", sale.due]
        : cash.length ? ["Troco a entregar", change] : [`Pago em ${names}`, ui.received ? last.amount : sale.total];
      return `<div class="pos-done"><div class="pos-tick">${icon("check")}</div><p>${main[0]}</p><b>${euros(main[1])}</b>` +
        (ui.received
          ? `<p>${h(sale.customer)} pagou ${euros(last.amount)} em ${names}. ${sale.due ? `Ainda deve ${euros(sale.due)} da venda ${sale.document}` : `A venda ${sale.document} está paga`}.</p>`
          : `<p>Comprovativo de venda n.º ${sale.document}</p>` +
            // Com troco ou divida, o numero grande nao e o valor da venda.
            `${sale.due || cash.length ? `<p>Total da venda: ${euros(sale.total)}</p>` : ""}` +
            `${sale.customer ? `<p>Cliente: ${h(sale.customer)}</p>` : ""}${sale.discount ? `<p>Desconto de ${euros(sale.discount)}</p>` : ""}`) +
        `${mailing ? mail : ""}${button("next", "", "Nova venda", { css: "pos-big pos-plain" })}${mailing ? "" : mail}` +
        `${state.receipt.printing ? button("print", "", `${icon("print")}Imprimir comprovativo`, { css: "pos-big pos-ghost pos-print" }) : ""}</div>`;
    },

    espera() {
      const held = heldSales();
      const side = cart.length
        ? `<p class="pos-due">Venda atual<b>${euros(cartTotal())}</b></p>${textField("pos-notes", "Nome (opcional)", ui.notes, 60)}${confirmButton("hold", "Pôr em espera", false)}`
        : '<p class="pos-lead">Sem venda no ecrã</p>';
      return `<div class="pos-page">${pageHead("Vendas em espera")}<aside>${side}<p class="pos-muted">Ficam só neste equipamento e não reservam os artigos.</p></aside>` +
        `<div class="pos-list">${held.length ? `<ul>${held.map(heldRow).join("")}</ul>` : `<div class="pos-empty">${icon("pause")}<p>Nenhuma venda em espera.</p></div>`}</div></div>`;
    },

    dividas: () => `<div class="pos-page pos-page-close">${pageHead("Dívidas")}<div class="pos-list">${ui.sales.length
      ? `<ul>${ui.sales.map((sale) => saleRow(sale, sale.customer, `${sale.document}, ${sale.at}`, sale.due)).join("")}</ul>`
      : `<div class="pos-empty">${icon("user")}<p>${busy ? "A procurar…" : "Ninguém deve nada."}</p></div>`}</div><aside>${salePanel()}</aside></div>`,

    vendas() {
      const rows = ui.sales.map((sale) => saleRow(sale, sale.document,
        [sale.at, sale.customer, sale.gift ? "oferta" : sale.payments.filter((row) => !row.at).map((row) => row.name).join(" e "), sale.due ? `falta pagar ${euros(sale.due)}` : ""].filter(Boolean).join(", "),
        sale.total)).join("");
      return `<div class="pos-page pos-page-close">${pageHead("Vendas")}<div class="pos-list"><div class="pos-find">` +
        `<label class="pos-field" for="pos-sale">Número do documento<input id="pos-sale" type="text" inputmode="none" maxlength="10" autocomplete="off" data-keys="number" value="${h(ui.saleNumber)}"></label>` +
        `${button("find-sale", "", "Procurar", { css: "pos-big pos-primary" })}${button("last-sales", "", "Últimas", { css: "pos-big pos-plain" })}</div>` +
        `${rows ? `<ul>${rows}</ul>` : `<div class="pos-empty">${icon("cup")}<p>${busy ? "A procurar…" : "Nenhuma venda encontrada."}</p></div>`}</div><aside>${salePanel()}</aside></div>`;
    },

    abrir: () => `<div class="pos-page">${pageHead("Abrir caixa", "", false)}<aside><p class="pos-lead">Quanto dinheiro está na gaveta?</p>` +
      `<p class="pos-muted">${state.suggested_opening ? `No último fecho ficaram ${euros(state.suggested_opening)}. Confirme e corrija se for outro valor.` : "Conte as notas e as moedas para os trocos."}</p></aside>` +
      `${moneyPanel([["Fundo de abertura", euros(rules.parseCents(ui.typed))]], "Último fecho", confirmButton("open-cash", "Abrir caixa", false))}</div>`,

    movimento() {
      const amount = rules.parseCents(ui.typed);
      const kinds = [
        { value: "handover", label: "Retirar", hint: "Entregar à Tesouraria", icon: "minus" },
        { value: "reinforcement", label: "Reforçar", hint: "Pôr dinheiro na gaveta", icon: "plus" },
        { value: "expense", label: "Pagar compra", hint: "Com dinheiro da gaveta", icon: "cash" },
      ];
      const confirm = ui.mustCheck
        ? confirmButton("check", "Verificar o que ficou registado", false)
        : confirmButton("move-cash", MOVE_LABELS[ui.kind][0], !amount);
      return `<div class="pos-page">${pageHead("Movimentos da gaveta")}<aside>${choices("kind", kinds, ui.kind)}${textField("pos-notes", ui.kind === "expense" ? "O que comprou e onde *" : "Motivo *", ui.notes)}${movementList()}</aside>` +
        `${moneyPanel([["Valor", euros(amount)], ["Na gaveta", euros(state.cash.expected)]], "Tudo", confirm)}</div>`;
    },

    fechar() {
      const cash = state.cash;
      const held = heldSales().length;
      const rows = data.denominations.map((value) => {
        const count = ui.counts[value] || 0;
        return `<li><span class="pos-piece ${value >= 500 ? `pos-note-${value / 100}` : "is-coin"}">${pieceText(value)}</span><div class="pos-step">` +
          `${button("count", `${value}:-1`, icon("minus"), { name: `Tirar uma de ${pieceText(value)}` })}` +
          `<input id="pos-count-${value}" type="text" inputmode="none" maxlength="4" autocomplete="off" data-keys="number" data-count="${value}" value="${count}" aria-label="Quantidade de ${pieceText(value)}">` +
          `${button("count", `${value}:1`, icon("plus"), { name: `Juntar uma de ${pieceText(value)}` })}</div><b data-count-total="${value}">${euros(value * count)}</b></li>`;
      }).join("");
      return `<div class="pos-page pos-page-close">${pageHead("Fechar caixa", `<span class="pos-opened">Aberta em ${h(cash.opened_at)} por ${h(cash.opened_by)}</span>`, !cash.stale)}` +
        `<div class="pos-count">${cash.stale ? '<p class="pos-warning" role="alert">Esta caixa ficou aberta de outro dia. Feche-a para voltar a vender.</p>' : ""}` +
        `${held ? `<p class="pos-warning" role="alert">Há ${plural(held, "venda", "vendas")} em espera neste equipamento. Não ${held === 1 ? "conta" : "contam"} para esta caixa.</p>` : ""}<h3>Conte o dinheiro na gaveta</h3><ul>${rows}</ul></div>` +
        `<aside><div data-close-sums>${closeSums()}</div>${textField("pos-notes", "Nota, se houver diferença", ui.notes)}${confirmButton("counted", "Continuar", false)}</aside></div>`;
    },

    entregar() {
      const delivered = rules.parseCents(ui.typed);
      const stays = countedTotal() - delivered;
      const confirm = ui.mustCheck
        ? confirmButton("check", "Verificar o que ficou registado", false)
        : confirmButton("close-cash", delivered ? "Entregar e fechar caixa" : "Fechar sem entregar", stays < 0);
      return `<div class="pos-page">${pageHead("Entregar à Tesouraria", "", true, "Voltar à contagem")}<aside><p class="pos-lead">Quanto dinheiro entrega à Tesouraria?</p>` +
        `<p class="pos-muted">O resto fica na gaveta, para a próxima abertura. Outra pessoa confirma no menu Caixa o valor que recebeu.</p>` +
        `<div>${sumRow("Contado na gaveta", countedTotal())}${state.cash.other_methods.map((method) => sumRow(`${method.name}, não se entrega`, method.amount, "pos-muted")).join("")}${state.cash.other_refunds.map((method) => sumRow(`Devolvido em ${method.name}`, -method.amount, "pos-muted")).join("")}</div></aside>` +
        `${moneyPanel([["Entrega", euros(delivered)], ["Fica na gaveta", euros(stays), stays < 0 ? "is-wrong" : ""]], "Tudo", confirm)}</div>`;
    },

    fechado: () => `<div class="pos-done"><div class="pos-tick">${icon("check")}</div><p>Caixa ${ui.closed.number} fechada. Ficaram na gaveta</p><b>${euros(ui.closed.counted - ui.closed.delivered)}</b>` +
      `${ui.closed.delivered ? `<p>Entregou ${euros(ui.closed.delivered)} à Tesouraria. Falta outra pessoa confirmar, no menu Caixa.</p>` : ""}` +
      `<p>${ui.closed.counted === ui.closed.expected ? "Sem diferença." : `Diferença de ${euros(ui.closed.counted - ui.closed.expected)}.`}</p>` +
      `<a class="pos-big pos-plain" href="/users/new">Sair</a>${button("next", "", "Abrir outra caixa", { css: "pos-big pos-ghost" })}</div>`,
  };

  function updateCount() {
    const difference = screenBox.querySelector("[data-close-sums]");
    difference.innerHTML = closeSums();
    screenBox.querySelectorAll("[data-count]").forEach((input) => {
      const value = Number(input.dataset.count);
      if (input !== document.activeElement) {
        input.value = ui.counts[value] || 0;
      }
      screenBox.querySelector(`[data-count-total="${value}"]`).textContent = euros(value * (ui.counts[value] || 0));
    });
  }

  function open(screen) {
    if (screen === "fechar" && ui.countedCash !== state.cash.number) {
      ui.counts = {};
      ui.countedCash = state.cash.number;
      ui.notes = "";
    }
    if (screen === ui.screen) {
      return;
    }
    ui.screen = screen;
    ui.layer = "";
    ui.mustCheck = false;
    // Um motivo por registar nao passa para a nota do fecho.
    ui.notes = "";
    ui.typed = screen === "abrir" ? rules.centsText(state.suggested_opening) : "";
    // Um valor sugerido desaparece quando se escreve outro.
    ui.fresh = screen === "abrir";
    if (screen === "pagar") {
      startPayment();
      ui.customer = null;
      ui.clients = [];
      ui.clientText = ui.newName = ui.newPhone = "";
    }
  }

  //###################################################################################
  // (6) JANELAS
  //###################################################################################

  const sheet = (title, body, css = "") =>
    `<div class="pos-overlay" data-overlay><div class="pos-sheet ${css}" role="dialog" aria-modal="true" aria-label="${h(title)}">${body}</div></div>`;
  const sheetHead = (title) =>
    `<div class="pos-sheet-head"><h2>${h(title)}</h2>${button("close-layer", "", icon("close"), { css: "pos-icon", name: "Fechar" })}</div>`;

  const LAYERS = {
    checkin: () => sheet("Check-in", `${sheetHead("Check-in")}<div class="pos-qr">` + (ui.checkinEnd
      ? `<p class="pos-warning" role="alert">${h(ui.checkinEnd)}</p>${button("checkin", "", "Novo código", { css: "pos-big pos-primary" })}`
      : ui.checkin
        ? `<img src="${h(ui.checkin.image)}" alt="Código QR do check-in"><p><b>Leia este código com a app Gênesis</b><br>ou com a câmara do telemóvel.</p><p class="pos-muted">Serve uma vez, durante ${Math.round(ui.checkin.seconds / 60)} minutos.</p>`
        : '<p class="pos-muted">A preparar o código…</p>') + "</div>"),
    detail() {
      const product = productOf(ui.product);
      const left = limitOf(product) - inCart(product.number);
      return sheet(product.title, `<div class="pos-detail-art">${cover(product)}</div><div class="pos-detail">${sheetHead(product.title)}<p class="pos-muted">${h(about(product))}</p>` +
        `<dl><div><dt>Preço</dt><dd>${euros(product.price)}</dd></div><div><dt>Em stock</dt><dd>${stockOf(product)}</dd></div>${product.category ? `<div><dt>Categoria</dt><dd>${h(product.category)}</dd></div>` : ""}</dl><span class="pos-space"></span>` +
        `${!state.can_sell ? "" : left > 0
          ? `<div class="pos-detail-add"><div class="pos-step">${button("amount", -1, icon("minus"), { name: "Menos", off: ui.quantity < 2 })}<b>${ui.quantity}</b>${button("amount", 1, icon("plus"), { name: "Mais", off: ui.quantity >= left })}</div>${button("add-many", product.number, "Juntar à venda", { css: "pos-big pos-primary" })}</div>`
          : `<p class="pos-warning">${stockOf(product) > 0 ? "Todo o stock já está na venda." : "Sem stock."}</p>`}</div>`, "pos-sheet-detail");
    },
    group() {
      return sheet(ui.group, `${sheetHead(ui.group)}<div class="pos-shelf">${rules.browseProducts(groupOf(ui.group), {}).map(tile).join("")}</div>`, "pos-sheet-group");
    },
    pick() {
      const key = ui.pick;
      const names = [...new Set(state.products.map((product) => product[key]).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt"));
      return sheet("Marca", `${sheetHead("Marca")}<div class="pos-pick">${button("filter", `${key}:`, "Todos", { on: !ui.filters[key] })}` +
        `${names.map((name) => button("filter", `${key}:${name}`, h(name), { on: ui.filters[key] === name })).join("")}</div>`);
    },
    cash() {
      const cash = state.cash;
      return sheet("Caixa", `${sheetHead(`Caixa ${cash.number}`)}<p class="pos-muted">Aberta em ${h(cash.opened_at)} por ${h(cash.opened_by)}. ${plural(cash.sales, "venda", "vendas")}${cash.gifts ? ` e ${plural(cash.gifts, "oferta", "ofertas")}` : ""}.</p>` +
        (state.can_sell || state.can_void ? `<div class="pos-actions">${button("sales", "", state.can_void ? "Ver ou anular vendas" : "Ver vendas", { css: "pos-big pos-plain" })}` +
        (state.can_sell ? `${button("debts", "", "Receber uma dívida", { css: "pos-big pos-plain" })}${button("go-cash", "handover", "Retirar para a Tesouraria", { css: "pos-big pos-plain" })}` +
        `${button("go-cash", "reinforcement", "Reforçar a gaveta", { css: "pos-big pos-plain" })}${button("go-cash", "expense", "Pagar uma compra da gaveta", { css: "pos-big pos-plain" })}${button("go-cash", "fechar", "Fechar caixa", { css: "pos-big pos-primary" })}` : "") + "</div>" : ""));
    },
    discount() {
      const limit = state.discount_limit;
      const typed = rules.parseCents(ui.typed);
      const now = ui.target ? percentOf(cart.find((line) => line.product === ui.target)) : percent;
      const target = (value, label, own) => button("discount-target", value, `<span>${h(label)}</span>${own ? `<b>−${rules.percentText(own)}</b>` : ""}`, { on: ui.target === value });
      const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", ",", "0"];
      return sheet("Desconto", `${sheetHead("Desconto")}<div class="pos-discount-box"><div class="pos-pick" data-keep-scroll>${target(0, "Toda a venda", percent)}` +
        `${cart.map((line) => target(line.product, productOf(line.product).title, percentOf(line))).join("")}</div><div class="pos-percents">` +
        `<div class="pos-percent-row">${[0, ...DISCOUNTS.filter((value) => value <= limit)].map((value) =>
          button("discount-set", value, value ? rules.percentText(value) : "Sem", { css: "pos-plain", on: now === value })).join("")}</div>` +
        `<div class="pos-box ${typed > limit ? "is-wrong" : ""}">Outro valor<b>${rules.percentText(typed)}</b></div>` +
        `<div class="pos-pad">${keys.map((key) => button("digit", key, key)).join("")}${button("digit", "back", icon("erase"), { name: "Apagar" })}</div>` +
        `${button("discount-set", typed, "Aplicar", { css: "pos-big pos-primary", off: !typed || typed > limit })}<p class="pos-muted">${limit < 10000 ? `Pode dar até ${rules.percentText(limit)}.` : "Sem limite."} O desconto de um artigo substitui o da venda.</p></div></div>`, "pos-sheet-discount");
    },
    "drop-held": () => sheet("Apagar da espera", `${sheetHead("Apagar da espera?")}<p>Esta venda não ficou registada e não se recupera. O stock não muda.</p><div class="pos-actions">` +
      `${button("drop-held-yes", ui.heldId, "Apagar", { css: "pos-big pos-primary" })}${button("close-layer", "", "Voltar", { css: "pos-big pos-plain" })}</div>`),
    clear: () => sheet("Limpar a venda", `${sheetHead("Limpar a venda?")}<p>Os artigos saem desta venda. O stock não muda.</p><div class="pos-actions">` +
      `${button("clear-yes", "", "Limpar a venda", { css: "pos-big pos-primary" })}${button("close-layer", "", "Voltar", { css: "pos-big pos-plain" })}</div>`),
  };

  //###################################################################################
  // (7) COMPROVATIVO: SO APARECE NO PAPEL
  //###################################################################################

  const receiptBox = document.createElement("section");
  receiptBox.id = "pos-receipt";
  document.body.append(receiptBox);

  function receipt(sale) {
    const { entity, logo, header: top, footer } = state.receipt;
    const line = (label, value, css = "") => `<div class="${css}"><span>${h(label)}</span><span>${euros(value)}</span></div>`;
    const note = (text) => (text ? `<p>${h(text)}</p>` : "");
    return `${logo ? `<img src="${h(logo)}" alt="">` : ""}<h1>${h(entity)}</h1>${note(top)}<hr><p>${sale.document}\n${h(sale.at)}\nAtendido por ${h(sale.by)}${sale.customer ? `\nCliente: ${h(sale.customer)}` : ""}</p>` +
      `${sale.voided ? "<h2>ANULADA</h2>" : ""}<hr>${sale.lines.map((row) => `<div><span>${h(row.title)}</span></div>` +
        `${line(`${row.quantity} × ${euros(row.price)}`, row.price * row.quantity)}${row.discount ? line(sale.gift ? "Oferta" : "Desconto", -row.discount) : ""}`).join("")}<hr>` +
      `${line("Total", sale.total, "is-total")}${sale.gift ? `<p>Oferta: ${h(sale.gift)}</p>` : ""}${sale.payments.map((row) => line(row.name + (row.at ? `, ${row.at}` : ""), row.amount) +
        (row.change ? line("Entregue", row.tendered) + line("Troco", row.change) : "")).join("")}` +
      `${sale.due ? line("Falta pagar", sale.due, "is-total") : ""}<hr><p>Documento interno. Não serve de fatura.</p>${note(footer)}`;
  }

  async function printReceipt(sale) {
    receiptBox.innerHTML = receipt(sale);
    const logo = receiptBox.querySelector("img");
    if (logo) {
      // Sem esperar, a primeira impressao saia sem logotipo. Se ele falhar ou demorar, imprime-se sem ele.
      const late = new Promise((_, reject) => { window.setTimeout(reject, 3000); });
      await Promise.race([logo.decode(), late]).catch(() => logo.remove());
    }
    window.print();
  }

  //###################################################################################
  // (8) TECLADO NO ECRA: UM LEITOR USB FAZ O WINDOWS ESCONDER O DELE
  //###################################################################################

  const keysBox = document.createElement("div");
  keysBox.id = "pos-keys";
  keysBox.hidden = true;
  document.body.append(keysBox);
  let keysInput = null;

  function hideKeys() {
    keysBox.hidden = true;
    keysInput = null;
    document.body.classList.remove("pos-keys-open");
  }

  function showKeys(input) {
    keysInput = input;
    const numeric = input.dataset.keys === "number";
    const rows = numeric ? ["1234567890"] : ["1234567890", "qwertyuiop", "asdfghjklç", "zxcvbnm"];
    if (input.dataset.keys === "text") {
      rows.push("áàâãéêíóôõú");
    } else if (input.dataset.keys === "email") {
      rows[2] = "asdfghjkl@";
      rows[3] = "zxcvbnm._-+";
    }
    const key = (char) => button("key", char, h(char));
    keysBox.innerHTML = rows.map((row, index) =>
      `<div>${[...row].map(key).join("")}${index === (numeric ? 0 : 3) ? button("key", "back", icon("erase"), { name: "Apagar" }) : ""}</div>`).join("") +
      `<div>${numeric || input.dataset.keys === "email" ? "" : button("key", " ", "espaço", { css: "pos-key-space" })}${button("keys-done", "", "Pronto", { css: "pos-key-done" })}</div>`;
    keysBox.hidden = false;
    document.body.classList.add("pos-keys-open");
    input.focus();
    if (numeric) {
      input.select();
    }
    input.scrollIntoView({ block: "center" });
  }

  function pressKey(char) {
    if (!keysInput || !keysInput.isConnected) {
      hideKeys();
      return;
    }
    const start = keysInput.selectionStart;
    const end = keysInput.selectionEnd;
    if (char === "back") {
      keysInput.setRangeText("", start === end ? Math.max(0, start - 1) : start, end, "end");
    } else if (keysInput.value.length - (end - start) < (keysInput.maxLength > 0 ? keysInput.maxLength : Infinity)) {
      keysInput.setRangeText(char, start, end, "end");
    }
    keysInput.dispatchEvent(new Event("input", { bubbles: true }));
  }

  // Um toque dentro do teclado nao tira o cursor do campo.
  keysBox.addEventListener("pointerdown", (event) => event.preventDefault());
  keysBox.addEventListener("mousedown", (event) => event.preventDefault());

  //###################################################################################
  // (9) DESENHAR
  //###################################################################################

  function focusKey(element) {
    if (!element || element === document.body) {
      return "";
    }
    return element.id && element.id !== "pos-screen" ? `#${element.id}`
      : element.dataset && element.dataset.action
        ? `[data-action="${element.dataset.action}"][data-value="${window.CSS.escape(element.dataset.value || "")}"]` : "";
  }

  function render() {
    const focused = focusKey(document.activeElement);
    const wall = screenBox.querySelector(".pos-shelves");
    const scroll = ui.screen === "venda" && wall ? wall.scrollTop : 0;
    const selling = ui.screen === "venda";
    screenBox.innerHTML = VIEWS[ui.screen]();
    if (selling) {
      drawShelves();
      drawCart();
      screenBox.querySelector(".pos-shelves").scrollTop = scroll;
    }
    if (ui.layer && (ui.layer !== "detail" || productOf(ui.product)) && (ui.layer !== "cash" || state.cash) && (ui.layer !== "discount" || cart.length) && (ui.layer !== "group" || groupOf(ui.group).length)) {
      if (ui.layer === "discount" && !inCart(ui.target)) {
        ui.target = 0;
      }
      const keptAt = (layerBox.querySelector("[data-keep-scroll]") || {}).scrollTop || 0;
      layerBox.innerHTML = LAYERS[ui.layer]();
      const kept = layerBox.querySelector("[data-keep-scroll]");
      if (kept) {
        kept.scrollTop = keptAt;
      }
    } else {
      ui.layer = "";
      layerBox.innerHTML = "";
    }
    screenBox.inert = Boolean(ui.layer);
    header.inert = Boolean(ui.layer) || !selling;
    cashPill.hidden = !state.cash;
    checkinPill.hidden = !state.checkin || !state.can_sell || Boolean(guest);
    document.body.dataset.screen = ui.screen;
    if (keysInput && !keysInput.isConnected) {
      hideKeys();
    }
    const target = focused && $(focused);
    if (target && target !== document.activeElement) {
      target.focus({ preventScroll: true });
    } else if (ui.layer && !layerBox.contains(document.activeElement)) {
      layerBox.querySelector("button").focus({ preventScroll: true });
    }
  }

  searchBox.innerHTML = `${icon("search")}<input id="pos-query" type="text" inputmode="none" autocomplete="off" maxlength="120" data-keys="search" aria-label="Procurar por nome, marca ou código">` +
    `${button("search-wipe", "", icon("close"), { name: "Limpar a pesquisa" })}${button("search-keys", "", icon("keyboard"), { name: "Abrir o teclado" })}`;
  const queryInput = $("#pos-query");
  const wipeButton = searchBox.querySelector('[data-action="search-wipe"]');
  wipeButton.hidden = true;

  let queryTimer = 0;
  // A escrever, a lista so se desenha numa pausa: um leitor envia 13 teclas de seguida.
  function setQuery(text, wait = 0) {
    if (queryInput.value !== text) {
      queryInput.value = text;
    }
    ui.query = text.trim();
    wipeButton.hidden = !text;
    window.clearTimeout(queryTimer);
    if (wait) {
      queryTimer = window.setTimeout(drawShelves, wait);
    } else {
      drawShelves();
    }
  }

  //###################################################################################
  // (10) ACOES
  //###################################################################################

  function setTyped(text) {
    ui.typed = text;
    ui.fresh = false;
    render();
  }

  const ACTIONS = {
    add(value) { addProduct(Number(value)); },
    // O cartao so poe o artigo na venda: a quantidade muda no seletor.
    take(value) {
      if (ui.layer === "group") {
        ui.layer = "";
        render();
      }
      if (inCart(Number(value))) {
        notice(`${productOf(Number(value)).title} já está na venda. Mude a quantidade em + e −.`);
      } else {
        addProduct(Number(value));
      }
    },
    group(value) { ui.layer = "group"; ui.group = value; render(); },
    less(value) { setQuantity(Number(value), inCart(Number(value)) - 1); drawCart(); },
    detail(value) { ui.layer = "detail"; ui.product = Number(value); ui.quantity = 1; render(); },
    amount(value) { ui.quantity += Number(value); render(); },
    "add-many"(value) { ui.layer = ""; render(); addProduct(Number(value), ui.quantity); },
    pick(value) { ui.layer = "pick"; ui.pick = value; render(); },
    filter(value) {
      const cut = value.indexOf(":");
      const key = value.slice(0, cut);
      ui.filters[key] = value.slice(cut + 1);
      // Um combo nao tem marca: os dois filtros juntos dariam sempre uma lista vazia.
      if (ui.filters.category === rules.COMBOS && ui.filters.brand) {
        ui.filters[key === "brand" ? "category" : "brand"] = "";
      }
      ui.layer = "";
      render();
      screenBox.querySelector(".pos-shelves").scrollTop = 0;
    },
    clear() { ui.layer = "clear"; render(); },
    "clear-yes"() { emptyCart(); ui.layer = ""; render(); },
    discount() { ui.layer = "discount"; ui.target = 0; ui.typed = ""; ui.fresh = false; render(); },
    "discount-target"(value) { ui.target = Number(value); ui.typed = ""; render(); },
    "discount-set"(value) {
      if (ui.target) {
        cart.find((line) => line.product === ui.target).percent = Number(value);
      } else {
        percent = Number(value);
        cart.forEach((line) => { delete line.percent; });
      }
      save();
      ui.layer = "";
      ui.typed = "";
      render();
    },
    checkin: () => { startCheckin(); },
    "guest-out"() { guest = null; save(); render(); },
    gift() { open("oferta"); render(); },
    "gift-reason"(value) { ui.notes = value; render(); },
    "give-away": giveAway,
    held() { open("espera"); render(); },
    hold() {
      if (keepHeld([...heldSales(), currentAsHeld(ui.notes.trim())])) {
        emptyCart();
        ui.screen = "venda";
        setQuery("");
        notice("Venda em espera.");
      }
      render();
    },
    // A venda que estava no ecra troca de lugar com a que se retoma.
    resume(value) {
      const held = heldSales();
      const chosen = held.find((row) => row.id === value);
      if (chosen && keepHeld([...held.filter((row) => row !== chosen), ...(cart.length ? [currentAsHeld(ui.notes.trim())] : [])])) {
        const swapped = cart.length > 0;
        cart = chosen.cart;
        percent = chosen.percent;
        guest = chosen.guest || null;
        ui.screen = "venda";
        const warning = reconcile();
        notice(warning || (swapped ? "A outra venda ficou em espera." : ""));
      }
      render();
    },
    "drop-held"(value) { ui.layer = "drop-held"; ui.heldId = value; render(); },
    "drop-held-yes"(value) { keepHeld(heldSales().filter((row) => row.id !== value)); ui.layer = ""; render(); },
    sales() { ui.sales = []; ui.saleNumber = ""; open("vendas"); chooseSale(0); loadSales(0); },
    "last-sales"() { ui.saleNumber = ""; loadSales(0); },
    "find-sale": () => loadSales(Number(ui.saleNumber)),
    choose(value) { chooseSale(Number(value)); render(); },
    "void-start"() { ui.voiding = true; render(); },
    "void-stop"() { chooseSale(ui.chosen); render(); },
    returned() { ui.returned = !ui.returned; render(); },
    void() {
      if (!ui.notes.trim()) {
        notice("Escreva o motivo.");
        $("#pos-notes").focus();
        return;
      }
      sendVoid();
    },
    split() { ui.split = true; ui.typed = ""; render(); },
    "pay-part"() { startPayment(); ui.split = true; ui.thenCredit = true; render(); },
    client(value) { ui.customer = ui.clients[Number(value)]; render(); },
    "other-client"() { ui.customer = null; render(); },
    "use-client"() {
      if (!ui.newName.trim() || ui.newPhone.replace(/\D/g, "").length < 6) {
        notice("Escreva o nome e o telefone.");
        $(ui.newName.trim() ? "#pos-phone" : "#pos-name").focus();
        return;
      }
      useNewClient();
    },
    debts() { ui.sales = []; open("dividas"); chooseSale(0); loadDebts(); },
    receive(value) { ui.debt = ui.sales.find((sale) => sale.number === Number(value)); open("pagar"); render(); },
    "pay-debt": payDebt,
    mail(value) {
      const sale = ui.screen === "fim" ? ui.sale : ui.sales.find((row) => row.number === Number(value));
      const email = ui.email.trim();
      // Sem email escrito, so segue para quem tem ligacao. Depois de falhar, pede-se outro ou repete-se.
      if (!email && !sale.person) {
        notice("Escreva o email do cliente.");
        $("#pos-email").focus();
        return;
      }
      sendReceipt(sale, email);
    },
    print: (value) => printReceipt(value ? ui.sales.find((sale) => sale.number === Number(value)) : ui.sale),
    unsplit() { startPayment(); render(); },
    "split-next"() {
      ui.first = { method: ui.method, amount: rules.parseCents(ui.typed) };
      ui.split = false;
      ui.typed = "";
      ui.method = ui.thenCredit && state.credit ? state.credit.id : allMethods().find((row) => row.id !== ui.first.method).id;
      render();
    },
    "close-layer"() { ui.layer = ""; render(); },
    cash() { ui.layer = "cash"; render(); },
    "go-cash"(value) {
      if (value !== "fechar") {
        ui.kind = value;
      }
      open(value === "fechar" ? "fechar" : "movimento");
      render();
      if (value === "fechar") {
        refresh();
      }
    },
    charge() {
      if (cartTotal() < 1) {
        notice("O total não pode ser zero. Para oferecer, use Registar como oferta.");
        return;
      }
      ui.debt = null;
      open("pagar");
      render();
    },
    back() {
      if (ui.screen === "entregar") {
        ui.screen = "fechar";
        ui.mustCheck = false;
        render();
        return;
      }
      const fromDebt = ui.screen === "pagar" && ui.debt;
      ui.debt = null;
      ui.screen = "venda";
      if (fromDebt) {
        ACTIONS.debts();
        return;
      }
      settle();
      render();
    },
    next() { ui.screen = "venda"; settle(); render(); },
    method(value) { ui.method = Number(value); render(); },
    kind(value) { ui.kind = value; render(); },
    note(value) {
      const sum = (ui.fresh ? 0 : rules.parseCents(ui.typed)) + Number(value) * 100;
      setTyped(sum <= 9999999 ? rules.centsText(sum) : ui.typed);
    },
    digit(value) { setTyped(rules.typeMoney(ui.fresh ? "" : ui.typed, value)); },
    wipe: () => setTyped(""),
    exact: () => setTyped(rules.centsText(
      ui.screen === "pagar" ? (ui.split ? Math.floor(due() / 2) : due()) : ui.screen === "abrir" ? state.suggested_opening
        : ui.screen === "entregar" ? countedTotal() : Math.max(0, state.cash.expected))),
    pay,
    retry: sendSale,
    "open-cash": () => sendCash("abrir", { amount: rules.parseCents(ui.typed) }, () => {}),
    "move-cash"() {
      if (!ui.notes.trim()) {
        notice("Escreva o motivo.");
        $("#pos-notes").focus();
        return;
      }
      sendCash("movimento", { kind: ui.kind, amount: rules.parseCents(ui.typed), notes: ui.notes }, () => {
        ui.typed = "";
        ui.notes = "";
        notice(MOVE_LABELS[ui.kind][1]);
      });
    },
    check: () => work(async () => {
      const answer = await call("estado");
      take(answer);
      ui.mustCheck = !(answer && answer.ok);
      notice(ui.mustCheck ? "Continua sem ligação ao servidor." : "Movimentos atualizados. Repita só se faltar.");
    }),
    count(value) {
      const [piece, step] = value.split(":").map(Number);
      ui.counts[piece] = Math.min(9999, Math.max(0, (ui.counts[piece] || 0) + step));
      updateCount();
    },
    counted() {
      if (countedTotal() !== state.cash.expected && !ui.notes.trim()) {
        notice("Há uma diferença. Conte outra vez ou escreva uma nota.");
        $("#pos-notes").focus();
        return;
      }
      ui.screen = "entregar";
      ui.seenExpected = state.cash.expected;
      ui.typed = "";
      ui.fresh = false;
      render();
    },
    "close-cash"() {
      sendCash("fechar", {
        number: state.cash.number, expected: ui.seenExpected, pieces: ui.counts, notes: ui.notes,
        delivered: rules.parseCents(ui.typed),
      }, (answer) => {
        ui.closed = answer.closed;
        ui.screen = "fechado";
      });
    },
    key: pressKey,
    "keys-done": hideKeys,
    "search-keys": () => (keysBox.hidden ? showKeys(queryInput) : hideKeys()),
    "search-wipe"() { setQuery(""); queryInput.focus(); },
  };

  //###################################################################################
  // (11) TOQUES E TECLAS
  //###################################################################################

  let holdTimer = 0;
  let held = false;

  document.addEventListener("click", (event) => {
    if (held) {
      held = false;
      event.preventDefault();
      return;
    }
    // So depois de levantar o dedo: ao pousar, o teclado abria por baixo dele.
    const input = event.target.closest("[data-keys]");
    if (input && event.pointerType && event.pointerType !== "mouse") {
      showKeys(input);
      return;
    }
    const target = event.target.closest("[data-action]");
    if (target && !busy) {
      ACTIONS[target.dataset.action](target.dataset.value || "");
    } else if (event.target.matches("[data-overlay]")) {
      ACTIONS["close-layer"]();
    }
  });

  // Toque longo num artigo mostra o detalhe.
  document.addEventListener("pointerdown", (event) => {
    held = false;
    const tile = event.target.closest("[data-product]");
    if (tile && event.button === 0) {
      holdTimer = window.setTimeout(() => {
        held = true;
        ACTIONS.detail(tile.dataset.product);
      }, 550);
    }
  });
  ["pointerup", "pointercancel", "scroll"].forEach((name) =>
    document.addEventListener(name, () => window.clearTimeout(holdTimer), true));
  document.addEventListener("contextmenu", (event) => {
    if (event.target.closest("[data-product]")) {
      event.preventDefault();
    }
  });

  document.addEventListener("input", (event) => {
    const input = event.target;
    if (input === queryInput) {
      setQuery(input.value, 120);
    } else if (input.id === "pos-notes") {
      ui.notes = input.value;
    } else if (input.id === "pos-client") {
      ui.clientText = input.value;
      window.clearTimeout(clientTimer);
      clientTimer = window.setTimeout(searchClients, 250);
    } else if (input.id === "pos-name") {
      ui.newName = input.value;
    } else if (input.id === "pos-phone") {
      input.value = input.value.replace(/[^\d+ ]/g, "");
      ui.newPhone = input.value;
    } else if (input.id === "pos-sale") {
      input.value = input.value.replace(/\D/g, "").slice(-8);
      ui.saleNumber = input.value;
    } else if (input.id === "pos-email") {
      ui.email = input.value;
    } else if (input.dataset.count) {
      input.value = input.value.replace(/\D/g, "");
      ui.counts[input.dataset.count] = Number(input.value);
      updateCount();
    }
  });
  document.addEventListener("focusin", (event) => {
    if (event.target.dataset.count) {
      event.target.select();
    }
  });

  const scanner = rules.createScanner();
  let beforeScan = null;

  // Desfaz o que o leitor escreveu no campo ou no valor onde estava o cursor.
  function undoScan() {
    if (!beforeScan) {
      return;
    }
    ui.typed = beforeScan.typed;
    ui.fresh = beforeScan.fresh;
    if (beforeScan.input && beforeScan.input.isConnected) {
      beforeScan.input.value = beforeScan.value;
      beforeScan.input.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }

  function readCode(code, typed) {
    undoScan();
    // Se o leitor fez uma pausa a meio, o codigo inteiro esta no campo da pesquisa.
    if (rules.findByCode(state.products, typed)) {
      setQuery("");
      code = typed;
    }
    if (ui.screen === "fim") {
      ui.screen = "venda";
      settle();
    }
    if (ui.screen !== "venda" || busy) {
      render();
      notice("Leitura ignorada. Termine primeiro este ecrã.");
      return;
    }
    ui.layer = "";
    render();
    const product = rules.findByCode(state.products, code);
    if (!product) {
      notice(`O código ${code} não está nos artigos à venda.`);
    } else if (!state.can_sell) {
      ACTIONS.detail(product.number);
    } else {
      addProduct(product.number);
    }
  }

  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.altKey || event.metaKey) {
      return;
    }
    const field = event.target.matches("input") ? event.target : null;
    const scan = scanner.press(event.key, event.timeStamp);
    if (scan === "start") {
      beforeScan = { typed: ui.typed, fresh: ui.fresh, input: field || queryInput, value: (field || queryInput).value };
    } else if (scan) {
      event.preventDefault();
      event.stopPropagation();
      readCode(scan, field === queryInput ? field.value : "");
      return;
    }
    if (event.key === "Escape") {
      if (!keysBox.hidden) {
        hideKeys();
      } else if (ui.layer) {
        ACTIONS["close-layer"]();
      }
      return;
    }
    if (busy || (ui.layer && ui.layer !== "discount")) {
      return;
    }
    if (field) {
      if (event.key === "Enter") {
        event.preventDefault();
        const product = field === queryInput && rules.findByCode(state.products, field.value);
        if (product && state.can_sell) {
          setQuery("");
          addProduct(product.number);
        } else if (field.id === "pos-sale") {
          ACTIONS["find-sale"]();
        } else if (field.id === "pos-phone") {
          ACTIONS["use-client"]();
        } else if (field.id === "pos-email") {
          ACTIONS.mail(ui.chosen);
        } else if (field.dataset.count) {
          const inputs = [...screenBox.querySelectorAll("[data-count]")];
          (inputs[inputs.indexOf(field) + 1] || $("#pos-notes")).focus();
        }
      }
      return;
    }
    if (ui.screen === "venda" && !ui.layer) {
      if (event.key.length === 1 && event.key !== " ") {
        queryInput.focus();
      }
      return;
    }
    if (document.querySelector(".pos-pad")) {
      const key = event.key === "." ? "," : event.key === "Backspace" ? "back" : event.key;
      if (/^(\d|,|back)$/.test(key)) {
        event.preventDefault();
        ACTIONS.digit(key);
      }
    }
  }, true);

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !busy && !pending) {
      refresh();
    }
  });

  // Outro separador pos ou tirou uma venda da espera.
  window.addEventListener("storage", (event) => {
    if (event.key === HELD_KEY && !busy && !ui.layer && keysBox.hidden) {
      render();
    }
  });

  //###################################################################################
  // (12) ARRANQUE
  //###################################################################################

  restore();
  const startWarning = reconcile();
  if (startWarning && !pending) {
    notice(startWarning);
  }
  settle();
  render();
})(window, document);
