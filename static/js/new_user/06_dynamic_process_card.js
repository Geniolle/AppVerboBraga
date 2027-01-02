// new_user/06_dynamic_process_card.js: Processo dinamico: card principal.
// Scripts classicos com escopo global partilhado; carregar pela ordem de templates/new_user.html.

//###################################################################################
// DEPARTAMENTOS DO UTILIZADOR: valor gravado nunca se perde; um so vem escolhido
//###################################################################################
function applyUserDepartmentValueV1(selectEl, savedValue) {
  const value = String(savedValue || "");
  selectEl.dataset.userDepartments = "1";
  if (value && !Array.from(selectEl.options).some((option) => option.value === value)) {
    selectEl.add(new Option(value, value, true, true));
  } else if (!value && selectEl.options.length === 2) {
    selectEl.options[1].defaultSelected = true;
  }
}

// Edicao: o valor gravado de outro departamento entra como opcao, so ate ao proximo reset().
function keepSavedDepartmentOptionV1(selectEl, value) {
  if (selectEl.dataset.userDepartments !== "1" || !value) {
    return;
  }
  if (Array.from(selectEl.options).some((option) => option.value === value)) {
    return;
  }
  const savedOption = new Option(value, value);
  selectEl.add(savedOption);
  if (selectEl.form) {
    selectEl.form.addEventListener("reset", () => savedOption.remove(), { once: true });
  }
}

//###################################################################################
// PESSOAS E CARGOS DO DEPARTAMENTO: a lista segue o departamento e a pessoa escolhidos no mesmo registo
//###################################################################################
function markDepartmentPeopleV2(selectEl, items, departmentFieldKeys, personFieldKeys, roleFieldKeys) {
  // Mesma marca dos departamentos: um valor gravado que ja nao esta na lista nao se perde ao editar.
  selectEl.dataset.userDepartments = "1";
  selectEl.dataset.departmentPeople = JSON.stringify(departmentFieldKeys);
  selectEl.dataset.rolePeople = JSON.stringify(personFieldKeys || []);
  selectEl.dataset.peopleRole = JSON.stringify(roleFieldKeys || []);
  const itemsByName = new Map(items.map((item) => [String(item.label || ""), item]));
  Array.from(selectEl.options).forEach((option) => {
    const item = itemsByName.get(option.value) || {};
    option.dataset.departments = String(item.departments || "");
    option.dataset.positions = JSON.stringify(item.positions || {});
  });
}

// keepSelected: ao abrir um registo, a pessoa gravada fica mesmo que ja nao sirva no departamento.
function refreshDepartmentPeopleV2(formEl, keepSelected) {
  const split = (text) => String(text || "").split(",").map((name) => name.trim().toLowerCase()).filter(Boolean);
  const controlsOf = (keys) => keys
    .flatMap((key) => Array.from(formEl.querySelectorAll(`[name="process_field__${key}"]`)));
  const peopleKeys = (selectEl) => JSON.parse(selectEl.dataset.rolePeople || "[]");
  // As pessoas primeiro: trocar de departamento pode limpar a pessoa de que os cargos dependem.
  const selects = Array.from(formEl.querySelectorAll("select[data-department-people]"))
    .sort((first, second) => peopleKeys(first).length - peopleKeys(second).length);
  selects.forEach((selectEl) => {
    const controls = controlsOf(JSON.parse(selectEl.dataset.departmentPeople));
    if (!controls.length) {
      return;
    }
    const chosen = controls
      .filter((controlEl) => controlEl.type !== "checkbox" || controlEl.checked)
      .flatMap((controlEl) => split(controlEl.value));
    // Sem lista de pessoa no formulario, os cargos seguem so o departamento (o servidor valida a pessoa).
    const peopleEls = controlsOf(peopleKeys(selectEl)).filter((controlEl) => controlEl.options);
    const assigned = new Set(peopleEls.flatMap((personEl) => {
      const personOption = Array.from(personEl.options).find((option) => option.value && option.value === personEl.value);
      return Object.entries(JSON.parse((personOption && personOption.dataset.positions) || "{}"))
        .filter(([department]) => chosen.includes(department.trim().toLowerCase()))
        .flatMap(([, roles]) => roles);
    }));
    // Funcao fixa na linha: so as pessoas que a tem num dos departamentos escolhidos.
    const wantedRoles = controlsOf(JSON.parse(selectEl.dataset.peopleRole || "[]"))
      .map((controlEl) => controlEl.value).filter(Boolean);
    const hasWantedRole = (option) => !wantedRoles.length || Object.entries(JSON.parse(option.dataset.positions || "{}"))
      .some(([department, roles]) => chosen.includes(department.trim().toLowerCase())
        && roles.some((role) => wantedRoles.includes(role)));
    const selectedValue = selectEl.value;
    let selectedFits = true;
    Array.from(selectEl.options).forEach((option) => {
      if (!option.value) {
        return;
      }
      const isSelected = option.value === selectedValue;
      const fits = (split(option.dataset.departments).some((name) => chosen.includes(name))
        && (!peopleEls.length || assigned.has(option.value)) && hasWantedRole(option)) || (keepSelected && isSelected);
      option.hidden = !fits;
      option.disabled = !fits;
      if (isSelected && !fits) {
        selectedFits = false;
      }
    });
    if (!selectedFits) {
      selectEl.value = "";
    }
  });
}

function bindDepartmentPeopleV2(formEl) {
  if (!formEl || formEl.dataset.boundDepartmentPeople === "1") {
    return;
  }
  formEl.dataset.boundDepartmentPeople = "1";
  ["input", "change"].forEach((eventName) => {
    formEl.addEventListener(eventName, (event) => {
      const changedKey = String((event.target && event.target.name) || "").replace(/^process_field__/, "");
      const sourceChanged = Array.from(formEl.querySelectorAll("select[data-department-people]"))
        .some((selectEl) => [
          ...JSON.parse(selectEl.dataset.departmentPeople), ...JSON.parse(selectEl.dataset.rolePeople || "[]"),
        ].includes(changedKey));
      refreshDepartmentPeopleV2(formEl, dynamicProcessPopulatingV1 || !sourceChanged);
    });
  });
  // O reset repoe os valores depois deste evento.
  formEl.addEventListener("reset", () => window.setTimeout(() => refreshDepartmentPeopleV2(formEl, true), 0));
}

// Esconde/mostra os campos de um formulario conforme as regras subsequent_fields (desativa os ocultos
// para nao irem no envio). So mexe quando o estado muda.
// Linha inteira: o campo ocupa do seu lugar ate o fim da linha (campos a esquerda ficam). CSS grid nao
// tem isso para item auto-posicionado, entao medimos a coluna de inicio e fixamos grid-column: inicio / -1.
// Recalcula ao redimensionar a grade. shortcut: medicao so no render e no resize, upgrade se layout mudar sem re-render.
function fitFillRowFieldsV1(gridEl) {
  if (!gridEl) {
    return;
  }
  const fillEls = Array.from(gridEl.querySelectorAll(":scope > .process-field-fill-row-v1"));
  fillEls.forEach((el) => {
    el.style.gridColumn = "";
  });
  const visibleEls = fillEls.filter((el) => el.offsetParent !== null);
  if (!visibleEls.length) {
    return;
  }
  const gridStyle = getComputedStyle(gridEl);
  const tracks = String(gridStyle.gridTemplateColumns || "")
    .split(" ")
    .map((value) => parseFloat(value))
    .filter((value) => !Number.isNaN(value));
  if (!tracks.length) {
    return;
  }
  const gap = parseFloat(gridStyle.columnGap) || 0;
  const trackStarts = [];
  let cursorX = 0;
  tracks.forEach((width) => {
    trackStarts.push(cursorX);
    cursorX += width + gap;
  });
  const gridRect = gridEl.getBoundingClientRect();
  const contentLeft = gridRect.left + gridEl.clientLeft + (parseFloat(gridStyle.paddingLeft) || 0);
  visibleEls.forEach((el) => {
    const offsetX = el.getBoundingClientRect().left - contentLeft;
    const trackIndex = trackStarts.findIndex((start) => Math.abs(start - offsetX) < 2);
    if (trackIndex >= 0) {
      el.style.gridColumn = `${trackIndex + 1} / -1`;
    }
  });
}

