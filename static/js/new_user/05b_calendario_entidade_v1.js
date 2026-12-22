//###################################################################################
// (1) CALENDARIO DA ENTIDADE: campo Data so aceita dias de trabalho (Dados da empresa)
// Spec: docs/specs/data-calendario-entidade-v1.md. Sem dias configurados = sem limite.
//###################################################################################
// Chaves dos dias (fixas, ordem do Date.getDay()); rotulos vem da configuracao do menu.
const ENTITY_CALENDAR_DAY_KEYS_V1 = ["domingo", "segunda", "terca", "quarta", "quinta", "sexta", "sabado"];
const ENTITY_CALENDAR_WEEKDAY_LABELS_V1 = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

function getEntityWorkDaysV1() {
  const days = Array.isArray(window.AppGenesisEntityWorkDays) ? window.AppGenesisEntityWorkDays : [];
  return days.map((day) => String(day || "").trim()).filter(Boolean);
}

function isoDateV1(year, monthIndex, day) {
  return `${year}-${String(monthIndex + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

// Anexa um calendario proprio ao input type=date. Dias fora dos dias de trabalho ficam desativados.
function attachEntityCalendarPickerV1(inputEl, workDays) {
  if (!inputEl || !workDays || !workDays.length) {
    return false;
  }
  const allowed = new Set(workDays);
  let popupEl = null;
  let viewYear = new Date().getFullYear();
  let viewMonth = new Date().getMonth();

  const close = () => {
    if (popupEl) {
      popupEl.remove();
      popupEl = null;
    }
    document.removeEventListener("mousedown", onOutside, true);
  };
  const onOutside = (event) => {
    if (popupEl && !popupEl.contains(event.target) && event.target !== inputEl) {
      close();
    }
  };
  const render = () => {
    const selected = inputEl.value;
    const first = new Date(viewYear, viewMonth, 1);
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
    // Semana comeca na segunda: offset 0 = segunda.
    const offset = (first.getDay() + 6) % 7;
    const monthLabel = first.toLocaleDateString("pt-PT", { month: "long", year: "numeric" });

    popupEl.innerHTML = "";
    const head = document.createElement("div");
    head.className = "entity-calendar-head-v1";
    const prevBtn = document.createElement("button");
    prevBtn.type = "button";
    prevBtn.className = "entity-calendar-nav-v1";
    prevBtn.textContent = "‹";
    prevBtn.addEventListener("click", () => {
      viewMonth -= 1;
      if (viewMonth < 0) { viewMonth = 11; viewYear -= 1; }
      render();
    });
    const nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "entity-calendar-nav-v1";
    nextBtn.textContent = "›";
    nextBtn.addEventListener("click", () => {
      viewMonth += 1;
      if (viewMonth > 11) { viewMonth = 0; viewYear += 1; }
      render();
    });
    const title = document.createElement("span");
    title.textContent = monthLabel;
    head.append(prevBtn, title, nextBtn);
    popupEl.appendChild(head);

    const grid = document.createElement("div");
    grid.className = "entity-calendar-grid-v1";
    ENTITY_CALENDAR_WEEKDAY_LABELS_V1.forEach((label) => {
      const cell = document.createElement("div");
      cell.className = "entity-calendar-weekday-v1";
      cell.textContent = label;
      grid.appendChild(cell);
    });
    for (let blank = 0; blank < offset; blank += 1) {
      const cell = document.createElement("div");
      cell.className = "entity-calendar-day-v1 is-empty";
      grid.appendChild(cell);
    }
    for (let day = 1; day <= daysInMonth; day += 1) {
      const date = new Date(viewYear, viewMonth, day);
      const dayKey = ENTITY_CALENDAR_DAY_KEYS_V1[date.getDay()];
      const iso = isoDateV1(viewYear, viewMonth, day);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "entity-calendar-day-v1";
      btn.textContent = String(day);
      btn.dataset.date = iso;
      if (!allowed.has(dayKey)) {
        btn.disabled = true;
        btn.title = "Fora dos dias de trabalho da entidade";
      }
      if (iso === selected) {
        btn.classList.add("is-selected");
      }
      btn.addEventListener("click", () => {
        inputEl.value = iso;
        inputEl.dispatchEvent(new Event("input", { bubbles: true }));
        inputEl.dispatchEvent(new Event("change", { bubbles: true }));
        close();
      });
      grid.appendChild(btn);
    }
    popupEl.appendChild(grid);
  };
  const open = () => {
    // Campo so de leitura (Objeto do perfil, regra Só leitura ou Exibir detalhes): o calendario nao abre.
    if (popupEl || inputEl.readOnly || inputEl.matches(":disabled")) {
      return;
    }
    if (inputEl.value && /^\d{4}-\d{2}-\d{2}$/.test(inputEl.value)) {
      const [y, m] = inputEl.value.split("-").map(Number);
      viewYear = y;
      viewMonth = m - 1;
    }
    popupEl = document.createElement("div");
    popupEl.className = "entity-calendar-popup-v1";
    const rect = inputEl.getBoundingClientRect();
    popupEl.style.left = `${rect.left + window.scrollX}px`;
    popupEl.style.top = `${rect.bottom + window.scrollY + 4}px`;
    document.body.appendChild(popupEl);
    render();
    document.addEventListener("mousedown", onOutside, true);
  };

  // Sem o picker nativo: o input nao recebe o clique (CSS pointer-events), o clique vai ao contentor.
  inputEl.classList.add("entity-calendar-input-v1");
  inputEl.tabIndex = -1;
  // O contentor ainda nao existe quando o input e criado: o clique e lido no documento, ja com o contentor montado.
  const onDocumentClick = (event) => {
    if (!inputEl.isConnected) {
      document.removeEventListener("click", onDocumentClick, true);
      return;
    }
    const host = inputEl.parentElement;
    if (host && host.contains(event.target)) {
      open();
    }
  };
  document.addEventListener("click", onDocumentClick, true);
  inputEl.addEventListener("focus", open);
  inputEl.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      close();
    }
  });
  return true;
}

//###################################################################################
// (2) PERGUNTA "ATIVAR CALENDARIO DE TRABALHO" (Dados organizativos, Dados da empresa)
//###################################################################################
document.addEventListener("change", (event) => {
  const input = event.target.closest && event.target.closest("[data-calendario-ativo-input]");
  if (!input) {
    return;
  }
  const field = input.closest(".entity-calendar-toggle-field-v1");
  const daysWrap = field && field.parentElement && field.parentElement.querySelector("[data-calendario-days-wrap]");
  if (daysWrap) {
    daysWrap.hidden = !input.checked;
  }
  if (!input.checked && daysWrap) {
    // Desativado: limpa os dias escolhidos (ao voltar a Sim comeca vazio).
    daysWrap.querySelectorAll('input[name="dias_de_culto"]').forEach((el) => {
      el.checked = false;
    });
  }
});
