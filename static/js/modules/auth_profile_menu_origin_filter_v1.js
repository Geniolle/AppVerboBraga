// Menu de origem depende da Sessao da origem: so mostra os menus da sessao escolhida.
(function initAppGenesisAuthProfileMenuOriginFilterV1(global) {
  const originalOptionsBySelect = new WeakMap();

  function getOriginalOptionsV1(selectEl) {
    if (!originalOptionsBySelect.has(selectEl)) {
      originalOptionsBySelect.set(
        selectEl,
        Array.from(selectEl.options).map((optionEl) => ({
          value: optionEl.value,
          label: optionEl.textContent,
          group: optionEl.getAttribute("data-group") || "",
        }))
      );
    }
    return originalOptionsBySelect.get(selectEl);
  }

  function applyDependentSelectV1(selectEl) {
    const formEl = selectEl.closest("form");
    const parentName = selectEl.getAttribute("data-depends-on") || "";
    const parentEl = formEl && parentName ? formEl.querySelector('[name="' + parentName + '"]') : null;

    if (!parentEl) {
      return;
    }

    // Menu que mudou de sessao: na primeira passagem, a sessao segue o menu gravado (nao o troca).
    if (!originalOptionsBySelect.has(selectEl)) {
      const savedEl = Array.from(selectEl.options).find((optionEl) => optionEl.defaultSelected && optionEl.value);
      const savedGroup = savedEl ? savedEl.getAttribute("data-group") || "" : "";
      if (savedGroup && Array.from(parentEl.options || []).some((optionEl) => optionEl.value === savedGroup)) {
        parentEl.value = savedGroup;
      }
    }

    const parentValue = String(parentEl.value || "");
    const previousValue = String(selectEl.value || "");
    const originals = getOriginalOptionsV1(selectEl);
    const visible = originals.filter((option) => option.group === parentValue);

    selectEl.innerHTML = "";
    visible.forEach((option) => {
      const optionEl = global.document.createElement("option");
      optionEl.value = option.value;
      optionEl.textContent = option.label;
      optionEl.setAttribute("data-group", option.group);
      selectEl.appendChild(optionEl);
    });

    const keepPrevious = visible.some((option) => option.value === previousValue);
    selectEl.value = keepPrevious ? previousValue : (visible[0] ? visible[0].value : "");

    // Cascata: os select dependentes deste (ex.: Menu -> Cabecalho) tambem se atualizam.
    // Objeto e Ocultar sao listas multi: tem de se atualizar aqui, senao ficam com os campos da aba antiga.
    if (formEl) {
      formEl.querySelectorAll('select[data-depends-on="' + selectEl.name + '"]').forEach(applyDependentSelectV1);
      formEl.querySelectorAll('[data-multi-depends][data-depends-on="' + selectEl.name + '"]').forEach((wrapEl) => applyDependentMultiV3(wrapEl, true));
    }
  }

  // Lista de checkboxes (multi) dependente: mostra as opcoes da aba escolhida; ao mudar de aba
  // (resetChecks) marca todas as visiveis por defeito. O utilizador desmarca o que nao quer.
  function applyDependentMultiV2(wrapEl, resetChecks) {
    const formEl = wrapEl.closest("form");
    const parentName = wrapEl.getAttribute("data-depends-on") || "";
    const parentEl = formEl && parentName ? formEl.querySelector('[name="' + parentName + '"]') : null;
    if (!parentEl) {
      return;
    }
    const parentValue = String(parentEl.value || "");
    // Opcoes simples (label com data-groups) e linhas do Objeto (div com data-groups: Visualizar + Alterar).
    wrapEl.querySelectorAll("[data-groups]").forEach((itemEl) => {
      const groups = itemEl.getAttribute("data-groups").split(" ");
      const visible = groups.indexOf(parentValue) !== -1;
      const inputs = Array.from(itemEl.querySelectorAll("input[type=checkbox]"));
      itemEl.style.display = visible ? "" : "none";
      inputs.forEach((inputEl) => {
        if (!visible) {
          inputEl.checked = false;
        } else if (resetChecks) {
          // "Ocultar abas" (data-default-off) nasce desmarcado; o Objeto nasce todo marcado.
          inputEl.checked = !wrapEl.hasAttribute("data-default-off");
        }
      });
    });
    const names = Array.from(wrapEl.querySelectorAll("[data-groups]"))
      .filter((itemEl) => itemEl.style.display !== "none" && itemEl.querySelector("input[type=checkbox]") && itemEl.querySelector("input[type=checkbox]").checked)
      .map((itemEl) => {
        const nameEl = itemEl.querySelector(".admin-object-level-name-v1");
        return nameEl ? nameEl.textContent.trim() : itemEl.textContent.trim();
      });
    const summaryEl = wrapEl.querySelector("[data-multi-summary]");
    if (summaryEl) {
      summaryEl.textContent = names.length ? names.join(", ") : "Selecione";
    }
  }

  // V3: o reset (marcar tudo) so acontece quando a aba muda de facto. Antes, a cascata ao abrir
  // o formulario marcava todas as linhas do Objeto e apagava o valor gravado na vista.
  function applyDependentMultiV3(wrapEl, resetChecks) {
    const formEl = wrapEl.closest("form");
    const parentName = wrapEl.getAttribute("data-depends-on") || "";
    const parentEl = formEl && parentName ? formEl.querySelector('[name="' + parentName + '"]') : null;
    if (!parentEl) {
      return;
    }
    const parentValue = String(parentEl.value || "");
    const lastParent = wrapEl.getAttribute("data-last-parent");
    wrapEl.setAttribute("data-last-parent", parentValue);
    const parentChanged = lastParent !== null && lastParent !== parentValue;
    const shouldReset = resetChecks && parentChanged;
    wrapEl.querySelectorAll("[data-groups]").forEach((itemEl) => {
      const groups = itemEl.getAttribute("data-groups").split(" ");
      const visible = groups.indexOf(parentValue) !== -1;
      const inputs = Array.from(itemEl.querySelectorAll("input[type=checkbox]"));
      itemEl.style.display = visible ? "" : "none";
      inputs.forEach((inputEl) => {
        if (!visible) {
          inputEl.checked = false;
        } else if (shouldReset) {
          inputEl.checked = !wrapEl.hasAttribute("data-default-off");
        }
      });
    });
    const names = Array.from(wrapEl.querySelectorAll("[data-groups]"))
      .filter((itemEl) => itemEl.style.display !== "none" && itemEl.querySelector("input[type=checkbox]") && itemEl.querySelector("input[type=checkbox]").checked)
      .map((itemEl) => {
        const nameEl = itemEl.querySelector(".admin-object-level-name-v1");
        return nameEl ? nameEl.textContent.trim() : itemEl.textContent.trim();
      });
    const summaryEl = wrapEl.querySelector("[data-multi-summary]");
    if (summaryEl) {
      summaryEl.textContent = names.length ? names.join(", ") : "Selecione";
    }
  }

  function applyAllV1(root) {
    (root || global.document).querySelectorAll("select[data-depends-on]").forEach(applyDependentSelectV1);
    (root || global.document).querySelectorAll("[data-multi-depends]").forEach((wrapEl) => applyDependentMultiV3(wrapEl, false));
  }

  // Objeto de autorizacao: botao Todos por coluna (Visualizar ou Alterar). Liga ou desliga so as linhas visiveis.
  global.document.addEventListener("click", (event) => {
    const buttonEl = event.target && event.target.closest ? event.target.closest("[data-object-select-all]") : null;
    if (!buttonEl) {
      return;
    }
    const panelEl = buttonEl.closest(".admin-object-levels-panel-v1");
    if (!panelEl) {
      return;
    }
    const kind = buttonEl.getAttribute("data-object-select-all");
    const inputSelector = kind === "edit" ? "input[data-object-edit]" : "input[data-object-view]";
    const inputs = Array.from(panelEl.querySelectorAll(inputSelector)).filter((inputEl) => {
      const rowEl = inputEl.closest(".admin-object-level-row-v1");
      return !inputEl.disabled && !(rowEl && rowEl.style.display === "none");
    });
    if (!inputs.length) {
      return;
    }
    const turnOn = !inputs.every((inputEl) => inputEl.checked);
    inputs.forEach((inputEl) => {
      if (inputEl.checked !== turnOn) {
        inputEl.checked = turnOn;
        inputEl.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
  });

  // Objeto de autorizacao: Alterar so com Visualizar; desligar Visualizar tambem desliga Alterar.
  global.document.addEventListener("change", (event) => {
    const target = event.target;
    const rowEl = target && target.closest ? target.closest(".admin-object-level-row-v1") : null;
    if (!rowEl) {
      return;
    }
    const viewEl = rowEl.querySelector("input[data-object-view]");
    const editEl = rowEl.querySelector("input[data-object-edit]");
    if (editEl && editEl.checked && viewEl && target === editEl) {
      viewEl.checked = true;
    }
    if (target === viewEl && !viewEl.checked && editEl) {
      editEl.checked = false;
    }
    const wrapEl = rowEl.closest("[data-multi-dropdown]");
    if (wrapEl) {
      const summaryEl = wrapEl.querySelector("[data-multi-summary]");
      const names = Array.from(wrapEl.querySelectorAll(".admin-object-level-row-v1"))
        .filter((itemEl) => itemEl.style.display !== "none" && itemEl.querySelector("input[data-object-view]").checked)
        .map((itemEl) => itemEl.querySelector(".admin-object-level-name-v1").textContent.trim());
      if (summaryEl) {
        summaryEl.textContent = names.length ? names.join(", ") : "Selecione";
      }
    }
  });

  global.document.addEventListener("change", (event) => {
    const target = event.target;
    if (!target || !target.name) {
      return;
    }
    const formEl = target.closest && target.closest("form");
    if (!formEl) {
      return;
    }
    formEl.querySelectorAll('select[data-depends-on="' + target.name + '"]').forEach(applyDependentSelectV1);
    formEl.querySelectorAll('[data-multi-depends][data-depends-on="' + target.name + '"]').forEach((wrapEl) => applyDependentMultiV3(wrapEl, true));
  });

  if (global.document.readyState === "loading") {
    global.document.addEventListener("DOMContentLoaded", () => applyAllV1());
  } else {
    applyAllV1();
  }

  global.AppGenesisAuthProfileMenuOriginFilterV1 = Object.freeze({
    applyAllV1,
  });
})(window);
