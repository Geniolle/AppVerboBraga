// new_user/05_dynamic_process_quantity.js: Processo dinamico e Meu Perfil: grupos de quantidade.
// Scripts classicos com escopo global partilhado; carregar pela ordem de templates/new_user.html.

function buildProcessOptionMetaMap(setting) {
  const metaByKey = new Map();
  const processListsByKey = new Map();
  const processLists = Array.isArray(setting && setting.process_lists) ? setting.process_lists : [];
  processLists.forEach((processList) => {
    const listKey = normalizeMenuKey(processList && processList.key);
    if (!listKey) {
      return;
    }
    processListsByKey.set(
      listKey,
      Array.isArray(processList.items)
        ? processList.items.map((item) => String(item || "").trim()).filter(Boolean)
        : []
    );
  });

  const processOptions = Array.isArray(setting && setting.process_field_options)
    ? setting.process_field_options
    : [];
  processOptions.forEach((option) => {
    const optionKey = normalizeMenuKey(option && option.key);
    if (!optionKey) {
      return;
    }
    const fieldType = normalizeProcessFieldType(option.field_type);
    const listKey = normalizeMenuKey(option.list_key || option.listKey);
    const optionRequiredRaw = Object.prototype.hasOwnProperty.call(option || {}, "is_required")
      ? option.is_required
      : option.required;
    // Opcoes resolvidas pelo servidor (ex.: fonte "Sessoes ativas") tem prioridade; senao, lista da aba Listas.
    const resolvedListOptions = Array.isArray(option.list_options)
      ? option.list_options.map((item) => String(item || "").trim()).filter(Boolean)
      : [];
    metaByKey.set(optionKey, {
      key: optionKey,
      label: toSentenceCaseText(option.label || optionKey) || optionKey,
      fieldType,
      size: normalizeProcessFieldSize(option.size, fieldType),
      listKey,
      listOptions: resolvedListOptions.length
        ? resolvedListOptions
        : processListsByKey.get(listKey) || [],
      isRequired: normalizeProcessFieldRequired(optionRequiredRaw),
      // Grupo e so de exibicao do campo dono: o bloco Multiplicar segue-os (appendQuantityBlockInGroupV1).
      fieldGroup: normalizeMenuKey(option.field_group),
      objectReadonly: Boolean(option.object_readonly),
      // Fonte "Cargos do departamento": { departamento: [cargos] }; o campo aceita varios.
      departmentRoleOptions: option.list_source_type === "department_roles" ? (option.department_role_options || {}) : null
    });
  });

  return metaByKey;
}

function collectCurrentDynamicProcessQuantityValues(menuKey) {
  const cleanMenuKey = normalizeMenuKey(menuKey);
  const baseValues = (
    menuProcessQuantityValuesMap &&
    menuProcessQuantityValuesMap[cleanMenuKey] &&
    typeof menuProcessQuantityValuesMap[cleanMenuKey] === "object"
  )
    ? JSON.parse(JSON.stringify(menuProcessQuantityValuesMap[cleanMenuKey]))
    : {};
  if (!dynamicProcessEditFormEl) {
    return baseValues;
  }

  const payloadInputs = dynamicProcessEditFormEl.querySelectorAll("[name^='process_quantity_payload__']");
  payloadInputs.forEach((inputEl) => {
    const ruleKey = normalizeMenuKey(String(inputEl.getAttribute("name") || "").replace(/^process_quantity_payload__/, ""));
    if (!ruleKey) {
      return;
    }
    try {
      const parsed = JSON.parse(String(inputEl.value || "[]"));
      baseValues[ruleKey] = normalizeProcessQuantityItems(parsed);
    } catch (error) {
      baseValues[ruleKey] = [];
    }
  });

  const fieldInputs = dynamicProcessEditFormEl.querySelectorAll("[data-process-quantity-field-key]");
  fieldInputs.forEach((controlEl) => {
    const ruleKey = normalizeMenuKey(controlEl.getAttribute("data-process-quantity-rule-key"));
    const itemIndex = Number.parseInt(String(controlEl.getAttribute("data-process-quantity-index") || "").trim(), 10);
    const fieldKey = normalizeMenuKey(controlEl.getAttribute("data-process-quantity-field-key"));
    if (!ruleKey || !fieldKey || !Number.isFinite(itemIndex) || itemIndex < 0) {
      return;
    }
    if (!Array.isArray(baseValues[ruleKey])) {
      baseValues[ruleKey] = [];
    }
    while (baseValues[ruleKey].length <= itemIndex) {
      baseValues[ruleKey].push({});
    }
    const itemValues = baseValues[ruleKey][itemIndex];
    if (controlEl.type === "checkbox") {
      itemValues[fieldKey] = controlEl.checked ? "1" : "0";
      return;
    }
    itemValues[fieldKey] = String(controlEl.value || "").trim();
  });

  return baseValues;
}

function syncDynamicProcessQuantityHiddenInputs(menuKey, quantityValuesByRule) {
  if (!dynamicProcessEditFormEl) {
    return;
  }
  dynamicProcessEditFormEl
    .querySelectorAll("[data-process-quantity-payload='1']")
    .forEach((inputEl) => inputEl.remove());

  const cleanMenuKey = normalizeMenuKey(menuKey);
  Object.keys(quantityValuesByRule || {}).forEach((rawRuleKey) => {
    const ruleKey = normalizeMenuKey(rawRuleKey);
    if (!ruleKey) {
      return;
    }
    const hiddenInputEl = document.createElement("input");
    hiddenInputEl.type = "hidden";
    hiddenInputEl.name = `process_quantity_payload__${ruleKey}`;
    hiddenInputEl.value = JSON.stringify(normalizeProcessQuantityItems(quantityValuesByRule[ruleKey]));
    hiddenInputEl.setAttribute("data-process-quantity-payload", "1");
    hiddenInputEl.setAttribute("data-process-quantity-menu-key", cleanMenuKey);
    hiddenInputEl.setAttribute("data-process-quantity-rule-key", ruleKey);
    dynamicProcessEditFormEl.appendChild(hiddenInputEl);
  });
}

function collectCurrentMeuPerfilQuantityValues() {
  const cleanMenuKey = MEU_PERFIL_MENU_KEY;
  const baseValues = (
    menuProcessQuantityValuesMap &&
    menuProcessQuantityValuesMap[cleanMenuKey] &&
    typeof menuProcessQuantityValuesMap[cleanMenuKey] === "object"
  )
    ? JSON.parse(JSON.stringify(menuProcessQuantityValuesMap[cleanMenuKey]))
    : {};
  const personalCardEl = document.getElementById("perfil-pessoal-card");
  const formEl = personalCardEl ? personalCardEl.querySelector(".profile-edit-form") : null;
  if (!formEl) {
    return baseValues;
  }

  formEl.querySelectorAll("[data-meu-perfil-quantity-payload='1']").forEach((inputEl) => {
    const ruleKey = normalizeMenuKey(String(inputEl.getAttribute("name") || "").replace(/^process_quantity_payload__/, ""));
    if (!ruleKey) {
      return;
    }
    try {
      baseValues[ruleKey] = normalizeProcessQuantityItems(JSON.parse(String(inputEl.value || "[]")));
    } catch (error) {
      baseValues[ruleKey] = [];
    }
  });

  formEl.querySelectorAll("[data-meu-perfil-quantity-field-key]").forEach((controlEl) => {
    const ruleKey = normalizeMenuKey(controlEl.getAttribute("data-meu-perfil-quantity-rule-key"));
    const fieldKey = normalizeMenuKey(controlEl.getAttribute("data-meu-perfil-quantity-field-key"));
    const itemIndex = Number.parseInt(String(controlEl.getAttribute("data-meu-perfil-quantity-index") || "").trim(), 10);
    if (!ruleKey || !fieldKey || !Number.isFinite(itemIndex) || itemIndex < 0) {
      return;
    }
    if (!Array.isArray(baseValues[ruleKey])) {
      baseValues[ruleKey] = [];
    }
    while (baseValues[ruleKey].length <= itemIndex) {
      baseValues[ruleKey].push({});
    }
    if (controlEl.type === "checkbox") {
      baseValues[ruleKey][itemIndex][fieldKey] = controlEl.checked ? "1" : "0";
      return;
    }
    baseValues[ruleKey][itemIndex][fieldKey] = String(controlEl.value || "").trim();
  });

  return baseValues;
}

