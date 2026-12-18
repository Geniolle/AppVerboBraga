(() => {
  "use strict";
  const root = document.getElementById("adam-widget");
  if (!root) return;
  const panel = root.querySelector(".adam-panel");
  const toggle = root.querySelector(".adam-toggle");
  const form = root.querySelector("form");
  const message = root.querySelector(".adam-message");
  const capabilities = root.querySelector(".adam-capabilities");
  const log = root.querySelector(".adam-log");
  const options = root.querySelector(".adam-options");
  const fields = root.querySelector(".adam-fields");
  const settings = root.querySelector(".adam-settings");
  const statusLabel = root.querySelector(".adam-status");
  let session = null;
  let activeCapability = "";
  let pending = "";
  let busy = false;
  const txt = (key, fallback) => session?.strings?.[key] || fallback;

  async function api(path, body) {
    const response = await fetch("/api/adam/" + path, {
      method: body === undefined ? "GET" : "POST",
      credentials: "same-origin",
      headers: body === undefined ? {} : {"Content-Type": "application/json"},
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Pedido indisponível.");
    return data;
  }

  function add(text, kind) {
    const row = document.createElement("p");
    row.className = "adam-entry adam-" + kind;
    row.textContent = text;
    log.append(row);
    log.scrollTop = log.scrollHeight;
  }

  function button(label, action) {
    const element = document.createElement("button");
    element.type = "button";
    element.textContent = label;
    element.addEventListener("click", action);
    return element;
  }

  function renderStatus() {
    root.hidden = !(session.available || session.can_administer);
    for (const element of root.querySelectorAll("[data-adam-text]")) {
      element.textContent = txt(element.dataset.adamText, element.textContent);
    }
    toggle.setAttribute("aria-label", txt("open", "Abrir Adam"));
    root.querySelector(".adam-close").setAttribute("aria-label", txt("close", "Fechar Adam"));
    form.hidden = !session.available;
    capabilities.hidden = !session.available;
    settings.hidden = !session.can_administer;
    for (const name of ["enabled", "execution", "preventive"]) {
      settings.querySelector("[name=" + name + "]").checked = Boolean(session.settings[name]);
    }
    capabilities.replaceChildren();
    const pageMenu = new URLSearchParams(location.search).get("menu");
    const relevant = cap => cap.permission?.menu === pageMenu || (pageMenu && cap.fields.includes("menu"));
    const ordered = [...session.capabilities].sort((a,b) => Number(Boolean(relevant(b))) - Number(Boolean(relevant(a))));
    for (const cap of ordered.slice(0, 4)) {
      capabilities.append(button(cap.label, () => selectCapability(cap)));
    }
    if (ordered.length > 4) {
      const more = document.createElement("details");
      more.className = "adam-more";
      const title = document.createElement("summary");
      title.textContent = txt("all_capabilities", "Todas as capacidades") + " (" + ordered.length + ")";
      more.append(title);
      const grid = document.createElement("div");
      for (const cap of ordered.slice(4)) {
        grid.append(button(cap.label, () => { more.open = false; selectCapability(cap); }));
      }
      more.append(grid);
      capabilities.append(more);
    }
    statusLabel.textContent = session.available ? txt("available", "Disponível") : txt("disabled", "Desativado");
    const historyPanel = root.querySelector(".adam-history");
    historyPanel.hidden = !session.available;
    const history = historyPanel.querySelector("ol");
    history.replaceChildren();
    for (const record of session.history.slice().reverse()) {
      const row = document.createElement("li");
      row.textContent = new Date(record.time).toLocaleString() + " · " + (session.capabilities.find(cap=>cap.key===record.capability)?.label || record.capability) + " · " + record.state;
      history.append(row);
    }
  }

  function selectCapability(cap) {
    if (busy || pending) return;
    activeCapability = cap.key;
    fields.replaceChildren();
    message.value = cap.label;
    for (const field of cap.fields) {
      const label = document.createElement("label");
      label.textContent = {name:"Nome", department:"Departamento", email:"Email", phone:"Telefone", role:"Cargo", function:"Função", field:"Campo", record:"ID do registo", module:"Módulo", value:"Opção", description:"Descrição", status:"Estado", request:"Request", list:"Lista", trigger:"Campo acionador", tab:"Cabeçalho", topic:"Assunto", profile:"Perfil de autorização",
        user:"Nome, ID ou email", menu:"Menu"}[field] || field;
      const input = document.createElement("input");
      input.name = field;
      input.maxLength = 300;
      input.required = true;
      if (field === "menu") input.value = new URLSearchParams(location.search).get("menu") || "";
      label.append(input);
      fields.append(label);
    }
    const first = fields.querySelector("input");
    if (first) first.focus();
    else form.requestSubmit();
  }

  function display(response) {
    add(response.message, response.state === "VALIDADO" || response.state === "CONCLUIDO" ? "success" : "answer");
    if (response.evidence && response.evidence.length) {
      const detail = document.createElement("details");
      detail.open = response.state === "AGUARDANDO_CONFIRMACAO";
      const summary = document.createElement("summary");
      summary.textContent = txt("evidence", "Evidências") + " (" + response.evidence.length + ")";
      detail.append(summary);
      const container = document.createElement("div");
      container.className = "adam-evidence";
      const names = {name:"Nome", department:"Departamento", role:"Cargo", function:"Função",
        status:"Estado", user:"Utilizador", active:"Ativo", memberships:"Vínculos", effective_functions:"Funções efetivas",
        menu:"Menu", visible:"Visível", actions:"Ações", hidden_tabs:"Abas ocultas", profile:"Perfil",
        authorization_profiles:"Perfis de autorização", configured_fields:"Campos configurados", conditions:"Condições",
        field:"Campo", configured_visible:"Visibilidade", tab_hidden:"Aba oculta", manual_users:"Utilizadores manuais"};
      const present = value => Array.isArray(value) ? value.map(present).join(" · ") || "—" :
        typeof value === "boolean" ? (value ? "Sim" : "Não") : value && typeof value === "object" ?
        Object.entries(value).map(([k,v]) => (names[k] || k) + ": " + present(v)).join(" · ") : String(value ?? "—");
      for (const evidence of response.evidence) {
        const row = document.createElement("dl");
        for (const [k,v] of Object.entries(evidence)) {
          const term = document.createElement("dt");
          term.textContent = names[k] || k;
          const val = document.createElement("dd");
          val.textContent = present(v);
          row.append(term, val);
        }
        container.append(row);
      }
      detail.append(container);
      log.append(detail);
    }
    options.replaceChildren();
    const available = response.capabilities || [];
    for (const cap of available) options.append(button(cap.label, () => selectCapability(cap)));
    if (response.fields && response.capability) {
      const cap = session.capabilities.find(item => item.key === response.capability);
      if (cap) {
        busy = false;
        selectCapability(cap);
      }
    }
    if (response.options) {
      for (const choice of response.options) options.append(button(choice, () => {
        const inputs = Array.from(fields.querySelectorAll("input"));
        const input = inputs.find(element => element.name === response.option_field) || (inputs.length === 1 ? inputs[0] : null);
        if (input) {input.value = choice; input.focus();}
        else add("Seleção: " + choice, "answer");
      }));
    }
    if (response.confirmation) {
      pending = response.confirmation;
      options.append(button(txt("confirm", "Confirmar"), () => confirm(false)), button(txt("cancel", "Cancelar"), () => confirm(true)));
    }
    statusLabel.textContent = pending ? txt("waiting", "A aguardar confirmação") : ["ERRO", "ERRO_TECNICO", "RESULTADO_DESCONHECIDO"].includes(response.state) ? txt("error", "Erro") : txt("available", "Disponível");
    log.scrollTop = log.scrollHeight;
  }

  async function perform(task) {
    if (busy) return;
    busy = true;
    root.setAttribute("aria-busy", "true");
    statusLabel.textContent = txt("analyzing", "A analisar");
    try { await task(); }
    catch (error) { add(error.message || "Falha de comunicação.", "error"); statusLabel.textContent = txt("error", "Erro"); }
    finally { busy = false; root.removeAttribute("aria-busy"); }
  }

  function confirm(cancel) {
    perform(async () => {
      statusLabel.textContent = cancel ? txt("analyzing", "A cancelar") : txt("executing", "A executar");
      const response = await api("confirm", {confirmation:pending, cancel});
      pending = "";
      display(response);
      session = await api("status");
      renderStatus();
    });
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    if (pending) { add("Confirme ou cancele a operação pendente.", "answer"); return; }
    const params = Object.fromEntries(new FormData(fields.closest("form")));
    delete params.message;
    const text = message.value.trim();
    if (!text && !activeCapability) return;
    perform(async () => {
      add(text, "user");
      display(await api("ask", {message:text, capability:activeCapability || null, params}));
    });
  });
  message.addEventListener("input", () => {
    if (activeCapability && !pending) {activeCapability = ""; fields.replaceChildren();}
  });
  root.querySelector(".adam-reset").addEventListener("click", () => {
    if (pending) {confirm(true); return;}
    activeCapability = "";
    message.value = "";
    fields.replaceChildren();
    options.replaceChildren();
    log.replaceChildren();
  });
  root.querySelector(".adam-save").addEventListener("click", () => perform(async () => {
    const next = Object.fromEntries(["enabled","execution","preventive"].map(name =>
      [name, settings.querySelector("[name=" + name + "]").checked]));
    display(await api("settings", next));
    session = await api("status");
    renderStatus();
  }));
  function open(value) {
    panel.hidden = !value;
    toggle.setAttribute("aria-expanded", String(value));
    if (value) root.querySelector(".adam-close").focus();
    else toggle.focus();
  }
  toggle.addEventListener("click", () => open(panel.hidden));
  root.querySelector(".adam-close").addEventListener("click", () => open(false));
  root.addEventListener("keydown", event => {
    if (event.key === "Escape" && !panel.hidden) open(false);
  });

  api("status").then(data => {
    session = data;
    renderStatus();
    if (session.available && session.capabilities.some(c => c.key === "configuration.check")) {
      api("preventive", {}).then(response => {
        if (response.state === "INCONCLUSIVO" || response.state === "CONFIGURACAO_INCOMPLETA") display(response);
      }).catch(() => {});
    }

  }).catch(() => {root.hidden = true;});
})();
