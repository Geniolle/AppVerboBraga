// Campo Multiplicar dos subprocessos administrativos (ex.: cargos do departamento).
// "+" adiciona uma linha (ate ao maximo da regra); "-" remove e deixa sempre uma linha vazia.
(function initAppGenesisAdminMultiplyRowsV1(global) {
  const doc = global.document;

  function syncAddButtonV1(fieldEl) {
    const total = fieldEl.querySelectorAll("[data-admin-multiply-row]").length;
    fieldEl.querySelector("[data-admin-multiply-add]").disabled =
      total >= Number(fieldEl.dataset.adminMultiplyMax || 10);
  }

  function addRowV1(fieldEl, focus) {
    const template = fieldEl.querySelector("template[data-admin-multiply-template]");
    const rowEl = template.content.firstElementChild.cloneNode(true);
    fieldEl.querySelector("[data-admin-multiply-rows]").appendChild(rowEl);
    if (focus) {
      rowEl.querySelector("input, select").focus();
    }
  }

  doc.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-admin-multiply-add], [data-admin-multiply-remove]");
    const fieldEl = button?.closest("[data-admin-multiply]");
    if (!fieldEl) {
      return;
    }
    event.preventDefault();
    if (button.hasAttribute("data-admin-multiply-add")) {
      addRowV1(fieldEl, true);
    } else {
      button.closest("[data-admin-multiply-row]").remove();
      if (!fieldEl.querySelector("[data-admin-multiply-row]")) {
        addRowV1(fieldEl, false);
      }
    }
    syncAddButtonV1(fieldEl);
  });

  function initV1() {
    doc.querySelectorAll("[data-admin-multiply]").forEach(syncAddButtonV1);
  }
  if (doc.readyState === "loading") {
    doc.addEventListener("DOMContentLoaded", initV1);
  } else {
    initV1();
  }
})(window);