function syncMeuPerfilQuantityHiddenInputs(quantityValuesByRule) {
  const personalCardEl = document.getElementById("perfil-pessoal-card");
  const formEl = personalCardEl ? personalCardEl.querySelector(".profile-edit-form") : null;
  if (!formEl) {
    return;
  }

  formEl.querySelectorAll("[data-meu-perfil-quantity-payload='1']").forEach((inputEl) => inputEl.remove());

  // O renderizador V1 (setupMeuPerfilQuantityRulesV1) ja envia o payload dos itens; este nao pode duplica-lo.
  if (formEl.dataset.meuPerfilQuantityRendererBoundV1 === "1") {
    return;
  }

  Object.keys(quantityValuesByRule || {}).forEach((rawRuleKey) => {
    const ruleKey = normalizeMenuKey(rawRuleKey);
    if (!ruleKey) {
      return;
    }
    const hiddenInputEl = document.createElement("input");
    hiddenInputEl.type = "hidden";
    hiddenInputEl.name = `process_quantity_payload__${ruleKey}`;
    hiddenInputEl.value = JSON.stringify(normalizeProcessQuantityItems(quantityValuesByRule[ruleKey]));
    hiddenInputEl.setAttribute("data-meu-perfil-quantity-payload", "1");
    formEl.appendChild(hiddenInputEl);
  });
}

