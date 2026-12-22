//###################################################################################
// APPGENESIS - PROCESS ADDITIONAL FIELDS MANAGER V3
//###################################################################################

(function (window, document) {
  "use strict";

  //###################################################################################
  // (1) CONSTANTES
  //###################################################################################

  const ROOT_SELECTOR = "[data-process-additional-fields-manager-v3]";
  const SUPPORTED_TYPES = new Set(["text", "nome", "longtext", "number", "email", "phone", "date", "time", "flag", "header", "group", "list", "createdby", "createdat"]);
  const BUTTON_STYLES_V3 = new Set(["checkbox", "radio", "toggle", "segmented", "confirm"]);
  const DEFAULT_BUTTON_STYLE_V3 = "toggle";
  const LIST_BUTTON_STYLES_V3 = new Set(["radio", "segmented", "confirm"]);
  const LIST_FIELD_BUTTON_STYLES_V3 = new Set(["checkbox", "radio", "segmented", "confirm"]);

  function effectiveFieldType_v3(fieldType, buttonStyle) {
    return fieldType === "flag" && LIST_BUTTON_STYLES_V3.has(buttonStyle) ? "list" : fieldType;
  }

  function normalizeButtonStyle_v3(value) {
    const clean = toSafeString_v3(value).trim().toLowerCase();
    return BUTTON_STYLES_V3.has(clean) ? clean : DEFAULT_BUTTON_STYLE_V3;
  }
  const TEXTUAL_TYPES = new Set(["text", "nome", "number", "email", "phone"]);

  const TYPE_LABELS = {
    text: "Texto",
    nome: "Nome",
    longtext: "Texto longo",
    number: "Numero",
    email: "Email",
    phone: "Telefone",
    date: "Data",
    time: "Horário",
    flag: "Sim/Nao",
    header: "Cabecalho",
    group: "Grupo",
    list: "Lista",
    createdby: "Criado por (automático)",
    createdat: "Criado em (automático)"
  };

  //###################################################################################
  // (2) HELPERS GERAIS
  //###################################################################################

  function toSafeString_v3(value) {
    return String(value === null || value === undefined ? "" : value);
  }

  function normalizeLookup_v3(value) {
    const core = window.AppGenesisConfigurableItems || {};

    if (typeof core.normalizeLookup_v1 === "function") {
      return core.normalizeLookup_v1(value);
    }

    return toSafeString_v3(value)
      .trim()
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
  }

  function normalizeFieldType_v4(value) {
    const cleanType = normalizeLookup_v3(value).replace(/_/g, "-");

    if (SUPPORTED_TYPES.has(cleanType)) {
      return cleanType;
    }

    return "text";
  }

  function normalizeFieldKey_v3(value) {
    let cleanKey = normalizeLookup_v3(value)
      .replace(/[^a-z0-9_]+/g, "_")
      .replace(/_+/g, "_")
      .replace(/^_|_$/g, "");

    if (!cleanKey) {
      return "";
    }

    if (!cleanKey.startsWith("custom_")) {
      cleanKey = `custom_${cleanKey}`;
    }

    return cleanKey;
  }

  function getFieldGroup_v3(fieldType) {
    const cleanType = normalizeFieldType_v4(fieldType);
    return cleanType === "header" || cleanType === "group" ? cleanType : "field";
  }

  function buildGroupScopedFieldKey_v3(label, fieldType) {
    return normalizeFieldKey_v3(`${getFieldGroup_v3(fieldType)}_${label}`);
  }

  function normalizeConditionMode_v3(value) {
    return toSafeString_v3(value).trim().toLowerCase() === "multiply_unique" ? "multiply_unique" : "padrao";
  }

  function normalizeListKey_v3(value) {
    return normalizeLookup_v3(value)
      .replace(/[^a-z0-9_]+/g, "_")
      .replace(/_+/g, "_")
      .replace(/^_|_$/g, "");
  }

  // Fontes que abrem Sessao/Menu/Cabecalho: "Sessoes ativas" e "Automatico" (mesmo comportamento).
  function isSessionListSource_v3(value) {
    const clean = normalizeLookup_v3(value);
    return clean === "active_sessions" || clean === "automatic_sessions";
  }

  function normalizeListSourceType_v4(value) {
    const clean = normalizeLookup_v3(value);
    if (clean === "automatic" || clean === "field_list" || clean === "active_menus" || clean === "active_sessions" || clean === "automatic_sessions" || clean === "active_departments" || clean === "user_departments" || clean === "department_members" || clean === "department_roles" || clean === "profile_menu_tabs") return clean;
    return "manual";
  }

  function normalizeRequired_v3(value) {
    if (typeof value === "boolean") {
      return value;
    }

    return ["1", "true", "sim", "yes", "on"].includes(normalizeLookup_v3(value));
  }

  function showValidationMessage_v3(message) {
    const core = window.AppGenesisConfigurableItems || {};

    if (typeof core.showAlertDialog_v1 === "function") {
      core.showAlertDialog_v1({
        title: "Validacao",
        message
      });
      return;
    }

    if (window.console && typeof window.console.warn === "function") {
      window.console.warn("[ProcessAdditionalFieldsManagerV3]", message);
    }
  }

  function normalizeSize_v3(value, fieldType) {
    if (!TEXTUAL_TYPES.has(fieldType)) {
      return "";
    }

    const parsedSize = Number.parseInt(toSafeString_v3(value).trim(), 10);

    if (!Number.isFinite(parsedSize)) {
      return "255";
    }

    return String(Math.min(255, Math.max(1, parsedSize)));
  }

  // Rotulo do tipo: mapa conhecido, senao o texto do select de tipos do editor (vem do servidor).
  // Nunca cai em "Texto" por defeito: tipo desconhecido mostra o proprio tipo.
  function getFieldTypeLabel_v3(fieldType) {
    const key = toSafeString_v3(fieldType).trim().toLowerCase().replace(/_/g, "-");
    if (TYPE_LABELS[key]) {
      return TYPE_LABELS[key];
    }
    const typeSelect = document.querySelector("[data-additional-field-editor-type]");
    const option = typeSelect ? Array.from(typeSelect.options).find((opt) => opt.value === key) : null;
    return option && option.text ? option.text.trim() : (key || "Texto");
  }

  function getInputValue_v3(root, selector) {
    const element = root.querySelector(selector);

    if (!element) {
      return "";
    }

    if (element.type === "checkbox") {
      return element.checked ? "1" : "";
    }

    return toSafeString_v3(element.value);
  }

  function setInputValue_v3(root, selector, value) {
    const element = root.querySelector(selector);

    if (!element) {
      return;
    }

    if (element.type === "checkbox") {
      element.checked = normalizeRequired_v3(value);
      return;
    }

    element.value = toSafeString_v3(value);
  }

  function createHiddenInput_v3(name, value) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = toSafeString_v3(value);
    return input;
  }

  function getEditorRoot_v3(root) {
    return (
      root.querySelector("[data-additional-field-editor-block]") ||
      root.querySelector("[data-additional-field-editor-form]") ||
      root
    );
  }

  // Sessao/Menu ficam em blocos diferentes; o escopo do formulario alcanca os dois.
  function getSourceScope_v3(root) {
    return root.closest("form") || getEditorRoot_v3(root);
  }

  function getHiddenContainer_v3(root) {
    return root.querySelector("[data-additional-fields-hidden-container]");
  }

  function getLegacyContainer_v3(root) {
    return (
      root.querySelector("[data-additional-fields-legacy-container]") ||
      root.querySelector("[data-additional-fields-legacy]") ||
      root
    );
  }

  function getProcessFieldResolver_v3() {
    return window.AppGenesisProcessFieldOptionsResolverV1 || {};
  }

  function ensureSelectOption_v3(select, value, label) {
    if (!select) {
      return;
    }

    const cleanValue = toSafeString_v3(value).trim();
    if (!cleanValue) {
      return;
    }

    const matchedOption = Array.from(select.options || []).find((option) => {
      return toSafeString_v3(option.value).trim() === cleanValue;
    });

    if (matchedOption) {
      return;
    }

    const option = document.createElement("option");
    option.value = cleanValue;
    option.textContent = toSafeString_v3(label).trim() || cleanValue;
    option.dataset.appgenesisInjectedOption = "1";
    select.appendChild(option);
  }

  function replaceSelectOptions_v3(select, options, placeholder) {
    if (!select) {
      return;
    }

    const currentValue = toSafeString_v3(select.value).trim();
    select.innerHTML = "";

    if (placeholder) {
      const placeholderOption = document.createElement("option");
      placeholderOption.value = "";
      placeholderOption.textContent = placeholder;
      select.appendChild(placeholderOption);
    }

    (Array.isArray(options) ? options : []).forEach((option) => {
      if (!option || typeof option !== "object") {
        return;
      }

      const cleanValue = toSafeString_v3(option.key).trim();
      if (!cleanValue) {
        return;
      }

      const optionElement = document.createElement("option");
      optionElement.value = cleanValue;
      optionElement.textContent = toSafeString_v3(option.label || cleanValue).trim() || cleanValue;
      select.appendChild(optionElement);
    });

    if (currentValue) {
      ensureSelectOption_v3(select, currentValue, currentValue);
    }

    select.value = currentValue;
  }

  function getManualListLabelByKey_v3(root, listKey) {
    const cleanListKey = normalizeListKey_v3(listKey);

    if (!cleanListKey) {
      return "-";
    }

    const options = Array.from(
      root.querySelectorAll("[data-additional-field-editor-list-key] option")
    );

    const matchedOption = options.find((option) => {
      return normalizeListKey_v3(option.value) === cleanListKey;
    });

    if (matchedOption) {
      return matchedOption.textContent || cleanListKey;
    }

    return cleanListKey;
  }

  function getAutomaticSourceLabelParts_v3(processKey, sectionKey, fieldKey) {
    const resolver = getProcessFieldResolver_v3();
    const processLabel = typeof resolver.getProcessSourceProcessLabel_v1 === "function"
      ? resolver.getProcessSourceProcessLabel_v1(processKey)
      : toSafeString_v3(processKey).trim();
    const sectionLabel = typeof resolver.getProcessSourceSectionLabel_v1 === "function"
      ? resolver.getProcessSourceSectionLabel_v1(processKey, sectionKey)
      : toSafeString_v3(sectionKey).trim();
    const fieldLabel = typeof resolver.getProcessSourceFieldLabel_v1 === "function"
      ? resolver.getProcessSourceFieldLabel_v1(processKey, sectionKey, fieldKey)
      : toSafeString_v3(fieldKey).trim();

    return {
      processLabel,
      sectionLabel,
      fieldLabel
    };
  }

  function getListSourceSummary_v3(root, item) {
    if (normalizeFieldType_v4(item.fieldType) !== "list") {
      return "-";
    }

    const listSourceType = normalizeListSourceType_v4(item.listSourceType);

    if (listSourceType === "active_menus") {
      return "Menus ativos";
    }

    if (listSourceType === "automatic_sessions") {
      return "Automático";
    }

    if (isSessionListSource_v3(listSourceType)) {
      return "Sessões ativas";
    }

    if (listSourceType === "active_departments") {
      return "Departamentos ativos";
    }

    if (listSourceType === "user_departments") {
      return "Departamentos do utilizador";
    }

    if (listSourceType === "department_members") {
      return "Pessoas do mesmo departamento";
    }

    if (listSourceType === "department_roles") {
      return "Cargos do departamento";
    }

    if (listSourceType === "profile_menu_tabs") {
      return "Abas do processo selecionado";
    }

    if (listSourceType === "automatic" || listSourceType === "field_list") {
      const parts = getAutomaticSourceLabelParts_v3(
        item.automaticSourceProcessKey,
        item.automaticSourceSectionKey,
        item.automaticSourceFieldKey
      );
      const summaryParts = [
        toSafeString_v3(parts.processLabel).trim(),
        toSafeString_v3(parts.sectionLabel).trim(),
        toSafeString_v3(parts.fieldLabel).trim()
      ].filter(Boolean);

      const prefix = listSourceType === "field_list" ? "Lista de campo" : "Automática";
      return summaryParts.length
        ? `${prefix}: ${summaryParts.join(" > ")}`
        : `${prefix}: configuração incompleta`;
    }

    const manualCsvText = item.manualListItemsCsv || (item.manualListItems && item.manualListItems.length ? item.manualListItems.join(", ") : "");
    if (manualCsvText) {
      return `Manual: ${manualCsvText}`;
    }
    const listKey = normalizeListKey_v3(item.manualListKey || item.listKey);
    const listOption = listKey ? findProcessListOption_v3(root, listKey) : null;
    if (listOption) {
      return `Lista: ${listOption.textContent.trim()}`;
    }
    return listKey ? `Lista indisponível (${listKey})` : "Manual: -";
  }

  function refreshAutomaticSourceOptions_v3(root, selectedValues) {
    const resolver = getProcessFieldResolver_v3();
    const editor = getEditorRoot_v3(root);

    // Fonte "Sessoes ativas" usa Sessao/Menu proprios (refreshSessionSource_v3), com os valores gravados.
    if (isSessionListSource_v3(normalizeListSourceType_v4(getInputValue_v3(editor, "[data-additional-field-editor-list-source-type]")))) {
      refreshSessionSource_v3(root, selectedValues || {
        processKey: getInputValue_v3(getSourceScope_v3(root), "[data-additional-field-editor-source-process-key]"),
        sectionKey: getInputValue_v3(getSourceScope_v3(root), "[data-additional-field-editor-source-section-key]")
      });
      return;
    }
    const processSelect = editor.querySelector("[data-additional-field-editor-source-process-key]");
    const sectionSelect = editor.querySelector("[data-additional-field-editor-source-section-key]");
    const fieldSelect = editor.querySelector("[data-additional-field-editor-source-field-key]");
    const selectedProcessKey = toSafeString_v3(
      selectedValues && selectedValues.processKey !== undefined
        ? selectedValues.processKey
        : getInputValue_v3(editor, "[data-additional-field-editor-source-process-key]")
    ).trim();
    const selectedSectionKey = toSafeString_v3(
      selectedValues && selectedValues.sectionKey !== undefined
        ? selectedValues.sectionKey
        : getInputValue_v3(editor, "[data-additional-field-editor-source-section-key]")
    ).trim();
    const selectedFieldKey = toSafeString_v3(
      selectedValues && selectedValues.fieldKey !== undefined
        ? selectedValues.fieldKey
        : getInputValue_v3(editor, "[data-additional-field-editor-source-field-key]")
    ).trim();

    if (processSelect && typeof resolver.getProcessSourceProcessOptions_v1 === "function") {
      replaceSelectOptions_v3(
        processSelect,
        resolver.getProcessSourceProcessOptions_v1(root),
        "Selecione o processo"
      );
      ensureSelectOption_v3(
        processSelect,
        selectedProcessKey,
        typeof resolver.getProcessSourceProcessLabel_v1 === "function"
          ? resolver.getProcessSourceProcessLabel_v1(selectedProcessKey)
          : selectedProcessKey
      );
      processSelect.value = selectedProcessKey;
    }

    if (sectionSelect && typeof resolver.getProcessSourceSectionOptions_v1 === "function") {
      replaceSelectOptions_v3(
        sectionSelect,
        resolver.getProcessSourceSectionOptions_v1(selectedProcessKey),
        "Selecione a secao"
      );
      ensureSelectOption_v3(
        sectionSelect,
        selectedSectionKey,
        typeof resolver.getProcessSourceSectionLabel_v1 === "function"
          ? resolver.getProcessSourceSectionLabel_v1(selectedProcessKey, selectedSectionKey)
          : selectedSectionKey
      );
      sectionSelect.value = selectedSectionKey;
    }

    if (fieldSelect && typeof resolver.getProcessSourceFieldOptions_v1 === "function") {
      const currentListSourceType = normalizeListSourceType_v4(
        getInputValue_v3(editor, "[data-additional-field-editor-list-source-type]")
      );
      let rawFieldOptions = resolver
        .getProcessSourceFieldOptions_v1(selectedProcessKey, selectedSectionKey)
        .filter((opt) => opt && opt.fieldType !== "header" && opt.fieldType !== "group");
      if (currentListSourceType === "field_list") {
        rawFieldOptions = rawFieldOptions.filter((opt) => opt && opt.fieldType === "list");
      }
      replaceSelectOptions_v3(fieldSelect, rawFieldOptions, "Selecione o campo");
      ensureSelectOption_v3(
        fieldSelect,
        selectedFieldKey,
        typeof resolver.getProcessSourceFieldLabel_v1 === "function"
          ? resolver.getProcessSourceFieldLabel_v1(selectedProcessKey, selectedSectionKey, selectedFieldKey)
          : selectedFieldKey
      );
      fieldSelect.value = selectedFieldKey;
    }
  }

  // Lista da aba Listas escolhida no editor; vazio = opções escritas manualmente.
  function findProcessListOption_v3(root, listKey) {
    const select = getEditorRoot_v3(root).querySelector("[data-additional-field-editor-list-key]");
    if (!select) {
      return null;
    }
    return Array.from(select.options || []).find((option) => option.value === listKey && !option.dataset.appgenesisInjectedOption) || null;
  }

  function resetListSourceFields_v3(root, options) {
    const editor = getEditorRoot_v3(root);
    const safeOptions = options && typeof options === "object" ? options : {};
    const resetSourceType = safeOptions.resetSourceType !== false;
    const resetManual = safeOptions.resetManual !== false;
    const resetAutomatic = safeOptions.resetAutomatic !== false;

    if (resetSourceType) {
      setInputValue_v3(editor, "[data-additional-field-editor-list-source-type]", "manual");
    }

    if (resetManual) {
      setInputValue_v3(editor, "[data-additional-field-editor-manual-items]", "");
      setInputValue_v3(editor, "[data-additional-field-editor-list-key]", "");
    }

    if (resetAutomatic) {
      setInputValue_v3(editor, "[data-additional-field-editor-source-process-key]", "");
      setInputValue_v3(editor, "[data-additional-field-editor-source-section-key]", "");
      setInputValue_v3(editor, "[data-additional-field-editor-source-field-key]", "");
      setInputValue_v3(editor, "[data-additional-field-editor-automatic-only-active]", "");
      refreshAutomaticSourceOptions_v3(root, {
        processKey: "",
        sectionKey: "",
        fieldKey: ""
      });
    }
  }

  //###################################################################################
  // (3) LER CAMPOS EXISTENTES
  //###################################################################################

  function getLegacyValues_v3(container, name) {
    return Array.from(container.querySelectorAll(`[name="${name}"]`)).map((element) => {
      if (element.type === "checkbox") {
        return element.checked ? "1" : "";
      }

      return toSafeString_v3(element.value);
    });
  }

  function readLegacyAdditionalFields_v3(root) {
    const container = getLegacyContainer_v3(root);

    if (!container) {
      return [];
    }

    const keys = getLegacyValues_v3(container, "additional_field_key");
    const labels = getLegacyValues_v3(container, "additional_field_label");
    const types = getLegacyValues_v3(container, "additional_field_type");
    const headerKeys = getLegacyValues_v3(container, "additional_field_header_key");
    const buttonStyles = getLegacyValues_v3(container, "additional_field_button_style");
    const requiredValues = getLegacyValues_v3(container, "additional_field_required");
    const sizes = getLegacyValues_v3(container, "additional_field_size");
    const listKeys = getLegacyValues_v3(container, "additional_field_list_key");
    const listSourceTypes = getLegacyValues_v3(container, "additional_field_list_source_type");
    const manualListKeys = getLegacyValues_v3(container, "additional_field_manual_list_key");
    const manualListItemsCsvValues = getLegacyValues_v3(container, "additional_field_manual_list_items");
    const automaticSourceProcessKeys = getLegacyValues_v3(container, "additional_field_automatic_source_process_key");
    const automaticSourceSectionKeys = getLegacyValues_v3(container, "additional_field_automatic_source_section_key");
    const automaticSourceFieldKeys = getLegacyValues_v3(container, "additional_field_automatic_source_field_key");
    const automaticOnlyActiveValues = getLegacyValues_v3(container, "additional_field_automatic_only_active");
    const conditionValues = getLegacyValues_v3(container, "additional_field_is_process_condition");
    const conditionModeValues = getLegacyValues_v3(container, "additional_field_condition_mode");

    const rowsCount = Math.max(
      keys.length,
      labels.length,
      types.length,
      headerKeys.length,
      requiredValues.length,
      sizes.length,
      listKeys.length,
      listSourceTypes.length,
      manualListKeys.length,
      automaticSourceProcessKeys.length,
      automaticSourceSectionKeys.length,
      automaticSourceFieldKeys.length,
      automaticOnlyActiveValues.length
    );

    const items = [];

    for (let index = 0; index < rowsCount; index += 1) {
      const fieldType = normalizeFieldType_v4(types[index] || "text");
      const key = normalizeFieldKey_v3(keys[index] || labels[index] || "");

      if (!key && !labels[index]) {
        continue;
      }

      const automaticSourceProcessKey = normalizeLookup_v3(automaticSourceProcessKeys[index]);
      const automaticSourceSectionKey = normalizeLookup_v3(automaticSourceSectionKeys[index]);
      const automaticSourceFieldKey = normalizeLookup_v3(automaticSourceFieldKeys[index]);
      const listSourceType = fieldType === "list"
        ? normalizeListSourceType_v4(
            listSourceTypes[index] ||
            (automaticSourceProcessKey || automaticSourceSectionKey || automaticSourceFieldKey
              ? "automatic"
              : "manual")
          )
        : "manual";
      const manualListKey = fieldType === "list"
        ? normalizeListKey_v3(manualListKeys[index] || listKeys[index])
        : "";
      const manualListItemsCsvRaw = fieldType === "list" && listSourceType === "manual"
        ? toSafeString_v3(manualListItemsCsvValues[index] || "").trim()
        : "";
      const manualListItemsParsed = manualListItemsCsvRaw
        ? manualListItemsCsvRaw.split(",").map(function(s) { return s.trim(); }).filter(Boolean)
        : [];

      items.push({
        id: key || `custom_field_${index + 1}`,
        key,
        label: toSafeString_v3(labels[index] || key),
        fieldType,
        headerKey: fieldType === "header" || fieldType === "group"
          ? ""
          : normalizeLookup_v3(headerKeys[index] || "__auto__"),
        isRequired: fieldType === "header" || fieldType === "group" ? false : normalizeRequired_v3(requiredValues[index]),
        size: normalizeSize_v3(sizes[index], fieldType),
        listKey: fieldType === "list" && listSourceType === "manual" ? manualListKey : "",
        listSourceType,
        manualListKey,
        manualListItemsCsv: manualListItemsCsvRaw,
        manualListItems: manualListItemsParsed,
        automaticSourceProcessKey,
        automaticSourceSectionKey,
        automaticSourceFieldKey,
        automaticOnlyActive: fieldType === "list"
          ? normalizeRequired_v3(automaticOnlyActiveValues[index])
          : false,
        buttonStyle: fieldType === "flag"
          ? normalizeButtonStyle_v3(buttonStyles[index])
          : (fieldType === "list" && LIST_FIELD_BUTTON_STYLES_V3.has(toSafeString_v3(buttonStyles[index]).trim().toLowerCase())
            ? toSafeString_v3(buttonStyles[index]).trim().toLowerCase()
            : ""),
        // CONDICAO do processo: so campos tipo Lista; configuracao, nao aparece no formulario.
        // Condicao = Valor "Multiplicar com opcoes unicas" em campo lista; Padrao nao tem efeito.
        isProcessCondition: fieldType === "list" && normalizeConditionMode_v3(conditionModeValues[index]) === "multiply_unique",
        conditionMode: normalizeConditionMode_v3(conditionModeValues[index]),
        // Alvo da condicao e sempre o proprio campo.
        conditionTargetKey: fieldType === "list" ? key : "",
        order: index + 1
      });
    }

    return items;
  }

  //###################################################################################
  // (4) EDITOR
  //###################################################################################

  function clearEditor_v3(context) {
    const root = context.root;
    const editor = getEditorRoot_v3(root);

    setInputValue_v3(editor, "[data-additional-field-editor-key]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-label]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-type]", "text");
    setInputValue_v3(editor, "[data-additional-field-editor-header-key]", "__auto__");
    setInputValue_v3(editor, "[data-additional-field-editor-button-style]", DEFAULT_BUTTON_STYLE_V3);
    setInputValue_v3(editor, "[data-additional-field-editor-size]", "255");
    setInputValue_v3(editor, "[data-additional-field-editor-required]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-list-source-type]", "manual");
    setInputValue_v3(editor, "[data-additional-field-editor-manual-items]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-list-key]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-source-process-key]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-source-section-key]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-source-field-key]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-automatic-only-active]", "");
    setInputValue_v3(editor, "[data-additional-field-editor-condition-mode]", "padrao");
    refreshAutomaticSourceOptions_v3(root, {
      processKey: "",
      sectionKey: "",
      fieldKey: ""
    });

    updateEditorVisibility_v3(root);

    const submitButton = editor.querySelector("[data-additional-field-editor-submit]");

    if (submitButton) {
      submitButton.textContent = "Guardar";
    }
    refreshFieldHeaderOptions_v3(root, context.manager, "__auto__");
  }

  function refreshFieldHeaderOptions_v3(root, manager, selectedKey) {
    const editor = getEditorRoot_v3(root);
    const select = editor.querySelector("[data-additional-field-editor-header-key]");
    if (!select) return;
    const currentKey = toSafeString_v3(selectedKey || select.value || "__auto__").trim().toLowerCase();
    select.innerHTML = "";
    const autoOption = document.createElement("option");
    autoOption.value = "__auto__";
    autoOption.textContent = "Definido pela ordem do processo";
    select.appendChild(autoOption);
    const headers = manager && typeof manager.getItems === "function"
      ? manager.getItems().filter((item) => normalizeFieldType_v4(item.fieldType) === "header")
      : [];
    headers.forEach((header) => {
      const option = document.createElement("option");
      option.value = normalizeFieldKey_v3(header.key);
      option.textContent = toSafeString_v3(header.label || header.key);
      select.appendChild(option);
    });
    select.value = headers.some((header) => normalizeLookup_v3(header.key) === currentKey)
      ? currentKey
      : "__auto__";
  }

  function loadEditorItem_v3(item, context) {
    const root = context.root;
    const editor = getEditorRoot_v3(root);

    setInputValue_v3(editor, "[data-additional-field-editor-key]", item.key || "");
    setInputValue_v3(editor, "[data-additional-field-editor-label]", item.label || "");
    const isRadioLike = item.fieldType === "list" && LIST_FIELD_BUTTON_STYLES_V3.has(item.buttonStyle);
    setInputValue_v3(editor, "[data-additional-field-editor-type]", isRadioLike ? "flag" : (item.fieldType || "text"));
    refreshFieldHeaderOptions_v3(root, context.manager, item.headerKey || "__auto__");
    setInputValue_v3(editor, "[data-additional-field-editor-button-style]", isRadioLike ? item.buttonStyle : normalizeButtonStyle_v3(item.buttonStyle));
    setInputValue_v3(editor, "[data-additional-field-editor-size]", item.size || "");
    setInputValue_v3(editor, "[data-additional-field-editor-required]", item.isRequired ? "1" : "");
    setInputValue_v3(editor, "[data-additional-field-editor-list-source-type]", item.listSourceType || "manual");
    const loadedManualCsv = item.manualListItemsCsv || (item.manualListItems && item.manualListItems.length ? item.manualListItems.join(", ") : "") || "";
    setInputValue_v3(editor, "[data-additional-field-editor-manual-items]", loadedManualCsv);
    // Opções escritas à mão têm prioridade no backend; sem elas, o campo usa a lista da aba Listas.
    const loadedListKey = item.fieldType === "list" && !loadedManualCsv
      ? normalizeListKey_v3(item.manualListKey || item.listKey)
      : "";
    const listKeySelect = editor.querySelector("[data-additional-field-editor-list-key]");
    if (listKeySelect) {
      ensureSelectOption_v3(listKeySelect, loadedListKey, `Lista indisponível (${loadedListKey})`);
      listKeySelect.value = loadedListKey;
    }
    setInputValue_v3(editor, "[data-additional-field-editor-source-process-key]", item.automaticSourceProcessKey || "");
    setInputValue_v3(editor, "[data-additional-field-editor-source-section-key]", item.automaticSourceSectionKey || "");
    setInputValue_v3(editor, "[data-additional-field-editor-source-field-key]", item.automaticSourceFieldKey || "");
    setInputValue_v3(editor, "[data-additional-field-editor-automatic-only-active]", item.automaticOnlyActive ? "1" : "");
    setInputValue_v3(editor, "[data-additional-field-editor-condition-mode]", normalizeConditionMode_v3(item.conditionMode));
    refreshAutomaticSourceOptions_v3(root, {
      processKey: item.automaticSourceProcessKey || "",
      sectionKey: item.automaticSourceSectionKey || "",
      fieldKey: item.automaticSourceFieldKey || ""
    });

    updateEditorVisibility_v3(root);

    const submitButton = editor.querySelector("[data-additional-field-editor-submit]");

    if (submitButton) {
      submitButton.textContent = "Guardar";
    }
  }

  function readEditorItem_v3(context) {
    const root = context.root;
    const editor = getEditorRoot_v3(root);

    const label = toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-label]")).trim();
    // Ao editar, a chave do item existente e mantida: renomear o rotulo nao pode mudar a chave.
    const editingId = toSafeString_v3(context.state && context.state.editingId);
    const editingItem = editingId && context.manager && typeof context.manager.getItems === "function"
      ? context.manager.getItems().find(function (existingItem) {
          return toSafeString_v3(existingItem.__managerId) === editingId;
        })
      : null;
    const explicitRawKey = toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-key]")).trim()
      || toSafeString_v3(editingItem && editingItem.key).trim();
    const rawKey = explicitRawKey || label;
    const selectedType = normalizeFieldType_v4(getInputValue_v3(editor, "[data-additional-field-editor-type]"));
    const selectedStyle = selectedType === "flag" || selectedType === "list"
      ? normalizeButtonStyle_v3(getInputValue_v3(editor, "[data-additional-field-editor-button-style]"))
      : "";
    const fieldType = effectiveFieldType_v3(selectedType, selectedStyle);
    const headerKey = fieldType === "header" || fieldType === "group"
      ? ""
      : normalizeLookup_v3(getInputValue_v3(editor, "[data-additional-field-editor-header-key]") || "__auto__");
    const buttonStyle = selectedType === "flag"
      ? selectedStyle
      : (selectedType === "list" && LIST_FIELD_BUTTON_STYLES_V3.has(selectedStyle) ? selectedStyle : "");
    const key = normalizeFieldKey_v3(rawKey);
    const listSourceType = normalizeListSourceType_v4(
      getInputValue_v3(editor, "[data-additional-field-editor-list-source-type]")
    );
    const manualItemsRaw = toSafeString_v3(
      getInputValue_v3(editor, "[data-additional-field-editor-manual-items]")
    ).trim();
    const selectedListKey = fieldType === "list" && listSourceType === "manual"
      ? normalizeListKey_v3(getInputValue_v3(editor, "[data-additional-field-editor-list-key]"))
      : "";
    const manualListItemsParsed = manualItemsRaw && !selectedListKey
      ? manualItemsRaw.split(",").map(function(s) { return s.trim(); }).filter(Boolean)
      : [];
    const manualListItemsCsv = manualListItemsParsed.join(", ");
    const automaticSourceProcessKey = normalizeLookup_v3(
      getInputValue_v3(editor, "[data-additional-field-editor-source-process-key]")
    );
    const automaticSourceSectionKey = normalizeLookup_v3(
      getInputValue_v3(editor, "[data-additional-field-editor-source-section-key]")
    );
    // Fonte "Sessoes ativas": o cabecalho escolhido vai em automatic_source_field_key.
    const automaticSourceFieldKey = isSessionListSource_v3(listSourceType)
      ? normalizeLookup_v3(getSessionHeaderKey_v3(editor))
      : normalizeLookup_v3(
          getInputValue_v3(editor, "[data-additional-field-editor-source-field-key]")
        );

    return {
      id: key,
      key,
      explicitKey: normalizeFieldKey_v3(explicitRawKey),
      label,
      fieldType,
      headerKey,
      buttonStyle,
      isRequired: fieldType === "header" || fieldType === "group"
        ? false
        : normalizeRequired_v3(getInputValue_v3(editor, "[data-additional-field-editor-required]")),
      size: normalizeSize_v3(getInputValue_v3(editor, "[data-additional-field-editor-size]"), fieldType),
      listSourceType: fieldType === "list" ? listSourceType : "manual",
      manualListKey: selectedListKey,
      listKey: selectedListKey,
      manualListItemsCsv: fieldType === "list" && listSourceType === "manual" ? manualListItemsCsv : "",
      manualListItems: fieldType === "list" && listSourceType === "manual" ? manualListItemsParsed : [],
      automaticSourceProcessKey: fieldType === "list" ? automaticSourceProcessKey : "",
      automaticSourceSectionKey: fieldType === "list" ? automaticSourceSectionKey : "",
      automaticSourceFieldKey: fieldType === "list" ? automaticSourceFieldKey : "",
      automaticOnlyActive: fieldType === "list"
        ? normalizeRequired_v3(getInputValue_v3(editor, "[data-additional-field-editor-automatic-only-active]"))
        : false,
      isProcessCondition: fieldType === "list"
        && normalizeConditionMode_v3(getInputValue_v3(editor, "[data-additional-field-editor-condition-mode]")) === "multiply_unique",
      conditionMode: normalizeConditionMode_v3(getInputValue_v3(editor, "[data-additional-field-editor-condition-mode]")),
      conditionTargetKey: fieldType === "list" ? key : ""
    };
  }

  function findGroupDuplicate_v3(item, context) {
    const editingId = toSafeString_v3(context.state.editingId);
    const itemGroup = getFieldGroup_v3(item.fieldType);
    const normalizedItemLabel = normalizeLookup_v3(item.label);

    return context.items.find((existingItem) => {
      const sameId = toSafeString_v3(existingItem.__managerId) === editingId;

      if (sameId) {
        return false;
      }

      if (getFieldGroup_v3(existingItem.fieldType) !== itemGroup) {
        return false;
      }

      if (normalizeLookup_v3(existingItem.label) !== normalizedItemLabel) return false;
      if (itemGroup === "field") {
        return normalizeLookup_v3(existingItem.headerKey || "__auto__") === normalizeLookup_v3(item.headerKey || "__auto__");
      }
      return true;
    });
  }

  function buildUniqueFieldKey_v3(baseKey, context) {
    const editingId = toSafeString_v3(context.state.editingId);
    const normalizedBaseKey = normalizeFieldKey_v3(baseKey);
    const usedKeys = new Set(
      context.items
        .filter((existingItem) => toSafeString_v3(existingItem.__managerId) !== editingId)
        .map((existingItem) => normalizeLookup_v3(existingItem.key))
        .filter(Boolean)
    );

    let uniqueKey = normalizedBaseKey;
    let suffixIndex = 2;

    while (usedKeys.has(normalizeLookup_v3(uniqueKey))) {
      uniqueKey = `${normalizedBaseKey}_${suffixIndex}`;
      suffixIndex += 1;
    }

    return uniqueKey;
  }

  function resolvePreferredFieldKey_v3(item, context) {
    if (item.explicitKey) {
      return item.explicitKey;
    }

    const normalizedLabel = normalizeLookup_v3(item.label);
    const crossGroupLabelExists = context.items.some((existingItem) => {
      const sameId = toSafeString_v3(existingItem.__managerId) === toSafeString_v3(context.state.editingId);

      if (sameId) {
        return false;
      }

      return (
        normalizeLookup_v3(existingItem.label) === normalizedLabel &&
        getFieldGroup_v3(existingItem.fieldType) !== getFieldGroup_v3(item.fieldType)
      );
    });

    if (crossGroupLabelExists) {
      return buildGroupScopedFieldKey_v3(item.label, item.fieldType);
    }

    return item.key;
  }

  function ensureUniqueCrossGroupKey_v3(item, context) {
    const preferredKey = resolvePreferredFieldKey_v3(item, context);
    const normalizedItemKey = normalizeLookup_v3(preferredKey);
    const editingId = toSafeString_v3(context.state.editingId);
    const conflictingItem = context.items.find((existingItem) => {
      const sameId = toSafeString_v3(existingItem.__managerId) === editingId;

      if (sameId) {
        return false;
      }

      return normalizeLookup_v3(existingItem.key) === normalizedItemKey;
    });

    if (!conflictingItem) {
      return {
        ...item,
        id: preferredKey,
        key: preferredKey
      };
    }

    const uniqueKey = buildUniqueFieldKey_v3(preferredKey, context);

    return {
      ...item,
      id: uniqueKey,
      key: uniqueKey
    };
  }

  function validateEditorItem_v3(item, context) {
    if (!item.label) {
      return { valid: false, message: "Informe o nome do campo." };
    }

    if (!item.key) {
      return { valid: false, message: "Informe a chave do campo." };
    }

    if (item.fieldType === "list" && normalizeListSourceType_v4(item.listSourceType) === "manual" && !item.manualListItemsCsv && !item.manualListKey) {
      return { valid: false, message: "Selecione o Nome da Lista ou informe pelo menos uma opção da lista manual." };
    }

    if (item.fieldType === "list" && normalizeListSourceType_v4(item.listSourceType) === "automatic") {
      if (!item.automaticSourceProcessKey) {
        return { valid: false, message: "Selecione o processo de origem da lista." };
      }
      if (!item.automaticSourceSectionKey) {
        return { valid: false, message: "Selecione a secao de origem da lista." };
      }
      if (!item.automaticSourceFieldKey) {
        return { valid: false, message: "Selecione o campo de origem da lista." };
      }
    }

    if (item.fieldType === "list" && normalizeListSourceType_v4(item.listSourceType) === "field_list") {
      if (!item.automaticSourceProcessKey) {
        return { valid: false, message: "Selecione o processo de origem do campo de lista." };
      }
      if (!item.automaticSourceFieldKey) {
        return { valid: false, message: "Selecione o campo de lista de origem." };
      }
    }

    const duplicated = findGroupDuplicate_v3(item, context);

    if (duplicated) {
      return {
        valid: false,
        message: getFieldGroup_v3(item.fieldType) === "header"
          ? "Já existe um cabeçalho com este nome."
          : (getFieldGroup_v3(item.fieldType) === "group"
            ? "Já existe um grupo com este nome."
            : "Já existe um campo com este nome.")
      };
    }

    return { valid: true };
  }

  // Tamanho padrao ao escolher o tipo (editavel depois). So na troca de tipo pelo utilizador,
  // para nao sobrescrever o tamanho gravado ao abrir a edicao de um campo existente.
  const DEFAULT_SIZE_BY_TYPE_V3 = { text: "255", email: "255", phone: "20", number: "10" };

  function applyDefaultSizeForType_v3(root) {
    const editor = getEditorRoot_v3(root);
    const fieldType = normalizeFieldType_v4(getInputValue_v3(editor, "[data-additional-field-editor-type]"));
    if (DEFAULT_SIZE_BY_TYPE_V3[fieldType]) {
      setInputValue_v3(editor, "[data-additional-field-editor-size]", DEFAULT_SIZE_BY_TYPE_V3[fieldType]);
    }
  }

  //###################################################################################
  // FONTE "SESSOES ATIVAS": SESSAO > MENU > CABECALHOS (grava secao = sessao, processo = menu)
  //###################################################################################

  function readSessionSourceMap_v3(root) {
    const holder = getEditorRoot_v3(root).querySelector("[data-additional-field-session-source-map]");

    try {
      const parsed = JSON.parse(holder ? holder.getAttribute("data-additional-field-session-source-map") || "{}" : "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (error) {
      return {};
    }
  }

  function fillSelectWithOptions_v3(select, options, placeholder, selectedValue) {
    if (!select) {
      return;
    }

    select.innerHTML = "";

    const emptyOption = document.createElement("option");
    emptyOption.value = "";
    emptyOption.textContent = placeholder;
    select.appendChild(emptyOption);

    (Array.isArray(options) ? options : []).forEach(function (option) {
      const element = document.createElement("option");
      element.value = option.key || "";
      element.textContent = option.label || option.key || "";
      select.appendChild(element);
    });

    // Valor gravado que nao existe mais (renomeado/removido) fica visivel como indisponivel.
    if (selectedValue && !Array.from(select.options).some(function (option) { return option.value === selectedValue; })) {
      const missing = document.createElement("option");
      missing.value = selectedValue;
      missing.textContent = "Indisponível (" + selectedValue + ")";
      select.appendChild(missing);
    }

    select.value = selectedValue || "";
  }

  function placeConditionFieldsAfter_v3(editor, anchorEl) {
    let reference = anchorEl;
    editor.querySelectorAll("[data-additional-field-condition-value-wrap]")
      .forEach(function (fieldEl) {
        reference.after(fieldEl);
        reference = fieldEl;
      });
  }

  function getSessionHeadersPreview_v3(editor) {
    let preview = editor.querySelector("[data-additional-field-session-headers-preview]");

    if (!preview) {
      const menuWrap = editor.querySelector("[data-additional-field-automatic-process-wrap]");
      preview = document.createElement("div");
      preview.className = "field";
      preview.setAttribute("data-additional-field-session-headers-preview", "");
      preview.style.display = "none";
      if (menuWrap) {
        menuWrap.after(preview);
      }
    }

    return preview;
  }

  // Cabecalho escolhido e gravado em automatic_source_field_key: vazio = todos os cabecalhos do menu.
  function renderSessionHeadersPreview_v3(editor, map, menuKey, headerKey) {
    const preview = getSessionHeadersPreview_v3(editor);

    preview.style.display = "";
    preview.innerHTML = "";
    // Campo de condicao fica logo depois de Cabecalhos do menu.
    placeConditionFieldsAfter_v3(editor, preview);

    const label = document.createElement("label");
    label.textContent = "Cabeçalhos do menu";
    label.setAttribute("for", "process-additional-field-session-headers-preview-select");
    preview.appendChild(label);

    const select = document.createElement("select");
    select.id = "process-additional-field-session-headers-preview-select";
    select.setAttribute("data-additional-field-session-headers-select", "");
    select.setAttribute("data-additional-field-editor-source-header-key", "");

    const headers = menuKey && map.headers && Array.isArray(map.headers[menuKey]) ? map.headers[menuKey] : null;
    let placeholder = "";
    if (!menuKey) {
      placeholder = "Selecione o menu primeiro";
    } else if (!headers) {
      placeholder = "Menu indisponível (" + menuKey + ")";
    } else if (!headers.length) {
      placeholder = "Este menu não tem campos do tipo Cabeçalho.";
    }

    if (placeholder) {
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = placeholder;
      select.appendChild(empty);
    } else {
      const all = document.createElement("option");
      all.value = "";
      all.textContent = "Todos os cabeçalhos";
      select.appendChild(all);
      headers.forEach(function (header) {
        const option = document.createElement("option");
        option.value = header.key || "";
        option.textContent = header.label || header.key;
        select.appendChild(option);
      });
    }

    // Cabecalho gravado que nao existe mais no menu fica visivel como indisponivel.
    const savedHeader = toSafeString_v3(headerKey).trim();
    if (savedHeader && !Array.from(select.options).some(function (option) { return option.value === savedHeader; })) {
      const missing = document.createElement("option");
      missing.value = savedHeader;
      missing.textContent = "Indisponível (" + savedHeader + ")";
      select.appendChild(missing);
    }
    select.value = savedHeader;

    preview.appendChild(select);
  }

  function getSessionHeaderKey_v3(editor) {
    const headerSelect = editor.querySelector("[data-additional-field-editor-source-header-key]");
    return headerSelect ? toSafeString_v3(headerSelect.value).trim() : "";
  }

  function refreshSessionSource_v3(root, selectedValues) {
    const editor = getSourceScope_v3(root);
    const map = readSessionSourceMap_v3(root);
    const sessionSelect = editor.querySelector("[data-additional-field-editor-source-section-key]");
    const menuSelect = editor.querySelector("[data-additional-field-editor-source-process-key]");
    // Valores vindos do item gravado (abrir edicao) antes de os selects terem opcoes.
    const sessionKey = selectedValues && selectedValues.sectionKey !== undefined
      ? toSafeString_v3(selectedValues.sectionKey).trim()
      : (sessionSelect ? sessionSelect.value : "");
    const menuKey = selectedValues && selectedValues.processKey !== undefined
      ? toSafeString_v3(selectedValues.processKey).trim()
      : (menuSelect ? menuSelect.value : "");
    const headerKey = selectedValues && selectedValues.fieldKey !== undefined
      ? toSafeString_v3(selectedValues.fieldKey).trim()
      : getSessionHeaderKey_v3(editor);
    fillSelectWithOptions_v3(sessionSelect, map.sessions, "Selecione a sessão", sessionKey);
    fillSelectWithOptions_v3(
      menuSelect,
      sessionKey && map.menus ? map.menus[sessionKey] || [] : [],
      "Selecione o menu",
      menuKey
    );
    renderSessionHeadersPreview_v3(editor, map, menuSelect ? menuSelect.value : "", headerKey);
  }

  function bindSessionSourceChange_v3(root) {
    if (root.dataset.sessionSourceBoundV3 === "1") {
      return;
    }
    root.dataset.sessionSourceBoundV3 = "1";

    root.addEventListener("change", function (event) {
      const target = event.target;
      if (!target || !target.matches) {
        return;
      }

      const editor = getSourceScope_v3(root);
      const sourceType = normalizeListSourceType_v4(
        getInputValue_v3(editor, "[data-additional-field-editor-list-source-type]")
      );
      if (!isSessionListSource_v3(sourceType)) {
        return;
      }

      if (target.matches("[data-additional-field-editor-source-section-key]")) {
        const menuSelect = editor.querySelector("[data-additional-field-editor-source-process-key]");
        if (menuSelect) {
          menuSelect.value = "";
        }
        refreshSessionSource_v3(root, { processKey: "", sectionKey: target.value, fieldKey: "" });
      } else if (target.matches("[data-additional-field-editor-source-process-key]")) {
        refreshSessionSource_v3(root, {
          processKey: target.value,
          sectionKey: getInputValue_v3(editor, "[data-additional-field-editor-source-section-key]"),
          fieldKey: ""
        });
      }
    });
  }

  function setSourceGroupLabels_v3(editor, isSession) {
    const sectionLabel = editor.querySelector("[data-additional-field-automatic-section-wrap] label");
    const processLabel = editor.querySelector("[data-additional-field-automatic-process-wrap] label");

    if (sectionLabel) {
      sectionLabel.textContent = isSession ? "Sessão" : "Aba/seção de origem";
    }
    if (processLabel) {
      processLabel.textContent = isSession ? "Menu" : "Processo de origem";
    }
  }

  function updateEditorVisibility_v3(root) {
    const editor = getEditorRoot_v3(root);
    const selectedType = normalizeFieldType_v4(getInputValue_v3(editor, "[data-additional-field-editor-type]"));
    const selectedStyle = normalizeButtonStyle_v3(getInputValue_v3(editor, "[data-additional-field-editor-button-style]"));
    const fieldType = effectiveFieldType_v3(selectedType, selectedStyle);
    const listSourceType = normalizeListSourceType_v4(
      getInputValue_v3(editor, "[data-additional-field-editor-list-source-type]")
    );
    const sizeWrap = editor.querySelector("[data-additional-field-size-wrap]");
    const listSourceWrap = editor.querySelector("[data-additional-field-list-source-wrap]");
    const manualListWrap = editor.querySelector("[data-additional-field-list-wrap]");
    const automaticProcessWrap = editor.querySelector("[data-additional-field-automatic-process-wrap]");
    const automaticSectionWrap = editor.querySelector("[data-additional-field-automatic-section-wrap]");
    const automaticFieldWrap = editor.querySelector("[data-additional-field-automatic-field-wrap]");
    const automaticOnlyActiveWrap = editor.querySelector("[data-additional-field-automatic-only-active-wrap]");
    const requiredWrap = editor.querySelector("[data-additional-field-required-wrap]");
    const headerWrap = editor.querySelector("[data-additional-field-header-wrap]");
    if (headerWrap) {
      headerWrap.style.display = fieldType === "header" || fieldType === "group" ? "none" : "";
    }
    const isListField = fieldType === "list";
    // Campo de condicao: so em Lista; o valor e o campo afetado aparecem so com o checkbox marcado.
    const conditionValueWrap = editor.querySelector("[data-additional-field-condition-value-wrap]");
    if (conditionValueWrap) {
      conditionValueWrap.style.display = isListField ? "" : "none";
    }

    if (!isListField) {
      resetListSourceFields_v3(root, {
        resetSourceType: true,
        resetManual: true,
        resetAutomatic: true
      });
    } else if (listSourceType === "manual") {
      resetListSourceFields_v3(root, {
        resetSourceType: false,
        resetManual: false,
        resetAutomatic: true
      });
    } else if (isSessionListSource_v3(listSourceType)) {
      // Sessao/Menu ficam gravados nos selects de origem: nao resetar.
      resetListSourceFields_v3(root, {
        resetSourceType: false,
        resetManual: true,
        resetAutomatic: false
      });
    } else if (listSourceType === "active_menus" || listSourceType === "active_departments" || listSourceType === "user_departments" || listSourceType === "department_members" || listSourceType === "department_roles" || listSourceType === "profile_menu_tabs") {
      resetListSourceFields_v3(root, {
        resetSourceType: false,
        resetManual: true,
        resetAutomatic: true
      });
    } else {
      resetListSourceFields_v3(root, {
        resetSourceType: false,
        resetManual: true,
        resetAutomatic: false
      });
    }

    if (sizeWrap) {
      sizeWrap.style.display = TEXTUAL_TYPES.has(fieldType) ? "" : "none";
    }

    if (listSourceWrap) {
      listSourceWrap.style.display = isListField ? "" : "none";
    }

    const buttonStyleWrap = editor.querySelector("[data-additional-field-button-style-wrap]");
    if (buttonStyleWrap) {
      buttonStyleWrap.style.display = selectedType === "flag" ? "" : "none";
    }

    const listKeyWrap = editor.querySelector("[data-additional-field-list-key-wrap]");
    const hasSelectedListKey = Boolean(getInputValue_v3(editor, "[data-additional-field-editor-list-key]"));

    if (listKeyWrap) {
      listKeyWrap.style.display = isListField && listSourceType === "manual" ? "" : "none";
    }

    if (manualListWrap) {
      manualListWrap.style.display = isListField && listSourceType === "manual" && !hasSelectedListKey ? "" : "none";
    }

    const isSourceGroupVisible = isListField && (listSourceType === "automatic" || listSourceType === "field_list");
    const isSessionSource = isListField && isSessionListSource_v3(listSourceType);

    if (automaticProcessWrap) {
      automaticProcessWrap.style.display = (isSourceGroupVisible || isSessionSource) ? "" : "none";
    }

    if (automaticSectionWrap) {
      automaticSectionWrap.style.display = (isSourceGroupVisible || isSessionSource) ? "" : "none";
    }

    if (automaticFieldWrap) {
      automaticFieldWrap.style.display = isSourceGroupVisible ? "" : "none";
    }

    setSourceGroupLabels_v3(editor, isSessionSource);
    if (isSessionSource) {
      refreshSessionSource_v3(root);
    } else {
      const previewEl = editor.querySelector("[data-additional-field-session-headers-preview]");
      if (previewEl) {
        previewEl.style.display = "none";
      }
    }

    if (automaticOnlyActiveWrap) {
      automaticOnlyActiveWrap.style.display = isListField && listSourceType === "automatic" ? "" : "none";
    }

    if (requiredWrap) {
      requiredWrap.style.display = fieldType === "header" || fieldType === "group" ? "none" : "";
    }
  }

  function submitEditorItem_v3(root, manager) {
    const item = readEditorItem_v3({
      manager,
      root,
      elements: manager.elements,
      state: manager.state
    });

    const validationResult = validateEditorItem_v3(item, {
      manager,
      root,
      elements: manager.elements,
      state: manager.state,
      items: manager.getItems()
    });

    if (validationResult && validationResult.valid === false) {
      if (validationResult.message) {
        showValidationMessage_v3(validationResult.message);
      }

      return;
    }

    manager.addOrUpdate(ensureUniqueCrossGroupKey_v3(item, {
      manager,
      root,
      elements: manager.elements,
      state: manager.state,
      items: manager.getItems()
    }));
  }

  function hasDraft_v3(root, manager) {
    if (manager && manager.state && manager.state.editingId) {
      return true;
    }

    const editor = getEditorRoot_v3(root);

    return Boolean(
      getInputValue_v3(editor, "[data-additional-field-editor-label]").trim() ||
      getInputValue_v3(editor, "[data-additional-field-editor-key]").trim() ||
      getInputValue_v3(editor, "[data-additional-field-editor-manual-items]").trim()
    );
  }

  function bindGlobalCancelReaction_v3(root, cancelButton, manager, datasetKey) {
    if (!root || !cancelButton || !manager) {
      return;
    }

    const boundKey = datasetKey || "additionalFieldsCancelBoundV3";

    if (root.dataset[boundKey] === "1") {
      return;
    }

    root.dataset[boundKey] = "1";
    cancelButton.dataset.appgenesisCancel = "1";
    cancelButton.dataset.appgenesisCancelLocal = "1";
    cancelButton.__appgenesisLocalDraftCheckV1 = function () {
      return hasDraft_v3(root, manager);
    };

    root.addEventListener("appgenesis:cancelled", (event) => {
      const detail = event && event.detail ? event.detail : {};

      if (detail.trigger !== cancelButton) {
        return;
      }

      manager.clearEditing();
    });
  }

  function bindEditorExtras_v3(root, manager) {
    if (root.dataset.additionalFieldsExtrasBoundV3 === "1") {
      return;
    }

    root.dataset.additionalFieldsExtrasBoundV3 = "1";

    const editor = getEditorRoot_v3(root);
    const typeSelect = editor.querySelector("[data-additional-field-editor-type]");
    const buttonStyleSelect = editor.querySelector("[data-additional-field-editor-button-style]");
    const listSourceTypeSelect = editor.querySelector("[data-additional-field-editor-list-source-type]");
    const sourceProcessSelect = editor.querySelector("[data-additional-field-editor-source-process-key]");
    const sourceSectionSelect = editor.querySelector("[data-additional-field-editor-source-section-key]");
    const submitButton = editor.querySelector("[data-additional-field-editor-submit]");
    const cancelButton = editor.querySelector("[data-additional-field-editor-cancel]");

    if (typeSelect) {
      typeSelect.addEventListener("change", () => {
        applyDefaultSizeForType_v3(root);
        refreshAutomaticSourceOptions_v3(root);
        updateEditorVisibility_v3(root);
      });
    }

    if (buttonStyleSelect) {
      buttonStyleSelect.addEventListener("change", () => {
        updateEditorVisibility_v3(root);
      });
    }

    if (listSourceTypeSelect) {
      listSourceTypeSelect.addEventListener("change", () => {
        refreshAutomaticSourceOptions_v3(root);
        updateEditorVisibility_v3(root);
      });
    }

    if (sourceProcessSelect) {
      sourceProcessSelect.addEventListener("change", () => {
        refreshAutomaticSourceOptions_v3(root, {
          processKey: sourceProcessSelect.value,
          sectionKey: getInputValue_v3(getSourceScope_v3(root), "[data-additional-field-editor-source-section-key]"),
          fieldKey: ""
        });
      });
    }

    if (sourceSectionSelect) {
      sourceSectionSelect.addEventListener("change", () => {
        refreshAutomaticSourceOptions_v3(root, {
          processKey: sourceProcessSelect ? sourceProcessSelect.value : "",
          sectionKey: sourceSectionSelect.value,
          fieldKey: ""
        });
      });
    }

    if (submitButton) {
      submitButton.addEventListener("click", (event) => {
        event.preventDefault();
        submitEditorItem_v3(root, manager);
      });
    }

    if (cancelButton) {
      bindGlobalCancelReaction_v3(root, cancelButton, manager, "additionalFieldsCancelBoundV3");
    }

    updateEditorVisibility_v3(root);
  }

  //###################################################################################
  // (5) SINCRONIZAR INPUTS PARA O BACKEND
  //###################################################################################

  function syncHiddenInputs_v3(context) {
    const root = context.root;
    const hiddenContainer = getHiddenContainer_v3(root);

    if (!hiddenContainer) {
      return;
    }

    hiddenContainer.innerHTML = "";

    context.items.forEach((item) => {
      const fieldType = normalizeFieldType_v4(item.fieldType);
      const listSourceType = normalizeListSourceType_v4(item.listSourceType);
      const manualListKey = normalizeListKey_v3(item.manualListKey || item.listKey);
      const manualItemsCsv = fieldType === "list" && listSourceType === "manual"
        ? toSafeString_v3(item.manualListItemsCsv || (item.manualListItems && item.manualListItems.length ? item.manualListItems.join(", ") : "")).trim()
        : "";

      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_key", item.key || ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_label", item.label || ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_type", fieldType));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_header_key", fieldType === "header" || fieldType === "group" ? "" : item.headerKey || "__auto__"));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_button_style",
        fieldType === "flag"
          ? normalizeButtonStyle_v3(item.buttonStyle)
          : (fieldType === "list" && LIST_FIELD_BUTTON_STYLES_V3.has(item.buttonStyle) ? item.buttonStyle : "")
      ));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_required", item.isRequired ? "1" : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_size", normalizeSize_v3(item.size, fieldType)));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_list_key", fieldType === "list" && listSourceType === "manual" ? manualListKey : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_list_source_type", fieldType === "list" ? listSourceType : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_manual_list_key", fieldType === "list" ? manualListKey : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_manual_list_items", manualItemsCsv));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_automatic_source_process_key", fieldType === "list" ? item.automaticSourceProcessKey || "" : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_automatic_source_section_key", fieldType === "list" ? item.automaticSourceSectionKey || "" : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_automatic_source_field_key", fieldType === "list" ? item.automaticSourceFieldKey || "" : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_automatic_only_active", fieldType === "list" && listSourceType === "automatic" && item.automaticOnlyActive ? "1" : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_is_process_condition", fieldType === "list" && item.isProcessCondition ? "1" : ""));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_condition_mode", normalizeConditionMode_v3(item.conditionMode)));
      hiddenContainer.appendChild(createHiddenInput_v3("additional_field_condition_target_key", fieldType === "list" && item.isProcessCondition ? normalizeListKey_v3(item.conditionTargetKey) : ""));
    });
  }