// Ocupacao da linha: campo com numero (Linha N) fica na linha N. Campos sem numero (Padrao) entram de 3 em 3
// na proxima linha livre, na ordem da configuracao. A largura de cada campo = 12 colunas divididas pelos campos da linha.
// Linha inteira fica na linha do campo; Linha sozinha ocupa uma linha propria (quebras ficam na mesma linha).
const PROCESS_ROW_DEFAULT_SIZE_V1 = 3;
const PROCESS_ROW_TRACKS_V1 = 12;

// Campo de edicao (.field) ou de visualizacao (.personal-item).
function isProcessRowItemV1(el) {
  return el.classList.contains("field") || el.classList.contains("personal-item");
}

function applyProcessRowSizesV1(gridEl) {
  if (!gridEl) {
    return;
  }
  // Ordem visual (CSS order, usada em Meus dados); estavel, processos sem order ficam na ordem do DOM.
  let children = Array.from(gridEl.children)
    .map((el, index) => ({ el, index, order: Number(getComputedStyle(el).order) || 0 }))
    .sort((a, b) => a.order - b.order || a.index - b.index)
    .map((entry) => entry.el);
  children.forEach((el) => {
    el.style.gridRow = "";
    if (isProcessRowItemV1(el) && !el.classList.contains("process-field-fill-row-v1")) {
      el.style.gridColumn = "";
    }
  });
  // Edicao e visualizacao de todos os processos, Meus dados incluido (docs/specs/ocupacao-da-linha-v1.md).
  const isMeuPerfil = Boolean(gridEl.closest("#perfil-pessoal-card .profile-edit-form, #perfil-pessoal-card .profile-readonly"));
  const scopeEl = gridEl.closest("#dynamic-process-card, .dynamic-process-inline-editor-row");
  const formEl = gridEl.closest("[data-menu-key]");
  const menuKey = formEl ? String(formEl.dataset.menuKey || "") : "";
  // Ate 1100px manda a regra global de colunas responsivas (12_colunas_responsivas_v1.css): sem linhas fixas.
  const narrow = typeof window.matchMedia === "function" && window.matchMedia("(max-width: 1100px)").matches;
  if (!(isMeuPerfil || gridEl.hasAttribute("data-process-layout-grid") || gridEl.id === "dynamic-process-readonly-grid" || (scopeEl && menuKey)) || narrow) {
    return;
  }
  // Meus dados: so conta os campos da aba ativa. Campos de outra aba (ex.: Dados de agregado familiar)
  // podem estar visiveis por instantes ao mudar um valor e entrariam na primeira linha.
  if (isMeuPerfil) {
    const cardEl = gridEl.closest("#perfil-pessoal-card");
    const sectionInputEl = cardEl ? cardEl.querySelector("[data-meu-perfil-section-input]") : null;
    const activeSection = sectionInputEl ? String(sectionInputEl.value || "").trim().toLowerCase() : "";
    if (activeSection) {
      children = children.filter((el) => {
        const pane = String(el.getAttribute("data-profile-section-pane") || "").trim().toLowerCase();
        return !pane || pane === activeSection;
      });
    }
  }
  const isFillRow = (el) => el.classList.contains("process-field-fill-row-v1");
  // Bloco Multiplicar em visualizacao ocupa uma linha propria.
  const isAlone = (el) => el.classList.contains("dynamic-process-quantity-group") || (el.classList.contains("full") && !isFillRow(el));
  const isVisible = (el) => el.offsetParent !== null;

  // 1) Campos com numero reservam a propria linha.
  const numbered = new Map();
  children.forEach((el) => {
    if (!isProcessRowItemV1(el) || isFillRow(el) || isAlone(el) || !isVisible(el)) {
      return;
    }
    const rowNo = Number(el.dataset.rowSize) || 0;
    if (rowNo) {
      numbered.set(rowNo, [...(numbered.get(rowNo) || []), el]);
    }
  });
  const usedRows = new Set(numbered.keys());
  let cursor = 1;
  const takeRow = () => {
    while (usedRows.has(cursor)) {
      cursor += 1;
    }
    usedRows.add(cursor);
    const rowNo = cursor;
    cursor += 1;
    return rowNo;
  };
  const placeRow = (members, rowNo) => {
    if (!members.length) {
      return;
    }
    const base = Math.floor(PROCESS_ROW_TRACKS_V1 / members.length);
    const extra = PROCESS_ROW_TRACKS_V1 % members.length;
    members.forEach((el, index) => {
      el.style.gridRow = String(rowNo);
      el.style.gridColumn = `span ${base + (index < extra ? 1 : 0)}`;
    });
  };

  // 2) Campos sem numero: grupos de 3 na ordem, cada grupo na proxima linha livre.
  let chunk = [];
  const flush = () => {
    if (chunk.length) {
      placeRow(chunk, takeRow());
      chunk = [];
    }
  };
  children.forEach((el) => {
    if (el.classList.contains("process-line-break-v1") || !isVisible(el)) {
      return;
    }
    if (isAlone(el)) {
      flush();
      const rowNo = takeRow();
      el.style.gridRow = String(rowNo);
      (el.lineBreaksV1 || []).forEach((breakEl) => {
        breakEl.style.gridRow = String(rowNo);
      });
      return;
    }
    if (isFillRow(el)) {
      flush();
      el.style.gridRow = String(takeRow());
      return;
    }
    if (!isProcessRowItemV1(el) || Number(el.dataset.rowSize) || 0) {
      return;
    }
    chunk.push(el);
    if (chunk.length >= PROCESS_ROW_DEFAULT_SIZE_V1) {
      flush();
    }
  });
  flush();

  // 3) Campos numerados.
  numbered.forEach((members, rowNo) => placeRow(members, rowNo));
}