function renderMeuPerfilQuantityGroups() {
  const personalCardEl = document.getElementById("perfil-pessoal-card");
  const readonlyGridEl = personalCardEl ? personalCardEl.querySelector(".profile-readonly .personal-grid") : null;
  const formEl = personalCardEl ? personalCardEl.querySelector(".profile-edit-form") : null;
  const editGridEl = formEl ? formEl.querySelector(".personal-grid") : null;
  const setting = getSidebarMenuSetting(MEU_PERFIL_MENU_KEY);
  const normalizedRules = normalizeProcessQuantityRules(setting && setting.process_quantity_fields);
  if (!readonlyGridEl && !editGridEl) {
    return;
  }

  if (readonlyGridEl) {
    readonlyGridEl.querySelectorAll("[data-meu-perfil-quantity-generated='1']").forEach((node) => node.remove());
  }
  if (editGridEl) {
    editGridEl.querySelectorAll("[data-meu-perfil-quantity-generated='1']").forEach((node) => node.remove());
  }

  if (!setting || !normalizedRules.length) {
    syncMeuPerfilQuantityHiddenInputs({});
    return;
  }

  const processValuesByField = collectCurrentMeuPerfilProcessValues();
  const quantityValuesByRule = collectCurrentMeuPerfilQuantityValues();
  const nextQuantityValuesByRule = { ...quantityValuesByRule };
  const optionMetaByKey = buildProcessOptionMetaMap(setting);
  const activeSectionKey = normalizeMenuKey(meuPerfilSelectedProfileSection || (profilePersonalSections[0] && profilePersonalSections[0].key) || "");

  normalizedRules.forEach((rule) => {
    const ruleSectionKey = normalizeMenuKey(rule.headerKey || activeSectionKey || "");
    if (ruleSectionKey && activeSectionKey && ruleSectionKey !== activeSectionKey) {
      return;
    }
    const readOnlyAnchorEl = readonlyGridEl
      ? readonlyGridEl.querySelector(`[data-profile-field-key="${rule.quantityFieldKey}"]`)
      : null;
    const editAnchorEl = editGridEl
      ? editGridEl.querySelector(`[data-profile-field-key="${rule.quantityFieldKey}"]`)
      : null;

    const sourceValueRaw = Number.parseInt(String(processValuesByField[rule.quantityFieldKey] || "").trim(), 10);
    const desiredCount = Number.isFinite(sourceValueRaw)
      ? Math.min(Math.max(sourceValueRaw, 0), rule.maxItems)
      : 0;
    // Ordem do campo origem: a que ja tem no formulario (a variavel profilePersonalVisibleFields nao existe neste escopo).
    const originAnchorEl = editAnchorEl || readOnlyAnchorEl;
    const baseOrder = (originAnchorEl && Number.parseInt(getComputedStyle(originAnchorEl).order, 10)) || 0;
    if (readOnlyAnchorEl) {
      readOnlyAnchorEl.style.order = String(baseOrder);
    }
    if (editAnchorEl) {
      editAnchorEl.style.order = String(baseOrder);
    }
    const existingItems = normalizeProcessQuantityItems(nextQuantityValuesByRule[rule.key]);
    const nextItems = [];
    for (let index = 0; index < desiredCount; index += 1) {
      nextItems.push(existingItems[index] && typeof existingItems[index] === "object"
        ? { ...existingItems[index] }
        : {});
    }
    nextQuantityValuesByRule[rule.key] = nextItems;

    // Leitura: o bloco por colunas (renderReadonlyRuleQuantityReadonlyV1) substitui este bloco empilhado; nao gerar duplicado.
    if (false && readonlyGridEl && nextItems.length) {
      const groupEl = document.createElement("div");
      groupEl.className = "personal-item";
      groupEl.style.gridColumn = "1 / -1";
      // Grupo repetido no fim da aba (depois dos campos fixos, ordem 190/200), por pedido.
      groupEl.style.order = "300";
      groupEl.setAttribute("data-profile-section-pane", ruleSectionKey || "");
      groupEl.setAttribute("data-meu-perfil-quantity-generated", "1");

      const titleEl = document.createElement("span");
      titleEl.className = "personal-label";
      titleEl.textContent = rule.label;
      groupEl.appendChild(titleEl);

      nextItems.forEach((itemValues, index) => {
        const itemWrapEl = document.createElement("div");
        itemWrapEl.className = "dynamic-process-quantity-item";
        itemWrapEl.style.marginTop = index === 0 ? "8px" : "12px";

        const itemHeadingEl = document.createElement("strong");
        itemHeadingEl.className = "personal-value";
        itemHeadingEl.textContent = `${rule.itemLabel} ${index + 1}`;
        itemWrapEl.appendChild(itemHeadingEl);

        rule.repeatedFieldKeys.forEach((fieldKey) => {
          const fieldMeta = optionMetaByKey.get(fieldKey) || {};
          const valueRowEl = document.createElement("div");
          valueRowEl.className = "dynamic-process-quantity-value-row";

          const valueLabelEl = document.createElement("span");
          valueLabelEl.className = "dynamic-process-quantity-value-label";
          valueLabelEl.textContent = `${fieldMeta.label || profilePersonalFieldLabels[fieldKey] || fieldKey}:`;

          const rawValue = String(itemValues[fieldKey] || "").trim();
          const valueTextEl = document.createElement("strong");
          valueTextEl.className = "personal-value";
          valueTextEl.textContent = normalizeProcessFieldType(fieldMeta.fieldType) === "flag"
            ? (isTruthyFlagValue(rawValue) ? "Sim" : "Não")
            : (formatIsoDatePtV1(rawValue) || "-");

          valueRowEl.appendChild(valueLabelEl);
          valueRowEl.appendChild(valueTextEl);
          itemWrapEl.appendChild(valueRowEl);
        });

        groupEl.appendChild(itemWrapEl);
      });

      if (readOnlyAnchorEl && readOnlyAnchorEl.parentNode === readonlyGridEl) {
        readonlyGridEl.insertBefore(groupEl, readOnlyAnchorEl.nextSibling);
      } else {
        readonlyGridEl.appendChild(groupEl);
      }
    }

    if (false && editGridEl && nextItems.length) {
      const blockEl = document.createElement("div");
      blockEl.className = "field full dynamic-process-quantity-editor-block";
      blockEl.style.order = "300";
      blockEl.setAttribute("data-profile-section-pane", ruleSectionKey || "");
      blockEl.setAttribute("data-meu-perfil-quantity-generated", "1");
      blockEl.setAttribute("data-meu-perfil-quantity-source-key", rule.quantityFieldKey);

      const titleEl = document.createElement("label");
      titleEl.className = "dynamic-process-quantity-title";
      titleEl.textContent = rule.label;
      blockEl.appendChild(titleEl);

      nextItems.forEach((itemValues, index) => {
        const itemWrapEl = document.createElement("div");
        itemWrapEl.className = "dynamic-process-quantity-item-edit";

        const itemHeadingEl = document.createElement("h4");
        itemHeadingEl.textContent = `${rule.itemLabel} ${index + 1}`;
        itemWrapEl.appendChild(itemHeadingEl);

        const itemGridEl = document.createElement("div");
        itemGridEl.className = "grid settings-general-grid";

        rule.repeatedFieldKeys.forEach((fieldKey) => {
          const fieldMeta = optionMetaByKey.get(fieldKey) || {};
          const fieldType = normalizeProcessFieldType(fieldMeta.fieldType);
          const fieldContainerEl = document.createElement("div");
          fieldContainerEl.className = "field";

          const inputId = `meu_perfil_quantity_${rule.key}_${index}_${fieldKey}`.replace(/[^a-z0-9_]+/gi, "_");
          const currentValue = String(itemValues[fieldKey] || "").trim();
          const labelEl = document.createElement("label");
          labelEl.setAttribute("for", inputId);
          labelEl.textContent = fieldMeta.isRequired ? `${fieldMeta.label || profilePersonalFieldLabels[fieldKey] || fieldKey} *` : (fieldMeta.label || profilePersonalFieldLabels[fieldKey] || fieldKey);
          fieldContainerEl.appendChild(labelEl);

          let controlEl = null;
          if (fieldType === "flag") {
            const wrapperEl = document.createElement("label");
            wrapperEl.className = "profile-custom-flag-control";
            controlEl = document.createElement("input");
            controlEl.type = "checkbox";
            controlEl.value = "1";
            controlEl.checked = isTruthyFlagValue(currentValue);
            wrapperEl.appendChild(controlEl);
            const spanEl = document.createElement("span");
            spanEl.className = "profile-flag-state-v1";
            wrapperEl.appendChild(spanEl);
            fieldContainerEl.appendChild(wrapperEl);
          } else if (fieldType === "list") {
            controlEl = document.createElement("select");
            const placeholderEl = document.createElement("option");
            placeholderEl.value = "";
            placeholderEl.textContent = "Selecione";
            controlEl.appendChild(placeholderEl);
            (Array.isArray(fieldMeta.listOptions) ? fieldMeta.listOptions : []).forEach((optionValue) => {
              const optionEl = document.createElement("option");
              optionEl.value = String(optionValue || "").trim();
              optionEl.textContent = String(optionValue || "").trim();
              optionEl.selected = optionEl.value === currentValue;
              controlEl.appendChild(optionEl);
            });
            fieldContainerEl.appendChild(controlEl);
          } else {
            controlEl = document.createElement("input");
            controlEl.type = getDynamicProcessInputType(fieldType);
            controlEl.value = currentValue;
            if (fieldType === "date" && !currentValue) {
              controlEl.placeholder = "dd/mm/aaaa";
            }
            if (fieldMeta.size && processTextualTypes.has(fieldType)) {
              controlEl.maxLength = Number(fieldMeta.size) || 255;
            }
            fieldContainerEl.appendChild(controlEl);
          }

          if (!controlEl) {
            return;
          }
          controlEl.id = inputId;
          controlEl.name = `process_quantity_field__${rule.key}__${index}__${fieldKey}`;
          if (fieldMeta.isRequired && fieldType !== "flag") {
            controlEl.required = true;
          }
          controlEl.setAttribute("data-meu-perfil-quantity-rule-key", rule.key);
          controlEl.setAttribute("data-meu-perfil-quantity-index", String(index));
          controlEl.setAttribute("data-meu-perfil-quantity-field-key", fieldKey);
          ["input", "change"].forEach((eventName) => {
            controlEl.addEventListener(eventName, () => {
              syncMeuPerfilQuantityHiddenInputs(collectCurrentMeuPerfilQuantityValues());
            });
          });

          itemGridEl.appendChild(fieldContainerEl);
        });

        itemWrapEl.appendChild(itemGridEl);
        blockEl.appendChild(itemWrapEl);
      });

      if (editAnchorEl && editAnchorEl.parentNode === editGridEl) {
        editGridEl.insertBefore(blockEl, editAnchorEl.nextSibling);
      } else {
        editGridEl.appendChild(blockEl);
      }
    }
  });

  syncMeuPerfilQuantityHiddenInputs(nextQuantityValuesByRule);
  if (typeof window.reorderMeuPerfilProfileFields === "function") {
    window.reorderMeuPerfilProfileFields();
  }
}

let lastDynamicProcessQuantityRenderArgsV1 = null;

// Multiplicar: + e - alteram so os blocos da regra (o cartao de processo nao e reaberto).
// removeIndex: remove aquele item (botao - ao lado do item); sem indice, remove o ultimo.
// Maximo efetivo: Multiplicar com opcoes unicas = nº de opcoes da lista alvo (ou maxItems, se menor).
function getMultiplyMaxItemsV1(rule, setting) {
  if (!rule.unique) {
    return rule.maxItems;
  }
  const targetMeta = buildProcessOptionMetaMap(setting).get(rule.repeatedFieldKeys[0]) || {};
  const optionsCount = targetMeta.fieldType === "list" ? (targetMeta.listOptions || []).length : 0;
  return Math.min(rule.maxItems, optionsCount);
}

// Opcoes da lista alvo que ainda nao foram usadas por outros itens (o valor do proprio item continua disponivel).
function getUniqueMultiplyAvailableOptionsV1(fieldMeta, items, index, fieldKey) {
  const usedElsewhere = new Set(
    items
      .filter((_, itemIndex) => itemIndex !== index)
      .map((itemValues) => String((itemValues && itemValues[fieldKey]) || "").trim())
      .filter(Boolean)
  );
  return (fieldMeta.listOptions || []).filter((optionValue) => !usedElsewhere.has(String(optionValue || "")));
}

