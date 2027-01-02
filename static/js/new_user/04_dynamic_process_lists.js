// new_user/04_dynamic_process_lists.js: Processo dinamico: historico, listas, editor de linhas.
// Scripts classicos com escopo global partilhado; carregar pela ordem de templates/new_user.html.

// Confirmacao de eliminar dentro da pagina (o confirm nativo e cancelado no browser integrado).
function confirmDynamicProcessDeleteV1(message) {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "appgenesis-confirm-overlay-v1";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    const dialog = document.createElement("div");
    dialog.className = "appgenesis-confirm-dialog-v1";
    const titleEl = document.createElement("h3");
    titleEl.className = "appgenesis-confirm-title-v1";
    titleEl.textContent = "Eliminar";
    const messageEl = document.createElement("p");
    messageEl.className = "appgenesis-confirm-message-v1";
    messageEl.textContent = message;
    const actionsEl = document.createElement("div");
    actionsEl.className = "appgenesis-confirm-actions-v1";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "appgenesis-confirm-cancel-v1";
    cancelBtn.textContent = "Cancelar";
    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.className = "appgenesis-confirm-action-v1 appgenesis-confirm-action-danger-v1";
    confirmBtn.textContent = "Eliminar";
    actionsEl.append(cancelBtn, confirmBtn);
    dialog.append(titleEl, messageEl, actionsEl);
    overlay.appendChild(dialog);

    function close(result) {
      document.removeEventListener("keydown", onKeydown);
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      resolve(result);
    }
    function onKeydown(event) {
      if (event.key === "Escape") close(false);
    }
    cancelBtn.addEventListener("click", () => close(false));
    confirmBtn.addEventListener("click", () => close(true));
    overlay.addEventListener("click", (event) => {
      if (event.target === overlay) close(false);
    });
    document.addEventListener("keydown", onKeydown);
    document.body.appendChild(overlay);
    confirmBtn.focus();
  });
}

