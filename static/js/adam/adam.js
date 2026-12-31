(() => {
  "use strict";
  const root = document.getElementById("adam-widget");
  if (!root) return;
  const panel = root.querySelector(".adam-panel");
  const toggle = root.querySelector(".adam-toggle");
  const form = root.querySelector(".adam-compose");
  const message = root.querySelector(".adam-message");
  const capabilities = root.querySelector(".adam-capabilities");
  const picker = root.querySelector(".adam-picker");
  const search = root.querySelector(".adam-search");
  const thread = root.querySelector(".adam-thread");
  const log = root.querySelector(".adam-log");
  const settingsCard = document.getElementById("adam-settings-card");
  const settings = settingsCard?.querySelector(".adam-settings");
  const settingsStatus = settings?.querySelector(".adam-settings-status");
  const statusLabel = root.querySelector(".adam-status");
  let session = null;
  let activeCapability = "";
  let lastQuestion = "";
  let activeFields = null;
  let conversationDepartment = "";
  let activeUserTurn = null;
  let loadingCapability = false;
  let pending = "";
  let pendingActions = null;
  let busy = false;
  const txt = (key, fallback) => session?.strings?.[key] || fallback;
  const foldText = value => String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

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
    const turn = document.createElement("article");
    turn.className = "adam-turn " + (kind === "user" ? "adam-user-turn" : "adam-assistant-turn");
    const row = document.createElement("p");
    row.className = "adam-entry adam-" + kind;
    row.textContent = text;
    turn.append(row);
    log.append(turn);
    thread.scrollTop = thread.scrollHeight;
    return turn;
  }

  function button(label, action) {
    const element = document.createElement("button");
    element.type = "button";
    element.textContent = label;
    element.addEventListener("click", action);
    return element;
  }

  function translate(element) {
    for (const item of element.querySelectorAll("[data-adam-text]")) {
      item.textContent = txt(item.dataset.adamText, item.textContent);
    }
  }

  function renderCapabilities() {
    capabilities.replaceChildren();
    const normalize = value => String(value).normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
    const query = normalize(search.value.trim());
    const pageMenu = new URLSearchParams(location.search).get("menu");
    const relevant = cap => cap.permission?.menu === pageMenu || (pageMenu && cap.fields.includes("menu"));
    const ordered = [...session.capabilities].sort((a,b) => Number(Boolean(relevant(b))) - Number(Boolean(relevant(a))));
    const processActions = ["user.assign_department", "user.remove_department"];
    const departmentActions = ordered.filter(item => item.key.startsWith("department.") || processActions.includes(item.key));
    if (!query && departmentActions.length) {
      capabilities.append(button(txt("process_department", "Gestão Departamental"), () => renderProcessGroup(departmentActions)));
    }
    const flat = ordered.filter(item => (query || !departmentActions.includes(item)) && normalize(item.label).includes(query));
    for (const cap of flat) {
      capabilities.append(button(cap.label, () => selectCapability(cap)));
    }
    if (!capabilities.childElementCount) {
      capabilities.textContent = txt("no_actions", "Nenhuma ação encontrada.");
    }
  }

  function renderProcessGroup(items) {
    capabilities.replaceChildren();
    capabilities.append(button("← " + txt("back", "Voltar"), renderCapabilities));
    const sorted = [...items].sort((a, b) => a.label.localeCompare(b.label, "pt", {sensitivity: "base"}));
    for (const cap of sorted) {
      capabilities.append(button(cap.label, () => selectCapability(cap)));
    }
  }

  function showPicker() {
    picker.open = true;
    search.value = "";
    renderCapabilities();
    search.focus();
  }

  // Campos enviados viram linhas de texto na própria conversa, como as evidências (sem caixa).
  function freezeFields(fields) {
    const parts = [];
    for (const item of fields.querySelectorAll("label, .adam-field-fixed")) {
      if (item.classList.contains("adam-field-fixed")) {
        parts.push(["Departamento", item.querySelector(".adam-field-value")?.textContent || ""]);
        continue;
      }
      const control = item.querySelector("input[name], select[name]");
      if (!control) continue;
      const name = item.firstChild?.textContent?.trim() || control.name;
      parts.push([name, control.tagName === "SELECT" ? (control.selectedOptions[0]?.text || "") : control.value]);
    }
    const container = document.createElement("div");
    container.className = "adam-evidence-lines";
    const row = document.createElement("p");
    parts.forEach(([name, value], index) => {
      if (index) row.append(" · ");
      const label = document.createElement("strong");
      label.textContent = name + ": ";
      row.append(label, value);
    });
    container.append(row);
    fields.replaceWith(container);
  }

  function renderStatus() {
    root.hidden = !session.available;
    translate(root);
    toggle.setAttribute("aria-label", txt("open", "Abrir Adam"));
    root.querySelector(".adam-close").setAttribute("aria-label", txt("close", "Fechar Adam"));
    message.placeholder = txt("prompt", "O que pretende fazer?");
    search.placeholder = txt("search_actions", "Pesquisar ação");
    renderCapabilities();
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

  function renderSettings() {
    if (!settings) return;
    translate(settingsCard);
    settings.querySelector("fieldset").disabled = !session.can_administer;
    for (const name of ["enabled", "execution", "preventive"]) {
      settings.querySelector("[name=" + name + "]").checked = Boolean(session.settings?.[name]);
    }
  }

  // only: campos que ainda faltam, quando o Adam já percebeu os restantes na frase.
  async function selectCapability(cap, turn = null, only = null) {
    const fields = only || cap.fields;
    if (busy || pending || loadingCapability) return;
    if (activeFields && !turn) {
      activeUserTurn?.remove();
      activeUserTurn = null;
      activeFields.remove();
      activeFields = null;
    }
    let collaborators = [];
    let departmentOptions = [];
    let roleOptions = [];
    const roleList = fields.includes("role") && (cap.key === "user.assign_department" || cap.key === "user.remove_department");
    const membersByDepartment = cap.key === "user.remove_department" && fields.includes("user") && fields.includes("department");
    if (fields.includes("user") || fields.includes("department") || roleList) {
      loadingCapability = true;
      try {
        if (fields.includes("user") && !membersByDepartment) collaborators = (await api("collaborators" + (cap.key === "authorization.diagnose" ? "?scope=diagnostico" : ""))).collaborators || [];
        if (fields.includes("department")) {
          const withInactive = ["department.set_status", "department.update_description", "department.memberships", "user.remove_department"].includes(cap.key);
          const query = cap.key === "department.delete" ? "?only_inactive=1" : (withInactive ? "?include_inactive=1" : "");
          departmentOptions = (await api("departments" + query)).departments || [];
        }
        if (roleList) roleOptions = (await api("roles")).roles || [];
      } catch (error) {
        add(error.message || "Não foi possível carregar as listas.", "error");
        loadingCapability = false;
        return;
      }
      loadingCapability = false;
    }
    picker.open = false;
    activeCapability = cap.key;
    activeFields = document.createElement("div");
    activeFields.className = "adam-fields";
    activeUserTurn = turn ? null : add(cap.label, "user");
    message.value = cap.label;
    for (const field of fields) {
      const label = document.createElement("label");
      label.textContent = {name:"Nome", department:"Departamento", email:"Email", phone:"Telefone", role:"Cargo", function:"Função", field:"Campo", record:"ID do registo", module:"Módulo", value:"Opção", description:"Descrição", status:"Estado", request:"Request", list:"Lista", trigger:"Campo acionador", tab:"Cabeçalho", topic:"Assunto", profile:"Perfil de autorização",
        user:"Colaborador", menu:"Menu"}[field] || field;
      const statusList = field === "status" && cap.key === "department.set_status";
      const isList = field === "user" || field === "department" || statusList || (field === "role" && roleList);
      const input = isList ? document.createElement("select") : document.createElement("input");
      input.name = field;
      if (isList) {
        const items = field === "user"
          ? collaborators.map(item => ({value: "#" + item.id, label: item.label}))
          : field === "role"
            ? roleOptions.map(item => ({value: item.label, label: item.label}))
            : statusList
              ? [{value: "Ativo", label: "Ativo"}, {value: "Inativo", label: "Inativo"}]
              : departmentOptions.map(item => ({value: item.label, label: item.label}));
        const emptyText = field === "user"
          ? (collaborators.length ? "Escolha um colaborador" : "Nenhum colaborador disponível")
          : field === "role"
            ? (roleOptions.length ? "Escolha um cargo" : "Nenhum cargo disponível")
            : statusList
              ? "Escolha ativo ou inativo"
              : (departmentOptions.length ? "Escolha um departamento" : "Nenhum departamento disponível");
        const fillOptions = (query = "") => {
          const wanted = foldText(query);
          const placeholder = document.createElement("option");
          placeholder.value = "";
          placeholder.textContent = emptyText;
          const matches = items.filter(item => !wanted || foldText(item.label).includes(wanted));
          input.replaceChildren(placeholder, ...matches.map(item => {
            const option = document.createElement("option");
            option.value = item.value;
            option.textContent = item.label;
            return option;
          }));
        };
        fillOptions();
        if (items.length > 8) {
          const search = document.createElement("input");
          search.type = "search";
          search.placeholder = "Pesquisar";
          search.setAttribute("aria-label", "Pesquisar " + label.firstChild.textContent);
          search.addEventListener("input", () => fillOptions(search.value));
          label.append(search);
        }
      } else input.maxLength = 300;
      input.required = true;
      if (field === "menu") input.value = new URLSearchParams(location.search).get("menu") || "";
      label.append(input);
      activeFields.append(label);
    }
    if (membersByDepartment) {
      const userSelect = activeFields.querySelector('select[name="user"]');
      let departmentSelect = activeFields.querySelector('select[name="department"]');
      const fromConversation = conversationDepartment && [...departmentSelect.options].some(option => option.value === conversationDepartment);
      if (fromConversation) {
        // Departamento vindo da conversa: fixo, não editável; o valor segue no envio.
        const label = departmentSelect.closest("label");
        const fixed = document.createElement("div");
        fixed.className = "adam-field-fixed";
        fixed.textContent = "Departamento";
        const shown = document.createElement("span");
        shown.className = "adam-field-value";
        shown.textContent = conversationDepartment;
        const hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.name = "department";
        hidden.value = conversationDepartment;
        fixed.append(shown, hidden);
        label.replaceWith(fixed);
        departmentSelect = { value: conversationDepartment, addEventListener() {} };
      }
      const fillMembers = async () => {
        userSelect.replaceChildren();
        const placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = departmentSelect.value ? "Escolha um colaborador" : "Escolha primeiro um departamento";
        userSelect.append(placeholder);
        if (!departmentSelect.value) return;
        const members = (await api("collaborators?department=" + encodeURIComponent(departmentSelect.value))).collaborators || [];
        for (const item of members) {
          const option = document.createElement("option");
          option.value = "#" + item.id;
          option.textContent = item.label;
          userSelect.append(option);
        }
        if (!members.length) placeholder.textContent = "Nenhum colaborador com vínculo neste departamento";
      };
      departmentSelect.addEventListener("change", () => fillMembers().catch(error => add(error.message || "Não foi possível carregar os colaboradores.", "error")));
      fillMembers();
    }
    const first = activeFields.querySelector("input[name], select[name]");
    if (first) {
      const prompt = turn || add(txt("complete_fields", "Preencha os dados para") + " " + cap.label + ".", "answer");
      prompt.append(activeFields);
      first.focus();
    }
    else form.requestSubmit();
  }

  function display(response) {
    const contextRow = (response.evidence || []).find(item => item && item.department);
    if (contextRow) conversationDepartment = contextRow.department;
    const turn = add(response.message, response.state === "VALIDADO" || response.state === "CONCLUIDO" ? "success" : "answer");
    // Na confirmação o resumo já está no cartão de campos: não repetir.
    if (response.evidence && response.evidence.length && response.state !== "AGUARDANDO_CONFIRMACAO") {
      const container = document.createElement("div");
      container.className = "adam-evidence-lines";
      const names = {name:"Nome", department:"Departamento", role:"Cargo", function:"Função",
        status:"Estado", user:"Utilizador", active:"Ativo", memberships:"Vínculos", effective_functions:"Funções efetivas",
        menu:"Menu", visible:"Visível", actions:"Ações", hidden_tabs:"Abas ocultas", profile:"Perfil",
        origin:"Origem", profiles:"Perfis", member:"Pessoa", people:"Pessoas", leaders:"Líderes",
        authorization_profiles:"Perfis de autorização", configured_fields:"Campos configurados", conditions:"Condições",
        field:"Campo", configured_visible:"Visibilidade", tab_hidden:"Aba oculta", manual_users:"Utilizadores manuais",
        tab:"Aba", tabs:"Abas", required:"Obrigatórios", optional:"Opcionais", repeated:"Pode repetir", automatic:"Automáticos",
        view_only:"Só leitura", change:"Alterar", remove:"Eliminar"};
      const present = value => Array.isArray(value) ? value.map(present).join(" · ") || "—" :
        typeof value === "boolean" ? (value ? "Sim" : "Não") : value && typeof value === "object" ?
        Object.entries(value).map(([k,v]) => (names[k] || k) + ": " + present(v)).join(" · ") : String(value ?? "—");
      for (const evidence of response.evidence) {
        const row = document.createElement("p");
        Object.entries(evidence).forEach(([k,v], index) => {
          if (index) row.append(" · ");
          const label = document.createElement("strong");
          label.textContent = (names[k] || k) + ": ";
          row.append(label, present(v));
        });
        container.append(row);
      }
      turn.append(container);
    }
    if (response.steps) {
      const title = document.createElement("strong");
      title.textContent = response.steps.title;
      const list = document.createElement("ol");
      for (const step of response.steps.items) {
        const item = document.createElement("li");
        const label = document.createElement("strong");
        label.textContent = step.label + ": ";
        item.append(label, step.text);
        list.append(item);
      }
      const block = document.createElement("div");
      block.className = "adam-steps";
      block.append(title, list);
      turn.append(block);
    }
    const options = document.createElement("div");
    options.className = "adam-options";
    turn.append(options);
    const available = response.capabilities || [];
    const question = lastQuestion;
    for (const cap of available.slice(0, 6)) options.append(button(cap.label, () => {
      if (!response.suggested) {selectCapability(cap); return;}
      // Sugestão escolhida: reenvia a frase, que já traz os nomes.
      if (pending || busy) return;
      options.remove();
      add(cap.label, "user");
      perform(async () => display(await api("ask", {message: question, capability: cap.key, params: {}, suggested: true})));
    }));
    if (available.length > 6 || response.suggested) options.append(button(txt("browse_actions", "Ver ações disponíveis"), showPicker));
    if (response.fields && response.capability) {
      const cap = session.capabilities.find(item => item.key === response.capability);
      if (cap) {
        busy = false;
        selectCapability(cap, turn, response.fields);
      }
    }
    if (response.options) {
      for (const choice of response.options) options.append(button(choice, () => {
        if (response.capability && response.option_field) {
          // O servidor guarda o resto do pedido: basta enviar a escolha.
          if (pending || busy) return;
          options.remove();
          add(choice, "user");
          perform(async () => display(await api("ask", {
            message: choice, capability: response.capability, params: {[response.option_field]: choice}
          })));
          return;
        }
        const inputs = Array.from(activeFields?.querySelectorAll("input[name]") || []);
        const input = inputs.find(element => element.name === response.option_field) || (inputs.length === 1 ? inputs[0] : null);
        if (input) {input.value = choice; input.focus();}
        else add("Seleção: " + choice, "answer");
      }));
    }
    if (response.confirmation) {
      pending = response.confirmation;
      pendingActions = document.createElement("div");
      pendingActions.className = "adam-confirm-actions";
      pendingActions.append(button(txt("confirm", "Confirmar"), () => confirm(false)), button(txt("cancel", "Cancelar"), () => confirm(true)));
      turn.append(pendingActions);
    }
    statusLabel.textContent = pending ? txt("waiting", "A aguardar confirmação") : ["ERRO", "ERRO_TECNICO", "RESULTADO_DESCONHECIDO"].includes(response.state) ? txt("error", "Erro") : txt("available", "Disponível");
    thread.scrollTop = thread.scrollHeight;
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
    if (!pending) return;
    // Retira os botões já usados: um segundo clique enviaria confirmação vazia (422).
    pendingActions?.remove();
    pendingActions = null;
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
    const inputs = Array.from(activeFields?.querySelectorAll("input[name], select[name]") || []);
    const missing = inputs.find(input => input.required && !input.value.trim());
    if (missing) {missing.focus(); return;}
    const params = Object.fromEntries(inputs.map(input => [input.name, input.value]));
    if (activeFields) freezeFields(activeFields);
    const text = message.value.trim();
    if (!text && !activeCapability) return;
    const capability = activeCapability || null;
    const userTurn = activeUserTurn;
    perform(async () => {
      if (!userTurn) add(text, "user");
      activeUserTurn = null;
      message.value = "";
      activeCapability = "";
      activeFields = null;
      lastQuestion = text;
      const response = await api("ask", {message:text, capability, params});
      display(response);
      // Duas perguntas na mesma frase: uma resposta para cada uma.
      for (const next of response.more || []) display(next);
    });
  });
  message.addEventListener("input", () => {
    if (activeCapability && !pending) {
      activeUserTurn?.remove();
      activeUserTurn = null;
      activeCapability = "";
      activeFields?.remove();
      activeFields = null;
    }
  });
  root.querySelector(".adam-reset").addEventListener("click", () => {
    if (pending) {confirm(true); return;}
    // O servidor também esquece o pedido em curso; a resposta não interessa.
    api("ask", {message:"cancelar", capability:null, params:{}}).catch(() => {});
    activeCapability = "";
    activeFields = null;
    activeUserTurn = null;
    conversationDepartment = "";
    message.value = "";
    const welcome = document.createElement("article");
    welcome.className = "adam-turn adam-assistant-turn adam-welcome";
    const greeting = document.createElement("p");
    greeting.className = "adam-entry adam-answer";
    greeting.textContent = txt("welcome", "Olá! Em que posso ajudar?");
    welcome.append(greeting);
    log.replaceChildren(welcome);
    picker.open = false;
    root.querySelector(".adam-history").open = false;
    message.focus();
  });
  search.addEventListener("input", renderCapabilities);
  const historyPanel = root.querySelector(".adam-history");
  for (const detail of [picker, historyPanel]) {
    detail.addEventListener("toggle", () => {
      if (detail.open) {
        (detail === picker ? historyPanel : picker).open = false;
      }
    });
  }

  if (settings) {
    settings.addEventListener("submit", async event => {
      event.preventDefault();
      if (!session?.can_administer || settings.querySelector("fieldset").disabled) return;
      const fieldset = settings.querySelector("fieldset");
      const next = Object.fromEntries(["enabled","execution","preventive"].map(name =>
        [name, settings.querySelector("[name=" + name + "]").checked]));
      fieldset.disabled = true;
      settingsStatus.textContent = txt("executing", "A executar");
      settingsStatus.dataset.error = "false";
      try {
        const response = await api("settings", next);
        session = await api("status");
        renderStatus();
        renderSettings();
        settingsStatus.textContent = response.message;
        settingsStatus.dataset.error = String(response.state !== "VALIDADO");
        if (response.state === "VALIDADO" && session.settings.preventive) runPreventive();
      } catch (error) {
        settingsStatus.textContent = error.message || txt("error", "Erro");
        settingsStatus.dataset.error = "true";
        fieldset.disabled = false;
      }
    });
  }
  function open(value) {
    panel.hidden = !value;
    root.classList.toggle("is-open", value);
    toggle.setAttribute("aria-expanded", String(value));
    if (value) root.querySelector(".adam-close").focus();
    else toggle.focus();
  }
  toggle.addEventListener("click", () => open(panel.hidden));
  root.querySelector(".adam-close").addEventListener("click", () => open(false));
  root.addEventListener("keydown", event => {
    if (event.key === "Escape" && !panel.hidden) open(false);
  });

  function runPreventive() {
    if (session.available && session.settings?.preventive && session.capabilities.some(c => c.key === "configuration.check")) {
      api("preventive", {}).then(response => {
        if (response.state === "INCONCLUSIVO" || response.state === "CONFIGURACAO_INCOMPLETA") display(response);
      }).catch(() => {});
    }
  }

  api("status").then(data => {
    session = data;
    renderStatus();
    renderSettings();
    runPreventive();
  }).catch(() => {
    root.hidden = true;
    if (settingsStatus) {
      settingsStatus.textContent = "Não foi possível consultar a configuração do Adam.";
      settingsStatus.dataset.error = "true";
    }
  });
})();