// Multiplicar ligado a um campo de quantidade (docs/specs/multiplicar-campo-quantidade-v1.md): o numero
// indicado manda no numero de linhas. As linhas escondidas ficam em memoria enquanto se reescreve o numero.
let linkedMultiplyMemoryV1 = {};

function linkedMultiplyCountV1(rawValue, maxItems) {
  const parsed = Number.parseInt(String(rawValue || "").trim(), 10);
  return Number.isFinite(parsed) ? Math.min(Math.max(parsed, 0), maxItems) : 0;
}

function mergeLinkedMultiplyItemsV1(currentItems, memoryItems) {
  return currentItems.concat((memoryItems || []).slice(currentItems.length));
}

// Ao escrever no campo de quantidade, refaz os blocos ligados a ele.
function refreshLinkedMultiplyV1(menuKey, fieldKey) {
  if (!dynamicProcessEditGridEl || !lastDynamicProcessQuantityRenderArgsV1) {
    return;
  }
  const renderArgs = lastDynamicProcessQuantityRenderArgsV1.slice();
  const isLinked = normalizeProcessQuantityRules(renderArgs[1] && renderArgs[1].process_quantity_fields)
    .some((rule) => rule.quantityFieldKey === fieldKey);
  if (!isLinked) {
    return;
  }
  renderArgs[5] = collectCurrentDynamicProcessQuantityValues(normalizeMenuKey(menuKey));
  dynamicProcessEditGridEl.querySelectorAll(".dynamic-process-quantity-editor-block").forEach((el) => el.remove());
  if (dynamicProcessReadOnlyGridEl) {
    dynamicProcessReadOnlyGridEl.querySelectorAll(".dynamic-process-quantity-group").forEach((el) => el.remove());
  }
  renderDynamicProcessQuantityGroups(...renderArgs);
  relayoutProcessGridV1(dynamicProcessEditGridEl);
}

function changeDynamicProcessMultiplyCountV1(menuKey, rule, delta, removeIndex = -1) {
  const values = collectCurrentDynamicProcessQuantityValues(normalizeMenuKey(menuKey));
  const items = normalizeProcessQuantityItems(values[rule.key]);
  const setting = lastDynamicProcessQuantityRenderArgsV1 ? lastDynamicProcessQuantityRenderArgsV1[1] : null;
  if (delta > 0 && items.length < getMultiplyMaxItemsV1(rule, setting)) {
    items.push({});
  }
  if (delta < 0 && items.length > 0) {
    if (removeIndex >= 0 && removeIndex < items.length) {
      items.splice(removeIndex, 1);
    } else {
      items.pop();
    }
  }
  values[rule.key] = items;
  if (!lastDynamicProcessQuantityRenderArgsV1) {
    return;
  }
  const renderArgs = lastDynamicProcessQuantityRenderArgsV1.slice();
  renderArgs[5] = values;
  if (dynamicProcessEditGridEl) {
    dynamicProcessEditGridEl.querySelectorAll(".dynamic-process-quantity-editor-block").forEach((el) => el.remove());
  }
  if (dynamicProcessReadOnlyGridEl) {
    dynamicProcessReadOnlyGridEl.querySelectorAll(".dynamic-process-quantity-group").forEach((el) => el.remove());
  }
  renderDynamicProcessQuantityGroups(...renderArgs);
  if (dynamicProcessEditGridEl) {
    relayoutProcessGridV1(dynamicProcessEditGridEl);
  }
}

// Assinatura das regras Multiplicar ocultas: so muda quando a visibilidade delas muda.
function getMultiplyHiddenSigV1(setting, hiddenTargets) {
  const hidden = hiddenTargets || new Set();
  return normalizeProcessQuantityRules(setting && setting.process_quantity_fields)
    .filter((rule) => rule.mode === "multiply" && rule.repeatedFieldKeys.some((fieldKey) => hidden.has(fieldKey)))
    .map((rule) => rule.key)
    .sort()
    .join("|");
}

// Formulario inline: ao mudar o gatilho, refaz so os blocos de Multiplicar (sem redesenhar o cartao).
// Refaz apenas quando a visibilidade de um Multiplicar muda, para nao perder foco ao digitar.
function refreshDynamicProcessMultiplyBlocksV1(menuKey, hiddenTargets) {
  if (!dynamicProcessEditGridEl || !lastDynamicProcessQuantityRenderArgsV1) {
    return;
  }
  const renderArgs = lastDynamicProcessQuantityRenderArgsV1.slice();
  const nextSig = getMultiplyHiddenSigV1(renderArgs[1], hiddenTargets);
  const prevSig = dynamicProcessEditGridEl.dataset.multiplyHiddenSigV1 || "";
  if (prevSig === nextSig) {
    return;
  }
  const prevHidden = new Set(prevSig ? prevSig.split("|") : []);
  const nextHidden = new Set(nextSig ? nextSig.split("|") : []);
  renderArgs[5] = collectCurrentDynamicProcessQuantityValues(normalizeMenuKey(menuKey));
  renderArgs[6] = hiddenTargets;
  // Bloco que acabou de aparecer (gatilho ligado): comeca com 1 item vazio, para o campo do item ficar visivel.
  // So na transicao oculto -> visivel; remover todos os itens com + / - nao volta a criar um.
  normalizeProcessQuantityRules(renderArgs[1] && renderArgs[1].process_quantity_fields)
    .filter((rule) => rule.mode === "multiply" && prevHidden.has(rule.key) && !nextHidden.has(rule.key))
    .forEach((rule) => {
      if (!normalizeProcessQuantityItems(renderArgs[5][rule.key]).length) {
        renderArgs[5][rule.key] = [{}];
      }
    });
  dynamicProcessEditGridEl.querySelectorAll(".dynamic-process-quantity-editor-block").forEach((el) => el.remove());
  renderDynamicProcessQuantityGroups(...renderArgs);
  relayoutProcessGridV1(dynamicProcessEditGridEl);
}

// Multiplicar em registos (ex.: Agenda): os blocos vem do proprio registo (row.values[rule_key]); sem registo = vazio.
// hiddenTargets: regras subsequentes ja com os valores do registo (o render correu com o formulario vazio).
function applyDynamicProcessRecordMultiplyV1(recordValues, hiddenTargets) {
  if (!lastDynamicProcessQuantityRenderArgsV1) {
    return;
  }
  const renderArgs = lastDynamicProcessQuantityRenderArgsV1.slice();
  linkedMultiplyMemoryV1 = {};
  if (hiddenTargets) {
    renderArgs[6] = hiddenTargets;
  }
  const values = {};
  normalizeProcessQuantityRules(renderArgs[1] && renderArgs[1].process_quantity_fields)
    .filter((rule) => rule.mode === "multiply")
    .forEach((rule) => {
      const raw = recordValues && typeof recordValues === "object" ? recordValues[rule.key] : "";
      let parsed = [];
      try {
        parsed = JSON.parse(String(raw || "[]"));
      } catch (error) {
        parsed = [];
      }
      values[rule.key] = normalizeProcessQuantityItems(parsed);
    });
  renderArgs[5] = values;
  if (dynamicProcessEditGridEl) {
    dynamicProcessEditGridEl.querySelectorAll(".dynamic-process-quantity-editor-block").forEach((el) => el.remove());
  }
  if (dynamicProcessReadOnlyGridEl) {
    dynamicProcessReadOnlyGridEl.querySelectorAll(".dynamic-process-quantity-group").forEach((el) => el.remove());
  }
  renderDynamicProcessQuantityGroups(...renderArgs);
  if (dynamicProcessEditGridEl) {
    relayoutProcessGridV1(dynamicProcessEditGridEl);
  }
}