function renderDynamicProcessHistoryV3(menuKey, sectionKey, sectionLabel, sectionFields, recordLabels) {
  if (
    !dynamicProcessHistoryBlockEl ||
    !dynamicProcessHistoryTableEl ||
    !dynamicProcessHistoryHeadEl ||
    !dynamicProcessHistoryBodyEl ||
    !dynamicProcessHistoryEmptyEl
  ) {
    return;
  }

  const cleanMenuKey = normalizeMenuKey(menuKey);
  const cleanSectionKey = String(sectionKey || "").trim();
  const historyRowsRaw = Array.isArray(menuProcessHistoryMap[cleanMenuKey])
    ? menuProcessHistoryMap[cleanMenuKey]
    : [];
  const historyRows = historyRowsRaw.filter((item) => item && typeof item === "object");
  const visibleRows = historyRows.filter((item) => {
    const rowSectionKey = String(item.section_key || "").trim();
    if (!cleanSectionKey) {
      return true;
    }
    if (!rowSectionKey) {
      return true;
    }
    return rowSectionKey === cleanSectionKey;
  });

  dynamicProcessHistoryHeadEl.innerHTML = "";
  dynamicProcessHistoryBodyEl.innerHTML = "";

  const normalizedFields = Array.isArray(sectionFields)
    ? sectionFields.filter((field) => field && typeof field === "object")
    : [];
  const tableFields = normalizedFields.filter((field) => String(field.key || "").trim());
  const showStateColumn = String(recordLabels.singular || "") === "departamento";

  if (!tableFields.length || !visibleRows.length) {
    dynamicProcessHistoryTableEl.style.display = "none";
    dynamicProcessHistoryEmptyEl.style.display = "";
    dynamicProcessHistoryEmptyEl.textContent = `Sem ${recordLabels.plural} criados.`;
    dynamicProcessHistoryBlockEl.style.display = "";
    if (dynamicProcessHistoryTitleEl) {
      dynamicProcessHistoryTitleEl.textContent = `Lista de ${recordLabels.plural} criados`;
    }
    return;
  }

  const headRowEl = document.createElement("tr");
  const createdHeadEl = document.createElement("th");
  createdHeadEl.textContent = "Criado em";
  headRowEl.appendChild(createdHeadEl);
  tableFields.forEach((field) => {
    const thEl = document.createElement("th");
    thEl.textContent = toSentenceCaseText(field.label || field.key);
    headRowEl.appendChild(thEl);
  });
  if (showStateColumn) {
    const stateHeadEl = document.createElement("th");
    stateHeadEl.textContent = "Estado";
    headRowEl.appendChild(stateHeadEl);
  }
  const actionsHeadEl = document.createElement("th");
  actionsHeadEl.textContent = "Ações";
  headRowEl.appendChild(actionsHeadEl);
  dynamicProcessHistoryHeadEl.appendChild(headRowEl);

  visibleRows.forEach((row) => {
    const trEl = document.createElement("tr");
    const rowRecordId = String(row.record_id || "").trim();

    const createdCellEl = document.createElement("td");
    createdCellEl.textContent = String(row.created_at || "-").trim() || "-";
    trEl.appendChild(createdCellEl);

    const values = row.values && typeof row.values === "object" ? row.values : {};
    tableFields.forEach((field) => {
      const fieldKey = normalizeMenuKey(field.key);
      const tdEl = document.createElement("td");
      const rawValue = String(values[fieldKey] || "").trim();
      if (normalizeProcessFieldType(field.fieldType) === "flag") {
        tdEl.textContent = isTruthyFlagValue(rawValue) ? "Sim" : "Não";
      } else {
        tdEl.textContent = rawValue || "-";
      }
      trEl.appendChild(tdEl);
    });
    if (showStateColumn) {
      const stateCellEl = document.createElement("td");
      const rawStateValue = normalizeLookupText(values.__estado || "");
      stateCellEl.textContent = rawStateValue === "inativo" ? "Inativo" : "Ativo";
      trEl.appendChild(stateCellEl);
    }

    const actionsCellEl = document.createElement("td");
    const actionsWrapEl = document.createElement("div");
    actionsWrapEl.className = "table-actions";

    const editBtnEl = document.createElement("button");
    editBtnEl.type = "button";
    editBtnEl.className = "table-icon-btn";
    editBtnEl.title = `Editar ${recordLabels.singular}`;
    editBtnEl.setAttribute("aria-label", `Editar ${recordLabels.singular}`);
    editBtnEl.innerHTML = "&#9998;";
    editBtnEl.disabled = !rowRecordId;
    editBtnEl.addEventListener("click", () => {
      if (!rowRecordId || !dynamicProcessEditFormEl) {
        return;
      }
      if (dynamicProcessHistoryActionInputEl) {
        dynamicProcessHistoryActionInputEl.value = "update";
      }
      if (dynamicProcessHistoryRecordIdInputEl) {
        dynamicProcessHistoryRecordIdInputEl.value = rowRecordId;
      }
      if (dynamicProcessSubmitBtnEl) {
        dynamicProcessSubmitBtnEl.textContent = "Guardar";
      }
      if (dynamicProcessCardEl) {
        dynamicProcessCardEl.classList.add("editing");
      }

      const values = row.values && typeof row.values === "object" ? row.values : {};
      tableFields.forEach((field) => {
        const fieldKey = normalizeMenuKey(field.key);
        if (!fieldKey) {
          return;
        }
        const inputName = `process_field__${fieldKey}`;
        const inputEl = dynamicProcessEditFormEl.querySelector(`[name="${inputName}"]`);
        if (!inputEl) {
          return;
        }
        const rawValue = String(values[fieldKey] || "").trim();
        if (inputEl.type === "checkbox") {
          const normalizedFlag = isTruthyFlagValue(rawValue);
          inputEl.checked = normalizedFlag;
          inputEl.dispatchEvent(new Event("input", { bubbles: true }));
          return;
        }
        let normalizedValue = rawValue;
        if (normalizeProcessFieldType(field.fieldType) === "date") {
          normalizedValue = normalizeDateInputValue(rawValue);
        }
        keepSavedDepartmentOptionV1(inputEl, normalizedValue);
        inputEl.value = normalizedValue;
        inputEl.dispatchEvent(new Event("input", { bubbles: true }));
      });
      if (showStateColumn) {
        const stateSelectEl = dynamicProcessEditFormEl.querySelector("[name='process_state']");
        if (stateSelectEl) {
          const rawStateValue = normalizeLookupText(values.__estado || "");
          stateSelectEl.value = rawStateValue === "inativo" ? "inativo" : "ativo";
        }
      }

      dynamicProcessEditFormEl.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    actionsWrapEl.appendChild(editBtnEl);

    const deleteBtnEl = document.createElement("button");
    deleteBtnEl.type = "button";
    deleteBtnEl.className = "table-icon-btn table-icon-btn-danger";
    deleteBtnEl.title = `Eliminar ${recordLabels.singular}`;
    deleteBtnEl.setAttribute("aria-label", `Eliminar ${recordLabels.singular}`);
    deleteBtnEl.innerHTML = "&#128465;";
    deleteBtnEl.disabled = !rowRecordId;
    deleteBtnEl.addEventListener("click", async () => {
      if (!rowRecordId || !dynamicProcessEditFormEl) {
        return;
      }
      if (!(await confirmDynamicProcessDeleteV1(`Deseja eliminar este ${recordLabels.singular}?`))) {
        return;
      }
      if (dynamicProcessHistoryActionInputEl) {
        dynamicProcessHistoryActionInputEl.value = "delete";
      }
      if (dynamicProcessHistoryRecordIdInputEl) {
        dynamicProcessHistoryRecordIdInputEl.value = rowRecordId;
      }
      dynamicProcessEditFormEl.submit();
    });
    actionsWrapEl.appendChild(deleteBtnEl);

    actionsCellEl.appendChild(actionsWrapEl);
    trEl.appendChild(actionsCellEl);

    dynamicProcessHistoryBodyEl.appendChild(trEl);
  });

  dynamicProcessHistoryTableEl.style.display = "";
  dynamicProcessHistoryEmptyEl.style.display = "none";
  dynamicProcessHistoryBlockEl.style.display = "";
  if (dynamicProcessHistoryTitleEl) {
    dynamicProcessHistoryTitleEl.textContent = `Lista de ${recordLabels.plural} criados`;
  }
}

function normalizeDynamicProcessRecordState(rawValue) {
  const cleanValue = normalizeLookupText(rawValue || "");
  if (
    cleanValue === "inativo" ||
    cleanValue === "inactive" ||
    cleanValue === "0" ||
    cleanValue === "false" ||
    cleanValue === "off"
  ) {
    return "inativo";
  }
  return "ativo";
}

function getDynamicProcessRecordState(row, layoutConfig) {
  // Registos de entidade trazem o estado do registo (ativo/inativo); usa-o antes do campo de valores.
  if (row && typeof row.state === "string" && row.state.trim()) {
    return normalizeDynamicProcessRecordState(row.state);
  }
  const values = row && row.values && typeof row.values === "object" ? row.values : {};
  const statusFieldKey = normalizeMenuKey(layoutConfig && layoutConfig.statusFieldKey || "__estado") || "__estado";
  return normalizeDynamicProcessRecordState(values[statusFieldKey]);
}

// Condicao de uma aba de consulta: um campo sim/nao grava "1"/"0" e configura-se "Sim"/"Não".
function matchesQueryTabValueV1(rawValue, expected) {
  const aliases = { "1": "sim", "true": "sim", "0": "nao", "false": "nao" };
  const norm = (value) => {
    const text = normalizeLookupText(value || "");
    return aliases[text] || text;
  };
  return norm(rawValue) === norm(expected);
}

// Aba de consulta: titulos proprios, colunas escolhidas e sem criar registos.
function applyQueryTabLayoutV1(layoutConfig, queryTab, label, processSetting) {
  // Badge do campo (Configuracao dos campos) tambem nas colunas da aba de consulta.
  const processOptions = Array.isArray(processSetting && processSetting.process_field_options)
    ? processSetting.process_field_options
    : [];
  const badgeRulesByKey = Object.fromEntries(processOptions
    .filter((option) => option && Array.isArray(option.list_badge_rules) && option.list_badge_rules.length)
    .map((option) => [String(option.key || "").trim().toLowerCase(), option.list_badge_rules]));
  const columns = queryTab.columns.map((key) => ({
    key, fieldKey: key, source: "field", sourceKind: "field", alwaysVisible: true,
    badgeRules: badgeRulesByKey[key] || []
  }));
  return {
    ...layoutConfig,
    ...(columns.length ? { columns, includeRemainingFields: false, showSystemColumn: false } : {}),
    activeTitle: `${label} ativos`,
    inactiveTitle: `${label} inativos`,
    emptyActiveMessage: `Sem registos em ${label}.`,
    emptyInactiveMessage: `Sem registos inativos em ${label}.`,
    createTitle: label,
    noCreate: true
  };
}

// Vista "os meus registos": como uma aba de consulta, mas com um so cartao (sem ativos/inativos).
function applyOwnRecordsLayoutV1(layoutConfig, label, processSetting) {
  return { ...applyQueryTabLayoutV1(layoutConfig, { columns: [] }, label, processSetting), activeTitle: label };
}

function splitDynamicProcessListRowsV2(rows, layoutConfig) {
  const normalizedRows = Array.isArray(rows) ? rows.filter((row) => row && typeof row === "object") : [];
  return normalizedRows.reduce((accumulator, row) => {
    // Registo vencido (data passada) vai sempre para os inativos, mesmo sem coluna Estado.
    if (row.expired) {
      accumulator.inactive.push(row);
      return accumulator;
    }
    // Regra por campo (ex.: Musicas com OBSOLETA = Sim vao para os inativos), mesmo sem estado do registo.
    if (layoutConfig && layoutConfig.inactiveFieldKey) {
      const fieldValue = String((row.values && row.values[layoutConfig.inactiveFieldKey]) || "").trim().toLowerCase();
      if (fieldValue === layoutConfig.inactiveFieldValue) {
        accumulator.inactive.push(row);
      } else {
        accumulator.active.push(row);
      }
      return accumulator;
    }
    if (!layoutConfig || !layoutConfig.stateEnabled) {
      accumulator.active.push(row);
      return accumulator;
    }
    if (getDynamicProcessRecordState(row, layoutConfig) === "inativo") {
      accumulator.inactive.push(row);
    } else {
      accumulator.active.push(row);
    }
    return accumulator;
  }, { active: [], inactive: [] });
}

function resetDynamicProcessListCardsV1() {
  [
    dynamicProcessActiveCardEl,
    dynamicProcessInactiveCardEl
  ].forEach((cardEl) => {
    if (cardEl) {
      cardEl.style.display = "none";
    }
  });
  [
    dynamicProcessActiveHeadEl,
    dynamicProcessActiveBodyEl,
    dynamicProcessInactiveHeadEl,
    dynamicProcessInactiveBodyEl
  ].forEach((sectionEl) => {
    if (sectionEl) {
      sectionEl.innerHTML = "";
    }
  });
  [
    dynamicProcessActiveEmptyEl,
    dynamicProcessInactiveEmptyEl
  ].forEach((emptyEl) => {
    if (emptyEl) {
      emptyEl.style.display = "none";
    }
  });
  [
    dynamicProcessActiveLimiterEl,
    dynamicProcessInactiveLimiterEl
  ].forEach((limiterEl) => {
    if (limiterEl) {
      // Nao apagar o conteudo: o controlador partilhado (process_shell) guarda referencias a estes elementos.
      limiterEl.style.display = "none";
    }
  });
}

// Nivel exibir no menu atual (marcador renderizado pelo servidor).
function isMenuReadOnlyV1() {
  return Boolean(document.querySelector(".access-no-editar"));
}

// Visualizar: bloqueia os campos (disabled) guardando o estado anterior; editar repoe-o.
function applyDynamicProcessViewLockV1(formEl, lock) {
  if (!formEl) {
    return;
  }
  formEl.querySelectorAll("input:not([type='hidden']), select, textarea").forEach((fieldEl) => {
    if (lock) {
      if (fieldEl.dataset.viewLockPrev === undefined) {
        fieldEl.dataset.viewLockPrev = fieldEl.disabled ? "1" : "0";
      }
      fieldEl.disabled = true;
      return;
    }
    if (fieldEl.dataset.viewLockPrev !== undefined) {
      fieldEl.disabled = fieldEl.dataset.viewLockPrev === "1";
      delete fieldEl.dataset.viewLockPrev;
    }
  });
}

// Criado por / Criado em sao do registo original: a copia comeca sem eles.
function copyRowWithoutSystemValuesV2(row) {
  const values = { ...(row && row.values) };
  ((row && row.system_keys) || []).forEach((key) => delete values[key]);
  return { ...row, values };
}

// Aviso do registo aberto, por baixo dos campos (texto calculado no servidor, ex.: porque aguarda o lider).
function setRecordNoticeV1(text) {
  const noticeEl = document.getElementById("dynamic-process-record-notice");
  if (noticeEl) {
    noticeEl.querySelector("span").textContent = text || "";
    noticeEl.hidden = !text;
  }
}

// Simular (escala recusada): o líder vê quem pode ocupar o lugar e clica num nome, que preenche a pessoa.
// Os nomes já passaram a avaliação da escala no servidor; o registo só grava pelo fluxo normal.
// A caixa do Simular fica logo abaixo do formulario, dentro do mesmo sitio visivel (linha inline).
// Chamada ao abrir o formulario inline: antes disso o formulario ainda esta no cartao escondido.
function placeSimulateBoxV1() {
  const boxEl = document.getElementById("dynamic-process-simulate");
  if (boxEl && dynamicProcessEditFormEl) {
    dynamicProcessEditFormEl.insertAdjacentElement("afterend", boxEl);
  }
}

function renderSimulateV1(row) {
  if (!dynamicProcessEditFormEl) {
    return;
  }
  let boxEl = document.getElementById("dynamic-process-simulate");
  if (!boxEl) {
    boxEl = document.createElement("div");
    boxEl.id = "dynamic-process-simulate";
    boxEl.className = "process-simulate-box-v1";
  }
  // A caixa so e colocada no sitio certo ao abrir o formulario inline (placeSimulateBoxV1).
  if (!boxEl.parentNode) {
    dynamicProcessEditFormEl.insertAdjacentElement("afterend", boxEl);
  }
  const simulate = row && row.simulate;
  boxEl.replaceChildren();
  boxEl.hidden = !simulate;
  if (!simulate) {
    return;
  }
  const listEl = document.createElement("div");
  listEl.className = "process-simulate-list-v1";
  const buttonEl = document.createElement("button");
  buttonEl.type = "button";
  buttonEl.className = "process-simulate-btn-v1";
  buttonEl.textContent = "Sugestão";
  buttonEl.addEventListener("click", async () => {
    const menuKey = document.getElementById("dynamic-process-menu-key").value;
    const query = new URLSearchParams({ menu_key: menuKey, record_id: String(row.record_id || "") });
    const response = await fetch(`/users/profile/scale-simulate?${query}`, { credentials: "same-origin" });
    const data = await response.json().catch(() => ({}));
    listEl.replaceChildren();
    if (!response.ok) {
      listEl.textContent = data.message || "Não foi possível simular.";
      return;
    }
    if (!data.names || !data.names.length) {
      listEl.textContent = "Ninguém disponível para este lugar.";
      return;
    }
    data.names.forEach((name) => {
      const optionEl = document.createElement("button");
      optionEl.type = "button";
      optionEl.className = "process-simulate-chip-v1";
      optionEl.textContent = name;
      optionEl.addEventListener("click", () => {
        const fieldEl = dynamicProcessEditFormEl.querySelector(`[name="process_field__${simulate.person_key}"]`);
        if (fieldEl) {
          fieldEl.value = name;
          fieldEl.dispatchEvent(new Event("change", { bubbles: true }));
        }
        listEl.replaceChildren();
      });
      listEl.appendChild(optionEl);
    });
  });
  boxEl.append(buttonEl, listEl);
}

function hasEditableProcessFieldV1(formEl) {
  // Nao usar offsetParent: grupos fechados escondem campos que continuam editaveis.
  // [data-multi-trigger]: lista de escolha multipla; os seus interruptores tem pointer-events none por estilo.
  return Array.from(formEl.querySelectorAll("input:not([type='hidden']), select, textarea, [data-multi-trigger]"))
    .some((fieldEl) => !fieldEl.disabled && !fieldEl.readOnly && window.getComputedStyle(fieldEl).pointerEvents !== "none");
}

function populateDynamicProcessListFormV5(sectionFields, row, layoutConfig, options) {
  if (!dynamicProcessEditFormEl) {
    return;
  }

  applyDynamicProcessViewLockV1(dynamicProcessEditFormEl, false);
  // Sem "Editar" nas acoes da aba, o registo abre so em visualizacao (a copia e um registo novo).
  const isViewOnly = Boolean(options && options.viewOnly)
    || (!(options && options.asCopy)
      && isListActionOffV1(layoutConfig, "editar"));
  dynamicProcessEditFormEl.classList.toggle("dynamic-process-view-only-v1", isViewOnly);
  if (dynamicProcessCardEl) {
    dynamicProcessCardEl.classList.toggle("dynamic-process-view-only-v1", isViewOnly);
  }

  dynamicProcessEditFormEl.reset();
  const values = row && row.values && typeof row.values === "object" ? row.values : {};
  // Valores gravados do registo: base da regra "so leitura" (applyProcessReadonlyRulesV3).
  dynamicProcessEditFormEl.savedValuesV1 = values;
  if (dynamicProcessHistoryActionInputEl) {
    dynamicProcessHistoryActionInputEl.value = "update";
  }
  if (dynamicProcessHistoryRecordIdInputEl) {
    dynamicProcessHistoryRecordIdInputEl.value = String(row && row.record_id || "").trim();
  }
  if (dynamicProcessHistoryRecordStateInputEl) {
    dynamicProcessHistoryRecordStateInputEl.value = "";
  }
  if (dynamicProcessSubmitBtnEl) {
    dynamicProcessSubmitBtnEl.textContent = "Guardar";
  }
  if (dynamicProcessCardEl) {
    dynamicProcessCardEl.classList.add("editing");
  }
  if (dynamicProcessTitleEl) {
    dynamicProcessTitleEl.textContent = isViewOnly
      ? "Exibir registo"
      : (layoutConfig && layoutConfig.editTitle ? layoutConfig.editTitle : "Editar registo");
  }

  dynamicProcessPopulatingV1 = true;
  try {
    sectionFields.forEach((field) => {
      const fieldKey = normalizeMenuKey(field && field.key);
      if (!fieldKey) {
        return;
      }
      const inputEl = dynamicProcessEditFormEl.querySelector(`[name="process_field__${fieldKey}"]`);
      if (!inputEl) {
        return;
      }
      const rawValue = String(values[fieldKey] || "").trim();
      if (inputEl.type === "checkbox") {
        inputEl.checked = isTruthyFlagValue(rawValue);
        inputEl.dispatchEvent(new Event("input", { bubbles: true }));
        return;
      }
      const normalizedValue = normalizeProcessFieldType(field && field.fieldType) === "date"
        ? normalizeDateInputValue(rawValue)
        : rawValue;
      keepSavedDepartmentOptionV1(inputEl, normalizedValue);
      inputEl.value = normalizedValue;
      inputEl.dispatchEvent(new Event("input", { bubbles: true }));
    });
  } finally {
    dynamicProcessPopulatingV1 = false;
  }
  resetProcessRowsFieldsV1(dynamicProcessEditFormEl, values);
  // Regras subsequentes com os valores do registo: o render correu com o formulario vazio
  // e o preenchimento acima nao dispara o recalculo (dynamicProcessPopulatingV1).
  const populatedMenuKey = normalizeMenuKey(dynamicProcessMenuKeyInputEl ? dynamicProcessMenuKeyInputEl.value : "");
  const recordHiddenTargets = populatedMenuKey ? getCurrentDynamicProcessHiddenTargetsV1(populatedMenuKey) : null;
  if (recordHiddenTargets && dynamicProcessEditGridEl) {
    applyProcessSubsequentVisibilityToFormV1(dynamicProcessEditGridEl, recordHiddenTargets);
  }
  applyDynamicProcessRecordMultiplyV1(values, recordHiddenTargets);
  applyConditionalProcessFieldRulesV1(dynamicProcessEditFormEl);
  applyDynamicProcessViewLockV1(dynamicProcessEditFormEl, isViewOnly);
  // So consulta (Exibir detalhes, sem Editar ou registo de outra pessoa): sem Guardar.
  if (dynamicProcessSubmitBtnEl) {
    dynamicProcessSubmitBtnEl.hidden = isViewOnly;
  }
  // Repoe o estado de edicao do registo selecionado.
  if (dynamicProcessHistoryActionInputEl) {
    dynamicProcessHistoryActionInputEl.value = "update";
  }
  if (dynamicProcessHistoryRecordIdInputEl) {
    dynamicProcessHistoryRecordIdInputEl.value = String(row && row.record_id || "").trim();
  }

  if (layoutConfig && layoutConfig.stateEnabled) {
    const stateSelectEl = dynamicProcessEditFormEl.querySelector("[name='process_state']");
    if (stateSelectEl) {
      stateSelectEl.value = getDynamicProcessRecordState(row, layoutConfig);
    }
  }

  setRecordNoticeV1(options && options.asCopy ? "" : row && row.notice);
  renderSimulateV1(options && options.asCopy ? null : row);
  const populatedRecordId = String(row && row.record_id || "").trim();
  const anchorRowEl = [dynamicProcessActiveBodyEl, dynamicProcessInactiveBodyEl]
    .filter(Boolean)
    .map((bodyEl) => bodyEl.querySelector(`tr[data-record-id="${populatedRecordId}"]`))
    .find(Boolean) || null;
  placeDynamicProcessFormInRowV1(anchorRowEl, anchorRowEl ? anchorRowEl.parentElement : dynamicProcessActiveBodyEl);
  // Registo todo bloqueado (ex.: concluido, por regra so leitura): tambem sem Guardar.
  if (dynamicProcessSubmitBtnEl && !isViewOnly) {
    dynamicProcessSubmitBtnEl.hidden = !hasEditableProcessFieldV1(dynamicProcessEditFormEl);
  }
  dynamicProcessEditFormEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// Abre o formulario de criacao logo abaixo do cabecalho da lista (topo do corpo da tabela).
function openDynamicProcessCreateInlineV2(sectionFields, layoutConfig, bodyEl) {
  if (!dynamicProcessEditFormEl || !bodyEl) {
    return;
  }
  dynamicProcessEditFormEl.reset();
  setRecordNoticeV1("");
  renderSimulateV1(null);
  // Uma consulta anterior deixa o formulario bloqueado: criar comeca editavel.
  applyDynamicProcessViewLockV1(dynamicProcessEditFormEl, false);
  dynamicProcessEditFormEl.classList.remove("dynamic-process-view-only-v1");
  if (dynamicProcessCardEl) {
    dynamicProcessCardEl.classList.remove("dynamic-process-view-only-v1");
  }
  if (dynamicProcessSubmitBtnEl) {
    dynamicProcessSubmitBtnEl.hidden = false;
  }
  resetProcessRowsFieldsV1(dynamicProcessEditFormEl, {});
  applyDynamicProcessRecordMultiplyV1({});
  if (dynamicProcessHistoryActionInputEl) {
    dynamicProcessHistoryActionInputEl.value = "create";
  }
  if (dynamicProcessHistoryRecordIdInputEl) {
    dynamicProcessHistoryRecordIdInputEl.value = "";
  }
  if (dynamicProcessSubmitBtnEl) {
    dynamicProcessSubmitBtnEl.textContent = "Guardar";
  }
  placeDynamicProcessFormInRowV1(null, bodyEl);
  dynamicProcessEditFormEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// Move o formulario para uma linha da tabela (apos anchorRowEl, ou no topo se nulo).
// Campo "rows" (ex.: Musica + Tom): linhas com "+" para adicionar e "-" para remover, como nas Funcoes.
// O valor vai para um input oculto em JSON: [{"musica": "...", "tom": "..."}].
function buildProcessRowsEditorV1(wrapEl, rowFields) {
  const hiddenEl = wrapEl._hiddenEl;
  const gridTemplate = `repeat(${Math.max(rowFields.length, 1)}, minmax(0, 1fr)) 36px`;
  const headEl = document.createElement("div");
  headEl.className = "dynamic-process-row-head-v1";
  headEl.style.gridTemplateColumns = gridTemplate;
  rowFields.forEach((rowField) => {
    const headCellEl = document.createElement("span");
    headCellEl.textContent = rowField.label + (rowField.required ? " *" : "");
    headEl.appendChild(headCellEl);
  });
  headEl.appendChild(document.createElement("span"));
  // Nome de cada sub-campo fica a esquerda do proprio campo (regra global); o cabecalho deixa de ser preciso.
  headEl.style.display = "none";
  const listEl = document.createElement("div");
  listEl.className = "dynamic-process-rows-list-v1";
  const addBtnEl = document.createElement("button");
  addBtnEl.type = "button";
  addBtnEl.className = "dynamic-process-row-add-v1";
  addBtnEl.textContent = "+";
  addBtnEl.setAttribute("aria-label", "Adicionar linha");
  addBtnEl.title = "Adicionar linha";
  wrapEl.appendChild(headEl);
  wrapEl.appendChild(listEl);
  wrapEl.appendChild(addBtnEl);

  const syncHidden = () => {
    const rows = [...listEl.querySelectorAll(".dynamic-process-row-v1")].map((rowEl) => {
      const rowValues = {};
      rowFields.forEach((rowField) => {
        const inputEl = rowEl.querySelector(`[data-row-field="${rowField.key}"]`);
        rowValues[rowField.key] = inputEl ? String(inputEl.value || "") : "";
      });
      return rowValues;
    });
    hiddenEl.value = JSON.stringify(rows.filter((rowValues) => Object.values(rowValues).some((value) => value.trim())));
  };
  // Liga/desliga os icones de video da linha conforme a musica escolhida tenha link.
  const refreshRowLinks = (rowEl) => {
    rowEl.querySelectorAll(".dynamic-process-row-link-v1").forEach((btnEl) => {
      const sourceEl = rowEl.querySelector(`[data-row-field="${btnEl.dataset.linkFrom}"]`);
      const chosenEl = sourceEl && sourceEl.tagName === "SELECT" ? sourceEl.options[sourceEl.selectedIndex] : null;
      btnEl.disabled = !(chosenEl && chosenEl.dataset.url);
    });
    // Icone de nota: o painel de letra (so leitura) acompanha a musica escolhida.
    rowEl.querySelectorAll(".dynamic-process-row-note-v1").forEach((btnEl) => {
      const sourceEl = rowEl.querySelector(`[data-row-field="${btnEl.dataset.lyricsFrom}"]`);
      const chosenEl = sourceEl && sourceEl.tagName === "SELECT" ? sourceEl.options[sourceEl.selectedIndex] : null;
      const panelEl = btnEl._lyricsPanelEl;
      btnEl.disabled = !(chosenEl && chosenEl.value);
      if (panelEl) {
        const lyrics = chosenEl ? String(chosenEl.dataset.lyrics || "") : "";
        panelEl.querySelector("textarea").value = lyrics || "Sem letra registada para esta música.";
        if (btnEl.disabled) {
          panelEl.hidden = true;
        }
      }
    });
  };
  const addRow = (values) => {
    const rowEl = document.createElement("div");
    rowEl.className = "dynamic-process-row-v1";
    rowEl.style.gridTemplateColumns = gridTemplate;
    rowFields.forEach((rowField) => {
      const listOptions = Array.isArray(rowField.list_options) ? rowField.list_options : [];
      let inputEl;
      if (rowField.readonly) {
        // Campo automatico: fechado (cinzento), preenchido a partir de outro campo da linha.
        inputEl = document.createElement("input");
        inputEl.type = "text";
        inputEl.readOnly = true;
        inputEl.tabIndex = -1;
        inputEl.className = "dynamic-process-row-readonly-v1";
        inputEl.value = String((values && values[rowField.key]) || "");
      } else if (listOptions.length) {
        inputEl = document.createElement("select");
        const emptyOptionEl = document.createElement("option");
        emptyOptionEl.value = "";
        emptyOptionEl.textContent = "Selecione";
        inputEl.appendChild(emptyOptionEl);
        listOptions.forEach((option) => {
          const optionEl = document.createElement("option");
          optionEl.value = String(option.value || "");
          optionEl.textContent = String(option.label || option.value || "");
          optionEl.dataset.extra = String(option.extra || "");
          optionEl.dataset.url = String(option.url || "");
          optionEl.dataset.lyrics = String(option.lyrics || "");
          inputEl.appendChild(optionEl);
        });
        inputEl.value = String((values && values[rowField.key]) || "");
        inputEl.addEventListener("change", () => {
          // Preenche os campos automaticos desta linha a partir da opcao escolhida.
          const chosenEl = inputEl.options[inputEl.selectedIndex];
          rowFields
            .filter((otherField) => otherField.autofill_from === rowField.key)
            .forEach((otherField) => {
              const autoEl = rowEl.querySelector(`[data-row-field="${otherField.key}"]`);
              if (autoEl) {
                autoEl.value = chosenEl ? String(chosenEl.dataset.extra || "") : "";
              }
            });
          refreshRowLinks(rowEl);
          syncHidden();
        });
      } else {
        inputEl = document.createElement("input");
        inputEl.type = "text";
        inputEl.value = String((values && values[rowField.key]) || "");
        inputEl.addEventListener("input", syncHidden);
      }
      inputEl.dataset.rowField = rowField.key;
      inputEl.setAttribute("aria-label", rowField.label);
      const cellEl = document.createElement("div");
      cellEl.className = "dynamic-process-row-cell-v1";
      const cellLabelEl = document.createElement("span");
      cellLabelEl.className = "dynamic-process-row-cell-label-v1";
      cellLabelEl.textContent = rowField.label + (rowField.required ? " *" : "");
      cellEl.appendChild(cellLabelEl);
      const controlWrapEl = document.createElement("div");
      controlWrapEl.className = "dynamic-process-row-control-v1";
      controlWrapEl.appendChild(inputEl);
      if (rowField.link_button_from) {
        // Icone de video: abre o link da musica escolhida em "link_button_from".
        const linkBtnEl = document.createElement("button");
        linkBtnEl.type = "button";
        linkBtnEl.className = "dynamic-process-row-link-v1";
        linkBtnEl.dataset.linkFrom = rowField.link_button_from;
        linkBtnEl.setAttribute("aria-label", "Abrir video");
        linkBtnEl.title = "Abrir video";
        linkBtnEl.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" style="display:block;width:20px;height:20px;min-width:20px;flex:0 0 auto"><rect x="2" y="6" width="13" height="12" rx="2.5" fill="currentColor"/><path d="M15 10.5l6-3.5v10l-6-3.5z" fill="currentColor"/></svg>';
        linkBtnEl.addEventListener("click", () => {
          const sourceEl = rowEl.querySelector(`[data-row-field="${rowField.link_button_from}"]`);
          const chosenEl = sourceEl && sourceEl.tagName === "SELECT" ? sourceEl.options[sourceEl.selectedIndex] : null;
          const url = chosenEl ? String(chosenEl.dataset.url || "") : "";
          if (url) {
            window.open(url, "_blank", "noopener");
          }
        });
        controlWrapEl.appendChild(linkBtnEl);
      }
      if (rowField.lyrics_button_from) {
        // Icone de nota: mostra a letra da musica escolhida em "lyrics_button_from", numa linha abaixo, so leitura.
        const noteBtnEl = document.createElement("button");
        noteBtnEl.type = "button";
        noteBtnEl.className = "dynamic-process-row-note-v1";
        noteBtnEl.dataset.lyricsFrom = rowField.lyrics_button_from;
        noteBtnEl.setAttribute("aria-label", "Ver letra");
        noteBtnEl.title = "Ver letra";
        noteBtnEl.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" style="display:block;width:20px;height:20px;min-width:20px;flex:0 0 auto"><path d="M9 18V5l11-2v13" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><circle cx="6" cy="18" r="3" fill="currentColor"/><circle cx="17" cy="16" r="3" fill="currentColor"/></svg>';
        const lyricsPanelEl = document.createElement("div");
        lyricsPanelEl.className = "dynamic-process-row-lyrics-v1";
        lyricsPanelEl.hidden = true;
        const lyricsLabelEl = document.createElement("span");
        lyricsLabelEl.className = "dynamic-process-row-cell-label-v1";
        lyricsLabelEl.textContent = "Letra";
        const lyricsTextEl = document.createElement("textarea");
        lyricsTextEl.readOnly = true;
        lyricsTextEl.tabIndex = -1;
        lyricsTextEl.rows = 8;
        lyricsTextEl.className = "dynamic-process-row-lyrics-text-v1";
        lyricsPanelEl.appendChild(lyricsLabelEl);
        lyricsPanelEl.appendChild(lyricsTextEl);
        noteBtnEl._lyricsPanelEl = lyricsPanelEl;
        noteBtnEl.addEventListener("click", () => {
          refreshRowLinks(rowEl);
          lyricsPanelEl.hidden = !lyricsPanelEl.hidden;
        });
        controlWrapEl.appendChild(noteBtnEl);
        rowEl._lyricsPanels = (rowEl._lyricsPanels || []).concat(lyricsPanelEl);
      }
      cellEl.appendChild(controlWrapEl);
      rowEl.appendChild(cellEl);
    });
    const removeBtnEl = document.createElement("button");
    removeBtnEl.type = "button";
    removeBtnEl.className = "dynamic-process-row-remove-v1";
    removeBtnEl.textContent = "−";
    removeBtnEl.setAttribute("aria-label", "Remover linha");
    removeBtnEl.addEventListener("click", () => {
      rowEl.remove();
      if (!listEl.children.length) {
        addRow({});
      }
      syncHidden();
    });
    rowEl.appendChild(removeBtnEl);
    // Paineis de letra ocupam a linha toda, abaixo dos campos da linha.
    (rowEl._lyricsPanels || []).forEach((panelEl) => rowEl.appendChild(panelEl));
    listEl.appendChild(rowEl);
    syncHidden();
  };
  addBtnEl.addEventListener("click", () => addRow({}));
  wrapEl._setRows = (rows) => {
    listEl.replaceChildren();
    (Array.isArray(rows) && rows.length ? rows : [{}]).forEach((rowValues) => addRow(rowValues));
    syncHidden();
  };
  wrapEl._setRows([]);
}

// Preenche (ou limpa) os campos "rows" do formulario com os valores do registo.
function resetProcessRowsFieldsV1(formEl, valuesByKey) {
  if (!formEl) {
    return;
  }
  formEl.querySelectorAll(".dynamic-process-rows-container-v1").forEach((wrapEl) => {
    const fieldKey = normalizeMenuKey(wrapEl.closest("[data-process-field-key]")?.dataset.processFieldKey);
    let rows = [];
    try {
      rows = JSON.parse(String((valuesByKey && valuesByKey[fieldKey]) || "[]"));
    } catch (error) {
      rows = [];
    }
    if (typeof wrapEl._setRows === "function") {
      wrapEl._setRows(Array.isArray(rows) ? rows : []);
    }
  });
}

// Campo calculado a partir de uma data (auto_document_number, ex.: R + AAMMDD): fechado e preenchido ao escolher a data.
function applyAutoDocumentNumbersV1(formEl) {
  formEl.querySelectorAll("[data-auto-document-number]").forEach((containerEl) => {
    let rule = null;
    try {
      rule = JSON.parse(containerEl.dataset.autoDocumentNumber || "null");
    } catch (error) {
      rule = null;
    }
    const inputEl = containerEl.querySelector("input");
    const dateEl = rule ? formEl.querySelector(`[name="process_field__${rule.date_field}"]`) : null;
    if (!inputEl || !dateEl) {
      return;
    }
    if (!dateEl._autoDocumentBound) {
      dateEl._autoDocumentBound = true;
      ["input", "change"].forEach((eventName) => {
        dateEl.addEventListener(eventName, () => applyAutoDocumentNumbersV1(formEl));
      });
    }
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateEl.value || "").trim());
    const weekdayNames = ["Domingo", "Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado"];
    if (!match) {
      inputEl.value = "";
    } else if (rule.format === "weekday") {
      inputEl.value = weekdayNames[new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])).getDay()];
    } else {
      inputEl.value = `${rule.prefix || ""}${match[1].slice(2)}${match[2]}${match[3]}`;
    }
    inputEl.readOnly = true;
    inputEl.tabIndex = -1;
    inputEl.classList.add("dynamic-process-auto-readonly-v1");
  });
}