// Grupo (dentro da aba): barra com chevron antes dos campos do grupo; em Meus dados, so titulo (docs/specs/grupos-de-campos-v1.md).
// Cada elemento com data-field-group / data-field-group-label; os membros ficam juntos logo apos a barra.
function applyProcessFieldGroupsV1(gridEl) {
  if (!gridEl) {
    return;
  }
  gridEl.querySelectorAll(":scope > .process-field-group-bar-v1").forEach((barEl) => barEl.remove());
  const groups = new Map();
  Array.from(gridEl.children).forEach((el) => {
    const groupKey = String(el.dataset.fieldGroup || "").trim();
    if (!groupKey) {
      return;
    }
    // Meus dados: um titulo por aba onde o grupo tem campos.
    const paneKey = String(el.getAttribute("data-profile-section-pane") || "");
    const mapKey = `${paneKey}::${groupKey}`;
    if (!groups.has(mapKey)) {
      groups.set(mapKey, { groupKey, paneKey, label: el.dataset.fieldGroupLabel || groupKey, members: [] });
    }
    groups.get(mapKey).members.push(el);
  });
  if (!gridEl.groupInvalidOpenerV1) {
    // Campo invalido num grupo fechado: abre o grupo para o navegador mostrar o aviso.
    gridEl.groupInvalidOpenerV1 = true;
    gridEl.addEventListener("invalid", (event) => {
      const memberEl = Array.from(gridEl.children).find((el) => el.contains(event.target));
      const groupKey = memberEl ? String(memberEl.dataset.fieldGroup || "") : "";
      const barEl = groupKey
        ? Array.from(gridEl.children).find((el) => el.dataset.fieldGroupBar === groupKey)
        : null;
      if (barEl && typeof barEl.setCollapsedV1 === "function" && memberEl.classList.contains("process-field-group-collapsed-v1")) {
        barEl.setCollapsedV1(false);
        relayoutProcessGridV1(gridEl);
      }
    }, true);
  }
  groups.forEach((group) => {
    const barEl = document.createElement("div");
    barEl.className = "full process-field-group-bar-v1";
    barEl.dataset.fieldGroupBar = group.groupKey;
    if (group.paneKey) {
      barEl.setAttribute("data-profile-section-pane", group.paneKey);
    }
    // Meus dados: titulo fixo, sem chevron nem recolher. Os outros processos mantem o chevron.
    if (gridEl.closest("#perfil-pessoal-card")) {
      const titleOnlyEl = document.createElement("span");
      titleOnlyEl.className = "process-field-group-title-v1";
      titleOnlyEl.textContent = group.label;
      barEl.appendChild(titleOnlyEl);
      let anchorEl = barEl;
      group.members[0].before(barEl);
      group.members.forEach((memberEl) => {
        anchorEl.after(memberEl);
        anchorEl = memberEl;
        (memberEl.lineBreaksV1 || []).forEach((breakEl) => {
          anchorEl.after(breakEl);
          anchorEl = breakEl;
        });
      });
      return;
    }
    const buttonEl = document.createElement("button");
    buttonEl.type = "button";
    buttonEl.className = "process-field-group-toggle-v1";
    buttonEl.setAttribute("aria-expanded", "false");
    const titleEl = document.createElement("span");
    titleEl.className = "process-field-group-title-v1";
    titleEl.textContent = group.label;
    // Mesmo icone (chevron) dos blocos recolhiveis da configuracao, ex.: Layout do campo.
    const chevronEl = document.createElement("span");
    chevronEl.className = "process-field-layout-chevron-v1";
    chevronEl.setAttribute("aria-hidden", "true");
    chevronEl.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" focusable="false"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    buttonEl.append(chevronEl, titleEl);
    buttonEl.setAttribute("aria-label", `Mostrar ${group.label}`);
    barEl.appendChild(buttonEl);
    // Barra antes do primeiro membro; os restantes passam para logo a seguir (com as suas quebras de linha).
    let anchorEl = barEl;
    group.members[0].before(barEl);
    group.members.forEach((memberEl) => {
      anchorEl.after(memberEl);
      anchorEl = memberEl;
      (memberEl.lineBreaksV1 || []).forEach((breakEl) => {
        anchorEl.after(breakEl);
        anchorEl = breakEl;
      });
    });
    const setCollapsed = (collapsed) => {
      buttonEl.setAttribute("aria-expanded", collapsed ? "false" : "true");
      buttonEl.setAttribute("aria-label", `${collapsed ? "Mostrar" : "Ocultar"} ${group.label}`);
      const quantityBlocks = Array.from(gridEl.children).filter((el) => (
        el.dataset.fieldGroup === group.groupKey && !group.members.includes(el)
      ));
      [...group.members, ...quantityBlocks].forEach((memberEl) => {
        memberEl.classList.toggle("process-field-group-collapsed-v1", collapsed);
        (memberEl.lineBreaksV1 || []).forEach((breakEl) => {
          breakEl.classList.toggle("process-field-group-collapsed-v1", collapsed);
        });
      });
    };
    barEl.setCollapsedV1 = setCollapsed;
    // Fechado por defeito: o utilizador abre no chevron para ver os dados.
    setCollapsed(true);
    buttonEl.addEventListener("click", () => {
      setCollapsed(buttonEl.getAttribute("aria-expanded") === "true");
      relayoutProcessGridV1(gridEl);
    });
  });
  // Titulo repetido com o nome de uma aba (Meus dados) fica oculto.
  refreshProcessFieldGroupTitlesV1();
}


// Grupo com o mesmo nome de uma aba do menu (Meus dados): o titulo da aba ja o mostra, a barra fica oculta.
// Chamada depois de montar as abas (as abas sao criadas depois dos grupos no arranque).
function refreshProcessFieldGroupTitlesV1() {
  const tabLabels = Array.from(document.querySelectorAll("#submenu-items a, #submenu-items button"))
    .map((el) => el.textContent.trim().toLowerCase());
  document.querySelectorAll(".process-field-group-bar-v1").forEach((barEl) => {
    const titleEl = barEl.querySelector(".process-field-group-title-v1");
    const hide = Boolean(titleEl && tabLabels.includes(titleEl.textContent.trim().toLowerCase()));
    if (barEl.hidden !== hide) {
      barEl.hidden = hide;
    }
  });
}

// Edicao e troca de aba recriam ou mostram a barra sem passar por applyProcessFieldGroupsV1: observa o DOM.
function observeProcessFieldGroupTitlesV1() {
  const observer = new MutationObserver(() => refreshProcessFieldGroupTitlesV1());
  observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["class", "hidden"] });
}

// Campo so de exibicao (Objeto sem Alterar, Contactos): nao muda por rato nem teclado.
// Os valores continuam no envio (readonly, nao disabled): o servidor compara com o gravado.
function lockObjectReadonlyFieldsV2(gridEl) {
  if (!gridEl) {
    return;
  }
  gridEl.querySelectorAll(".process-field-object-readonly-v1").forEach((containerEl) => {
    containerEl.querySelectorAll("input, select, textarea").forEach((inputEl) => {
      inputEl.setAttribute("aria-readonly", "true");
      if (inputEl.tagName === "SELECT" || inputEl.type === "checkbox" || inputEl.type === "radio") {
        inputEl.tabIndex = -1;
      } else {
        inputEl.readOnly = true;
      }
    });
    if (containerEl.dataset.readonlyLockV1) {
      return;
    }
    containerEl.dataset.readonlyLockV1 = "1";
    // Clique no rotulo ou no interruptor nao altera o valor.
    containerEl.addEventListener("click", (event) => {
      if (containerEl.classList.contains("process-field-object-readonly-v1") && event.target.closest("label, input, select")) {
        event.preventDefault();
      }
    }, true);
    // Lista (select) abre-se no mousedown: sem este bloqueio o valor muda na tela e o servidor so o descarta.
    containerEl.addEventListener("mousedown", (event) => {
      if (containerEl.classList.contains("process-field-object-readonly-v1") && event.target.closest("select")) {
        event.preventDefault();
      }
    }, true);
    containerEl.addEventListener("keydown", (event) => {
      if (containerEl.classList.contains("process-field-object-readonly-v1") && event.target.matches("select, input[type=checkbox], input[type=radio]") && event.key !== "Tab") {
        event.preventDefault();
      }
    }, true);
  });
}

function relayoutProcessGridV1(gridEl) {
  applyProcessRowSizesV1(gridEl);
  fitFillRowFieldsV1(gridEl);
}

////////////////////////////////////////////////////////////////////////////////
// (1) Grelhas configuráveis renderizadas pelo servidor
////////////////////////////////////////////////////////////////////////////////
function applyLinkedRestrictionsV1(fields, hidden, locked) {
  fields.forEach(({ el, key }) => {
    const linked = el.dataset.ruleLinked;
    if (!linked) return;
    if (hidden.has(linked)) hidden.add(key);
    if (locked.has(linked)) locked.add(key);
  });
}