// APPGENESIS_ADDITIONAL_FIELDS_SAVE_FROM_TOP_V4_START

  //###################################################################################
  // (8) EDITOR SUPERIOR - GUARDAR E SUBMIT PELO BLOCO DE CIMA
  //###################################################################################

  function setEditorSubmitLabel_v4(root) {
    const editor = getEditorRoot_v3(root);
    const submitButton = editor.querySelector("[data-additional-field-editor-submit]");

    if (submitButton) {
      submitButton.textContent = "Guardar";
    }
  }

  function clearEditor_v4(context) {
    clearEditor_v3(context);
    setEditorSubmitLabel_v4(context.root);
  }

  function loadEditorItem_v4(item, context) {
    loadEditorItem_v3(item, context);
    setEditorSubmitLabel_v4(context.root);
  }

  function hasEditorDraft_v4(root, manager) {
    const editor = getEditorRoot_v3(root);
    const label = toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-label]")).trim();
    const fieldType = normalizeFieldType_v4(getInputValue_v3(editor, "[data-additional-field-editor-type]"));
    const size = toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-size]")).trim();
    const listSourceType = normalizeListSourceType_v4(
      getInputValue_v3(editor, "[data-additional-field-editor-list-source-type]")
    );
    const listKey = toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-manual-items]")).trim();
    const automaticSourceProcessKey = toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-source-process-key]")).trim();
    const automaticSourceSectionKey = toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-source-section-key]")).trim();
    const automaticSourceFieldKey = isSessionListSource_v3(listSourceType)
      ? getSessionHeaderKey_v3(editor)
      : toSafeString_v3(getInputValue_v3(editor, "[data-additional-field-editor-source-field-key]")).trim();
    const automaticOnlyActive = normalizeRequired_v3(
      getInputValue_v3(editor, "[data-additional-field-editor-automatic-only-active]")
    );
    const isRequired = normalizeRequired_v3(getInputValue_v3(editor, "[data-additional-field-editor-required]"));

    if (manager && manager.state && manager.state.editingId) {
      return true;
    }

    return Boolean(
      label ||
      listKey ||
      automaticSourceProcessKey ||
      automaticSourceSectionKey ||
      automaticSourceFieldKey ||
      automaticOnlyActive ||
      isRequired ||
      (fieldType === "list" && listSourceType !== "manual") ||
      (fieldType !== "text" && fieldType !== "nome") ||
      (size && size !== "255" && size !== "30")
    );
  }

  function submitAdditionalFieldsForm_v4(root, manager) {
    const parentForm = root.closest("form");

    if (manager && typeof manager.syncHiddenInputs === "function") {
      manager.syncHiddenInputs();
    }

    if (!parentForm) {
      return;
    }

    if (typeof parentForm.requestSubmit === "function") {
      parentForm.requestSubmit();
      return;
    }

    parentForm.submit();
  }

  function submitEditorDraft_v4(root, manager) {
    if (!hasEditorDraft_v4(root, manager)) {
      return true;
    }

    const item = readEditorItem_v3({
      manager,
      root,
      elements: manager.elements,
      state: manager.state
    });

    const validationResult = validateEditorItem_v3(item, {
      manager,
      root,
      elements: manager.elements,
      state: manager.state,
      items: manager.getItems()
    });

    if (validationResult && validationResult.valid === false) {
      if (validationResult.message) {
        showValidationMessage_v3(validationResult.message);
      }

      return false;
    }

    manager.addOrUpdate(ensureUniqueCrossGroupKey_v3(item, {
      manager,
      root,
      elements: manager.elements,
      state: manager.state,
      items: manager.getItems()
    }));
    return true;
  }

  function bindEditorExtras_v4(root, manager) {
    if (root.dataset.additionalFieldsExtrasBoundV4 === "1") {
      return;
    }

    root.dataset.additionalFieldsExtrasBoundV4 = "1";

    const conditionModeSelect = getEditorRoot_v3(root).querySelector("[data-additional-field-editor-condition-mode]");
    if (conditionModeSelect) {
      conditionModeSelect.addEventListener("change", () => updateEditorVisibility_v3(root));
    }

    const editor = getEditorRoot_v3(root);
    const parentForm = root.closest("form");
    const typeSelect = editor.querySelector("[data-additional-field-editor-type]");
    const buttonStyleSelect = editor.querySelector("[data-additional-field-editor-button-style]");
    const listSourceTypeSelect = editor.querySelector("[data-additional-field-editor-list-source-type]");
    const sourceProcessSelect = editor.querySelector("[data-additional-field-editor-source-process-key]");
    const sourceSectionSelect = editor.querySelector("[data-additional-field-editor-source-section-key]");
    const submitButton = editor.querySelector("[data-additional-field-editor-submit]");
    const cancelButton = editor.querySelector("[data-additional-field-editor-cancel]");

    if (typeSelect) {
      typeSelect.addEventListener("change", () => {
        applyDefaultSizeForType_v3(root);
        refreshAutomaticSourceOptions_v3(root);
        updateEditorVisibility_v3(root);
      });
    }

    if (buttonStyleSelect) {
      buttonStyleSelect.addEventListener("change", () => {
        updateEditorVisibility_v3(root);
      });
    }

    if (listSourceTypeSelect) {
      listSourceTypeSelect.addEventListener("change", () => {
        refreshAutomaticSourceOptions_v3(root);
        updateEditorVisibility_v3(root);
      });
    }

    const listKeySelect = editor.querySelector("[data-additional-field-editor-list-key]");
    if (listKeySelect) {
      listKeySelect.addEventListener("change", () => {
        updateEditorVisibility_v3(root);
      });
    }

    if (sourceProcessSelect) {
      sourceProcessSelect.addEventListener("change", () => {
        refreshAutomaticSourceOptions_v3(root, {
          processKey: sourceProcessSelect.value,
          sectionKey: getInputValue_v3(getSourceScope_v3(root), "[data-additional-field-editor-source-section-key]"),
          fieldKey: ""
        });
      });
    }

    if (sourceSectionSelect) {
      sourceSectionSelect.addEventListener("change", () => {
        refreshAutomaticSourceOptions_v3(root, {
          processKey: sourceProcessSelect ? sourceProcessSelect.value : "",
          sectionKey: sourceSectionSelect.value,
          fieldKey: ""
        });
      });
    }

    if (submitButton) {
      submitButton.textContent = "Guardar";
    }

    if (cancelButton) {
      cancelButton.textContent = "Cancelar";
      bindGlobalCancelReaction_v3(root, cancelButton, manager, "additionalFieldsCancelBoundV4");
    }

    if (parentForm && parentForm.dataset.additionalFieldsTopSubmitBoundV4 !== "1") {
      parentForm.dataset.additionalFieldsTopSubmitBoundV4 = "1";

      parentForm.addEventListener("submit", (event) => {
        const submitter = event.submitter || document.activeElement;

        if (!submitter || submitter !== submitButton) {
          return;
        }

        try {
          const canSubmit = submitEditorDraft_v4(root, manager);

          if (canSubmit === false) {
            event.preventDefault();
            return;
          }

          manager.syncHiddenInputs();
        } catch (error) {
          event.preventDefault();
          throw error;
        }
      });
    }

    updateEditorVisibility_v3(root);
  }