// Campo com auto_fill "utilizador_logado": nome do utilizador logado, so leitura (o servidor grava o mesmo).
function applyAutoFillLoggedUserV2(formEl) {
  const markerEl = document.getElementById("appgenesis-current-user-v1");
  const fullName = markerEl ? String(markerEl.dataset.fullName || "").trim() : "";
  const entityNumber = markerEl ? String(markerEl.dataset.entityNumber || "").trim() : "";
  const autoValues = { utilizador_logado: fullName, entidade_logada: entityNumber };
  // Ao editar mostra o valor gravado (quem criou); o logado so entra em registo novo.
  const isUpdate = Boolean(dynamicProcessHistoryActionInputEl && dynamicProcessHistoryActionInputEl.value === "update");
  const savedValues = isUpdate && formEl.savedValuesV1 ? formEl.savedValuesV1 : {};
  formEl.querySelectorAll('[data-auto-fill="utilizador_logado"], [data-auto-fill="entidade_logada"]').forEach((containerEl) => {
    const inputEl = containerEl.querySelector("input");
    if (!inputEl) {
      return;
    }
    const savedValue = savedValues[normalizeMenuKey(containerEl.dataset.processFieldKey)];
    inputEl.value = savedValue || autoValues[containerEl.dataset.autoFill];
    inputEl.readOnly = true;
    inputEl.tabIndex = -1;
    inputEl.classList.add("dynamic-process-auto-readonly-v1");
  });
}