// Botao + de Multiplicar: fica embaixo dos itens (padrao do campo tipo linhas).
function buildDynamicProcessMultiplyToolbarV1(menuKey, rule, currentCount) {
  const toolbarEl = document.createElement("div");
  toolbarEl.className = "dynamic-process-quantity-multiply-toolbar";

  const plusEl = document.createElement("button");
  plusEl.type = "button";
  plusEl.className = "dynamic-process-row-add-v1";
  plusEl.textContent = "+";
  plusEl.setAttribute("aria-label", `Adicionar ${rule.itemLabel}`);
  plusEl.title = `Adicionar ${rule.itemLabel}`;
  plusEl.disabled = currentCount >= rule.maxItems;
  plusEl.addEventListener("click", () => changeDynamicProcessMultiplyCountV1(menuKey, rule, 1));

  toolbarEl.appendChild(plusEl);
  return toolbarEl;
}

// Multiplicar dentro de um Grupo (dentro da aba): o bloco fica no fim do grupo do campo dono
// e segue o recolher do grupo. Campo dono so de exibicao: bloco so de exibicao (sem +/-).
function appendQuantityBlockInGroupV1(gridEl, blockEl, rule, optionMetaByKey) {
  const ownerMeta = optionMetaByKey.get(rule.repeatedFieldKeys[0]) || {};
  if (ownerMeta.objectReadonly) {
    blockEl.classList.add("process-field-object-readonly-v1");
  }
  // Grupo vem do primeiro campo repetido que pertence a um grupo (o dono pode estar fora dele).
  const groupMeta = rule.repeatedFieldKeys
    .map((key) => optionMetaByKey.get(key) || {})
    // O grupo recolhido dentro da linha nao decide onde fica o bloco.
    .filter((meta) => !rule.rowGroupKey || meta.fieldGroup !== rule.rowGroupKey)
    .find((meta) => meta.fieldGroup) || ownerMeta;
  const groupKey = String(groupMeta.fieldGroup || "");
  const members = groupKey
    ? Array.from(gridEl.children).filter((el) => el.dataset.fieldGroup === groupKey)
    : [];
  if (!members.length) {
    // Os campos do dono estao todos no bloco (repetidos): o bloco leva o grupo para o titulo aparecer.
    if (groupKey) {
      blockEl.dataset.fieldGroup = groupKey;
      blockEl.dataset.fieldGroupLabel = (optionMetaByKey.get(groupKey) || {}).label || groupKey;
    }
    gridEl.appendChild(blockEl);
    // Estado sempre no fim: o bloco novo vai antes dele.
    const stateFieldEl = gridEl.querySelector(":scope > [data-state-field-v1]");
    if (stateFieldEl) {
      gridEl.appendChild(stateFieldEl);
    }
    return;
  }
  blockEl.dataset.fieldGroup = groupKey;
  const lastEl = members[members.length - 1];
  const breaks = lastEl.lineBreaksV1 || [];
  (breaks.length ? breaks[breaks.length - 1] : lastEl).after(blockEl);
  if (lastEl.classList.contains("process-field-group-collapsed-v1")) {
    blockEl.classList.add("process-field-group-collapsed-v1");
  }
}

// Campos da linha em filas de 3, cada fila a ocupar a largura toda; um campo de largura total fecha a fila.
function layoutQuantityItemLinesV1(gridEl) {
  gridEl.style.gridTemplateColumns = "";
  gridEl.classList.add("dynamic-process-quantity-lines-v1");
  let line = [];
  const closeLine = () => {
    line.forEach((fieldEl) => { fieldEl.style.gridColumn = `span ${12 / line.length}`; });
    line = [];
  };
  Array.from(gridEl.children).forEach((fieldEl) => {
    if (fieldEl.style.gridColumn === "1 / -1") {
      closeLine();
      return;
    }
    line.push(fieldEl);
    if (line.length === 3) {
      closeLine();
    }
  });
  closeLine();
}

// Grupo recolhido dentro da linha: mesma barra e chevron dos Grupos (docs/specs/grupos-de-campos-v1.md).
function appendQuantityRowGroupV1(itemWrapEl, rowGroupEl, label) {
  const barEl = document.createElement("div");
  barEl.className = "process-field-group-bar-v1";
  const buttonEl = document.createElement("button");
  buttonEl.type = "button";
  buttonEl.className = "process-field-group-toggle-v1";
  const chevronEl = document.createElement("span");
  chevronEl.className = "process-field-layout-chevron-v1";
  chevronEl.setAttribute("aria-hidden", "true");
  chevronEl.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" focusable="false"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const titleEl = document.createElement("span");
  titleEl.className = "process-field-group-title-v1";
  titleEl.textContent = label;
  buttonEl.append(chevronEl, titleEl);
  barEl.appendChild(buttonEl);
  const setCollapsed = (collapsed) => {
    buttonEl.setAttribute("aria-expanded", collapsed ? "false" : "true");
    buttonEl.setAttribute("aria-label", `${collapsed ? "Mostrar" : "Ocultar"} ${label}`);
    rowGroupEl.classList.toggle("process-field-group-collapsed-v1", collapsed);
  };
  setCollapsed(true);
  buttonEl.addEventListener("click", () => setCollapsed(buttonEl.getAttribute("aria-expanded") === "true"));
  // Campo invalido num grupo fechado: abre-o para o navegador mostrar o aviso.
  rowGroupEl.addEventListener("invalid", () => setCollapsed(false), true);
  itemWrapEl.append(barEl, rowGroupEl);
}