// APPGENESIS_ADDITIONAL_FIELDS_SAVE_FROM_TOP_V4_END

  //###################################################################################
  // (6) CRIAR MANAGER
  //###################################################################################

  function setupOneProcessAdditionalFieldsManagerV3_v3(root) {
    if (!root || root.dataset.additionalFieldsManagerReadyV3 === "1") {
      return null;
    }

    const core = window.AppGenesisConfigurableItems || {};

    if (typeof core.createConfigurableItemsManager_v1 !== "function") {
      return null;
    }

    const initialItems = readLegacyAdditionalFields_v3(root);

    const manager = core.createConfigurableItemsManager_v1({
      persistOnChange: true,
      root,
      itemName: "campo",
      itemNamePlural: "campos",
      createTitle: "Criar campo adicional",
      editTitle: "Editar campo adicional",
      pageSizeDefault: core.DEFAULT_CONFIGURABLE_PAGE_SIZE_V1,
      pageSizeOptions: core.DEFAULT_CONFIGURABLE_PAGE_SIZE_OPTIONS_V1,
      initialItems,
      selectors: {
        editorForm: "[data-additional-field-editor-block]",
        table: "[data-configurable-table]",
        tableBody: "[data-configurable-table-body]",
        emptyState: "[data-configurable-empty]",
        pagination: "[data-configurable-pagination]",
        pageSize: "[data-configurable-page-size]",
        hiddenContainer: "[data-additional-fields-hidden-container]",
        totalLabel: "[data-configurable-total-label]"
      },
      // Clicar na linha abre a edicao logo abaixo dela.
      inlineEditor: true,
      actions: { copy: true },
      // Linhas do tipo Cabecalho: nome em negrito.
      onRender: function (ctx) {
        const headerLabel = getFieldTypeLabel_v3("header");
        const body = ctx.elements && ctx.elements.tableBody ? ctx.elements.tableBody : ctx.root;
        body.querySelectorAll("tr").forEach(function (rowEl) {
          const cells = rowEl.querySelectorAll("td");
          if (cells.length < 3) return;
          const isHeader = cells[2].textContent.trim() === headerLabel;
          const isGroup = cells[2].textContent.trim() === getFieldTypeLabel_v3("group");
          const copyAction = rowEl.querySelector('[data-configurable-action="copy"]');
          if (copyAction) {
            if (isHeader || isGroup) {
              copyAction.remove();
            } else {
              copyAction.textContent = "Copiar campo";
              copyAction.title = "Copiar campo";
              copyAction.setAttribute("aria-label", "Copiar campo");
            }
          }
          Array.prototype.forEach.call(cells, function (cellEl) {
            cellEl.style.fontWeight = isHeader ? "700" : "";
          });
        });
      },
      columns: [
        {
          key: "label",
          label: "Nome do campo adicional"
        },
        {
          key: "headerKey",
          label: "Cabeçalho",
          render: function (item, index, currentManager) {
            const header = (currentManager.getItems() || []).find(function (candidate) {
              return normalizeLookup_v3(candidate.key) === normalizeLookup_v3(item.headerKey)
                && normalizeFieldType_v4(candidate.fieldType) === "header";
            });
            return header ? header.label : "Automático";
          }
        },
        {
          key: "fieldType",
          label: "Tipo do campo",
          render: function (item) {
            return item.buttonStyle ? "Botão" : getFieldTypeLabel_v3(item.fieldType);
          }
        },
        {
          key: "isRequired",
          label: "Obrigatorio",
          render: function (item) {
            return item.isRequired ? "Sim" : "Nao";
          }
        },
        {
          key: "size",
          label: "Tamanho",
          render: function (item) {
            return item.size || "-";
          }
        },
        {
          key: "listSource",
          label: "Lista/Fonte",
          render: function (item) {
            return getListSourceSummary_v3(root, item);
          }
        }
      ],
      getItemId: function (item, index) {
        return item.key || item.id || `custom_field_${index + 1}`;
      },
      readEditorItem: readEditorItem_v3,
      loadEditorItem: loadEditorItem_v4,
      clearEditor: clearEditor_v4,
      validateItem: validateEditorItem_v3,
      syncHiddenInputs: syncHiddenInputs_v3
    });

    if (!manager) {
      return null;
    }

    root.dataset.additionalFieldsManagerReadyV3 = "1";
    bindSessionSourceChange_v3(root);
    bindEditorExtras_v4(root, manager);
    refreshAutomaticSourceOptions_v3(root);
    manager.syncHiddenInputs();

    return manager;
  }

  function setupProcessAdditionalFieldsManagerV3() {
    const roots = Array.from(document.querySelectorAll(ROOT_SELECTOR));

    if (!roots.length) {
      return [];
    }

    return roots
      .map((root) => setupOneProcessAdditionalFieldsManagerV3_v3(root))
      .filter(Boolean);
  }

  //###################################################################################
  // (7) INICIALIZACAO
  //###################################################################################

  window.setupProcessAdditionalFieldsManagerV3 = setupProcessAdditionalFieldsManagerV3;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setupProcessAdditionalFieldsManagerV3);
  } else {
    setupProcessAdditionalFieldsManagerV3();
  }
})(window, document);