// Campo "herdado": ao editar vale o gravado; ao criar, a unica opcao que houver. Vazio: tem de se escolher.
function getInheritedFieldValueV1(containerEl, savedValue) {
  const selectEl = containerEl.dataset.autoFill === "herdado" ? containerEl.querySelector("select") : null;
  if (!selectEl) {
    return "";
  }
  const options = Array.from(selectEl.options).filter((option) => option.value);
  return String(savedValue || (options.length === 1 ? options[0].value : ""));
}

// Regra "so leitura" dos Campos subsequentes: so na edicao de um registo gravado.
// Campo bloqueado mostra o valor gravado (repoe-o se o utilizador voltar a bloquear na mesma edicao).
function applyProcessReadonlyRulesV3(formEl) {
  const isUpdate = Boolean(dynamicProcessHistoryActionInputEl && dynamicProcessHistoryActionInputEl.value === "update");
  const savedValues = isUpdate && formEl.savedValuesV1 ? formEl.savedValuesV1 : {};
  const menuKey = normalizeMenuKey(dynamicProcessMenuKeyInputEl ? dynamicProcessMenuKeyInputEl.value : "");
  const processSetting = menuKey ? getSidebarMenuSetting(menuKey) : null;
  // Acionador que o perfil nao mostra nao tem controlo no formulario: vale o gravado.
  const currentValues = collectCurrentDynamicProcessValues(menuKey);
  Object.keys(savedValues).forEach((fieldKey) => {
    if (!formEl.querySelector(`[name="process_field__${fieldKey}"]`)) {
      currentValues[fieldKey] = savedValues[fieldKey];
    }
  });
  const rules = (processSetting && processSetting.process_subsequent_fields) || [];
  const lockedTargets = getReadonlyProcessTargets(rules, savedValues, currentValues);
  const lockIconTargets = getReadonlyProcessTargets(
    rules.filter((rule) => rule && rule.show_lock),
    savedValues,
    currentValues
  );
  formEl.querySelectorAll("[data-process-field-key]").forEach((containerEl) => {
    const fieldKey = normalizeMenuKey(containerEl.dataset.processFieldKey);
    const inheritedValue = getInheritedFieldValueV1(containerEl, savedValues[fieldKey]);
    const locked = lockedTargets.has(fieldKey) || Boolean(inheritedValue);
    const wasLocked = containerEl.classList.contains("process-field-rule-locked-v1");
    if (!locked && !wasLocked) {
      return;
    }
    containerEl.classList.toggle("process-field-rule-locked-v1", locked);
    containerEl.classList.toggle("process-field-rule-lock-icon-v1", lockIconTargets.has(fieldKey));
    containerEl.querySelectorAll("input:not([type='hidden']), select, textarea").forEach((controlEl) => {
      if (locked) {
        const savedValue = String(inheritedValue || savedValues[fieldKey] || "");
        if (controlEl.type === "checkbox") {
          controlEl.checked = isTruthyFlagValue(savedValue);
        } else if (controlEl.type !== "date" && controlEl.value !== savedValue && !controlEl.closest(".dynamic-process-rows-container-v1")) {
          controlEl.value = savedValue;
        }
        controlEl.readOnly = true;
        controlEl.tabIndex = -1;
        controlEl.setAttribute("aria-readonly", "true");
        return;
      }
      // Bloqueio do perfil (Objeto) continua depois de a regra libertar o campo.
      if (containerEl.classList.contains("process-field-object-readonly-v1")) {
        return;
      }
      controlEl.readOnly = false;
      controlEl.removeAttribute("tabindex");
      controlEl.removeAttribute("aria-readonly");
    });
  });
}