function bindProcessGridRulesV2(gridEl) {
  const menu = getSidebarMenuSetting(gridEl.dataset.processRulesMenu);
  const rules = menu && menu.process_subsequent_fields;
  if (!Array.isArray(rules) || !rules.length) {
    return;
  }
  const fields = Array.from(gridEl.querySelectorAll("[data-rule-source]"), (el) => ({
    el, key: el.dataset.ruleSource,
    controls: Array.from(el.querySelectorAll("input,select,textarea"), (control) => ({
      control, disabled: control.disabled,
      initial: control.type === "password" ? "" : control.value, checked: control.checked
    }))
  })).filter((field) => field.controls.length);
  const values = () => Object.fromEntries(fields.map(({ key, controls }) => {
    const input = controls[0].control;
    if (input.type === "password") {
      return [key, ""];
    }
    return [key, input.type === "checkbox" ? input.checked : input.value];
  }));
  const saved = values();
  const refresh = () => {
    const current = values();
    const hidden = new Set();
    const locked = new Set();
    // Como na gravação, um acionador bloqueado só conta com o valor guardado.
    for (let pass = 0; pass <= fields.length; pass += 1) {
      getHiddenProcessTargets(rules, current).forEach((key) => hidden.add(key));
      getReadonlyProcessTargets(rules, saved, current).forEach((key) => locked.add(key));
      const previousSize = hidden.size + locked.size;
      applyLinkedRestrictionsV1(fields, hidden, locked);
      let changed = hidden.size + locked.size !== previousSize;
      fields.forEach(({ key }) => {
        if ((hidden.has(key) || locked.has(key)) && current[key] !== saved[key]) {
          current[key] = saved[key];
          changed = true;
        }
      });
      if (!changed) break;
    }
    fields.forEach(({ el, key, controls }) => {
      el.style.display = hidden.has(key) ? "none" : "";
      controls.forEach(({ control, disabled, initial, checked }) => {
        control.disabled = disabled || hidden.has(key) || locked.has(key);
        if (locked.has(key)) {
          if (control.type === "checkbox") control.checked = checked;
          else control.value = initial;
        }
      });
    });
    gridEl.querySelectorAll("[data-field-group-bar]").forEach((bar) => {
      const shown = fields.some(({ el, key }) => el.dataset.fieldGroup === bar.dataset.fieldGroupBar && !hidden.has(key));
      bar.style.display = shown ? "" : "none";
    });
    const section = gridEl.dataset.processRulesSection;
    const submit = gridEl.closest("form").querySelector('[type="submit"]');
    if (submit && (hidden.has(section) || locked.has(section))) {
      if (!submit.disabled) submit.dataset.ruleBlocked = "1";
      submit.disabled = true;
    } else if (submit && submit.dataset.ruleBlocked) {
      delete submit.dataset.ruleBlocked;
      submit.disabled = false;
    }
    relayoutProcessGridV1(gridEl);
  };
  gridEl.addEventListener("input", refresh);
  gridEl.addEventListener("change", refresh);
  refresh();
}

function setupProcessLayoutGridsV2() {
  document.querySelectorAll("[data-process-layout-grid]").forEach((gridEl) => {
    applyProcessFieldGroupsV1(gridEl);
    if (gridEl.dataset.processRulesMenu) bindProcessGridRulesV2(gridEl);
    relayoutProcessGridV1(gridEl);
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(() => relayoutProcessGridV1(gridEl));
      observer.observe(gridEl);
    }
  });
}

document.addEventListener("DOMContentLoaded", setupProcessLayoutGridsV2);

function applyProcessSubsequentVisibilityToFormV1(rootEl, hiddenTargets) {
  if (!rootEl) {
    return;
  }
  // Multiplicar (blocos renderizados depois dos campos): mesma regra, pelo campo dono.
  rootEl.querySelectorAll(".dynamic-process-quantity-editor-block[data-process-quantity-owner-key-v1]").forEach((blockEl) => {
    const hidden = hiddenTargets.has(normalizeMenuKey(blockEl.dataset.processQuantityOwnerKeyV1));
    blockEl.style.display = hidden ? "none" : "";
    blockEl.querySelectorAll("input, select, textarea, button").forEach((controlEl) => {
      controlEl.disabled = hidden;
    });
  });
  rootEl.querySelectorAll("[data-process-field-key]").forEach((containerEl) => {
    const hidden = hiddenTargets.has(normalizeMenuKey(containerEl.dataset.processFieldKey));
    const wasHidden = containerEl.dataset.subsequentHiddenV1 === "1";
    if (hidden === wasHidden) {
      return;
    }
    if (hidden) {
      containerEl.dataset.subsequentHiddenV1 = "1";
      containerEl.style.display = "none";
    } else {
      delete containerEl.dataset.subsequentHiddenV1;
      containerEl.style.display = "";
    }
    (containerEl.lineBreaksV1 || []).forEach((breakEl) => {
      breakEl.style.display = hidden ? "none" : "";
    });
    containerEl.querySelectorAll("input, select, textarea").forEach((controlEl) => {
      controlEl.disabled = hidden;
    });
  });
  if (rootEl) {
    relayoutProcessGridV1(rootEl);
  }
}

function getCurrentDynamicProcessHiddenTargetsV1(menuKey) {
  const processSetting = getSidebarMenuSetting(menuKey);
  return getHiddenProcessTargets(
    processSetting ? processSetting.process_subsequent_fields : [],
    collectCurrentDynamicProcessValues(menuKey)
  );
}