function renderDynamicProcessQuantityGroups(
  menuKey,
  setting,
  selectedSection,
  sectionFields,
  processValuesByField,
  processQuantityValuesByRule,
  hiddenTargets = new Set()
) {
  const cleanMenuKey = normalizeMenuKey(menuKey);
  lastDynamicProcessQuantityRenderArgsV1 = [
    menuKey, setting, selectedSection, sectionFields, processValuesByField, processQuantityValuesByRule, hiddenTargets
  ];
  if (dynamicProcessEditGridEl) {
    dynamicProcessEditGridEl.dataset.multiplyHiddenSigV1 = getMultiplyHiddenSigV1(setting, hiddenTargets);
  }
  const normalizedRules = normalizeProcessQuantityRules(setting && setting.process_quantity_fields);
  if (!normalizedRules.length) {
    syncDynamicProcessQuantityHiddenInputs(cleanMenuKey, {});
    return;
  }

  const selectedSectionKey = normalizeMenuKey(selectedSection && selectedSection.key) || "__geral__";
  const optionMetaByKey = buildProcessOptionMetaMap(setting);
  const currentSectionFieldKeys = new Set(
    Array.isArray(sectionFields)
      ? sectionFields
        .map((field) => normalizeMenuKey(field && field.key))
        .filter(Boolean)
      : []
  );
  const rulesForSection = normalizedRules.filter((rule) => {
    // Multiplicar de campo oculto por regra: nao mostra (o cabecalho pode continuar visivel).
    if (rule.mode === "multiply" && rule.repeatedFieldKeys.some((fieldKey) => hiddenTargets.has(fieldKey))) {
      return false;
    }
    if (rule.headerKey) {
      return rule.headerKey === selectedSectionKey;
    }
    return currentSectionFieldKeys.has(rule.quantityFieldKey);
  });

  if (!rulesForSection.length) {
    syncDynamicProcessQuantityHiddenInputs(cleanMenuKey, processQuantityValuesByRule || {});
    return;
  }

  const nextQuantityValuesByRule = {
    ...(processQuantityValuesByRule && typeof processQuantityValuesByRule === "object"
      ? processQuantityValuesByRule
      : {})
  };

  rulesForSection.forEach((rule) => {
    const isMultiplyRule = rule.mode === "multiply";
    let existingItems = normalizeProcessQuantityItems(nextQuantityValuesByRule[rule.key]);
    const isLinkedRule = isMultiplyRule && optionMetaByKey.has(rule.quantityFieldKey);
    let desiredCount = 0;
    if (isLinkedRule) {
      existingItems = mergeLinkedMultiplyItemsV1(existingItems, linkedMultiplyMemoryV1[rule.key]);
      linkedMultiplyMemoryV1[rule.key] = existingItems;
      const quantityControlEl = dynamicProcessEditFormEl
        ? dynamicProcessEditFormEl.querySelector(`[name="process_field__${rule.quantityFieldKey}"]`)
        : null;
      desiredCount = linkedMultiplyCountV1(
        quantityControlEl ? quantityControlEl.value : processValuesByField[rule.quantityFieldKey],
        rule.maxItems
      );
    } else if (isMultiplyRule) {
      desiredCount = Math.min(existingItems.length, getMultiplyMaxItemsV1(rule, setting));
    } else {
      const sourceValueRaw = Number.parseInt(String(processValuesByField[rule.quantityFieldKey] || "").trim(), 10);
      desiredCount = Number.isFinite(sourceValueRaw)
        ? Math.min(Math.max(sourceValueRaw, 0), rule.maxItems)
        : 0;
    }
    const nextItems = [];

    for (let index = 0; index < desiredCount; index += 1) {
      nextItems.push(existingItems[index] && typeof existingItems[index] === "object"
        ? { ...existingItems[index] }
        : {});
    }

    nextQuantityValuesByRule[rule.key] = nextItems;

    if (dynamicProcessReadOnlyGridEl) {
      const readOnlyBlockEl = document.createElement("div");
      readOnlyBlockEl.className = "dynamic-process-quantity-group";
      readOnlyBlockEl.dataset.processQuantityRuleKey = rule.key;

      // Multiplicar: sem titulo do bloco (o rotulo de cada campo ja mostra o nome), como no modo edicao.
      if (!isMultiplyRule) {
        const readOnlyTitleEl = document.createElement("div");
        readOnlyTitleEl.className = "dynamic-process-quantity-title";
        readOnlyTitleEl.textContent = rule.label;
        readOnlyBlockEl.appendChild(readOnlyTitleEl);
      }

      if (!nextItems.length) {
        const emptyEl = document.createElement("p");
        emptyEl.className = "empty";
        emptyEl.textContent = `Sem ${String(rule.itemLabel || "item").toLowerCase()}s registados.`;
        readOnlyBlockEl.appendChild(emptyEl);
      } else {
        nextItems.forEach((itemValues, index) => {
          const itemCardEl = document.createElement("div");
          itemCardEl.className = "personal-item dynamic-process-quantity-item";

          const itemLabelEl = document.createElement("span");
          itemLabelEl.className = "personal-label";
          itemLabelEl.textContent = `${rule.itemLabel} ${index + 1}`;
          itemCardEl.appendChild(itemLabelEl);

          rule.repeatedFieldKeys.forEach((fieldKey) => {
            const fieldMeta = optionMetaByKey.get(fieldKey) || {};
            const valueRowEl = document.createElement("div");
            valueRowEl.className = "dynamic-process-quantity-value-row";

            const valueLabelEl = document.createElement("span");
            valueLabelEl.className = "dynamic-process-quantity-value-label";
            valueLabelEl.textContent = `${fieldMeta.label || fieldKey}:`;

            const rawValue = String(itemValues[fieldKey] || "").trim();
            const valueTextEl = document.createElement("strong");
            valueTextEl.className = "personal-value";
            valueTextEl.textContent = normalizeProcessFieldType(fieldMeta.fieldType) === "flag"
              ? (isTruthyFlagValue(rawValue) ? "Sim" : "Não")
              : (formatIsoDatePtV1(rawValue) || "-");

            valueRowEl.appendChild(valueLabelEl);
            valueRowEl.appendChild(valueTextEl);
            itemCardEl.appendChild(valueRowEl);
          });

          readOnlyBlockEl.appendChild(itemCardEl);
        });
      }

      appendQuantityBlockInGroupV1(dynamicProcessReadOnlyGridEl, readOnlyBlockEl, rule, optionMetaByKey);
    }

    if (dynamicProcessEditGridEl) {
      const editBlockEl = document.createElement("div");
      editBlockEl.className = "field full dynamic-process-quantity-editor-block";
      editBlockEl.dataset.processQuantityRuleKey = rule.key;
      if (isMultiplyRule) {
        // Campo dono da regra: ocultar por regra (applyProcessSubsequentVisibilityToFormV1) sem redesenhar.
        editBlockEl.dataset.processQuantityOwnerKeyV1 = rule.repeatedFieldKeys[0] || "";
      }
      // Dono Só leitura no grupo (ex.: Departamento na Equipa): as linhas são fixas, sem + nem −.
      const fixedRowsV1 = (rule.readOnlyFields || []).includes(rule.repeatedFieldKeys[0]);
      const ownerReadonlyV1 = fixedRowsV1 || Boolean((optionMetaByKey.get(rule.repeatedFieldKeys[0]) || {}).objectReadonly);

      // Multiplicar: sem titulo do bloco (o rotulo do campo do item ja mostra o nome), como no Perfil de autorizacao.
      if (!isMultiplyRule) {
        const blockTitleEl = document.createElement("label");
        blockTitleEl.className = "dynamic-process-quantity-title";
        blockTitleEl.textContent = rule.label;
        editBlockEl.appendChild(blockTitleEl);
      }

      if (!nextItems.length) {
        const emptyEl = document.createElement("p");
        emptyEl.className = "empty";
        emptyEl.textContent = isMultiplyRule
          ? (ownerReadonlyV1 ? "Nenhum item registado." : "Nenhum item registado. Use + para adicionar.")
          : `Informe ${rule.quantityFieldKey === rule.itemLabel ? "uma quantidade" : "a quantidade"} para gerar blocos.`;
        editBlockEl.appendChild(emptyEl);
      } else {
        nextItems.forEach((itemValues, index) => {
          const itemWrapEl = document.createElement("div");
          itemWrapEl.className = "dynamic-process-quantity-item-edit";

          // Multiplicar: sem titulo "Item N" (padrao do campo tipo linhas).
          if (!isMultiplyRule) {
            const itemHeadingEl = document.createElement("h4");
            itemHeadingEl.textContent = `${rule.itemLabel} ${index + 1}`;
            itemWrapEl.appendChild(itemHeadingEl);
          }

          const itemGridEl = document.createElement("div");
          itemGridEl.className = "grid settings-general-grid";
          // Campos do mesmo item lado a lado (ex.: Departamento e Cargo).
          if (rule.repeatedFieldKeys.length > 1) {
            const columnCountV1 = rule.repeatedFieldKeys
              .filter((fieldKey) => !(optionMetaByKey.get(fieldKey) || {}).departmentRoleOptions).length;
            itemGridEl.style.gridTemplateColumns = `repeat(${columnCountV1}, minmax(0, 1fr))`;
          }

          const rowGroupEl = document.createElement("div");
          rowGroupEl.className = "grid settings-general-grid";

          rule.repeatedFieldKeys.forEach((fieldKey) => {
            const fieldMeta = optionMetaByKey.get(fieldKey) || {};
            const fieldType = normalizeProcessFieldType(fieldMeta.fieldType);
            const fieldContainerEl = document.createElement("div");
            fieldContainerEl.className = "field";

            const inputId = `dynamic_quantity_${cleanMenuKey}_${rule.key}_${index}_${fieldKey}`
              .replace(/[^a-z0-9_]+/gi, "_");
            const currentValue = String(itemValues[fieldKey] || "").trim();

            const labelEl = document.createElement("label");
            labelEl.setAttribute("for", inputId);
            labelEl.textContent = fieldMeta.isRequired ? `${fieldMeta.label || fieldKey} *` : (fieldMeta.label || fieldKey);
            fieldContainerEl.appendChild(labelEl);

            if ((rule.readOnlyFields || []).includes(fieldKey)) {
              fieldContainerEl.appendChild(
                buildDynamicProcessQuantityReadonlyControlV2(inputId, rule.key, index, fieldKey, currentValue)
              );
            } else if (fieldMeta.departmentRoleOptions) {
              fieldContainerEl.style.gridColumn = "1 / -1";
              fieldContainerEl.appendChild(
                buildDepartmentRolesControlV1(inputId, rule, index, fieldKey, itemValues, fieldMeta.departmentRoleOptions, itemGridEl)
              );
            } else if (fieldType === "flag") {
              const wrapperEl = document.createElement("label");
              wrapperEl.className = "profile-custom-flag-control";

              const inputEl = document.createElement("input");
              inputEl.id = inputId;
              inputEl.type = "checkbox";
              inputEl.value = "1";
              inputEl.checked = isTruthyFlagValue(currentValue);
              inputEl.defaultChecked = inputEl.checked;
              inputEl.setAttribute("data-process-quantity-rule-key", rule.key);
              inputEl.setAttribute("data-process-quantity-index", String(index));
              inputEl.setAttribute("data-process-quantity-field-key", fieldKey);

              const textEl = document.createElement("span");
              textEl.className = "profile-flag-state-v1";

              wrapperEl.appendChild(inputEl);
              wrapperEl.appendChild(textEl);
              fieldContainerEl.appendChild(wrapperEl);
            } else if (fieldType === "list") {
              const selectEl = document.createElement("select");
              selectEl.id = inputId;
              selectEl.required = Boolean(fieldMeta.isRequired);
              selectEl.setAttribute("data-process-quantity-rule-key", rule.key);
              selectEl.setAttribute("data-process-quantity-index", String(index));
              selectEl.setAttribute("data-process-quantity-field-key", fieldKey);

              const defaultOptionEl = document.createElement("option");
              defaultOptionEl.value = "";
              defaultOptionEl.textContent = "Selecione";
              selectEl.appendChild(defaultOptionEl);

              const selectableOptions = rule.unique
                ? getUniqueMultiplyAvailableOptionsV1(fieldMeta, nextItems, index, fieldKey)
                : (Array.isArray(fieldMeta.listOptions) ? fieldMeta.listOptions : []);
              selectableOptions.forEach((optionValue) => {
                const optionEl = document.createElement("option");
                optionEl.value = String(optionValue || "");
                optionEl.textContent = String(optionValue || "");
                if (String(optionValue || "") === currentValue) {
                  optionEl.selected = true;
                }
                selectEl.appendChild(optionEl);
              });

              if (rule.unique) {
                selectEl.addEventListener("change", () => changeDynamicProcessMultiplyCountV1(cleanMenuKey, rule, 0));
              }
              fieldContainerEl.appendChild(selectEl);
            } else {
              const inputEl = document.createElement("input");
              const normalizedValue = fieldType === "date"
                ? normalizeDateInputValue(currentValue)
                : currentValue;
              inputEl.id = inputId;
              inputEl.type = getDynamicProcessInputType(fieldType);
              inputEl.value = normalizedValue;
              inputEl.defaultValue = normalizedValue;
              inputEl.required = Boolean(fieldMeta.isRequired);
              if (fieldType === "number") {
                inputEl.inputMode = "numeric";
              }
              if (
                typeof fieldMeta.size === "number" &&
                fieldMeta.size > 0 &&
                processTextualTypes.has(fieldType)
              ) {
                inputEl.maxLength = fieldMeta.size;
              }
              inputEl.setAttribute("data-process-quantity-rule-key", rule.key);
              inputEl.setAttribute("data-process-quantity-index", String(index));
              inputEl.setAttribute("data-process-quantity-field-key", fieldKey);
              fieldContainerEl.appendChild(inputEl);
            }

            (rule.rowGroupKey && fieldMeta.fieldGroup === rule.rowGroupKey ? rowGroupEl : itemGridEl)
              .appendChild(fieldContainerEl);
          });
          if (rule.rowGroupKey) {
            layoutQuantityItemLinesV1(itemGridEl);
            layoutQuantityItemLinesV1(rowGroupEl);
          }

          if (isMultiplyRule && !isLinkedRule && !fixedRowsV1) {
            // Campo a esquerda, botao - a direita do proprio item (alinhado na base do campo).
            const itemRowEl = document.createElement("div");
            itemRowEl.className = "dynamic-process-quantity-item-row-v1";
            itemRowEl.appendChild(itemGridEl);
            const removeItemEl = document.createElement("button");
            removeItemEl.type = "button";
            removeItemEl.className = "dynamic-process-row-remove-v1";
            removeItemEl.textContent = "−";
            removeItemEl.setAttribute("aria-label", `Remover ${rule.itemLabel} ${index + 1}`);
            removeItemEl.title = `Remover ${rule.itemLabel} ${index + 1}`;
            removeItemEl.addEventListener("click", () => changeDynamicProcessMultiplyCountV1(cleanMenuKey, rule, -1, index));
            itemRowEl.appendChild(removeItemEl);
            itemWrapEl.appendChild(itemRowEl);
          } else {
            itemWrapEl.appendChild(itemGridEl);
          }
          if (rowGroupEl.children.length) {
            appendQuantityRowGroupV1(
              itemWrapEl, rowGroupEl, (optionMetaByKey.get(rule.rowGroupKey) || {}).label || rule.rowGroupKey
            );
          }
          editBlockEl.appendChild(itemWrapEl);
        });
      }

      // Opcoes unicas sem opcao restante: o + some (nao fica desabilitado).
      if (isMultiplyRule && !isLinkedRule && !fixedRowsV1 && !(rule.unique && nextItems.length >= getMultiplyMaxItemsV1(rule, setting))) {
        editBlockEl.appendChild(buildDynamicProcessMultiplyToolbarV1(cleanMenuKey, rule, nextItems.length));
      }

      appendQuantityBlockInGroupV1(dynamicProcessEditGridEl, editBlockEl, rule, optionMetaByKey);
    }
  });

  // Bloco sem campos do dono no grid: o titulo do grupo so existe depois de applyProcessFieldGroupsV1.
  [dynamicProcessEditGridEl, dynamicProcessReadOnlyGridEl].forEach((gridEl) => {
    if (!gridEl || typeof applyProcessFieldGroupsV1 !== "function") {
      return;
    }
    const children = Array.from(gridEl.children);
    const hasOrphanGroup = children.some(
      (el) => el.dataset.fieldGroup && !children.some((bar) => bar.dataset.fieldGroupBar === el.dataset.fieldGroup)
    );
    if (hasOrphanGroup) {
      applyProcessFieldGroupsV1(gridEl);
      // Estado fica sempre no fim do formulario (o bloco acabado de criar nao o pode empurrar).
      const stateFieldEl = gridEl.querySelector(":scope > [data-state-field-v1]");
      if (stateFieldEl) {
        gridEl.appendChild(stateFieldEl);
      }
      relayoutProcessGridV1(gridEl);
    }
  });
  syncDynamicProcessQuantityHiddenInputs(cleanMenuKey, nextQuantityValuesByRule);
}