// Regras por campo: editable_when, required_when e visible_when (equals ou is_not_empty).
function applyConditionalProcessFieldRulesV1(formEl) {
  if (!formEl) {
    return;
  }
  applyProcessReadonlyRulesV3(formEl);
  const readTriggerValue = (triggerField) => {
    const triggerEl = formEl.querySelector(`[name="process_field__${triggerField}"]`);
    if (!triggerEl) {
      return "";
    }
    if (triggerEl.type === "checkbox") {
      return triggerEl.checked ? "1" : "0";
    }
    return String(triggerEl.value || "").trim().toLowerCase();
  };
  const ruleMet = (rule) => {
    const current = readTriggerValue(rule.trigger_field);
    if (rule.operator === "is_not_empty") {
      return current !== "";
    }
    return current === String(rule.trigger_value).trim().toLowerCase();
  };
  formEl.querySelectorAll("[data-process-field-key]").forEach((containerEl) => {
    const editableRaw = containerEl.dataset.editableWhen;
    const requiredRaw = containerEl.dataset.requiredWhen;
    const visibleRaw = containerEl.dataset.visibleWhen;
    if (!editableRaw && !requiredRaw && !visibleRaw) {
      return;
    }
    const inputEl = containerEl.querySelector("input, select, textarea");
    if (!inputEl) {
      return;
    }
    const isRowsField = Boolean(containerEl.querySelector(".dynamic-process-rows-container-v1"));
    const labelEl = containerEl.querySelector("label");
    const fieldLabel = containerEl.dataset.fieldLabel || "";
    let visible = true;
    if (visibleRaw) {
      visible = ruleMet(JSON.parse(visibleRaw));
      containerEl.style.display = visible ? "" : "none";
    }
    let editable = true;
    if (editableRaw) {
      editable = ruleMet(JSON.parse(editableRaw));
    }
    containerEl.querySelectorAll("input, select, textarea").forEach((controlEl) => {
      controlEl.disabled = !visible || !editable;
    });
    let required = false;
    if (requiredRaw) {
      required = ruleMet(JSON.parse(requiredRaw));
    }
    if (!isRowsField) {
      inputEl.required = visible && required;
    }
    if (labelEl && fieldLabel && requiredRaw) {
      labelEl.textContent = required && visible ? `${fieldLabel} *` : fieldLabel;
    }
  });

  // Campos "adicionar": ficam ocultos ate o botao "+" ou ate terem valor (um par de cada vez).
  // O botao so aparece quando o campo anterior (ex.: Tom n) ja esta visivel.
  formEl.querySelectorAll("[data-process-field-key][data-add-button-label]").forEach((containerEl) => {
    const key = containerEl.dataset.processFieldKey;
    const inputEl = containerEl.querySelector("input, select, textarea");
    const revealed = formEl.dataset[`reveal_${key}`] === "1";
    const filled = Boolean(inputEl && String(inputEl.value || "").trim());
    const visible = revealed || filled;
    containerEl.style.display = visible ? "" : "none";
    if (inputEl) {
      inputEl.disabled = !visible;
    }
    if (!containerEl._addButtonEl) {
      const buttonEl = document.createElement("button");
      buttonEl.type = "button";
      buttonEl.className = "dynamic-process-add-pair-btn-v1";
      buttonEl.textContent = `+ ${containerEl.dataset.addButtonLabel}`;
      buttonEl.addEventListener("click", () => {
        formEl.dataset[`reveal_${key}`] = "1";
        applyConditionalProcessFieldRulesV1(formEl);
      });
      containerEl.parentNode.insertBefore(buttonEl, containerEl);
      containerEl._addButtonEl = buttonEl;
    }
    let previousEl = containerEl.previousElementSibling;
    while (previousEl && previousEl.classList.contains("dynamic-process-add-pair-btn-v1")) {
      previousEl = previousEl.previousElementSibling;
    }
    const previousShown = !previousEl || previousEl.style.display !== "none";
    containerEl._addButtonEl.style.display = !visible && previousShown ? "" : "none";
  });
  applyAutoDocumentNumbersV1(formEl);
  applyAutoFillLoggedUserV2(formEl);
}

function placeDynamicProcessFormInRowV1(anchorRowEl, bodyEl) {
  if (!dynamicProcessEditFormEl || !bodyEl) {
    return;
  }
  // Cada abertura do formulario comeca sem pares "+" revelados.
  Object.keys(dynamicProcessEditFormEl.dataset)
    .filter((datasetKey) => datasetKey.startsWith("reveal_"))
    .forEach((datasetKey) => delete dynamicProcessEditFormEl.dataset[datasetKey]);
  if (!dynamicProcessInlineOriginV1) {
    dynamicProcessInlineOriginV1 = {
      parent: dynamicProcessEditFormEl.parentNode,
      next: dynamicProcessEditFormEl.nextSibling
    };
  }
  let holderEl = dynamicProcessInlineHolderV1;
  if (!holderEl) {
    holderEl = document.createElement("tr");
    holderEl.className = "dynamic-process-inline-editor-row";
    const cellEl = document.createElement("td");
    cellEl.colSpan = Math.max(1, bodyEl.parentElement ? bodyEl.parentElement.querySelectorAll("thead th").length : 1);
    holderEl.appendChild(cellEl);
  }
  holderEl.firstElementChild.appendChild(dynamicProcessEditFormEl);
  applyConditionalProcessFieldRulesV1(dynamicProcessEditFormEl);
  if (anchorRowEl) {
    anchorRowEl.insertAdjacentElement("afterend", holderEl);
  } else {
    bodyEl.insertBefore(holderEl, bodyEl.firstChild);
  }
  dynamicProcessEditFormEl.style.display = "";
  placeSimulateBoxV1();
  dynamicProcessInlineHolderV1 = holderEl;
  dynamicProcessInlineSnapshotV1 = serializeDynamicProcessFormV1();
}

function serializeDynamicProcessFormV1() {
  if (!dynamicProcessEditFormEl) {
    return "";
  }
  return Array.from(dynamicProcessEditFormEl.querySelectorAll("input, select, textarea"))
    .map((el) => `${el.name || el.id}=${el.type === "checkbox" || el.type === "radio" ? String(el.checked) : String(el.value)}`)
    .join("&");
}

function dynamicProcessInlineHasChangesV1() {
  return Boolean(dynamicProcessInlineHolderV1) && serializeDynamicProcessFormV1() !== dynamicProcessInlineSnapshotV1;
}

// Devolve o formulario a sua posicao original e fecha a edicao inline.
function closeDynamicProcessInlineFormV1() {
  setRecordNoticeV1("");
  renderSimulateV1(null);
  if (dynamicProcessEditFormEl && dynamicProcessInlineOriginV1 && dynamicProcessInlineOriginV1.parent) {
    const origin = dynamicProcessInlineOriginV1;
    const anchor = origin.next && origin.next.parentNode === origin.parent ? origin.next : null;
    origin.parent.insertBefore(dynamicProcessEditFormEl, anchor);
    dynamicProcessEditFormEl.style.display = "none";
  }
  if (dynamicProcessInlineHolderV1 && dynamicProcessInlineHolderV1.parentNode) {
    dynamicProcessInlineHolderV1.parentNode.removeChild(dynamicProcessInlineHolderV1);
  }
  dynamicProcessInlineHolderV1 = null;
}

async function submitDynamicProcessListRecordDeleteV1(rowRecordId, singularLabel) {
  if (!dynamicProcessEditFormEl || !rowRecordId) {
    return;
  }
  if (!(await confirmDynamicProcessDeleteV1(`Deseja eliminar este ${singularLabel}?`))) {
    return;
  }
  if (dynamicProcessHistoryActionInputEl) {
    dynamicProcessHistoryActionInputEl.value = "delete";
  }
  if (dynamicProcessHistoryRecordIdInputEl) {
    dynamicProcessHistoryRecordIdInputEl.value = rowRecordId;
  }
  if (dynamicProcessHistoryRecordStateInputEl) {
    dynamicProcessHistoryRecordStateInputEl.value = "";
  }
  dynamicProcessEditFormEl.submit();
}

