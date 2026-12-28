//###################################################################################
// APPGENESIS - PROCESS FIELDS CONFIG MANAGER V7
// Usa o core generico AppGenesisConfigurableItems, igual ao processo Campos adicionais.
//###################################################################################

(function (window, document) {
  "use strict";

  //###################################################################################
  // (1) CONSTANTES
  //###################################################################################

  const FORM_SELECTOR = "form[data-process-fields-config-manager-v1='1']";
  const CORE_NAMESPACE = "AppGenesisConfigurableItems";
  const FIELD_OPTIONS_RESOLVER_NAMESPACE = "AppGenesisProcessFieldOptionsResolverV1";

  //###################################################################################
  // (2) HELPERS GERAIS
  //###################################################################################

  function textoSeguro_v7(value) {
    return String(value === null || value === undefined ? "" : value);
  }

  function normalizarTexto_v7(value) {
    return textoSeguro_v7(value)
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .trim()
      .toLowerCase();
  }

  function normalizarChave_v7(value) {
    return normalizarTexto_v7(value);
  }

  function limparLabelCabecalho_v7(value) {
    return textoSeguro_v7(value)
      .replace(/\s*-\s*Cabeçalho\s*$/i, "")
      .replace(/\s*-\s*Cabecalho\s*$/i, "")
      .trim();
  }

  function optionEhCabecalho_v7(option) {
    if (!option || !textoSeguro_v7(option.value).trim()) {
      return false;
    }

    const kind = normalizarTexto_v7(
      option.dataset.processConfigKind ||
      option.dataset.fieldType ||
      option.dataset.type ||
      option.getAttribute("data-process-config-kind") ||
      option.getAttribute("data-field-type") ||
      option.getAttribute("data-type") ||
      ""
    );

    const texto = normalizarTexto_v7(option.textContent);
    const value = normalizarTexto_v7(option.value);

    return kind === "header" || texto.includes("cabecalho") || value.includes("cabecalho");
  }

  function criarOption_v7(value, label, selectedValue, kind) {
    const option = document.createElement("option");

    option.value = value || "";
    option.textContent = label || "";

    if (kind) {
      option.dataset.processConfigKind = kind;
    }

    if (label) {
      option.dataset.processConfigLabel = label;
    }

    if (textoSeguro_v7(value) === textoSeguro_v7(selectedValue)) {
      option.selected = true;
    }

    return option;
  }

  function getFieldOptionsResolver_v7() {
    return window[FIELD_OPTIONS_RESOLVER_NAMESPACE] || null;
  }

  function showValidationMessage_v7(message) {
    const core = window[CORE_NAMESPACE];

    if (core && typeof core.showAlertDialog_v1 === "function") {
      core.showAlertDialog_v1({
        title: "Validacao",
        message
      });
      return;
    }

    if (window.console && typeof window.console.warn === "function") {
      window.console.warn("[ProcessFieldsConfigManagerV7]", message);
    }
  }

  //###################################################################################
  // (3) ELEMENTOS
  //###################################################################################

  function obterElementos_v7(form) {
    return {
      legacyContainer: form.querySelector("[data-process-fields-config-legacy-container]"),
      hiddenContainer: form.querySelector("[data-process-fields-config-hidden-container]"),
      editorBlock: (
        form.querySelector("[data-process-fields-config-editor-block]") ||
        form.querySelector(".process-fields-config-editor-v1") ||
        form
      ),
      editorKey: form.querySelector("[data-process-fields-config-editor-key]"),
      headerKey: form.querySelector("[data-process-fields-config-header-editor-key]"),
      submitButton: form.querySelector("[data-process-fields-config-submit]"),
      cancelButton: form.querySelector("[data-process-fields-config-cancel]"),
      table: form.querySelector("[data-process-fields-config-table]"),
      tableBody: form.querySelector("[data-process-fields-config-table-body]"),
      emptyState: form.querySelector("[data-process-fields-config-empty]"),
      totalLabel: form.querySelector("[data-process-fields-config-total-label]"),
      pageSize: form.querySelector("[data-process-fields-config-page-size]"),
      pagination: form.querySelector("[data-process-fields-config-pagination]"),
      layoutWrap: form.querySelector("[data-process-field-layout-editor]"),
      layoutFieldKey: form.querySelector("[data-process-field-layout-field-key]"),
      layoutOccupation: form.querySelector("[data-process-field-layout-occupation]"),
      groupWrap: form.querySelector("[data-process-field-group-wrap]"),
      purpose: form.querySelector("[data-message-purpose]"),
      groupKey: form.querySelector("[data-process-field-group-key]"),
      listColumnWrap: form.querySelector("[data-process-field-list-column-wrap]"),
      listColumn: form.querySelector("[data-process-field-list-column]"),
      layoutRowSize: form.querySelector("[data-process-field-layout-row-size]"),
      layoutAutoFill: form.querySelector("[data-process-field-layout-auto-fill]"),
      layoutAllowNegative: form.querySelector("[data-process-field-layout-allow-negative]"),
      layoutUseEntityCalendar: form.querySelector("[data-process-field-layout-use-entity-calendar]"),
      layoutKeepOrder: form.querySelector("[data-process-field-layout-keep-order]"),
      badgeEnable: form.querySelector("[data-process-field-badge-enable]"),
      badgeRulesWrap: form.querySelector("[data-process-field-badge-rules-wrap]"),
      badgeRulesList: form.querySelector("[data-process-field-badge-rules-list]"),
      badgeOperator: form.querySelector("[data-process-field-badge-operator]"),
      badgeValue: form.querySelector("[data-process-field-badge-value]"),
      badgeCondField: form.querySelector("[data-process-field-badge-cond-field]"),
      badgeCondValue: form.querySelector("[data-process-field-badge-cond-value]"),
      badgeColor: form.querySelector("[data-process-field-badge-color]"),
      badgeAdd: form.querySelector("[data-process-field-badge-add]"),
      badgeJson: form.querySelector("[data-process-field-badge-json]")
    };
  }

  //###################################################################################
  // (6B) BADGE NA LISTA (campo lista): regras Condicao / Valor / Cor gravadas no campo
  //###################################################################################

  const BADGE_OPERADORES_LABEL_V1 = { equals: "Igual a", not_equals: "Diferente de" };
  const BADGE_MAX_REGRAS_V1 = 10;
  let badgeRegrasAtuais_v1 = [];

  function lerBadgeRegrasV1(elements) {
    return elements.badgeEnable && elements.badgeEnable.checked
      ? badgeRegrasAtuais_v1.map(function (rule) { return Object.assign({}, rule); })
      : [];
  }

  function renderBadgeRegrasV1(elements) {
    elements.badgeRulesList.textContent = "";
    badgeRegrasAtuais_v1.forEach(function (rule, index) {
      const row = document.createElement("div");
      row.className = "process-field-badge-rule-row-v1";
      const badge = document.createElement("span");
      badge.className = "dynamic-process-badge-v1 dynamic-process-badge-" + rule.color + "-v1";
      badge.textContent = rule.value;
      const text = document.createElement("span");
      text.textContent = BADGE_OPERADORES_LABEL_V1[rule.operator] + " " + rule.value + ": " + rule.color
        + (rule.condition_field_key
          ? " · quando " + (rule.condition_field_label || rule.condition_field_key) + " = " + rule.condition_value
          : "");
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "action-btn-secondary";
      remove.textContent = "Remover";
      remove.addEventListener("click", function () {
        badgeRegrasAtuais_v1.splice(index, 1);
        renderBadgeRegrasV1(elements);
      });
      row.append(badge, text, remove);
      elements.badgeRulesList.appendChild(row);
    });
    elements.badgeJson.value = JSON.stringify(lerBadgeRegrasV1(elements));
  }

  function sincronizarBadgeV1(elements, ativo) {
    elements.badgeEnable.checked = ativo;
    elements.badgeRulesWrap.hidden = !ativo;
    renderBadgeRegrasV1(elements);
  }

  function iniciarBadgeV1(elements) {
    if (elements.badgeEnable.dataset.badgeV1) {
      return;
    }
    elements.badgeEnable.dataset.badgeV1 = "1";
    elements.badgeEnable.addEventListener("change", function () {
      if (!elements.badgeEnable.checked) {
        badgeRegrasAtuais_v1 = [];
      }
      sincronizarBadgeV1(elements, elements.badgeEnable.checked);
    });
    elements.badgeAdd.addEventListener("click", function () {
      const value = elements.badgeValue.value.trim();
      if (!value || badgeRegrasAtuais_v1.length >= BADGE_MAX_REGRAS_V1) {
        return;
      }
      const rule = {
        operator: elements.badgeOperator.value,
        value: value,
        color: elements.badgeColor.value
      };
      const condOption = elements.badgeCondField && elements.badgeCondField.selectedOptions[0];
      const condValue = elements.badgeCondValue ? elements.badgeCondValue.value.trim() : "";
      if (condOption && condOption.value && condValue) {
        rule.condition_field_key = condOption.value;
        rule.condition_field_label = condOption.textContent.trim();
        rule.condition_field_type = condOption.dataset.fieldType || "";
        rule.condition_value = condValue;
      }
      badgeRegrasAtuais_v1.push(rule);
      elements.badgeValue.value = "";
      if (elements.badgeCondValue) {
        elements.badgeCondValue.value = "";
      }
      renderBadgeRegrasV1(elements);
    });
  }

  //###################################################################################
  // (6A) LAYOUT DO CAMPO (dentro do editor; so campos adicionais, nunca cabecalhos)
  //###################################################################################

  function lerMapaLayoutV7(elements) {
    try {
      return JSON.parse(elements.layoutWrap.dataset.processFieldLayoutMap || "{}") || {};
    } catch (error) {
      return {};
    }
  }

  // Preenchimento automatico permitido por tipo de campo (Texto -> utilizador, Numero -> entidade, Lista -> herdado).
  const AUTO_FILL_OPCOES_POR_TIPO_V1 = {
    nome: [{ value: "utilizador_logado", label: "Utilizador logado (Nome)" }],
    number: [{ value: "entidade_logada", label: "Nº da entidade logada (Número)" }],
    list: [{ value: "herdado", label: "Herdado (não muda depois de gravado)" }]
  };

  function reconstruirOpcoesAutoFill_v7(elements, tipo) {
    const select = elements.layoutAutoFill;
    const atual = select.value;
    const opcoes = AUTO_FILL_OPCOES_POR_TIPO_V1[tipo] || [];
    select.innerHTML = "";
    select.appendChild(criarOption_v7("", "Nenhum", "", ""));
    opcoes.forEach(function (opcao) {
      select.appendChild(criarOption_v7(opcao.value, opcao.label, "", ""));
    });
    select.value = opcoes.some(function (o) { return o.value === atual; }) ? atual : "";
  }

  function mostrarPorTipo_v7(elements, tipo) {
    const ocultar = function (el, visivel) {
      if (el) {
        el.style.display = visivel ? "" : "none";
      }
    };
    elements.layoutWrap.querySelectorAll("[data-layout-for]").forEach(function (el) {
      const alvo = el.getAttribute("data-layout-for");
      const visivel = alvo === "auto" ? Boolean(AUTO_FILL_OPCOES_POR_TIPO_V1[tipo]) : alvo === tipo;
      ocultar(el, visivel);
    });
  }

  // Grupo Multiplicar: outros campos do mesmo cabecalho com Ocupacao = Multiplicar (nunca o proprio campo).
  function sincronizarGrupoMultiplicarV2(elements, entry) {
    const wrap = elements.layoutWrap.querySelector("[data-process-field-layout-multiply-group]");
    if (!wrap) {
      return;
    }
    const key = elements.layoutFieldKey.value;
    if (entry) {
      wrap.dataset.headerKey = String(entry.header_key || "");
      wrap.dataset.fieldKey = key;
    }
    const header = wrap.dataset.headerKey || "";
    const selected = new Set(entry && Array.isArray(entry.multiply_group_fields) ? entry.multiply_group_fields : []);
    wrap.style.display = elements.layoutOccupation.value === "multiply" ? "" : "none";
    const readOnlyEl = wrap.querySelector("input[type=checkbox][name='layout_multiply_read_only']");
    if (readOnlyEl && entry) {
      readOnlyEl.checked = Boolean(entry.multiply_read_only);
    }
    const readOnlyFields = new Set(entry && Array.isArray(entry.multiply_readonly_fields) ? entry.multiply_readonly_fields : []);
    const uniqueFields = new Set(entry && Array.isArray(entry.multiply_unique_fields) ? entry.multiply_unique_fields : []);
    wrap.querySelectorAll("[data-process-field-layout-group-option]").forEach(function (option) {
      const checkbox = option.querySelector("input[name='layout_multiply_group_fields']");
      const readOnlyBox = option.querySelector("input[name='layout_multiply_readonly_fields']");
      const uniqueBox = option.querySelector("input[name='layout_multiply_unique_fields']");
      // O proprio campo (dono do grupo) aparece sempre marcado e fixo: so se escolhe Só leitura / Chave única.
      const proprioCampo = option.dataset.fieldKey === wrap.dataset.fieldKey;
      const mesmoCabecalho = proprioCampo || (Boolean(header) && option.dataset.headerKey === header && option.dataset.occupation === "multiply");
      option.style.display = mesmoCabecalho ? "" : "none";
      checkbox.disabled = proprioCampo;
      if (proprioCampo) {
        checkbox.checked = true;
      }
      if (entry) {
        checkbox.checked = proprioCampo || (mesmoCabecalho && selected.has(option.dataset.fieldKey));
        readOnlyBox.checked = checkbox.checked && readOnlyFields.has(option.dataset.fieldKey);
        if (uniqueBox) {
          uniqueBox.checked = checkbox.checked && uniqueFields.has(option.dataset.fieldKey);
        }
      }
    });
  }

  // Campo de quantidade do Multiplicar: o numero indicado nele manda no numero de linhas.
  function campoQuantidadeMultiplicarV1(elements) {
    return elements.layoutWrap.querySelector("[name='layout_multiply_quantity_field']");
  }

  function sincronizarQuantidadeMultiplicarV1(elements, entry) {
    const selectEl = campoQuantidadeMultiplicarV1(elements);
    if (!selectEl) {
      return;
    }
    selectEl.closest("[data-process-field-layout-multiply-quantity]").style.display =
      elements.layoutOccupation.value === "multiply" ? "" : "none";
    if (entry) {
      selectEl.value = String(entry.multiply_quantity_field || "");
    }
  }

  // Restaura os campos marcados do grupo (sem filtrar por cabecalho: o campo ainda nao foi reselecionado).
  function restaurarGrupoMultiplicarV1(elements, selectedKeys) {
    const wrap = elements.layoutWrap.querySelector("[data-process-field-layout-multiply-group]");
    if (!wrap) {
      return;
    }
    const selected = new Set(selectedKeys || []);
    wrap.querySelectorAll("input[name='layout_multiply_group_fields']").forEach(function (cb) {
      cb.checked = selected.has(cb.value);
    });
  }

  function lerGrupoMultiplicarV1(elements) {
    const wrap = elements.layoutWrap.querySelector("[data-process-field-layout-multiply-group]");
    if (!wrap) {
      return [];
    }
    return Array.from(wrap.querySelectorAll("input[name='layout_multiply_group_fields']:checked")).map(function (cb) {
      return cb.value;
    });
  }

  // Campos do grupo marcados "Só leitura" (por campo).
  function lerSoLeituraGrupoMultiplicarV1(elements) {
    const wrap = elements.layoutWrap.querySelector("[data-process-field-layout-multiply-group]");
    if (!wrap) {
      return [];
    }
    return Array.from(wrap.querySelectorAll("input[name='layout_multiply_readonly_fields']:checked")).map(function (cb) {
      return cb.value;
    });
  }

  function restaurarSoLeituraGrupoMultiplicarV1(elements, keys) {
    const wrap = elements.layoutWrap.querySelector("[data-process-field-layout-multiply-group]");
    if (!wrap) {
      return;
    }
    const marked = new Set(keys || []);
    wrap.querySelectorAll("input[name='layout_multiply_readonly_fields']").forEach(function (cb) {
      cb.checked = marked.has(cb.value);
    });
  }

  // Campos do grupo marcados "Chave única": a combinacao nao se repete entre linhas.
  function lerChaveUnicaGrupoMultiplicarV1(elements) {
    const wrap = elements.layoutWrap.querySelector("[data-process-field-layout-multiply-group]");
    if (!wrap) {
      return [];
    }
    return Array.from(wrap.querySelectorAll("input[name='layout_multiply_unique_fields']:checked")).map(function (cb) {
      return cb.value;
    });
  }

  function restaurarChaveUnicaGrupoMultiplicarV1(elements, keys) {
    const wrap = elements.layoutWrap.querySelector("[data-process-field-layout-multiply-group]");
    if (!wrap) {
      return;
    }
    const marked = new Set(keys || []);
    wrap.querySelectorAll("input[name='layout_multiply_unique_fields']").forEach(function (cb) {
      cb.checked = marked.has(cb.value);
    });
  }

  ////////////////////////////////////////////////////////////////////////////////
  // (8) FINALIDADE DO TEXTO NO CABEÇALHO CONFIGURADO
  ////////////////////////////////////////////////////////////////////////////////
  function sincronizarFinalidadeV1(elements) {
    const select = elements.purpose;
    if (!select) return;
    const entry = lerMapaLayoutV7(elements)[elements.layoutFieldKey.value];
    const visible = Boolean(entry && entry.message_purpose && elements.headerKey.value === "custom_mensagens");
    select.closest("[data-message-purpose-wrap]").style.display = visible ? "" : "none";
    select.value = visible ? entry.message_purpose : "";
    select.disabled = !visible || !select.value;
  }

  function sincronizarLayoutEditor_v8(elements) {
    sincronizarLayoutEditor_v7(elements);
    sincronizarFinalidadeV1(elements);
  }

  function sincronizarLayoutEditor_v7(elements) {
    if (!elements || !elements.layoutWrap || !elements.editorKey) {
      return;
    }

    const selectedOption = elements.editorKey.options[elements.editorKey.selectedIndex];
    const key = normalizarChave_v7(selectedOption ? selectedOption.value : "");
    const isHeader = !selectedOption || selectedOption.dataset.processConfigKind === "header";
    const map = lerMapaLayoutV7(elements);
    const entry = !isHeader && key && map[key] && map[key].field_type !== "header" ? map[key] : null;
    const tipo = entry ? String(entry.field_type || "") : "";

    elements.layoutWrap.style.display = entry ? "" : "none";
    elements.layoutFieldKey.value = entry ? key : "";
    // Grupo (dentro da aba): so para campos de dados.
    if (elements.groupWrap && elements.groupKey) {
      elements.groupWrap.style.display = entry ? "" : "none";
      elements.groupKey.value = entry && entry.field_group ? entry.field_group : "";
    }
    // Exibir na lista (so processos tipo lista): colunas da lista vem da configuracao dos campos.
    if (elements.listColumnWrap && elements.listColumn) {
      elements.listColumnWrap.style.display = entry ? "" : "none";
      elements.listColumn.value = entry && entry.list_column ? "1" : "0";
    }
    reconstruirOpcoesAutoFill_v7(elements, tipo);
    mostrarPorTipo_v7(elements, tipo);
    elements.layoutOccupation.value = entry && entry.occupation ? entry.occupation : "normal";
    elements.layoutRowSize.value = entry && entry.row_size ? String(entry.row_size) : "";
    elements.layoutAutoFill.value = entry ? entry.auto_fill || "" : "";
    elements.layoutAllowNegative.checked = Boolean(entry && entry.allow_negative);
    if (elements.layoutUseEntityCalendar) {
      elements.layoutUseEntityCalendar.checked = Boolean(entry && entry.use_entity_calendar);
    }
    elements.layoutKeepOrder.checked = Boolean(entry && entry.keep_order);
    if (elements.badgeEnable) {
      iniciarBadgeV1(elements);
      badgeRegrasAtuais_v1 = entry && Array.isArray(entry.list_badge_rules)
        ? entry.list_badge_rules.map(function (rule) { return Object.assign({}, rule); })
        : [];
      sincronizarBadgeV1(elements, badgeRegrasAtuais_v1.length > 0);
    }
    if (!elements.layoutOccupation.dataset.grupoMultiplicarV1) {
      elements.layoutOccupation.dataset.grupoMultiplicarV1 = "1";
      elements.layoutOccupation.addEventListener("change", function () {
        sincronizarGrupoMultiplicarV2(elements, null);
        sincronizarQuantidadeMultiplicarV1(elements, null);
      });
    }
    sincronizarGrupoMultiplicarV2(elements, entry);
    sincronizarQuantidadeMultiplicarV1(elements, entry);
  }

  function capturarLayoutV7(elements) {
    return {
      key: elements.layoutFieldKey.value,
      occupation: elements.layoutOccupation.value,
      rowSize: elements.layoutRowSize.value,
      autoFill: elements.layoutAutoFill.value,
      allowNegative: elements.layoutAllowNegative.checked,
      useEntityCalendar: elements.layoutUseEntityCalendar ? elements.layoutUseEntityCalendar.checked : false,
      keepOrder: elements.layoutKeepOrder.checked,
      fieldGroup: elements.groupKey ? elements.groupKey.value : "",
      listColumn: elements.listColumn ? elements.listColumn.value : "",
      listBadgeRules: lerBadgeRegrasV1(elements),
      multiplyGroup: lerGrupoMultiplicarV1(elements),
      multiplyReadonly: lerSoLeituraGrupoMultiplicarV1(elements),
      multiplyUnique: lerChaveUnicaGrupoMultiplicarV1(elements),
      multiplyQuantity: campoQuantidadeMultiplicarV1(elements) ? campoQuantidadeMultiplicarV1(elements).value : ""
    };
  }

  // Repoe o layout capturado (o editor foi limpo ao gravar o item na lista). Sem isso o envio perde o campo.
  function restaurarLayoutV7(elements, layout) {
    if (!layout) {
      return;
    }
    if (layout.autoFill && !Array.from(elements.layoutAutoFill.options).some(function (opt) { return opt.value === layout.autoFill; })) {
      elements.layoutAutoFill.appendChild(criarOption_v7(layout.autoFill, layout.autoFill, "", ""));
    }
    elements.layoutFieldKey.value = layout.key;
    elements.layoutOccupation.value = layout.occupation;
    elements.layoutRowSize.value = layout.rowSize || "";
    elements.layoutAutoFill.value = layout.autoFill;
    elements.layoutAllowNegative.checked = layout.allowNegative;
    if (elements.layoutUseEntityCalendar) {
      elements.layoutUseEntityCalendar.checked = Boolean(layout.useEntityCalendar);
    }
    elements.layoutKeepOrder.checked = layout.keepOrder;
    if (elements.groupKey) {
      elements.groupKey.value = layout.fieldGroup || "";
    }
    if (elements.listColumn) {
      elements.listColumn.value = layout.listColumn || "0";
    }
    if (elements.badgeEnable) {
      iniciarBadgeV1(elements);
      badgeRegrasAtuais_v1 = (layout.listBadgeRules || []).map(function (rule) { return Object.assign({}, rule); });
      sincronizarBadgeV1(elements, badgeRegrasAtuais_v1.length > 0);
    }
    restaurarGrupoMultiplicarV1(elements, layout.multiplyGroup || []);
    restaurarSoLeituraGrupoMultiplicarV1(elements, layout.multiplyReadonly || []);
    restaurarChaveUnicaGrupoMultiplicarV1(elements, layout.multiplyUnique || []);
    if (campoQuantidadeMultiplicarV1(elements)) {
      campoQuantidadeMultiplicarV1(elements).value = layout.multiplyQuantity || "";
    }
  }

  function elementosMinimosValidos_v7(elements) {
    return Boolean(
      elements.hiddenContainer &&
      elements.editorKey &&
      elements.headerKey &&
      elements.submitButton &&
      elements.cancelButton &&
      elements.table &&
      elements.tableBody &&
      elements.emptyState &&
      elements.totalLabel &&
      elements.pageSize &&
      elements.pagination
    );
  }

  //###################################################################################
  // (4) OPÇÕES DISPONIVEIS
  //###################################################################################

  function lerOpcoesOriginais_v7(elements) {
    const seen = new Set();

    return Array.from(elements.editorKey.options)
      .map(function (option) {
        const key = textoSeguro_v7(option.value).trim().toLowerCase();

        if (!key || seen.has(key)) {
          return null;
        }

        seen.add(key);

        return {
          key,
          label: limparLabelCabecalho_v7(
            textoSeguro_v7(option.dataset.processConfigLabel || option.textContent)
          ),
          kind: optionEhCabecalho_v7(option) ? "header" : "field"
        };
      })
      .filter(Boolean);
  }

  function lerHeaderOptions_v7(elements, originalOptions) {
    const fromHeaderSelect = Array.from(elements.headerKey.options)
      .map(function (option) {
        const key = textoSeguro_v7(option.value).trim().toLowerCase();

        if (!key) {
          return null;
        }

        return {
          key,
          label: limparLabelCabecalho_v7(
            textoSeguro_v7(option.dataset.processConfigLabel || option.textContent)
          ),
          kind: "header"
        };
      })
      .filter(Boolean);

    if (fromHeaderSelect.length) {
      return fromHeaderSelect;
    }

    return originalOptions.filter(function (item) {
      return item.kind === "header";
    });
  }

  function relabelItens_v7(state) {
    if (!state || !Array.isArray(state.items)) {
      return;
    }

    state.items.forEach(function (item) {
      item.label = labelCampo_v7(state, item.key);

      if (item.headerKey && !localizarPorChave_v7(state.headerOptions, item.headerKey)) {
        item.headerKey = "";
      }

      item.headerLabel = labelCabecalho_v7(state, item.headerKey);
    });
  }

  function resolverOpcoesDisponiveisV7(form, optionCache) {
    const fallbackOriginalOptions = Array.isArray(optionCache && optionCache.originalOptions)
      ? optionCache.originalOptions
      : [];
    const fallbackStaticOptions = Array.isArray(optionCache && optionCache.staticOptions)
      ? optionCache.staticOptions
      : [];
    const resolver = getFieldOptionsResolver_v7();

    if (resolver && typeof resolver.resolveScopeOptions_v1 === "function") {
      const resolvedOptions = resolver.resolveScopeOptions_v1(
        form.closest("#settings-menu-edit-card") || form,
        fallbackStaticOptions
      );

      return {
        fieldOptions: Array.isArray(resolvedOptions.selectableOptions)
          ? resolvedOptions.selectableOptions
          : [],
        headerOptions: Array.isArray(resolvedOptions.headerOptions)
          ? resolvedOptions.headerOptions
          : []
      };
    }

    return {
      fieldOptions: fallbackOriginalOptions.filter(function (item) { return item.kind !== "header"; }),
      headerOptions: lerHeaderOptions_v7(
        form.__processFieldsConfigElementsV7 || obterElementos_v7(form),
        fallbackOriginalOptions
      )
    };
  }

  function atualizarOpcoesDisponiveisV7(form, elements, manager, optionCache) {
    if (!manager || !manager.state) {
      return;
    }

    const resolvedOptions = resolverOpcoesDisponiveisV7(form, optionCache);

    manager.state.fieldOptions = resolvedOptions.fieldOptions;
    manager.state.headerOptions = resolvedOptions.headerOptions;
    relabelItens_v7(manager.state);
    manager.render();
    manager.syncHiddenInputs();
  }

  function localizarPorChave_v7(options, key) {
    const cleanKey = normalizarChave_v7(key);

    return options.find(function (item) {
      return normalizarChave_v7(item.key) === cleanKey;
    }) || null;
  }

  function labelCampo_v7(state, key) {
    const item = localizarPorChave_v7(state.fieldOptions, key);
    return item ? item.label : key;
  }

  function labelCabecalho_v7(state, key) {
    const item = localizarPorChave_v7(state.headerOptions, key);
    return item ? item.label : "";
  }

  //###################################################################################
  // (5) RECONSTRUIR SELECTS
  //###################################################################################

  function obterEditingItem_v7(state) {
    if (!state || !state.editingId) {
      return null;
    }

    return state.items.find(function (item) {
      return textoSeguro_v7(item.__managerId || item.managerId || item.id) === textoSeguro_v7(state.editingId);
    }) || null;
  }

  function isEditingModeActive_v7(state, currentValue, editingItem) {
    return Boolean(
      editingItem ||
      (state && state.editingId) ||
      normalizarChave_v7(currentValue)
    );
  }

  function getResolvedFieldOptions_v7(state) {
    return Array.isArray(state && state.fieldOptions) ? state.fieldOptions.slice() : [];
  }

  function getResolvedHeaderOptions_v7(state) {
    return Array.isArray(state && state.headerOptions) ? state.headerOptions.slice() : [];
  }

  function ensureEditingFieldOption_v7(options, editingItem) {
    const resolvedOptions = Array.isArray(options) ? options.slice() : [];

    if (!editingItem || !normalizarChave_v7(editingItem.key)) {
      return resolvedOptions;
    }

    if (localizarPorChave_v7(resolvedOptions, editingItem.key)) {
      return resolvedOptions;
    }

    resolvedOptions.push({
      key: editingItem.key,
      label: textoSeguro_v7(editingItem.label || editingItem.key),
      fieldType: "text",
      isEditingFallback: true
    });

    return resolvedOptions;
  }

  function ensureEditingHeaderOption_v7(options, editingItem) {
    const resolvedOptions = Array.isArray(options) ? options.slice() : [];

    if (!editingItem || !normalizarChave_v7(editingItem.headerKey)) {
      return resolvedOptions;
    }

    if (localizarPorChave_v7(resolvedOptions, editingItem.headerKey)) {
      return resolvedOptions;
    }

    resolvedOptions.push(
      {
        key: editingItem.headerKey,
        label: textoSeguro_v7(editingItem.headerLabel || editingItem.headerKey),
        fieldType: "header",
        isEditingFallback: true
      }
    );

    return resolvedOptions;
  }

  function buildFieldOptionsForEditorMode_v7(state, currentValue, editingItem) {
    const configuredKeys = new Set(
      Array.isArray(state && state.items)
        ? state.items.map(function (item) {
            return normalizarChave_v7(item.key);
          }).filter(Boolean)
        : []
    );
    const isEditingMode = isEditingModeActive_v7(state, currentValue, editingItem);
    const resolvedOptions = isEditingMode
      ? ensureEditingFieldOption_v7(getResolvedFieldOptions_v7(state), editingItem)
      : getResolvedFieldOptions_v7(state);

    return resolvedOptions.filter(function (item) {
      const itemKey = normalizarChave_v7(item.key);

      if (!itemKey) {
        return false;
      }

      if (!configuredKeys.has(itemKey)) {
        return true;
      }

      return isEditingMode && itemKey === normalizarChave_v7(currentValue);
    });
  }

  function reconstruirSelectCampo_v7(elements, state, selectedKey) {
    const editingItem = obterEditingItem_v7(state);
    const currentValue = normalizarChave_v7(
      selectedKey ||
      elements.editorKey.dataset.processFieldsConfigEditingKeyV7 ||
      elements.editorKey.value ||
      (editingItem ? editingItem.key : "")
    );
    const fieldOptions = buildFieldOptionsForEditorMode_v7(state, currentValue, editingItem);

    if (!fieldOptions.length && !currentValue && !Array.isArray(state && state.fieldOptions)) {
      return;
    }

    elements.editorKey.innerHTML = "";
    elements.editorKey.appendChild(criarOption_v7("", "Selecione", "", ""));

    fieldOptions.forEach(function (item) {
      elements.editorKey.appendChild(
        criarOption_v7(item.key, item.label, currentValue, "field")
      );
    });

    if (currentValue && elements.editorKey.value !== currentValue) {
      elements.editorKey.appendChild(
        criarOption_v7(
          currentValue,
          textoSeguro_v7((editingItem && editingItem.label) || labelCampo_v7(state, currentValue) || currentValue),
          currentValue,
          "field"
        )
      );
    }

    elements.editorKey.value = currentValue;
  }

  function reconstruirSelectCabecalho_v7(elements, state, selectedKey) {
    const editingItem = obterEditingItem_v7(state);
    const currentValue = normalizarChave_v7(selectedKey || elements.headerKey.value);
    const headerOptions = ensureEditingHeaderOption_v7(getResolvedHeaderOptions_v7(state), editingItem);

    if (!headerOptions.length && !currentValue && !Array.isArray(state && state.headerOptions)) {
      return;
    }

    elements.headerKey.innerHTML = "";
    elements.headerKey.appendChild(criarOption_v7("", "Sem cabeçalho", currentValue, ""));

    headerOptions.forEach(function (item) {
      elements.headerKey.appendChild(
        criarOption_v7(item.key, item.label, currentValue, "header")
      );
    });

    if (currentValue && elements.headerKey.value !== currentValue) {
      elements.headerKey.appendChild(
        criarOption_v7(
          currentValue,
          textoSeguro_v7((editingItem && editingItem.headerLabel) || labelCabecalho_v7(state, currentValue) || currentValue),
          currentValue,
          "header"
        )
      );
    }

    elements.headerKey.value = currentValue;
  }

  //###################################################################################
  // (6) LER CONFIGURACOES EXISTENTES
  //###################################################################################

  function valorLinhaLegacy_v7(row, selector) {
    const input = row.querySelector(selector);
    return input ? textoSeguro_v7(input.value).trim().toLowerCase() : "";
  }

  function lerItensLegacy_v7(elements, state) {
    if (!elements.legacyContainer) {
      return [];
    }

    const rows = Array.from(
      elements.legacyContainer.querySelectorAll("[data-process-config-field-row]")
    );

    const items = [];
    let currentHeaderKey = "";

    rows.forEach(function (row, index) {
      const key = valorLinhaLegacy_v7(row, "[data-process-config-key]");
      const kind = valorLinhaLegacy_v7(row, "[data-process-config-kind]");
      const explicitHeaderKey = valorLinhaLegacy_v7(row, "[data-process-config-header-key]");

      if (!key) {
        return;
      }

      if (kind === "header") {
        currentHeaderKey = key;
        return;
      }

      items.push({
        id: "legacy_" + index + "_" + key,
        key,
        label: labelCampo_v7(state, key),
        headerKey: explicitHeaderKey || currentHeaderKey,
        headerLabel: labelCabecalho_v7(state, explicitHeaderKey || currentHeaderKey)
      });
    });

    return items;
  }

  function lerItensHidden_v7(elements, state) {
    const fieldInputs = Array.from(
      elements.hiddenContainer.querySelectorAll("input[name='visible_fields']")
    );

    const headerInputs = Array.from(
      elements.hiddenContainer.querySelectorAll("input[name='visible_headers']")
    );

    return fieldInputs
      .map(function (input, index) {
        const key = textoSeguro_v7(input.value).trim().toLowerCase();

        if (!key) {
          return null;
        }

        const headerKey = textoSeguro_v7(headerInputs[index] ? headerInputs[index].value : "")
          .trim()
          .toLowerCase();

        return {
          id: "hidden_" + index + "_" + key,
          key,
          label: labelCampo_v7(state, key),
          headerKey,
          headerLabel: labelCabecalho_v7(state, headerKey)
        };
      })
      .filter(Boolean);
  }

  function juntarItensSemDuplicados_v7(first, second) {
    const merged = [];
    const seen = new Set();

    first.concat(second).forEach(function (item) {
      const key = normalizarChave_v7(item.key);

      if (!key || seen.has(key)) {
        return;
      }

      seen.add(key);
      merged.push(item);
    });

    return merged;
  }

  //###################################################################################
  // (7) EDITOR
  //###################################################################################

  function limparEditor_v7(context) {
    const root = context.root;
    const elements = root.__processFieldsConfigElementsV7;

    if (!elements) {
      return;
    }

    delete elements.editorKey.dataset.processFieldsConfigEditingKeyV7;
    elements.editorKey.value = "";
    elements.headerKey.value = "";

    reconstruirSelectCampo_v7(elements, context.state || context.manager.state, "");
    reconstruirSelectCabecalho_v7(elements, context.state || context.manager.state, "");
    sincronizarLayoutEditor_v8(elements);
  }

  function carregarEditor_v7(item, context) {
    const root = context.root;
    const elements = root.__processFieldsConfigElementsV7;
    const state = context.state || context.manager.state;

    if (!elements) {
      return;
    }

    elements.editorKey.dataset.processFieldsConfigEditingKeyV7 = item.key || "";
    reconstruirSelectCampo_v7(elements, state, item.key || "");
    reconstruirSelectCabecalho_v7(elements, state, item.headerKey || "");

    elements.editorKey.value = item.key || "";
    elements.headerKey.value = item.headerKey || "";
    sincronizarLayoutEditor_v8(elements);

    if (typeof elements.editorKey.focus === "function") {
      elements.editorKey.focus();
    }
  }

  function lerEditorItem_v7(context) {
    const root = context.root;
    const elements = root.__processFieldsConfigElementsV7;
    const state = context.state || context.manager.state;

    if (!elements) {
      return null;
    }

    const selectedOption = elements.editorKey.options[elements.editorKey.selectedIndex];

    if (!selectedOption || !selectedOption.value) {
      return null;
    }

    const key = textoSeguro_v7(selectedOption.value).trim().toLowerCase();
    const headerKey = textoSeguro_v7(elements.headerKey.value).trim().toLowerCase();

    return {
      id: state.editingId || "field_" + Date.now() + "_" + key,
      key,
      label: textoSeguro_v7(selectedOption.dataset.processConfigLabel || selectedOption.textContent),
      headerKey,
      headerLabel: labelCabecalho_v7(state, headerKey)
    };
  }

  function validarEditorItem_v7(item, context) {
    if (!item || !item.key) {
      return { valid: false, message: "Selecione um campo." };
    }

    const editingId = textoSeguro_v7(context.state.editingId);

    const duplicated = context.items.some(function (existingItem) {
      const sameKey = normalizarChave_v7(existingItem.key) === normalizarChave_v7(item.key);
      const sameId = textoSeguro_v7(existingItem.__managerId) === editingId;

      return sameKey && !sameId;
    });

    if (duplicated) {
      return { valid: false, message: "Este campo já está configurado." };
    }

    return { valid: true };
  }

  function existeDraft_v7(elements, manager) {
    return Boolean(manager.state.editingId || elements.editorKey.value);
  }

  //###################################################################################
  // (8) SINCRONIZAR INPUTS PARA BACKEND
  //###################################################################################

  function sincronizarHiddenInputs_v7(context) {
    const root = context.root;
    const elements = root.__processFieldsConfigElementsV7;

    if (!elements || !elements.hiddenContainer) {
      return;
    }

    elements.hiddenContainer.innerHTML = "";

    context.items.forEach(function (item) {
      const fieldInput = document.createElement("input");
      fieldInput.type = "hidden";
      fieldInput.name = "visible_fields";
      fieldInput.value = item.key || "";
      elements.hiddenContainer.appendChild(fieldInput);

      const headerInput = document.createElement("input");
      headerInput.type = "hidden";
      headerInput.name = "visible_headers";
      headerInput.value = item.headerKey || "";
      elements.hiddenContainer.appendChild(headerInput);
    });
  }

  //###################################################################################
  // (9) SUBMIT DA CONFIGURACAO
  //###################################################################################


  //###################################################################################
  // (8A) EVITAR ENVIO DE INPUTS LEGADOS/DUPLICADOS
  //###################################################################################

  function desativarInputsLegadosV8(form, elements) {
    const hiddenContainer = elements && elements.hiddenContainer ? elements.hiddenContainer : null;
    const legacyContainer = elements && elements.legacyContainer ? elements.legacyContainer : null;

    function devePreservarControle_v8(control) {
      return Boolean(hiddenContainer && hiddenContainer.contains(control));
    }

    function desativarControle_v8(control) {
      if (!control || devePreservarControle_v8(control)) {
        return;
      }

      control.disabled = true;
      control.dataset.processFieldsConfigDisabledByV8 = "1";
    }

    Array.from(
      form.querySelectorAll(
        "input[name='visible_fields'], input[name='visible_headers'], input[name='visible_fields[]'], input[name='visible_headers[]']"
      )
    ).forEach(desativarControle_v8);

    if (legacyContainer) {
      Array.from(
        legacyContainer.querySelectorAll("input, select, textarea")
      ).forEach(desativarControle_v8);
    }
  }

  function submitNativo_v7(form) {
    HTMLFormElement.prototype.submit.call(form);
  }

  // Gravacao sem recarregar a pagina: o servidor responde JSON. Sem recarregar, a sidebar
  // nao deve reiniciar a pagina por causa da alteracao (pauseOnce + refreshBaseline).
  // Se o pedido falhar de forma inesperada, cai no envio nativo.
  async function enviarSalvarAjaxV7(form, manager, editorCardEl) {
    const sidebarApi = window.AppGenesisSidebarGlobalRefreshV1;

    // Campos que deixam de estar visiveis perdem os dados: o administrador confirma antes.
    const purgeApi = window.AppGenesisHiddenDataPurgeConfirmV1;
    if (purgeApi && typeof purgeApi.confirmPurge === "function" && !(await purgeApi.confirmPurge(form, null))) {
      if (editorCardEl) {
        editorCardEl.hidden = false;
      }
      return;
    }

    if (sidebarApi && typeof sidebarApi.pauseOnce === "function") {
      sidebarApi.pauseOnce();
    }

    let data = null;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        credentials: "same-origin",
        headers: {
          "X-Requested-With": "appgenesis-ajax-save",
          "Accept": "application/json"
        }
      });
      data = await response.json();
    } catch (error) {
      submitNativo_v7(form);
      return;
    }

    if (data && data.ok) {
      // Gravado na base de dados: atualiza a página com o estado guardado (mesmo destino do envio normal).
      ["appgenesis:return_after_save", "appgenesis:return_after_save_time", "appgenesis:post-save-context-v3", "appgenesis:return-url-post-save-v4"].forEach(function (key) {
        try {
          window.sessionStorage.removeItem(key);
        } catch (error) {
          // sessionStorage indisponivel: nada a limpar.
        }
      });
      window.location.assign(data.redirect_url || window.location.href);
      return;
    }

    if (data && data.error) {
      if (editorCardEl) {
        editorCardEl.hidden = false;
      }
      showValidationMessage_v7(data.error);
      return;
    }

    submitNativo_v7(form);
  }

  function vincularCancelamentoGlobalV7(form, elements, manager) {
    if (!form || !elements || !elements.cancelButton || form.dataset.processFieldsConfigCancelBoundV7 === "1") {
      return;
    }

    form.dataset.processFieldsConfigCancelBoundV7 = "1";
    elements.cancelButton.dataset.appgenesisCancel = "1";
    elements.cancelButton.dataset.appgenesisCancelLocal = "1";
    elements.cancelButton.__appgenesisLocalDraftCheckV1 = function () {
      return existeDraft_v7(elements, manager);
    };

    form.addEventListener("appgenesis:cancelled", function (event) {
      const detail = event && event.detail ? event.detail : {};

      if (detail.trigger !== elements.cancelButton) {
        return;
      }

      manager.clearEditing();
    });
  }

  function vincularBotoesFormulario_v7(form, elements, manager) {
    if (form.dataset.processFieldsConfigSubmitBoundV7 === "1") {
      return;
    }

    form.dataset.processFieldsConfigSubmitBoundV7 = "1";

    elements.submitButton.addEventListener("click", function (event) {
      event.preventDefault();

      // Layout do campo: capturado antes de addOrUpdate, que limpa o editor (limparEditor_v7 zera a chave).
      const layoutCapturado = capturarLayoutV7(elements);
      const purpose = elements.purpose && !elements.purpose.disabled ? elements.purpose.value : "";

      if (existeDraft_v7(elements, manager)) {
        const item = lerEditorItem_v7({
          manager,
          root: form,
          elements: manager.elements,
          state: manager.state
        });

        const validationResult = validarEditorItem_v7(item, {
          manager,
          root: form,
          elements: manager.elements,
          state: manager.state,
          items: manager.getItems()
        });

        if (validationResult && validationResult.valid === false) {
          if (validationResult.message) {
            showValidationMessage_v7(validationResult.message);
          }

          return;
        }

        manager.addOrUpdate(item);
      }

      manager.syncHiddenInputs();
      desativarInputsLegadosV8(form, elements);
      restaurarLayoutV7(elements, layoutCapturado);
      if (elements.purpose) {
        elements.purpose.value = purpose;
        elements.purpose.disabled = !purpose;
      }
      // O formulario inline fica dentro da secção do card de edição: escondemos a secção durante o pedido.
      const editorCardEl = elements.editorBlock && elements.editorBlock.closest("section");
      if (editorCardEl) {
        editorCardEl.hidden = true;
      }
      enviarSalvarAjaxV7(form, manager, editorCardEl);
    });

    if (form.dataset.processFieldsConfigSubmitNativeBoundV8 !== "1") {
      form.dataset.processFieldsConfigSubmitNativeBoundV8 = "1";

      form.addEventListener("submit", function () {
        manager.syncHiddenInputs();
        desativarInputsLegadosV8(form, elements);
      });
    }
  }

  function vincularAtualizacaoOpcoesV7(form, elements, manager, optionCache) {
    if (!form || form.dataset.processFieldsConfigOptionsBoundV7 === "1") {
      return;
    }

    form.dataset.processFieldsConfigOptionsBoundV7 = "1";

    document.addEventListener("appgenesis:configurable-items-change", function (event) {
      const additionalRoot = event && event.target && typeof event.target.closest === "function"
        ? event.target.closest("[data-process-additional-fields-manager-v3='1']")
        : null;

      if (!additionalRoot) {
        return;
      }

      const formScope = form.closest("#settings-menu-edit-card") || form;

      if (!formScope.contains(additionalRoot)) {
        return;
      }

      atualizarOpcoesDisponiveisV7(form, elements, manager, optionCache);
    });
  }

  //###################################################################################
  // (10) INICIALIZAR UM FORMULARIO
  //###################################################################################

  function iniciarGestorV7(form) {
    if (!form || form.dataset.processFieldsConfigManagerBoundV7 === "1") {
      return null;
    }

    const core = window[CORE_NAMESPACE];

    if (!core || typeof core.createConfigurableItemsManager_v1 !== "function") {
      return null;
    }

    const elements = obterElementos_v7(form);

    if (!elementosMinimosValidos_v7(elements)) {
      return null;
    }

    form.dataset.processFieldsConfigManagerBoundV7 = "1";
    form.__processFieldsConfigElementsV7 = elements;
    if (elements.purpose) {
      elements.headerKey.addEventListener("change", () => sincronizarFinalidadeV1(elements));
    }
    elements.editorKey.addEventListener("change", function () {
      sincronizarLayoutEditor_v8(elements);
    });

    const originalOptions = lerOpcoesOriginais_v7(elements);

    const optionCache = {
      originalOptions,
      staticOptions: originalOptions.filter(function (item) {
        return !normalizarChave_v7(item.key).startsWith("custom_");
      })
    };

    const provisionalState = {
      fieldOptions: [],
      headerOptions: [],
      items: [],
      page: 1,
      pageSize: Number.parseInt(elements.pageSize.value, 10) || 5,
      editingId: ""
    };

    const resolvedInitialOptions = resolverOpcoesDisponiveisV7(form, optionCache);
    provisionalState.fieldOptions = resolvedInitialOptions.fieldOptions;
    provisionalState.headerOptions = resolvedInitialOptions.headerOptions;

    const initialItems = juntarItensSemDuplicados_v7(
      lerItensHidden_v7(elements, provisionalState),
      lerItensLegacy_v7(elements, provisionalState)
    );

    const manager = core.createConfigurableItemsManager_v1({
      persistOnChange: true,
      inlineEditor: true,
      root: form,
      itemName: "campo",
      itemNamePlural: "campos",
      createTitle: "Configurar campo",
      editTitle: "Editar configuração do campo",
      pageSizeDefault: Number.parseInt(elements.pageSize.value, 10) || core.DEFAULT_CONFIGURABLE_PAGE_SIZE_V1,
      pageSizeOptions: core.DEFAULT_CONFIGURABLE_PAGE_SIZE_OPTIONS_V1,
      initialItems,
      selectors: {
        editorForm: "[data-process-fields-config-editor-block]",
        table: "[data-process-fields-config-table]",
        tableBody: "[data-process-fields-config-table-body]",
        emptyState: "[data-process-fields-config-empty]",
        pagination: "[data-process-fields-config-pagination]",
        pageSize: "[data-process-fields-config-page-size]",
        hiddenContainer: "[data-process-fields-config-hidden-container]",
        totalLabel: "[data-process-fields-config-total-label]"
      },
      columns: [
        {
          key: "label",
          label: "Nome do campo"
        },
        {
          key: "headerLabel",
          label: "Cabeçalho do campo",
          render: function (item) {
            if (item.headerLabel) {
              return item.headerLabel;
            }
            // Campo sem cabeçalho: etiqueta amarela para destacar.
            const tagEl = document.createElement("span");
            tagEl.className = "field-no-header-tag-v1";
            tagEl.textContent = "Sem cabeçalho";
            return tagEl;
          }
        }
      ],
      getItemId: function (item, index) {
        return item.id || item.key || "field_" + (index + 1);
      },
      readEditorItem: lerEditorItem_v7,
      loadEditorItem: carregarEditor_v7,
      clearEditor: limparEditor_v7,
      validateItem: validarEditorItem_v7,
      syncHiddenInputs: sincronizarHiddenInputs_v7,
      onRender: function (context) {
        const editingItem = obterEditingItem_v7(context.state);
        reconstruirSelectCampo_v7(elements, context.state, editingItem ? editingItem.key : "");
        reconstruirSelectCabecalho_v7(elements, context.state, editingItem ? editingItem.headerKey : "");
      }
    });

    if (!manager) {
      return null;
    }

    manager.state.fieldOptions = provisionalState.fieldOptions;
    manager.state.headerOptions = provisionalState.headerOptions;

    reconstruirSelectCampo_v7(elements, manager.state);
    reconstruirSelectCabecalho_v7(elements, manager.state);
    vincularAtualizacaoOpcoesV7(form, elements, manager, optionCache);
    vincularCancelamentoGlobalV7(form, elements, manager);
    vincularBotoesFormulario_v7(form, elements, manager);
    manager.syncHiddenInputs();

    return manager;
  }

  function iniciarTodosV7() {
    Array.from(document.querySelectorAll(FORM_SELECTOR)).forEach(iniciarGestorV7);
  }

  //###################################################################################
  // (11) INICIALIZACAO
  //###################################################################################

  window.setupProcessFieldsConfigManagerV7 = iniciarTodosV7;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciarTodosV7);
  } else {
    iniciarTodosV7();
  }
})(window, document);