function collectCurrentDynamicProcessValues(menuKey) {
  const cleanMenuKey = normalizeMenuKey(menuKey);
  const baseValues = (
    menuProcessValuesMap &&
    menuProcessValuesMap[cleanMenuKey] &&
    typeof menuProcessValuesMap[cleanMenuKey] === "object"
  )
    ? { ...menuProcessValuesMap[cleanMenuKey] }
    : {};
  if (!dynamicProcessEditFormEl) {
    return baseValues;
  }

  const controls = dynamicProcessEditFormEl.querySelectorAll("[name^='process_field__']");
  controls.forEach((controlEl) => {
    const fieldKey = normalizeMenuKey(String(controlEl.getAttribute("name") || "").replace(/^process_field__/, ""));
    if (!fieldKey) {
      return;
    }
    if (controlEl.type === "checkbox") {
      baseValues[fieldKey] = controlEl.checked ? "1" : "0";
      return;
    }
    baseValues[fieldKey] = String(controlEl.value || "").trim();
  });

  return baseValues;
}

//###################################################################################
// (V2) CAMPO SO LEITURA DO GRUPO MULTIPLICAR (Configuracao dos campos > Só leitura)
//###################################################################################
// Mostra o valor (ex.: disponibilidade e ligacao de escala da propria pessoa em Contactos) sem permitir editar.
function buildDynamicProcessQuantityReadonlyControlV2(inputId, ruleKey, index, fieldKey, currentValue) {
  const inputEl = document.createElement("input");
  inputEl.id = inputId;
  inputEl.type = "text";
  inputEl.className = "readonly-field";
  inputEl.readOnly = true;
  inputEl.tabIndex = -1;
  inputEl.value = currentValue;
  inputEl.defaultValue = currentValue;
  inputEl.setAttribute("data-process-quantity-rule-key", ruleKey);
  inputEl.setAttribute("data-process-quantity-index", String(index));
  inputEl.setAttribute("data-process-quantity-field-key", fieldKey);
  return inputEl;
}