function normalizeDynamicProcessListColumnSourceV1(rawValue) {
  const normalizedValue = normalizeLookupText(rawValue || "");
  if (
    normalizedValue === "field" ||
    normalizedValue === "visible_field" ||
    normalizedValue === "field_value" ||
    normalizedValue === "campo"
  ) {
    return "field";
  }
  if (
    normalizedValue === "menu_visibility_scope" ||
    normalizedValue === "visibility_scope" ||
    normalizedValue === "scope" ||
    normalizedValue === "system" ||
    normalizedValue === "sistema"
  ) {
    return "menu_visibility_scope";
  }
  if (normalizedValue === "status" || normalizedValue === "estado") {
    return "status";
  }
  return "";
}

function resolveDynamicProcessListColumnsV2(sectionFields, layoutConfig) {
  // Objeto dos perfis sem o campo de estado: a coluna esconde-se, como o campo no formulario.
  const showStateColumn = Boolean(layoutConfig && layoutConfig.stateEnabled && !layoutConfig.stateFieldHidden);
  const availableFields = Array.isArray(sectionFields)
    ? sectionFields.filter((field) => field && normalizeMenuKey(field.key))
    : [];
  const availableFieldsByKey = new Map(
    availableFields.map((field) => [normalizeMenuKey(field.key), field])
  );
  const configuredColumns = Array.isArray(layoutConfig && layoutConfig.columns)
    ? layoutConfig.columns
    : [];
  const resolvedColumns = [];
  const emittedColumnKeys = new Set();
  const usedFieldKeys = new Set();
  let hasFieldColumn = false;
  let hasSystemColumn = false;
  let hasStatusColumn = false;

  function appendFieldColumn(fieldKey, column, defaultCssClass, defaultAlwaysVisible) {
    const normalizedFieldKey = normalizeMenuKey(fieldKey);
    const repeatedFields = layoutConfig && layoutConfig.repeatedFields || {};
    const fieldMeta = normalizedFieldKey
      ? availableFieldsByKey.get(normalizedFieldKey) || repeatedFields[normalizedFieldKey] || null
      : null;
    if (!fieldMeta) {
      return false;
    }
    const columnKey = normalizeMenuKey(column && column.key) || normalizedFieldKey;
    if (!columnKey || emittedColumnKeys.has(columnKey)) {
      return false;
    }
    emittedColumnKeys.add(columnKey);
    usedFieldKeys.add(normalizedFieldKey);
    hasFieldColumn = true;
    resolvedColumns.push({
      key: columnKey,
      label: String(
        column && column.label
          ? column.label
          : fieldMeta && fieldMeta.label
            ? fieldMeta.label
            : fieldMeta && fieldMeta.key
              ? fieldMeta.key
              : "Campo"
      ).trim() || "Campo",
      sourceKind: "field",
      fieldKey: normalizedFieldKey,
      fieldType: normalizeProcessFieldType(fieldMeta && fieldMeta.fieldType),
      cssClass: String(column && column.cssClass || defaultCssClass || "").trim(),
      responsivePriority: Number.parseInt(
        column && column.responsivePriority || 0,
        10
      ) || 0,
      alwaysVisible: Boolean(
        column && typeof column.alwaysVisible === "boolean"
          ? column.alwaysVisible
          : defaultAlwaysVisible
      ),
      // Campo repetido (Multiplicar): a celula junta os valores dos itens.
      repeatRuleKey: fieldMeta && fieldMeta.repeatRuleKey || "",
      // Regra de badge do campo lista: sem isto a celula perde o badge ao recriar a coluna.
      badgeRules: Array.isArray(column && column.badgeRules) ? column.badgeRules : []
    });
    return true;
  }

  configuredColumns.forEach((column) => {
    if (!column || typeof column !== "object") {
      return;
    }
    const sourceKind = normalizeDynamicProcessListColumnSourceV1(
      column.sourceKind || column.source
    );
    if (!sourceKind) {
      return;
    }
    if (sourceKind === "field") {
      const explicitFieldKey = normalizeMenuKey(column.fieldKey);
      if (explicitFieldKey) {
        appendFieldColumn(explicitFieldKey, column, "admin-col-main-v1", !hasFieldColumn);
        return;
      }
      const nextField = availableFields.find((field) => !usedFieldKeys.has(normalizeMenuKey(field.key)));
      if (nextField) {
        appendFieldColumn(nextField.key, column, "admin-col-main-v1", !hasFieldColumn);
      }
      return;
    }
    if (sourceKind === "menu_visibility_scope") {
      const columnKey = normalizeMenuKey(column.key) || "system";
      if (emittedColumnKeys.has(columnKey)) {
        return;
      }
      emittedColumnKeys.add(columnKey);
      hasSystemColumn = true;
      resolvedColumns.push({
        key: columnKey,
        label: String(column.label || "Sistema").trim() || "Sistema",
        sourceKind,
        cssClass: String(column.cssClass || "admin-col-system-v1").trim() || "admin-col-system-v1",
        responsivePriority: Number.parseInt(column.responsivePriority || 0, 10) || 0,
        alwaysVisible: Boolean(column.alwaysVisible)
      });
      return;
    }
    if (sourceKind === "status" && showStateColumn) {
      const columnKey = normalizeMenuKey(column.key) || "status";
      if (emittedColumnKeys.has(columnKey)) {
        return;
      }
      emittedColumnKeys.add(columnKey);
      hasStatusColumn = true;
      resolvedColumns.push({
        key: columnKey,
        label: String(column.label || "Estado").trim() || "Estado",
        sourceKind,
        cssClass: String(column.cssClass || "admin-col-status-v1").trim() || "admin-col-status-v1",
        responsivePriority: Number.parseInt(column.responsivePriority || 0, 10) || 0,
        alwaysVisible: true
      });
    }
  });

  if (!hasFieldColumn && availableFields.length) {
    appendFieldColumn(availableFields[0].key, {}, "admin-col-main-v1", true);
  }

  if (layoutConfig && layoutConfig.includeRemainingFields) {
    availableFields.forEach((field, index) => {
      const fieldKey = normalizeMenuKey(field && field.key);
      if (!fieldKey || usedFieldKeys.has(fieldKey)) {
        return;
      }
      appendFieldColumn(fieldKey, {
        responsivePriority: index + 2
      }, "", false);
    });
  }

  if (!hasSystemColumn && layoutConfig && layoutConfig.showSystemColumn) {
    resolvedColumns.push({
      key: "system",
      label: "Sistema",
      sourceKind: "menu_visibility_scope",
      cssClass: "admin-col-system-v1",
      responsivePriority: 2,
      alwaysVisible: false
    });
    hasSystemColumn = true;
  }

  if (!hasStatusColumn && showStateColumn) {
    resolvedColumns.push({
      key: "status",
      label: "Estado",
      sourceKind: "status",
      cssClass: "admin-col-status-v1",
      responsivePriority: 0,
      alwaysVisible: true
    });
  }

  return resolvedColumns;
}

function resolveDynamicProcessListCellTextV1(row, column, layoutConfig) {
  const values = row && row.values && typeof row.values === "object" ? row.values : {};
  if (!column || typeof column !== "object") {
    return "-";
  }
  if (column.sourceKind === "menu_visibility_scope") {
    return String(layoutConfig && layoutConfig.visibilityScopeLabel || "").trim() || "-";
  }
  if (column.sourceKind === "status") {
    return getDynamicProcessRecordState(row, layoutConfig) === "inativo" ? "Inativo" : "Ativo";
  }
  // Sem valor proprio (o Colaborador ja traz pares "Departamento — Cargo" do servidor): juntar os itens.
  if (column.sourceKind === "field" && column.repeatRuleKey && !String(values[normalizeMenuKey(column.fieldKey)] || "").trim()) {
    return formatRepeatedFieldForListV1(values[column.repeatRuleKey], column) || "-";
  }
  if (column.sourceKind === "field") {
    const rawValue = String(values[normalizeMenuKey(column.fieldKey)] || "").trim();
    const rowsText = formatProcessRowsForListV1(rawValue);
    if (rowsText !== null) {
      return rowsText || "-";
    }
    if (column.fieldType === "flag") {
      return isTruthyFlagValue(rawValue) ? "Sim" : "Não";
    }
    // Data com dia da semana (qua, dom...), para ver se o problema é de quarta ou de domingo. Sem badges: estes comparam o texto.
    if (column.fieldType === "date" && !(Array.isArray(column.badgeRules) && column.badgeRules.length)) {
      return formatIsoDateWithWeekdayPtV1(rawValue) || "-";
    }
    return formatIsoDatePtV1(rawValue) || "-";
  }
  return "-";
}

// Valores de um campo repetido em todos os itens do bloco: unicos, pela ordem, separados por virgula.
function formatRepeatedFieldForListV1(rawItems, column) {
  let items = rawItems;
  if (typeof rawItems === "string") {
    try {
      items = JSON.parse(rawItems || "[]");
    } catch (error) {
      return "";
    }
  }
  if (!Array.isArray(items)) {
    return "";
  }
  const seen = new Set();
  items.forEach((item) => {
    const rawValue = String(item && typeof item === "object" ? item[column.fieldKey] || "" : "").trim();
    if (!rawValue) {
      return;
    }
    seen.add(column.fieldType === "flag" ? (isTruthyFlagValue(rawValue) ? "Sim" : "Não") : formatIsoDatePtV1(rawValue));
  });
  return Array.from(seen).join(", ");
}

// Datas em exibicao: dd/mm/aaaa (guardado em aaaa-mm-dd; sem conversao de fuso, e so data).
function formatIsoDatePtV1(value) {
  const cleanValue = String(value || "");
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(cleanValue);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : cleanValue;
}

const DYNAMIC_PROCESS_WEEKDAYS_PT_V1 = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];

function formatIsoDateWithWeekdayPtV1(value) {
  const cleanValue = String(value || "");
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(cleanValue);
  if (!match) {
    return formatIsoDatePtV1(cleanValue);
  }
  const weekday = DYNAMIC_PROCESS_WEEKDAYS_PT_V1[new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])).getDay()];
  return `${formatIsoDatePtV1(cleanValue)} · ${weekday}`;
}

function formatProcessRowsForListV1(rawValue) {
  if (!rawValue.startsWith("[{")) {
    return null;
  }
  try {
    const rows = JSON.parse(rawValue);
    if (!Array.isArray(rows)) {
      return null;
    }
    return rows
      .map((rowValues) => Object.values(rowValues || {}).map((value) => String(value || "").trim()).filter(Boolean).join(" / "))
      .filter(Boolean)
      .join(", ");
  } catch (error) {
    return null;
  }
}