function renderDynamicProcessCard(menuKey, sectionKey) {
  debugTabsLogV1("renderDynamicProcessCard", { menuKey, sectionKey });
  if (!dynamicProcessCardEl) {
    return;
  }
  const cleanMenuKey = normalizeMenuKey(menuKey);
  const menuData = dynamicProcessDataByMenu[cleanMenuKey];
  const processSetting = getSidebarMenuSetting(cleanMenuKey);
  const currentProcessValuesByField = collectCurrentDynamicProcessValues(cleanMenuKey);
  const currentProcessQuantityValuesByRule = collectCurrentDynamicProcessQuantityValues(cleanMenuKey);
  dynamicProcessCardEl.classList.remove("editing");
  dynamicProcessCardEl.classList.remove("dynamic-process-open");

  if (dynamicProcessReadOnlyGridEl) {
    dynamicProcessReadOnlyGridEl.innerHTML = "";
  }
  if (dynamicProcessEditGridEl) {
    dynamicProcessEditGridEl.innerHTML = "";
  }
  resetDynamicProcessListCardsV1();
  if (dynamicProcessReadOnlyGridEl && dynamicProcessReadOnlyGridEl.parentElement) {
    dynamicProcessReadOnlyGridEl.parentElement.style.display = "";
  }
  if (dynamicProcessHistoryBlockEl) {
    dynamicProcessHistoryBlockEl.style.display = "none";
  }

  if (!menuData) {
    if (dynamicProcessTitleEl) {
      dynamicProcessTitleEl.textContent = "Processo";
    }
    if (dynamicProcessDescriptionEl) {
      dynamicProcessDescriptionEl.textContent = "Campos configurados para este processo.";
    }
    if (dynamicProcessSectionLabelEl) {
      dynamicProcessSectionLabelEl.textContent = "";
    }
    if (dynamicProcessMenuKeyInputEl) {
      dynamicProcessMenuKeyInputEl.value = "";
      dynamicProcessMenuKeyInputEl.defaultValue = "";
    }
    if (dynamicProcessSectionKeyInputEl) {
      dynamicProcessSectionKeyInputEl.value = "";
      dynamicProcessSectionKeyInputEl.defaultValue = "";
    }
    setDynamicProcessEditToggleVisible(false);
    if (dynamicProcessHistoryActionInputEl) {
      dynamicProcessHistoryActionInputEl.value = "create";
    }
    if (dynamicProcessHistoryRecordIdInputEl) {
      dynamicProcessHistoryRecordIdInputEl.value = "";
    }
    if (dynamicProcessSubmitBtnEl) {
      dynamicProcessSubmitBtnEl.textContent = "Guardar";
      dynamicProcessSubmitBtnEl.hidden = false;
    }
    if (dynamicProcessEmptyEl) {
      dynamicProcessEmptyEl.style.display = "";
      dynamicProcessEmptyEl.textContent = "Sem campos configurados para esta aba.";
    }
    syncDynamicProcessQuantityHiddenInputs(cleanMenuKey, {});
    return;
  }

  const hiddenTargets = getHiddenProcessTargets(
    processSetting ? processSetting.process_subsequent_fields : [],
    currentProcessValuesByField
  );
  const fieldSectionMap = getFieldSectionMap(processSetting);
  const visibleSections = menuData.sections.filter(
    (section) => !hiddenTargets.has(normalizeMenuKey(section && section.key))
  );
  if (itemsEl) {
    const submenuLinks = itemsEl.querySelectorAll(".submenu-item[data-dynamic-process-section]");
    submenuLinks.forEach((linkEl) => {
      const linkSectionKey = normalizeMenuKey(linkEl.dataset.dynamicProcessSection);
      linkEl.style.display = hiddenTargets.has(linkSectionKey) ? "none" : "";
    });
  }

  const cleanSectionKey = String(sectionKey || selectedDynamicSectionByMenu[cleanMenuKey] || "").trim();
  let selectedSection = visibleSections.find((section) => String(section.key || "") === cleanSectionKey);
  if (!selectedSection) {
    selectedSection = visibleSections[0];
  }
  if (selectedSection) {
    selectedDynamicSectionByMenu[cleanMenuKey] = String(selectedSection.key || "");
    setActiveSubmenu("#dynamic-process-card", {
      dynamicProcessSectionKey: String(selectedSection.key || "")
    });
  }

  const menuLabel = toSentenceCaseText(menuData.menuLabel || "Processo");
  const sectionLabel = selectedSection
    ? toSentenceCaseText(selectedSection.label || "Campos")
    : "Campos";
  const queryTab = selectedSection && selectedSection.queryTab ? selectedSection.queryTab : null;
  const dataSectionKey = queryTab ? queryTab.sourceKey : String(selectedSection ? (selectedSection.key || "") : "");
  const baseLayoutConfig = getDynamicProcessLayoutConfig(processSetting, menuLabel, sectionLabel);
  const tabLayoutConfig = queryTab ? applyQueryTabLayoutV1(baseLayoutConfig, queryTab, sectionLabel, processSetting) : baseLayoutConfig;
  const viewLayoutConfig = processSetting && processSetting.own_records_view
    ? applyOwnRecordsLayoutV1(tabLayoutConfig, sectionLabel, processSetting)
    : tabLayoutConfig;
  const listActionsOff = (processSetting && processSetting.menu_config && processSetting.menu_config.list_actions_off) || {};
  const layoutConfig = {
    ...viewLayoutConfig,
    // Aba de consulta herda o que esta desligado na aba de origem (o servidor recusa pelas duas).
    actionsOff: [dataSectionKey, String(selectedSection ? (selectedSection.key || "") : "")]
      .flatMap((key) => listActionsOff[key || "__geral__"] || [])
  };
  const listProcessLayoutMode = Boolean(layoutConfig.isListProcess);
  // Processos normais: devolve os cards que a lista escondeu.
  if (!listProcessLayoutMode) {
    [dynamicProcessCardEl].forEach((cardEl) => {
      if (cardEl && cardEl.dataset.hiddenByListV1 === "1") {
        delete cardEl.dataset.hiddenByListV1;
        cardEl.style.display = "";
      }
    });
  }
  const absenceProcessMode = isAbsenceProcessMenu(cleanMenuKey, menuLabel, sectionLabel);
  // "uses_record_history" (calculado no backend a partir de process_record_uses_history/process_layout
  // no menu_config) permite ativar o modo "Criar <processo>" com lista de registos para qualquer
  // processo via configuracao, sem depender apenas dos padroes legados hardcoded abaixo.
  const historyProcessMode = Boolean(processSetting && processSetting.uses_record_history) ||
    isHistoryProcessMenu(cleanMenuKey, menuLabel, sectionLabel);
  const recordProcessMode = historyProcessMode || listProcessLayoutMode;
  const historyRecordLabels = { singular: layoutConfig.singularLabel, plural: layoutConfig.pluralLabel };
  const showStateField = listProcessLayoutMode
    ? Boolean(layoutConfig.stateEnabled)
    : (historyProcessMode && !absenceProcessMode && historyRecordLabels.singular === "departamento");
  dynamicProcessCardEl.classList.toggle("dynamic-process-open", absenceProcessMode);

  if (dynamicProcessTitleEl) {
    dynamicProcessTitleEl.textContent = sectionLabel || menuLabel;
  }
  if (dynamicProcessDescriptionEl) {
    dynamicProcessDescriptionEl.textContent = "Campos visíveis definidos na configuração desta pasta.";
  }
  if (dynamicProcessSectionLabelEl) {
    dynamicProcessSectionLabelEl.textContent = `Pasta: ${menuLabel} | Aba: ${sectionLabel}`;
  }
  if (dynamicProcessMenuKeyInputEl) {
    dynamicProcessMenuKeyInputEl.value = cleanMenuKey;
    dynamicProcessMenuKeyInputEl.defaultValue = cleanMenuKey;
  }
  if (dynamicProcessEditFormEl) {
    dynamicProcessEditFormEl.dataset.menuKey = cleanMenuKey;
  }
  if (dynamicProcessSectionKeyInputEl) {
    dynamicProcessSectionKeyInputEl.value = dataSectionKey;
    dynamicProcessSectionKeyInputEl.defaultValue = dataSectionKey;
  }
  if (dynamicProcessViewSectionKeyInputEl) {
    const viewSectionKey = queryTab ? String(selectedSection.key || "") : "";
    dynamicProcessViewSectionKeyInputEl.value = viewSectionKey;
    dynamicProcessViewSectionKeyInputEl.defaultValue = viewSectionKey;
  }
  if (dynamicProcessHistoryActionInputEl) {
    dynamicProcessHistoryActionInputEl.value = "create";
  }
  if (dynamicProcessHistoryRecordIdInputEl) {
    dynamicProcessHistoryRecordIdInputEl.value = "";
  }
  if (dynamicProcessHistoryRecordStateInputEl) {
    dynamicProcessHistoryRecordStateInputEl.value = "";
  }
  if (dynamicProcessSubmitBtnEl) {
    dynamicProcessSubmitBtnEl.textContent = "Guardar";
    dynamicProcessSubmitBtnEl.hidden = false;
  }

  const selectedSectionKey = normalizeMenuKey(dataSectionKey);
  // Campos ocultos por regra ficam no formulario escondidos (ver applyProcessSubsequentVisibilityToFormV1),
  // assim o editor inline mostra-os ao mudar o gatilho sem redesenhar a lista.
  const sectionFieldsWithRules = selectedSection && Array.isArray(selectedSection.fields)
    ? selectedSection.fields.filter((field) => {
        const fieldSectionKey = fieldSectionMap.get(normalizeMenuKey(field && field.key)) || selectedSectionKey;
        // Objeto por aba: a secao ativa (ou a consulta) decide quais campos aparecem.
        return !hiddenTargets.has(fieldSectionKey)
          && isFieldInObjetoViewV1(processSetting, field && field.key, selectedSection.key);
      })
    : [];
  const isRuleHiddenField = (field) => hiddenTargets.has(normalizeMenuKey(field && field.key));
  const sectionFields = sectionFieldsWithRules.filter((field) => !isRuleHiddenField(field));
  const hasQuantityRulesForSection = normalizeProcessQuantityRules(
    processSetting ? processSetting.process_quantity_fields : []
  ).some((rule) => (
    rule.headerKey
      ? rule.headerKey === selectedSectionKey
      : sectionFields.some((field) => normalizeMenuKey(field && field.key) === rule.quantityFieldKey)
  ));
  if (!sectionFields.length && !hasQuantityRulesForSection) {
    setDynamicProcessEditToggleVisible(false);
    if (dynamicProcessEmptyEl) {
      dynamicProcessEmptyEl.style.display = "";
      dynamicProcessEmptyEl.textContent = "Sem campos configurados para esta aba.";
    }
    if (dynamicProcessHistoryBlockEl) {
      dynamicProcessHistoryBlockEl.style.display = "none";
    }
    syncDynamicProcessQuantityHiddenInputs(cleanMenuKey, currentProcessQuantityValuesByRule);
    return;
  }

  if (dynamicProcessEditToggleEl) {
    setDynamicProcessEditToggleVisible(false);
    if (!absenceProcessMode && (sectionFields.length || hasQuantityRulesForSection)) {
      setDynamicProcessEditToggleVisible(true);
      dynamicProcessEditToggleEl.textContent = listProcessLayoutMode
        ? layoutConfig.createTitle
        : (historyProcessMode ? `Criar ${historyRecordLabels.singular}` : "Editar");
    }
  }
  if (dynamicProcessEmptyEl) {
    dynamicProcessEmptyEl.style.display = "none";
  }

  const createProcessLineBreakV1 = () => {
    const breakEl = document.createElement("div");
    breakEl.className = "process-line-break-v1";
    breakEl.setAttribute("aria-hidden", "true");
    return breakEl;
  };
  const renderedInputsByFieldKey = new Map();
  const renderedFieldContainersByKey = new Map();
  let stateAnchorFieldKey = "";
  // Toggle switches (flags) ficam no fim do formulario, exceto os marcados com keep_order (ordem configurada).
  const isEndFlagField = (field) => normalizeProcessFieldType(field.fieldType) === "flag" && !field.keepOrder;
  const orderedSectionFields = [
    ...sectionFieldsWithRules.filter((field) => !isEndFlagField(field)),
    ...sectionFieldsWithRules.filter((field) => isEndFlagField(field)),
  ];
  orderedSectionFields.forEach((field) => {
    const fieldKey = normalizeMenuKey(field.key);
    if (!fieldKey) {
      return;
    }
    const fieldLabel = toSentenceCaseText(field.label || fieldKey);
    const fieldType = normalizeProcessFieldType(field.fieldType);
    const fieldSize = normalizeProcessFieldSize(field.size, fieldType);
    const fieldRequired = Boolean(field.isRequired) && fieldType !== "flag";
    const readOnlyValue = String(field.value || "").trim();
    const fieldValue = absenceProcessMode ? "" : readOnlyValue;
    const editDefaultValue = recordProcessMode ? "" : fieldValue;

    if (dynamicProcessReadOnlyGridEl && !isRuleHiddenField(field)) {
      const readOnlyItemEl = document.createElement("div");
      readOnlyItemEl.className = "personal-item";
      readOnlyItemEl.dataset.processFieldKey = fieldKey;
      readOnlyItemEl.dataset.rowSize = field.rowSize ? String(field.rowSize) : "";
      if (field.occupation === "alone") {
        readOnlyItemEl.classList.add("full");
      } else if (field.occupation === "full") {
        readOnlyItemEl.classList.add("process-field-fill-row-v1");
      }
      if (field.fieldGroup) {
        readOnlyItemEl.dataset.fieldGroup = field.fieldGroup;
        readOnlyItemEl.dataset.fieldGroupLabel = field.fieldGroupLabel || field.fieldGroup;
      }

      const labelEl = document.createElement("span");
      labelEl.className = "personal-label";
      labelEl.textContent = fieldLabel;

      const valueEl = document.createElement("strong");
      valueEl.className = "personal-value";
      if (fieldType === "flag") {
        valueEl.textContent = isTruthyFlagValue(fieldValue) ? "Sim" : "Não";
      } else {
        valueEl.textContent = formatIsoDatePtV1(fieldValue) || "-";
      }

      readOnlyItemEl.appendChild(labelEl);
      readOnlyItemEl.appendChild(valueEl);
      dynamicProcessReadOnlyGridEl.appendChild(readOnlyItemEl);
    }

    if (dynamicProcessEditGridEl) {
      const fieldContainerEl = document.createElement("div");
      fieldContainerEl.className = field.formWidth === "compact" ? "field process-field-compact-v1" : "field";
      if (field.occupation === "alone") {
        fieldContainerEl.classList.add("full");
      } else if (field.occupation === "full") {
        fieldContainerEl.classList.add("process-field-fill-row-v1");
      }
      if (field.objectReadonly) {
        // Objeto de autorizacao (Alterar desligado): so visualizar.
        fieldContainerEl.classList.add("process-field-object-readonly-v1");
      }
      fieldContainerEl.dataset.processFieldKey = fieldKey;
      if (field.fieldGroup) {
        fieldContainerEl.dataset.fieldGroup = field.fieldGroup;
        fieldContainerEl.dataset.fieldGroupLabel = field.fieldGroupLabel || field.fieldGroup;
      }
      fieldContainerEl.dataset.rowSize = field.rowSize ? String(field.rowSize) : "";
      if (field.stateAfter) {
        stateAnchorFieldKey = fieldKey;
      }
      if (field.editableWhen) {
        fieldContainerEl.dataset.editableWhen = JSON.stringify(field.editableWhen);
      }
      if (field.requiredWhen) {
        fieldContainerEl.dataset.requiredWhen = JSON.stringify(field.requiredWhen);
      }
      if (field.visibleWhen) {
        fieldContainerEl.dataset.visibleWhen = JSON.stringify(field.visibleWhen);
      }
      if (field.autoFill) {
        fieldContainerEl.dataset.autoFill = String(field.autoFill);
      }
      if (field.autoDocumentNumber) {
        fieldContainerEl.dataset.autoDocumentNumber = JSON.stringify(field.autoDocumentNumber);
      }
      if (field.addButtonLabel) {
        fieldContainerEl.dataset.addButtonLabel = field.addButtonLabel;
      }
      fieldContainerEl.dataset.fieldLabel = fieldLabel;

      const inputId = `dynamic_process_${cleanMenuKey}_${String(selectedSection ? (selectedSection.key || "") : "")}_${fieldKey}`
        .replace(/[^a-z0-9_]+/gi, "_");
      const inputName = `process_field__${fieldKey}`;

      const labelEl = document.createElement("label");
      labelEl.setAttribute("for", inputId);
      labelEl.textContent = fieldRequired ? `${fieldLabel} *` : fieldLabel;

      if (fieldType === "flag") {
        const wrapperEl = document.createElement("label");
        wrapperEl.className = "profile-custom-flag-control";

        const inputEl = document.createElement("input");
        inputEl.id = inputId;
        inputEl.type = "checkbox";
        inputEl.name = inputName;
        inputEl.value = "1";
        inputEl.checked = isTruthyFlagValue(editDefaultValue);
        inputEl.defaultChecked = inputEl.checked;

        const textEl = document.createElement("span");
        textEl.className = "profile-flag-state-v1";

        wrapperEl.appendChild(inputEl);
        wrapperEl.appendChild(textEl);
        renderedInputsByFieldKey.set(fieldKey, inputEl);

        fieldContainerEl.appendChild(labelEl);
        fieldContainerEl.appendChild(wrapperEl);
      } else if (fieldType === "list" && field.buttonStyle === "checkbox") {
        // Lista em checkbox: varias opcoes; valores guardados como "a, b" (mesmo formato do save).
        const groupEl = document.createElement("div");
        groupEl.className = "profile-custom-checkbox-group-v1";
        groupEl.setAttribute("role", "group");
        groupEl.setAttribute("aria-label", fieldLabel);
        const selectedValues = String(editDefaultValue || "").split(",").map((item) => item.trim()).filter(Boolean);
        const listOptionsCb = Array.isArray(field.listOptions) ? field.listOptions : [];
        listOptionsCb.forEach((optionValue, optionIndex) => {
          const wrapperCbEl = document.createElement("label");
          wrapperCbEl.className = "profile-custom-flag-control profile-custom-flag-control--checkbox";
          const inputCbEl = document.createElement("input");
          inputCbEl.type = "checkbox";
          inputCbEl.name = inputName;
          inputCbEl.value = String(optionValue || "");
          if (optionIndex === 0) {
            inputCbEl.id = inputId;
          }
          inputCbEl.checked = selectedValues.includes(String(optionValue || ""));
          inputCbEl.defaultChecked = inputCbEl.checked;
          const textCbEl = document.createElement("span");
          textCbEl.textContent = String(optionValue || "");
          wrapperCbEl.appendChild(inputCbEl);
          wrapperCbEl.appendChild(textCbEl);
          groupEl.appendChild(wrapperCbEl);
        });
        renderedInputsByFieldKey.set(fieldKey, groupEl.querySelector("input"));
        fieldContainerEl.appendChild(labelEl);
        fieldContainerEl.appendChild(groupEl);
      } else if (fieldType === "list") {
        const selectEl = document.createElement("select");
        selectEl.id = inputId;
        selectEl.name = inputName;
        selectEl.required = fieldRequired;
        // Lista manual: mantem a ordem configurada (sem ordenacao alfabetica global).
        if (field.listSourceType === "manual") {
          selectEl.setAttribute("data-appgenesis-keep-order", "");
        }

        const defaultOptionEl = document.createElement("option");
        defaultOptionEl.value = "";
        defaultOptionEl.textContent = "Selecione";
        selectEl.appendChild(defaultOptionEl);

        const listOptions = Array.isArray(field.listOptions) ? field.listOptions : [];
        listOptions.forEach((optionValue) => {
          const optionEl = document.createElement("option");
          optionEl.value = String(optionValue || "");
          optionEl.textContent = String(optionValue || "");
          if (String(optionValue || "") === editDefaultValue) {
            optionEl.selected = true;
          }
          selectEl.appendChild(optionEl);
        });

        if (field.listSourceType === "user_departments" || field.autoFill === "herdado") {
          applyUserDepartmentValueV1(selectEl, editDefaultValue);
        }
        if ((field.departmentFieldKeys || []).length) {
          markDepartmentPeopleV2(
            selectEl, field.listOptionItems || [], field.departmentFieldKeys, field.personFieldKeys, field.roleFieldKeys
          );
        }

        renderedInputsByFieldKey.set(fieldKey, selectEl);
        fieldContainerEl.appendChild(labelEl);
        fieldContainerEl.appendChild(selectEl);
      } else if (fieldType === "longtext") {
        const areaEl = document.createElement("textarea");
        areaEl.id = inputId;
        areaEl.name = inputName;
        areaEl.rows = 4;
        areaEl.value = editDefaultValue;
        areaEl.required = fieldRequired;
        renderedInputsByFieldKey.set(fieldKey, areaEl);
        fieldContainerEl.appendChild(labelEl);
        fieldContainerEl.appendChild(areaEl);
      } else if (fieldType === "rows") {
        const hiddenEl = document.createElement("input");
        hiddenEl.type = "hidden";
        hiddenEl.name = inputName;
        hiddenEl.value = "[]";
        const rowsWrapEl = document.createElement("div");
        rowsWrapEl.className = "dynamic-process-rows-container-v1";
        rowsWrapEl._hiddenEl = hiddenEl;
        rowsWrapEl.appendChild(hiddenEl);
        buildProcessRowsEditorV1(rowsWrapEl, field.rowFields || []);
        renderedInputsByFieldKey.set(fieldKey, hiddenEl);
        fieldContainerEl.appendChild(labelEl);
        fieldContainerEl.appendChild(rowsWrapEl);
      } else {
        const inputEl = document.createElement("input");
        const inputValue = fieldType === "date"
          ? normalizeDateInputValue(editDefaultValue)
          : editDefaultValue;
        inputEl.id = inputId;
        inputEl.name = inputName;
        inputEl.type = getDynamicProcessInputType(fieldType);
        inputEl.value = inputValue;
        inputEl.defaultValue = inputValue;
        inputEl.required = fieldRequired;
        // Data com "Seguir calendario da entidade": so dias de trabalho (ver 05b_calendario_entidade_v1.js).
        const usesEntityCalendar = fieldType === "date" && Boolean(field.useEntityCalendar)
          && attachEntityCalendarPickerV1(inputEl, getEntityWorkDaysV1());
        if (fieldType === "date" && !usesEntityCalendar && typeof inputEl.showPicker === "function") {
          const openDatePicker = () => {
            try {
              inputEl.showPicker();
            } catch (error) {
              // Some browsers block showPicker outside trusted user events.
            }
          };
          inputEl.addEventListener("click", openDatePicker);
          inputEl.addEventListener("focus", openDatePicker);
        }
        if (fieldType === "number") {
          inputEl.inputMode = "numeric";
          // Campo numerico nao aceita negativos (validacao tambem no servidor).
          if (!field.allowNegative) {
            inputEl.min = "0";
          }
        }
        if (typeof fieldSize === "number" && fieldSize > 0 && processTextualTypes.has(fieldType)) {
          inputEl.maxLength = fieldSize;
        }
        renderedInputsByFieldKey.set(fieldKey, inputEl);

        fieldContainerEl.appendChild(labelEl);
        if (field.openLink) {
          // Icone de video que abre o endereco escrito no campo, numa nova aba.
          const openWrapEl = document.createElement("div");
          openWrapEl.className = "process-field-open-link-wrap-v1";
          const openBtnEl = document.createElement("button");
          openBtnEl.type = "button";
          openBtnEl.className = "process-field-open-link-btn-v1";
          openBtnEl.setAttribute("aria-label", "Abrir vídeo");
          openBtnEl.title = "Abrir vídeo";
          openBtnEl.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" style="display:block;width:20px;height:20px;min-width:20px;flex:0 0 auto"><rect x="2" y="6" width="13" height="12" rx="2.5" fill="currentColor"/><path d="M15 10.5l6-3.5v10l-6-3.5z" fill="currentColor"/></svg>';
          openBtnEl.addEventListener("click", () => {
            const rawUrl = inputEl.value.trim();
            if (!rawUrl) {
              return;
            }
            const href = /^https?:\/\//i.test(rawUrl) ? rawUrl : `https://${rawUrl}`;
            window.open(href, "_blank", "noopener");
          });
          openWrapEl.appendChild(inputEl);
          openWrapEl.appendChild(openBtnEl);
          fieldContainerEl.appendChild(openWrapEl);
        } else {
          fieldContainerEl.appendChild(inputEl);
        }
      }

      // Linha sozinha: quebra a linha antes e depois do campo (quebra = bloco vazio que ocupa a linha inteira).
      // Quebras ficam ligadas ao campo: ocultar o campo oculta tambem as quebras dele.
      fieldContainerEl.lineBreaksV1 = [];
      if (field.occupation === "alone") {
        const breakBeforeEl = createProcessLineBreakV1();
        fieldContainerEl.lineBreaksV1.push(breakBeforeEl);
        dynamicProcessEditGridEl.appendChild(breakBeforeEl);
      }
      dynamicProcessEditGridEl.appendChild(fieldContainerEl);
      if (field.occupation === "alone") {
        const breakAfterEl = createProcessLineBreakV1();
        fieldContainerEl.lineBreaksV1.push(breakAfterEl);
        dynamicProcessEditGridEl.appendChild(breakAfterEl);
      }
      renderedFieldContainersByKey.set(fieldKey, fieldContainerEl);
    }
  });
  applyProcessSubsequentVisibilityToFormV1(dynamicProcessEditGridEl, hiddenTargets);

  if (showStateField && !(layoutConfig && layoutConfig.stateFieldHidden) && dynamicProcessEditGridEl) {
    const stateFieldEl = document.createElement("div");
    // Objeto de autorizacao com o Estado so em visualizar: bloqueado como os outros campos.
    stateFieldEl.className = layoutConfig && layoutConfig.stateFieldReadonly
      ? "field process-field-object-readonly-v1"
      : "field";
    stateFieldEl.dataset.stateFieldV1 = "1";

    const stateInputId = `dynamic_process_${cleanMenuKey}_${String(selectedSection ? (selectedSection.key || "") : "")}_estado`
      .replace(/[^a-z0-9_]+/gi, "_");

    const stateLabelEl = document.createElement("label");
    stateLabelEl.setAttribute("for", stateInputId);
    stateLabelEl.textContent = "Estado";

    const stateSelectEl = document.createElement("select");
    stateSelectEl.id = stateInputId;
    stateSelectEl.name = "process_state";
    stateSelectEl.innerHTML = `
      <option value="ativo" selected>Ativo</option>
      <option value="inativo">Inativo</option>
    `;

    stateFieldEl.appendChild(stateLabelEl);
    stateFieldEl.appendChild(stateSelectEl);
    // Estado ao lado do campo marcado com state_after (ex.: Ensaio > Responsavel); senao, no fim.
    const stateAnchorEl = stateAnchorFieldKey ? renderedFieldContainersByKey.get(stateAnchorFieldKey) : null;
    if (stateAnchorEl) {
      // Depois da quebra final da ancora (se for Linha sozinha), senao o Estado fica sozinho antes dela.
      const anchorBreaks = stateAnchorEl.lineBreaksV1 || [];
      const stateAfterEl = anchorBreaks.length ? anchorBreaks[anchorBreaks.length - 1] : stateAnchorEl;
      stateAfterEl.after(stateFieldEl);
    } else {
      dynamicProcessEditGridEl.appendChild(stateFieldEl);
    }
  }

  applyProcessFieldGroupsV1(dynamicProcessReadOnlyGridEl);
  if (dynamicProcessEditGridEl) {
    applyProcessFieldGroupsV1(dynamicProcessEditGridEl);
    lockObjectReadonlyFieldsV2(dynamicProcessEditGridEl);
    relayoutProcessGridV1(dynamicProcessEditGridEl);
    relayoutProcessGridV1(dynamicProcessReadOnlyGridEl);
    if (dynamicProcessReadOnlyGridEl && !dynamicProcessReadOnlyGridEl.fillRowObserverV1 && typeof ResizeObserver === "function") {
      dynamicProcessReadOnlyGridEl.fillRowObserverV1 = new ResizeObserver(() => relayoutProcessGridV1(dynamicProcessReadOnlyGridEl));
      dynamicProcessReadOnlyGridEl.fillRowObserverV1.observe(dynamicProcessReadOnlyGridEl);
    }
    if (!dynamicProcessEditGridEl.fillRowObserverV1 && typeof ResizeObserver === "function") {
      dynamicProcessEditGridEl.fillRowObserverV1 = new ResizeObserver(() => relayoutProcessGridV1(dynamicProcessEditGridEl));
      dynamicProcessEditGridEl.fillRowObserverV1.observe(dynamicProcessEditGridEl);
    }
  }

  if (absenceProcessMode) {
    setupAbsenceDateRangeValidation(sectionFields, renderedInputsByFieldKey);
  }

  if (dynamicProcessEditFormEl) {
    bindDepartmentPeopleV2(dynamicProcessEditFormEl);
    refreshDepartmentPeopleV2(dynamicProcessEditFormEl, true);
  }

  renderDynamicProcessQuantityGroups(
    cleanMenuKey,
    processSetting,
    selectedSection,
    sectionFields,
    currentProcessValuesByField,
    currentProcessQuantityValuesByRule,
    hiddenTargets
  );

  if (listProcessLayoutMode) {
    const historyRowsRaw = Array.isArray(menuProcessHistoryMap[cleanMenuKey])
      ? menuProcessHistoryMap[cleanMenuKey]
      : [];
    const visibleRows = historyRowsRaw.filter((item) => {
      const rowSectionKey = String(item && item.section_key || "").trim();
      if (!selectedSection) {
        return true;
      }
      if (!rowSectionKey) {
        return true;
      }
      return rowSectionKey === dataSectionKey;
    }).filter((item) => !queryTab || matchesQueryTabValueV1(item.values && item.values[queryTab.fieldKey], queryTab.value));
    const sortFieldKey = normalizeMenuKey(processSetting && processSetting.process_record_sort_field);
    if (sortFieldKey) {
      visibleRows.sort((left, right) => {
        const leftValue = String((left && left.values && left.values[sortFieldKey]) || "");
        const rightValue = String((right && right.values && right.values[sortFieldKey]) || "");
        return leftValue.localeCompare(rightValue, "pt", { sensitivity: "base" });
      });
    }
    const splitRows = splitDynamicProcessListRowsV2(visibleRows, layoutConfig);
    // Campos repetidos por Multiplicar saem do formulario (ficam no bloco), mas podem ser colunas da lista.
    const listRuleFieldKeys = new Set(
      normalizeProcessQuantityRules(processSetting && processSetting.process_quantity_fields)
        .flatMap((rule) => rule.repeatedFieldKeys || [])
        .map((key) => normalizeMenuKey(key))
    );
    const listSectionFields = [
      ...sectionFieldsWithRules,
      ...((selectedSection && Array.isArray(selectedSection.fields) ? selectedSection.fields : []).filter((field) => {
        const fieldKey = normalizeMenuKey(field && field.key);
        return listRuleFieldKeys.has(fieldKey) && !sectionFieldsWithRules.some((item) => normalizeMenuKey(item && item.key) === fieldKey);
      })),
    ];

    if (dynamicProcessTitleEl) {
      dynamicProcessTitleEl.textContent = layoutConfig.createTitle;
    }
    if (dynamicProcessReadOnlyGridEl && dynamicProcessReadOnlyGridEl.parentElement) {
      dynamicProcessReadOnlyGridEl.parentElement.style.display = "none";
    }
    if (dynamicProcessHistoryBlockEl) {
      dynamicProcessHistoryBlockEl.style.display = "none";
    }

    closeDynamicProcessInlineFormV1();
    // Escondido por atributo (regra CSS !important), para nao ser reposto por outros redesenhos.
    [dynamicProcessCardEl].forEach((cardEl) => {
      if (cardEl) {
        cardEl.dataset.hiddenByListV1 = "1";
      }
    });
    renderDynamicProcessListTableCardV1({
      cardEl: dynamicProcessActiveCardEl,
      titleEl: dynamicProcessActiveTitleEl,
      tableEl: dynamicProcessActiveTableEl,
      headEl: dynamicProcessActiveHeadEl,
      bodyEl: dynamicProcessActiveBodyEl,
      emptyEl: dynamicProcessActiveEmptyEl,
      limiterEl: dynamicProcessActiveLimiterEl,
      rows: splitRows.active,
      sectionFields: listSectionFields,
      layoutConfig,
      title: layoutConfig.activeTitle,
      emptyMessage: layoutConfig.emptyActiveMessage,
      onCreate: layoutConfig.noCreate
        ? null
        : () => openDynamicProcessCreateInlineV2(sectionFieldsWithRules, layoutConfig, dynamicProcessActiveBodyEl)
    });
    if (!layoutConfig.noCreate) {
      openAdamFormDraftV1(
        cleanMenuKey, normalizeMenuKey(selectedSection && selectedSection.key), sectionFieldsWithRules, layoutConfig, dynamicProcessActiveBodyEl
      );
    }
    // Perfil "Ocultar > Registos inativos": escondido por atributo (CSS !important), porque outros redesenhos voltam a mostrar o cartao.
    const hideInactiveRecords = Boolean(processSetting && processSetting.hide_inactive_records);
    if (dynamicProcessInactiveCardEl) {
      dynamicProcessInactiveCardEl.toggleAttribute("data-hidden-by-profile-v1", hideInactiveRecords);
    }
    if (hideInactiveRecords) {
      return;
    }
    renderDynamicProcessListTableCardV1({
      cardEl: dynamicProcessInactiveCardEl,
      titleEl: dynamicProcessInactiveTitleEl,
      tableEl: dynamicProcessInactiveTableEl,
      headEl: dynamicProcessInactiveHeadEl,
      bodyEl: dynamicProcessInactiveBodyEl,
      emptyEl: dynamicProcessInactiveEmptyEl,
      limiterEl: dynamicProcessInactiveLimiterEl,
      rows: splitRows.inactive,
      sectionFields: listSectionFields,
      layoutConfig,
      title: layoutConfig.inactiveTitle,
      emptyMessage: layoutConfig.emptyInactiveMessage
    });
    return;
  }

  if (historyProcessMode) {
    renderDynamicProcessHistoryV3(
      cleanMenuKey,
      selectedSection ? (selectedSection.key || "") : "",
      sectionLabel,
      sectionFields,
      historyRecordLabels
    );
  } else if (dynamicProcessHistoryBlockEl) {
    dynamicProcessHistoryBlockEl.style.display = "none";
  }
}