//###################################################################################
// (V3) CARGOS DO DEPARTAMENTO (fonte "Cargos do departamento"): varios por linha
//###################################################################################
// Mesmo componente da selecao multipla do Perfil de autorizacao (abrir/fechar e resumo em 16_ui_feedback.js).
// As opcoes seguem o departamento escolhido na linha; o valor (nomes separados por " · ") fica num input oculto.
const DEPARTMENT_ROLES_SEPARATOR_V1 = " · ";

function buildDepartmentRolesControlV1(inputId, rule, index, fieldKey, itemValues, rolesByDepartment, itemGridEl) {
  const departmentKey = rule.repeatedFieldKeys[0];
  const storedDepartment = String(itemValues[departmentKey] || "").trim();
  const storedRoles = String(itemValues[fieldKey] || "").split("·").map((name) => name.trim()).filter(Boolean);

  const dropdownEl = document.createElement("div");
  dropdownEl.className = "admin-subprocess-multi-dropdown-v1";
  dropdownEl.setAttribute("data-multi-dropdown", "");

  const valueEl = document.createElement("input");
  valueEl.type = "hidden";
  valueEl.setAttribute("data-process-quantity-rule-key", rule.key);
  valueEl.setAttribute("data-process-quantity-index", String(index));
  valueEl.setAttribute("data-process-quantity-field-key", fieldKey);

  const triggerEl = document.createElement("button");
  triggerEl.type = "button";
  triggerEl.id = inputId;
  triggerEl.className = "admin-subprocess-multi-trigger-v1";
  triggerEl.setAttribute("aria-haspopup", "true");
  triggerEl.setAttribute("aria-expanded", "false");
  triggerEl.setAttribute("data-multi-trigger", "");
  const summaryEl = document.createElement("span");
  summaryEl.className = "admin-subprocess-multi-summary-v1";
  summaryEl.setAttribute("data-multi-summary", "");
  const chevronEl = document.createElement("span");
  chevronEl.className = "admin-subprocess-multi-chevron-v1";
  chevronEl.setAttribute("aria-hidden", "true");
  chevronEl.textContent = "▾";
  triggerEl.append(summaryEl, chevronEl);

  const panelEl = document.createElement("div");
  panelEl.className = "admin-subprocess-multi-panel-v1";
  panelEl.setAttribute("role", "group");
  panelEl.setAttribute("data-multi-fit-viewport", "");
  panelEl.style.overflowY = "auto";
  panelEl.hidden = true;
  dropdownEl.append(valueEl, triggerEl, panelEl);

  function syncValue() {
    valueEl.value = Array.from(panelEl.querySelectorAll("input:checked"))
      .map((inputEl) => inputEl.value).join(DEPARTMENT_ROLES_SEPARATOR_V1);
  }

  function renderOptions(department, selected) {
    // Cargo gravado que saiu da lista do departamento continua visivel, para o lider o poder retirar.
    const names = [...new Set([
      ...(rolesByDepartment[department] || []),
      ...(department === storedDepartment ? storedRoles : [])
    ])].sort((a, b) => a.localeCompare(b, "pt"));
    panelEl.replaceChildren(...names.map((name) => {
      const labelEl = document.createElement("label");
      labelEl.className = "admin-subprocess-toggle-v1";
      const inputEl = document.createElement("input");
      inputEl.type = "checkbox";
      inputEl.value = name;
      inputEl.checked = selected.includes(name);
      const trackEl = document.createElement("span");
      trackEl.className = "admin-subprocess-toggle-track-v1";
      trackEl.setAttribute("aria-hidden", "true");
      const thumbEl = document.createElement("span");
      thumbEl.className = "admin-subprocess-toggle-thumb-v1";
      trackEl.appendChild(thumbEl);
      const textEl = document.createElement("span");
      textEl.className = "admin-subprocess-toggle-label-v1";
      textEl.textContent = name;
      labelEl.append(inputEl, trackEl, textEl);
      return labelEl;
    }));
    syncValue();
    // Sem cargos nao ha lista para abrir (o formulario reativa botoes, por isso nao basta disabled).
    triggerEl.toggleAttribute("data-multi-trigger", names.length > 0);
    summaryEl.textContent = valueEl.value.split(DEPARTMENT_ROLES_SEPARATOR_V1).filter(Boolean).join(", ")
      || (names.length || !department ? "Selecione" : "Departamento sem cargos registados");
  }

  panelEl.addEventListener("change", syncValue);
  itemGridEl.addEventListener("change", (event) => {
    if (event.target.getAttribute("data-process-quantity-field-key") === departmentKey) {
      const department = String(event.target.value || "").trim();
      renderOptions(department, department === storedDepartment ? storedRoles : []);
    }
  });
  renderOptions(storedDepartment, storedRoles);
  return dropdownEl;
}
