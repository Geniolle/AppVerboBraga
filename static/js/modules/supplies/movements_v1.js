// Mercadorias: linhas da entrada e da saida, contagem e envio unico.
(function (document) {
  "use strict";

  //###################################################################################
  // (1) LINHAS
  //###################################################################################

  function addLine(form) {
    const lines = form.querySelector("[data-lines]");
    lines.append(form.querySelector("[data-line-template]").content.cloneNode(true));
    lines.lastElementChild.querySelector("[data-line-product]").focus();
  }

  // Uma doacao nao tem fornecedor nem valor pago.
  function updateOrigin(form) {
    form.querySelectorAll("[data-purchase-only]").forEach((input) => {
      input.readOnly = form.elements.origem.value === "donation";
      if (input.readOnly) {
        input.value = "";
      }
    });
  }

  document.addEventListener("click", (event) => {
    const form = event.target.closest("[data-lines-form]");
    if (!form) {
      return;
    }
    if (event.target.closest("[data-line-add]")) {
      addLine(form);
    } else if (event.target.closest("[data-line-remove]")) {
      event.target.closest("[data-supplies-line]").remove();
      if (!form.querySelector("[data-supplies-line]")) {
        addLine(form);
      }
    }
  });

  document.addEventListener("change", (event) => {
    const form = event.target.closest("[data-lines-form]");
    if (form) {
      updateOrigin(form);
    }
    if (event.target.matches("[data-filter-submit]")) {
      event.target.form.submit();
    }
  });

  //###################################################################################
  // (2) ENTER PASSA AO CAMPO SEGUINTE, EM VEZ DE GUARDAR A MEIO
  //###################################################################################

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !event.target.matches("[data-count-form] td input, [data-lines-form] input")) {
      return;
    }
    event.preventDefault();
    const fields = Array.from(event.target.form.elements).filter((field) =>
      field.matches("input:not([type=hidden]), select, textarea, [data-line-add]") && field.offsetParent !== null);
    const next = fields[fields.indexOf(event.target) + 1];
    if (next) {
      next.focus();
    }
  });

  //###################################################################################
  // (3) ENVIO UNICO. O SERVIDOR TAMBEM RECONHECE O MESMO PEDIDO
  //###################################################################################

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!form.matches("[data-send-once]")) {
      return;
    }
    if (form.dataset.sent) {
      event.preventDefault();
      return;
    }
    form.dataset.sent = "1";
    // So seguem os produtos contados.
    form.querySelectorAll("[data-count-input]").forEach((input) => {
      if (input.value.trim() === "") {
        input.closest("td").querySelectorAll("input").forEach((field) => { field.disabled = true; });
      }
    });
  });

  // Voltar atras no browser devolve a pagina guardada em memoria: o formulario tem de voltar a funcionar.
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) {
      return;
    }
    document.querySelectorAll("[data-send-once]").forEach((form) => {
      delete form.dataset.sent;
      form.querySelectorAll("td input").forEach((field) => { field.disabled = false; });
    });
  });

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-lines-form]").forEach(updateOrigin);
  });
})(document);