function appendDynamicProcessListCellV1(trEl, row, column, layoutConfig) {
  if (!trEl || !column) {
    return;
  }
  const tdEl = document.createElement("td");
  if (column.cssClass) {
    tdEl.className = column.cssClass;
  }
  tdEl.setAttribute("data-admin-column-key", column.key || "");
  if (column.responsivePriority) {
    tdEl.setAttribute("data-admin-responsive-priority", String(column.responsivePriority));
  }
  if (column.alwaysVisible) {
    tdEl.setAttribute("data-admin-always-visible", "1");
  }

  if (column.sourceKind === "status") {
    const normalizedState = getDynamicProcessRecordState(row, layoutConfig);
    const badgeEl = document.createElement("span");
    badgeEl.className = normalizedState === "inativo"
      ? "admin-subprocess-badge-v1 admin-subprocess-badge-inactive-v1"
      : "admin-subprocess-badge-v1 admin-subprocess-badge-active-v1";
    badgeEl.textContent = normalizedState === "inativo" ? "Inativo" : "Ativo";
    tdEl.appendChild(badgeEl);
    trEl.appendChild(tdEl);
    return;
  }

  const cellText = resolveDynamicProcessListCellTextV1(row, column, layoutConfig);
  const badgeRule = column.sourceKind === "field"
    ? findDynamicProcessBadgeRuleV1(column.badgeRules, cellText, row && row.values)
    : null;
  if (badgeRule) {
    const badgeEl = document.createElement("span");
    badgeEl.className = "dynamic-process-badge-v1 dynamic-process-badge-" + badgeRule.color + "-v1";
    badgeEl.textContent = cellText;
    tdEl.appendChild(badgeEl);
  } else {
    tdEl.textContent = cellText;
  }
  // Estado calculado no servidor (ex.: ausencia a espera do lider), junto do campo indicado.
  if (row && row.badge && row.badge.field === column.key) {
    const stateEl = document.createElement("span");
    stateEl.className = "dynamic-process-badge-v1 record-state-badge-v1 dynamic-process-badge-" + row.badge.tone + "-v1";
    stateEl.textContent = row.badge.label;
    tdEl.appendChild(stateEl);
  }
  // Na celula da resposta, que se ve sempre: a das acoes tem largura fixa e no telemovel fica fora do ecra.
  if (row && row.swap && row.swap_field === column.key && row.record_id && !isMenuReadOnlyV1()) {
    tdEl.appendChild(createScaleSwapFormV1(row));
  }
  trEl.appendChild(tdEl);
}

// Regra de badge do campo lista (Configuracao dos campos): primeira regra que bate com o valor mostrado.
function findDynamicProcessBadgeRuleV1(rules, cellText, values) {
  const value = String(cellText || "").trim();
  if (!value || !Array.isArray(rules)) {
    return null;
  }
  return rules.find((rule) => {
    const ruleValue = String(rule && rule.value || "").trim().toLowerCase();
    const same = value.toLowerCase() === ruleValue;
    // Condicao opcional ("so quando o campo X = Y"), avaliada no registo. Sem condicao vale sempre.
    const conditionKey = String(rule && rule.condition_field_key || "").trim().toLowerCase();
    const conditionHolds = !conditionKey || (() => {
      const rawCondition = String(values && values[conditionKey] || "").trim();
      const expected = String(rule.condition_value || "").trim();
      return rule.condition_field_type === "flag"
        ? isTruthyFlagValue(rawCondition) === (expected.toLowerCase() === "sim")
        : rawCondition.toLowerCase() === expected.toLowerCase();
    })();
    return rule && (rule.operator === "not_equals" ? !same : same) && conditionHolds;
  }) || null;
}

// Acao desligada em Definicoes > Acoes da lista.
function isListActionOffV1(layoutConfig, action) {
  const off = layoutConfig && Array.isArray(layoutConfig.actionsOff) ? layoutConfig.actionsOff : [];
  return off.includes(action);
}

// Minhas Escalas: numa escala confirmada, pedir troca; com o pedido aberto, cancelar.
// row.swap vem do servidor. A confirmacao e o envio sao os dos formularios com data-appgenesis-confirm.
function createScaleSwapFormV1(row) {
  const requested = row.swap === "requested";
  const formEl = document.createElement("form");
  formEl.className = "scale-swap-form-v1";
  formEl.method = "post";
  formEl.action = "/users/profile/scale-swap";
  Object.entries({
    "data-appgenesis-confirm": "1",
    "data-appgenesis-confirm-title": requested ? "Cancelar o pedido de troca" : "Solicitar troca",
    "data-appgenesis-confirm-message": requested
      ? "O pedido deixa de aparecer aos colegas e a escala continua a ser sua."
      : "Os colegas com a mesma função vão receber o pedido. Até alguém aceitar, a escala continua a ser sua.",
    "data-appgenesis-confirm-action-label": requested ? "Cancelar o pedido" : "Solicitar",
    "data-appgenesis-confirm-cancel-label": "Voltar"
  }).forEach(([name, value]) => formEl.setAttribute(name, value));
  Object.entries({
    menu_key: dynamicProcessMenuKeyInputEl ? dynamicProcessMenuKeyInputEl.value : "",
    section_key: row.section_key,
    record_id: row.record_id,
    swap_action: requested ? "cancel" : "request"
  }).forEach(([name, value]) => {
    const inputEl = document.createElement("input");
    inputEl.type = "hidden";
    inputEl.name = name;
    inputEl.value = String(value || "");
    formEl.appendChild(inputEl);
  });
  const buttonEl = document.createElement("button");
  buttonEl.type = "submit";
  buttonEl.className = requested ? "scale-swap-btn-v1 scale-swap-requested-v1" : "scale-swap-btn-v1";
  buttonEl.textContent = requested ? "Troca solicitada" : "Solicitar troca";
  buttonEl.title = requested ? "Cancelar o pedido de troca" : "Solicitar troca";
  formEl.appendChild(buttonEl);
  return formEl;
}

function createDynamicProcessListActionsCellV5(row, sectionFields, layoutConfig) {
  const rowRecordId = String(row && row.record_id || "").trim();
  const actionsCellEl = document.createElement("td");
  actionsCellEl.className = "admin-col-actions-v1";
  actionsCellEl.setAttribute("data-admin-column-key", "actions");
  actionsCellEl.setAttribute("data-admin-always-visible", "1");

  const actionsWrapEl = document.createElement("div");
  actionsWrapEl.className = "table-actions admin-subprocess-row-actions-v1";

  const viewBtnEl = document.createElement("button");
  viewBtnEl.type = "button";
  viewBtnEl.className = "admin-subprocess-action-btn-v1";
  viewBtnEl.title = "Visualizar detalhes";
  viewBtnEl.setAttribute("aria-label", "Visualizar detalhes");
  viewBtnEl.innerHTML = "&#128065;";
  viewBtnEl.disabled = !rowRecordId;
  viewBtnEl.addEventListener("click", () => {
    if (!rowRecordId) {
      return;
    }
    populateDynamicProcessListFormV5(sectionFields, row, layoutConfig, { viewOnly: true });
  });
  actionsWrapEl.appendChild(viewBtnEl);

  const editBtnEl = document.createElement("button");
  editBtnEl.type = "button";
  editBtnEl.className = "admin-subprocess-action-btn-v1";
  editBtnEl.title = `Editar ${layoutConfig.singularLabel}`;
  editBtnEl.setAttribute("aria-label", `Editar ${layoutConfig.singularLabel}`);
  editBtnEl.innerHTML = "&#9998;";
  editBtnEl.disabled = !rowRecordId;
  editBtnEl.addEventListener("click", () => {
    if (!rowRecordId) {
      return;
    }
    populateDynamicProcessListFormV5(sectionFields, row, layoutConfig, { viewOnly: false });
  });
  if (!isListActionOffV1(layoutConfig, "editar")) {
    actionsWrapEl.appendChild(editBtnEl);
  }

  // Criar por copia: abre o formulario de criacao com os valores deste registo (novo registo ao guardar).
  if (!layoutConfig.noCreate && !isListActionOffV1(layoutConfig, "copiar")) {
    const copyBtnEl = document.createElement("button");
    copyBtnEl.type = "button";
    copyBtnEl.className = "admin-subprocess-action-btn-v1";
    copyBtnEl.title = `Copiar ${layoutConfig.singularLabel} (criar por cópia)`;
    copyBtnEl.setAttribute("aria-label", copyBtnEl.title);
    copyBtnEl.innerHTML = "&#10697;";
    copyBtnEl.disabled = !rowRecordId;
    copyBtnEl.addEventListener("click", () => {
      if (!rowRecordId) {
        return;
      }
      populateDynamicProcessListFormV5(sectionFields, copyRowWithoutSystemValuesV2(row), layoutConfig, { viewOnly: false, asCopy: true });
      // A copia e um registo novo: nasce Ativo, mesmo que a origem esteja inativa.
      const copyStateSelectEl = dynamicProcessEditFormEl.querySelector("[name='process_state']");
      if (copyStateSelectEl) {
        copyStateSelectEl.value = "ativo";
      }
      if (dynamicProcessHistoryActionInputEl) {
        dynamicProcessHistoryActionInputEl.value = "create";
      }
      if (dynamicProcessHistoryRecordIdInputEl) {
        dynamicProcessHistoryRecordIdInputEl.value = "";
      }
    });
    actionsWrapEl.appendChild(copyBtnEl);
  }

  if (getDynamicProcessRecordState(row, layoutConfig) === "inativo" && !isListActionOffV1(layoutConfig, "eliminar")) {
    const deleteBtnEl = document.createElement("button");
    deleteBtnEl.type = "button";
    deleteBtnEl.className = "admin-subprocess-action-btn-v1 admin-subprocess-action-btn-danger-v1";
    deleteBtnEl.title = `Eliminar ${layoutConfig.singularLabel}`;
    deleteBtnEl.setAttribute("aria-label", `Eliminar ${layoutConfig.singularLabel}`);
    deleteBtnEl.innerHTML = "&#128465;";
    deleteBtnEl.disabled = !rowRecordId;
    deleteBtnEl.addEventListener("click", () => {
      submitDynamicProcessListRecordDeleteV1(rowRecordId, layoutConfig.singularLabel);
    });
    actionsWrapEl.appendChild(deleteBtnEl);
  }

  actionsCellEl.appendChild(actionsWrapEl);
  return actionsCellEl;
}

