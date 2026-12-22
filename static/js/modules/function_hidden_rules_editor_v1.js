//###################################################################################
// (1) EDITOR DE CAMPOS OCULTOS DA FUNCAO (Administrativo > Funcoes)
// Cada regra: processo, campo gatilho, operador, valor e campo a ocultar. Gravada em JSON no campo oculto.
//###################################################################################
(function () {
  const OPERATORS = [
    ["equals", "é igual a"],
    ["not_equals", "é diferente de"],
    ["is_empty", "está vazio"],
    ["is_not_empty", "não está vazio"],
  ];

  function parseJson(raw, fallback) {
    try {
      const parsed = JSON.parse(raw || "");
      return Array.isArray(parsed) ? parsed : fallback;
    } catch (error) {
      return fallback;
    }
  }

  function makeSelect(options, selectedValue, placeholder) {
    const selectEl = document.createElement("select");
    const emptyOption = document.createElement("option");
    emptyOption.value = "";
    emptyOption.textContent = placeholder;
    selectEl.appendChild(emptyOption);
    options.forEach(([value, label]) => {
      const optionEl = document.createElement("option");
      optionEl.value = value;
      optionEl.textContent = label;
      if (value === selectedValue) {
        optionEl.selected = true;
      }
      selectEl.appendChild(optionEl);
    });
    return selectEl;
  }

  function initEditor(editorEl) {
    const menus = parseJson(editorEl.dataset.hiddenRulesSource, []);
    const hiddenInputEl = editorEl.querySelector("[data-hidden-rules-json]");
    const rowsEl = editorEl.querySelector("[data-hidden-rules-rows]");
    const addButtonEl = editorEl.querySelector("[data-hidden-rules-add]");
    const menuByKey = new Map(menus.map((menu) => [menu.key, menu]));
    const initialRules = parseJson(hiddenInputEl.value, []);

    function fieldOptions(menuKey) {
      const menu = menuByKey.get(menuKey);
      return menu ? menu.fields.map((field) => [field.key, field.label]) : [];
    }

    function serialize() {
      const rules = [];
      rowsEl.querySelectorAll("[data-hidden-rule-row]").forEach((rowEl) => {
        const menuKey = rowEl.querySelector("[data-rule-menu]").value;
        const triggerKey = rowEl.querySelector("[data-rule-trigger]").value;
        const operator = rowEl.querySelector("[data-rule-operator]").value;
        const valueEl = rowEl.querySelector("[data-rule-value]");
        const targetKey = rowEl.querySelector("[data-rule-target]").value;
        if (!menuKey || !triggerKey || !targetKey) {
          return;
        }
        const needsValue = operator === "equals" || operator === "not_equals";
        if (needsValue && !valueEl.value.trim()) {
          return;
        }
        rules.push({
          menu_key: menuKey,
          trigger_field_key: triggerKey,
          operator,
          trigger_value: needsValue ? valueEl.value.trim() : "",
          field_key: targetKey,
        });
      });
      hiddenInputEl.value = JSON.stringify(rules);
    }

    function fillFieldSelects(rowEl, menuKey, triggerKey, targetKey) {
      const options = fieldOptions(menuKey);
      const triggerEl = rowEl.querySelector("[data-rule-trigger]");
      const targetEl = rowEl.querySelector("[data-rule-target]");
      triggerEl.replaceChildren(...makeSelect(options, triggerKey, "Campo gatilho").childNodes);
      targetEl.replaceChildren(...makeSelect(options, targetKey, "Campo a ocultar").childNodes);
    }

    function addRow(rule) {
      const rowEl = document.createElement("div");
      rowEl.className = "admin-hidden-rule-row-v1";
      rowEl.dataset.hiddenRuleRow = "1";
      const menuEl = makeSelect(
        menus.map((menu) => [menu.key, menu.label]),
        rule ? rule.menu_key : "",
        "Processo"
      );
      menuEl.dataset.ruleMenu = "1";
      const triggerEl = makeSelect([], "", "Campo gatilho");
      triggerEl.dataset.ruleTrigger = "1";
      const operatorEl = makeSelect(OPERATORS, rule ? rule.operator : "equals", "Operador");
      operatorEl.dataset.ruleOperator = "1";
      const valueEl = document.createElement("input");
      valueEl.type = "text";
      valueEl.dataset.ruleValue = "1";
      valueEl.placeholder = "Valor";
      valueEl.value = rule ? rule.trigger_value || "" : "";
      const targetEl = makeSelect([], "", "Campo a ocultar");
      targetEl.dataset.ruleTarget = "1";
      const removeEl = document.createElement("button");
      removeEl.type = "button";
      removeEl.className = "admin-subprocess-action-btn-v1 admin-profile-multi-remove-v1";
      removeEl.textContent = "−";
      removeEl.title = "Remover regra";
      removeEl.setAttribute("aria-label", "Remover regra");
      removeEl.addEventListener("click", () => {
        rowEl.remove();
        serialize();
      });
      rowEl.append(menuEl, triggerEl, operatorEl, valueEl, targetEl, removeEl);
      rowsEl.appendChild(rowEl);
      if (rule) {
        fillFieldSelects(rowEl, rule.menu_key, rule.trigger_field_key, rule.field_key);
      }
      // Campo valor: so com operadores de igual/diferente.
      const syncValue = () => {
        const needsValue = operatorEl.value === "equals" || operatorEl.value === "not_equals";
        valueEl.style.display = needsValue ? "" : "none";
      };
      syncValue();
      menuEl.addEventListener("change", () => {
        fillFieldSelects(rowEl, menuEl.value, "", "");
        serialize();
      });
      operatorEl.addEventListener("change", () => {
        syncValue();
        serialize();
      });
      rowEl.addEventListener("change", serialize);
      valueEl.addEventListener("input", serialize);
    }

    initialRules.forEach((rule) => addRow(rule));
    addButtonEl.addEventListener("click", () => addRow(null));
    serialize();
  }

  function initAll() {
    document.querySelectorAll("[data-hidden-rules-editor]").forEach((editorEl) => {
      if (editorEl.dataset.hiddenRulesReadyV1 === "1") {
        return;
      }
      editorEl.dataset.hiddenRulesReadyV1 = "1";
      initEditor(editorEl);
    });
  }

  document.addEventListener("DOMContentLoaded", initAll);
  document.addEventListener("click", () => setTimeout(initAll, 0));
})();
