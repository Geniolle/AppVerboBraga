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
  const voiceButton = root.querySelector(".adam-voice");
  const voiceNote = root.querySelector(".adam-voice-note");
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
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
  // Preenchimento em curso: a resposta seguinte pertence a esta pergunta.
  let fillingDraft = "";
  let questionControls = null;
  const MESSAGE_LENGTH = message.maxLength;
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

  // Voz: o browser passa a fala a texto. O Adam só recebe o texto, depois de a pessoa o enviar.
  function renderVoice(note = "") {
    const listening = Boolean(recognition);
    const offered = Boolean(session.voice && SpeechRecognition);
    const label = listening ? txt("voice_stop", "Parar de ouvir") : txt("voice_start", "Falar");
    voiceButton.hidden = voiceNote.hidden = !offered;
    voiceButton.setAttribute("aria-pressed", String(listening));
    voiceButton.setAttribute("aria-label", label);
    voiceButton.title = label;
    voiceNote.textContent = note || (listening ? txt("voice_listening", "A ouvir…")
      : txt("voice_notice", "Ao usar o microfone, o browser pode enviar o áudio à Google, à Apple ou a outro fornecedor."));
  }

  function stopVoice() {
    if (!recognition) return;
    const current = recognition;
    recognition = null;
    current.abort();
    renderVoice();
  }

  function startVoice() {
    const current = new SpeechRecognition();
    // O Adam lê português: usa a variante do browser (pt-BR, pt-PT) quando existe.
    current.lang = /^pt/i.test(navigator.language) ? navigator.language : "pt-PT";
    current.interimResults = true;
    const before = activeCapability ? "" : message.value.trim();
    let problem = "";
    current.addEventListener("result", event => {
      if (recognition !== current) return;
      const spoken = Array.from(event.results, item => item[0].transcript.trim()).join(" ");
      message.value = (before + " " + spoken).trim().slice(0, message.maxLength);
      message.dispatchEvent(new Event("input"));
      message.scrollLeft = message.scrollWidth;
    });
    current.addEventListener("error", event => {
      problem = ["not-allowed", "audio-capture"].includes(event.error)
        ? txt("voice_blocked", "Sem acesso ao microfone. Autorize-o nas definições do browser.")
        : event.error === "no-speech" ? txt("voice_silence", "Não ouvi nada. Tente de novo.")
        : txt("voice_error", "Não foi possível usar a voz neste browser. Escreva a pergunta.");
    });
    current.addEventListener("end", () => {
      if (recognition !== current) return;
      recognition = null;
      renderVoice(problem);
    });
    recognition = current;
    renderVoice();
    current.start();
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
    stopVoice();
    renderVoice();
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
    for (const name of ["enabled", "execution", "preventive", "voice", "fill_records"]) {
      settings.querySelector("[name=" + name + "]").checked = Boolean(session.settings?.[name]);
    }
  }

  // Rótulos e listas vêm do servidor, os mesmos do app.
  async function loadFields(capability, fields, department = "") {
    return (await api("form?" + new URLSearchParams({capability, fields: fields.join(","), department}))).fields;
  }

  function fillOptions(select, definition, query = "") {
    const wanted = foldText(query);
    const choice = (value, text) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = text;
      return option;
    };
    select.replaceChildren(choice("", definition.prompt), ...definition.options
      .filter(item => !wanted || foldText(item.label).includes(wanted))
      .map(item => choice(item.value, item.label)));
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
    let definitions = [];
    if (fields.length) {
      loadingCapability = true;
      try { definitions = await loadFields(cap.key, fields); }
      catch (error) { add(error.message || "Não foi possível carregar as listas.", "error"); return; }
      finally { loadingCapability = false; }
    }
    picker.open = false;
    activeCapability = cap.key;
    activeFields = document.createElement("div");
    activeFields.className = "adam-fields";
    activeUserTurn = turn ? null : add(cap.label, "user");
    message.value = cap.label;
    for (const definition of definitions) {
      const label = document.createElement("label");
      label.textContent = definition.label;
      const isList = definition.type === "list";
      const input = document.createElement(isList ? "select" : "input");
      input.name = definition.name;
      if (isList) {
        fillOptions(input, definition);
        if (definition.options.length > 8) {
          const search = document.createElement("input");
          search.type = "search";
          search.placeholder = "Pesquisar";
          search.setAttribute("aria-label", "Pesquisar " + definition.label);
          search.addEventListener("input", () => fillOptions(input, definition, search.value));
          label.append(search);
        }
      } else input.maxLength = definition.max_length;
      input.required = true;
      if (definition.name === "menu") input.value = new URLSearchParams(location.search).get("menu") || "";
      label.append(input);
      activeFields.append(label);
    }
    if (definitions.some(item => item.refresh)) {
      const userSelect = activeFields.querySelector('select[name="user"]');
      const departmentSelect = activeFields.querySelector('select[name="department"]');
      const fillMembers = async department => {
        const [people] = await loadFields(cap.key, ["user"], department);
        fillOptions(userSelect, people);
      };
      const refresh = department => fillMembers(department)
        .catch(error => add(error.message || "Não foi possível carregar os colaboradores.", "error"));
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
        refresh(conversationDepartment);
      } else {
        departmentSelect.addEventListener("change", () => {
          if (departmentSelect.value) refresh(departmentSelect.value);
          else fillOptions(userSelect, definitions.find(item => item.name === "user"));
        });
      }
    }
    const first = activeFields.querySelector("input[name], select[name]");
    if (first) {
      const prompt = turn || add(txt("complete_fields", "Preencha os dados para") + " " + cap.label + ".", "answer");
      prompt.append(activeFields);
      first.focus();
    }
    else form.requestSubmit();
  }

  //###################################################################################
  // PREENCHER UM REGISTO: o servidor pergunta um campo de cada vez; o formulário abre no fim, sem gravar.
  //###################################################################################
  function endQuestion() {
    questionControls?.remove();
    questionControls = null;
    fillingDraft = "";
    message.maxLength = MESSAGE_LENGTH;
  }

  function replyToQuestion(text) {
    if (busy || pending) return;
    const draft = fillingDraft;
    endQuestion();
    message.value = "";
    add(text, "user");
    perform(async () => {
      try {
        display(await api("ask", {message: text, draft}));
      } catch (error) {
        // Falha de rede: a pergunta continua em curso e a resposta volta ao campo.
        fillingDraft = draft;
        message.maxLength = Math.max(MESSAGE_LENGTH, text.length);
        message.value = text;
        throw error;
      }
    });
  }

  function showQuestion(question, turn) {
    fillingDraft = question.id;
    message.maxLength = question.max_length;
    questionControls = document.createElement("div");
    questionControls.className = "adam-question";
    const answers = document.createElement("div");
    answers.className = "adam-options";
    if (question.options.length > 12) {
      const definition = {prompt: txt("choose", "Escolha uma opção"), options: question.options.map(item => ({value: item, label: item}))};
      const select = document.createElement("select");
      select.setAttribute("aria-label", turn.textContent);
      select.setAttribute("data-appgenesis-keep-order", "");
      fillOptions(select, definition);
      const filter = document.createElement("input");
      filter.type = "search";
      filter.placeholder = txt("search", "Pesquisar");
      filter.setAttribute("aria-label", txt("search", "Pesquisar"));
      filter.addEventListener("input", () => fillOptions(select, definition, filter.value));
      select.addEventListener("change", () => { if (select.value) replyToQuestion(select.value); });
      answers.append(filter, select);
    } else {
      for (const option of question.options) answers.append(button(option, () => replyToQuestion(option)));
    }
    const commands = document.createElement("div");
    commands.className = "adam-options adam-question-commands";
    for (const command of question.commands) commands.append(button(command, () => replyToQuestion(command)));
    questionControls.append(answers, commands);
    turn.append(questionControls);
    message.focus();
  }

  // Os valores passam pela memória deste separador, nunca pelo endereço. A página lê-os uma vez e apaga-os.
  function openFilledForm(draft) {
    try {
      sessionStorage.setItem("adamFormDraftV1", JSON.stringify(draft));
    } catch (error) {
      add(txt("fill_error", "Este browser não deixou passar os dados ao formulário. Preencha-o no menu."), "error");
      return;
    }
    location.assign("/users/new?" + new URLSearchParams({menu: draft.menu, dynamic_process_section: draft.tab}));
  }

  function display(response) {
    const contextRow = (response.evidence || []).find(item => item && item.department);
    if (contextRow) conversationDepartment = contextRow.department;
    const turn = add(response.message, response.state === "VALIDADO" || response.state === "CONCLUIDO" ? "success" : "answer");
    // Na confirmação o resumo já está no cartão de campos: não repetir.
    if (response.lines && response.lines.length && response.state !== "AGUARDANDO_CONFIRMACAO") {
      const container = document.createElement("div");
      container.className = "adam-evidence-lines";
      for (const line of response.lines) {
        const row = document.createElement("p");
        line.forEach((item, index) => {
          if (index) row.append(" · ");
          const label = document.createElement("strong");
          label.textContent = item.label + ": ";
          row.append(label, item.value);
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
    if (response.question) showQuestion(response.question, turn);
    if (response.open_form) openFilledForm(response.open_form);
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
    stopVoice();
    if (pending) { add("Confirme ou cancele a operação pendente.", "answer"); return; }
    if (fillingDraft && !activeCapability) {
      if (message.value.trim()) replyToQuestion(message.value.trim());
      return;
    }
    if (fillingDraft) endQuestion();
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
  // Parar à mão deixa o browser entregar as últimas palavras.
  voiceButton.addEventListener("click", () => recognition ? recognition.stop() : startVoice());
  root.querySelector(".adam-reset").addEventListener("click", () => {
    stopVoice();
    if (pending) {confirm(true); return;}
    // O servidor também esquece o pedido em curso; a resposta não interessa.
    api("ask", {message:"cancelar", capability:null, params:{}, ...(fillingDraft ? {draft: fillingDraft} : {})}).catch(() => {});
    endQuestion();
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
      const next = Object.fromEntries(["enabled","execution","preventive","voice","fill_records"].map(name =>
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
    if (!value) stopVoice();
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