function renderDynamicProcessListTableCardV1(options) {
  const safeOptions = options && typeof options === "object" ? options : {};
  const cardEl = safeOptions.cardEl;
  const titleEl = safeOptions.titleEl;
  const tableEl = safeOptions.tableEl;
  const headEl = safeOptions.headEl;
  const bodyEl = safeOptions.bodyEl;
  const emptyEl = safeOptions.emptyEl;
  const limiterEl = safeOptions.limiterEl;
  const rows = Array.isArray(safeOptions.rows) ? safeOptions.rows : [];
  const sectionFields = Array.isArray(safeOptions.sectionFields) ? safeOptions.sectionFields : [];
  const layoutConfig = safeOptions.layoutConfig || {};
  const title = String(safeOptions.title || "").trim();
  const emptyMessage = String(safeOptions.emptyMessage || "").trim();
  const resolvedColumns = resolveDynamicProcessListColumnsV2(sectionFields, layoutConfig);

  if (!cardEl || !tableEl || !headEl || !bodyEl || !emptyEl) {
    return;
  }

  if (titleEl) {
    titleEl.textContent = title;
  }

  headEl.innerHTML = "";
  bodyEl.innerHTML = "";
  bodyEl.__processListRowMap = new Map();
  emptyEl.textContent = emptyMessage;
  cardEl.style.display = "";

  // Botao "+" logo apos o titulo para criar registo (margin-right:auto no botao mantem os restantes elementos a direita).
  cardEl.querySelectorAll(".dynamic-process-list-create-btn-v1").forEach((btnEl) => btnEl.remove());
  // Titulo nao cresce e o "+" fica junto dele (regra de cartao com botao inline; ver admin_subprocess_inline_create_v1.css).
  if (typeof safeOptions.onCreate === "function") {
    cardEl.setAttribute("data-admin-subprocess-inline-create-enabled", "1");
  } else {
    cardEl.removeAttribute("data-admin-subprocess-inline-create-enabled");
  }
  if (titleEl && typeof safeOptions.onCreate === "function") {
    const createBtnEl = document.createElement("button");
    createBtnEl.type = "button";
    createBtnEl.className = "admin-subprocess-inline-create-btn-v1 dynamic-process-list-create-btn-v1";
    const createIconEl = document.createElement("span");
    createIconEl.className = "admin-subprocess-inline-create-icon-v1";
    createIconEl.setAttribute("aria-hidden", "true");
    createIconEl.textContent = "+";
    createBtnEl.appendChild(createIconEl);
    const createLabelEl = document.createElement("span");
    createLabelEl.textContent = String(layoutConfig.createTitle || "Criar");
    createBtnEl.appendChild(createLabelEl);
    createBtnEl.title = String(layoutConfig.createTitle || "Criar");
    createBtnEl.setAttribute("aria-label", String(layoutConfig.createTitle || "Criar"));
    createBtnEl.addEventListener("click", () => safeOptions.onCreate());
    titleEl.insertAdjacentElement("afterend", createBtnEl);
  }

  const headerRowEl = document.createElement("tr");
  resolvedColumns.forEach((column) => {
    const thEl = document.createElement("th");
    if (column.cssClass) {
      thEl.className = column.cssClass;
    }
    thEl.setAttribute("data-admin-column-key", column.key || "");
    if (column.responsivePriority) {
      thEl.setAttribute("data-admin-responsive-priority", String(column.responsivePriority));
    }
    if (column.alwaysVisible) {
      thEl.setAttribute("data-admin-always-visible", "1");
    }
    thEl.textContent = String(column.label || "Campo").trim() || "Campo";
    headerRowEl.appendChild(thEl);
  });

  const actionsHeadEl = document.createElement("th");
  actionsHeadEl.className = "admin-col-actions-v1";
  actionsHeadEl.setAttribute("data-admin-column-key", "actions");
  actionsHeadEl.setAttribute("data-admin-always-visible", "1");
  actionsHeadEl.textContent = "AÇÕES";
  headerRowEl.appendChild(actionsHeadEl);
  headEl.appendChild(headerRowEl);

  rows.forEach((row) => {
    const trEl = document.createElement("tr");
    resolvedColumns.forEach((column) => {
      appendDynamicProcessListCellV1(trEl, row, column, layoutConfig);
    });

    trEl.appendChild(
      createDynamicProcessListActionsCellV5(row, sectionFields, layoutConfig)
    );
    // Clicar na linha abre a edicao do registo (botoes e campos dentro da linha mantem a sua acao).
    const rowRecordKey = String(row && row.record_id || "").trim();
    if (rowRecordKey) {
      trEl.classList.add("dynamic-process-list-row-clickable-v1");
      trEl.dataset.recordId = rowRecordKey;
      bodyEl.__processListRowMap.set(rowRecordKey, { row, sectionFields, layoutConfig });
    }
    bodyEl.appendChild(trEl);
  });
  // Listener unico no tbody (sobrevive a linhas recriadas/clonadas pela tabela).
  if (!bodyEl.dataset.processListRowEditBound) {
    bodyEl.dataset.processListRowEditBound = "1";
    bodyEl.addEventListener("click", (event) => {
      const clickedRowEl = event.target.closest ? event.target.closest("tr[data-record-id]") : null;
      if (!clickedRowEl || !bodyEl.contains(clickedRowEl)) {
        return;
      }
      if (event.target.closest("button, a, input, select, textarea, label")) {
        return;
      }
      const entry = bodyEl.__processListRowMap && bodyEl.__processListRowMap.get(clickedRowEl.dataset.recordId);
      if (!entry) {
        return;
      }
      // Com alteracoes por guardar, o clique na linha nao navega (igual ao editor inline de Campos adicionais).
      if (dynamicProcessInlineHasChangesV1()) {
        return;
      }
      const openedRowEl = dynamicProcessInlineHolderV1 ? dynamicProcessInlineHolderV1.previousElementSibling : null;
      if (openedRowEl && openedRowEl.dataset && openedRowEl.dataset.recordId === clickedRowEl.dataset.recordId) {
        closeDynamicProcessInlineFormV1();
        return;
      }
      // Nivel exibir (marcador da pagina): clicar na linha abre em modo visualizar.
      populateDynamicProcessListFormV5(entry.sectionFields, entry.row, entry.layoutConfig, {
        viewOnly: isMenuReadOnlyV1(),
      });
    });
  }

  tableEl.style.display = "";
  emptyEl.style.display = rows.length ? "none" : "";
  if (limiterEl) {
    limiterEl.style.display = "";
  }

  enhanceProcessShellTables(cardEl);
  openRequestedProcessRecordV1(bodyEl);
}


//###################################################################################
// (X) ABRIR UM REGISTO PELO ENDERECO (botao "Abrir" das pendencias do Home)
//###################################################################################
// O pedido vale uma vez: sai do endereco para que Guardar nao volte a abrir o registo.
function takeOpenRecordParamV1() {
  const url = new URL(window.location.href);
  const recordId = url.searchParams.get("open_record") || "";
  if (recordId) {
    url.searchParams.delete("open_record");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }
  return recordId;
}

let pendingOpenRecordIdV1 = takeOpenRecordParamV1();

function openRequestedProcessRecordV1(bodyEl) {
  if (!pendingOpenRecordIdV1 || !bodyEl || !bodyEl.__processListRowMap) {
    return;
  }
  const entry = bodyEl.__processListRowMap.get(pendingOpenRecordIdV1);
  if (!entry) {
    return;
  }
  const recordId = pendingOpenRecordIdV1;
  pendingOpenRecordIdV1 = "";
  // Depois de a lista acabar de ser montada (paginacao e menu de acoes).
  window.setTimeout(() => {
    // O formulario abre por baixo da linha do registo: a linha tem de estar a vista.
    const rowEl = Array.from(bodyEl.rows).find((item) => item.dataset.recordId === recordId);
    if (window.AppGenesisProcessShell && window.AppGenesisProcessShell.revealTableRow) {
      window.AppGenesisProcessShell.revealTableRow(rowEl);
    }
    populateDynamicProcessListFormV5(entry.sectionFields, entry.row, entry.layoutConfig, {
      viewOnly: isMenuReadOnlyV1(),
    });
  }, 0);
}

//###################################################################################
// (X) ABRIR O FORMULARIO DE CRIACAO PREENCHIDO PELO ADAM (nada se grava ate Guardar)
//###################################################################################
// Vale uma vez, seja qual for a pagina: outra pessoa ou entidade neste separador nunca ve estes dados.
function takeAdamFormDraftV1() {
  try {
    const draft = JSON.parse(window.sessionStorage.getItem("adamFormDraftV1") || "null");
    window.sessionStorage.removeItem("adamFormDraftV1");
    return draft && typeof draft === "object" && draft.values && typeof draft.values === "object" ? draft : null;
  } catch (error) {
    return null;
  }
}

let pendingAdamFormDraftV1 = takeAdamFormDraftV1();

// So os campos respondidos: os automaticos (ex.: Responsavel) e os outros ficam como ao criar no "+".
function fillCreateFormValuesV1(sectionFields, values) {
  const setValues = () => sectionFields.forEach((field) => {
    const fieldKey = normalizeMenuKey(field && field.key);
    if (!fieldKey || !Object.prototype.hasOwnProperty.call(values, fieldKey)) {
      return;
    }
    const value = String(values[fieldKey] || "");
    const controls = Array.from(dynamicProcessEditFormEl.querySelectorAll(`[name="process_field__${fieldKey}"]`));
    controls.forEach((controlEl) => {
      if (controlEl.type !== "checkbox") {
        controlEl.value = value;
      } else if (normalizeProcessFieldType(field && field.fieldType) === "flag") {
        controlEl.checked = isTruthyFlagValue(value);
      } else {
        controlEl.checked = value === controlEl.value
          || value.split(",").map((item) => item.trim()).includes(controlEl.value);
      }
      controlEl.dispatchEvent(new Event("input", { bubbles: true }));
      controlEl.dispatchEvent(new Event("change", { bubbles: true }));
    });
    // Grupo fechado: abre, para a pessoa rever o que vai guardar.
    const containerEl = controls.length ? controls[0].closest("[data-field-group]") : null;
    const barEl = containerEl && Array.from(containerEl.parentElement.children)
      .find((el) => el.dataset.fieldGroupBar === containerEl.dataset.fieldGroup);
    if (barEl && typeof barEl.setCollapsedV1 === "function") {
      barEl.setCollapsedV1(false);
      relayoutProcessGridV1(containerEl.parentElement);
    }
  });
  // Segunda volta: um campo que so aparece, ou uma lista que so se enche, depois de outro estar preenchido.
  setValues();
  setValues();
}

function openAdamFormDraftV1(menuKey, sectionKey, sectionFields, layoutConfig, bodyEl) {
  const draft = pendingAdamFormDraftV1;
  if (!draft || normalizeMenuKey(draft.menu) !== menuKey || normalizeMenuKey(draft.tab) !== sectionKey) {
    return;
  }
  // Depois de a pagina acabar de se montar: um novo desenho da lista fecha o formulario.
  window.setTimeout(() => {
    if (!pendingAdamFormDraftV1) {
      return;
    }
    pendingAdamFormDraftV1 = null;
    openDynamicProcessCreateInlineV2(sectionFields, layoutConfig, bodyEl);
    // O reset do formulario acerta as listas dependentes logo a seguir; os valores entram depois.
    window.setTimeout(() => fillCreateFormValuesV1(sectionFields, draft.values), 0);
  }, 0);
}
