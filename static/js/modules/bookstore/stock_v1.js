// Compras e stock da Livraria: linhas da compra, contagem e envio unico.
(function (document) {
  "use strict";

  //###################################################################################
  // (1) LINHAS DA COMPRA
  //###################################################################################

  const euros = new Intl.NumberFormat("pt-PT", { style: "currency", currency: "EUR" });

  function numberOf(input) {
    const text = input.value.trim().replace(",", ".");
    return text === "" ? NaN : Number(text);
  }

  // So para comparar com a fatura: quem calcula o custo gravado e o servidor.
  function updateTotals(form) {
    let total = 0;
    form.querySelectorAll("[data-purchase-line]").forEach((line) => {
      const discount = line.querySelector("[data-line-discount]");
      const value =
        numberOf(line.querySelector("[data-line-quantity]")) *
        numberOf(line.querySelector("[data-line-price]")) *
        (1 - (discount.value.trim() === "" ? 0 : numberOf(discount)) / 100);
      line.querySelector("[data-line-total]").textContent = Number.isFinite(value) ? euros.format(value) : "-";
      total += Number.isFinite(value) ? value : 0;
    });
    form.querySelector("[data-purchase-total]").textContent = euros.format(total);
  }

  function addLine(form) {
    const template = form.querySelector("[data-purchase-line-template]");
    const lines = form.querySelector("[data-purchase-lines]");
    lines.append(template.content.cloneNode(true));
    lines.lastElementChild.querySelector("[data-line-book]").focus();
  }

  document.addEventListener("click", (event) => {
    const form = event.target.closest("[data-purchase-form]");
    if (!form) {
      return;
    }
    if (event.target.closest("[data-line-add]")) {
      addLine(form);
    } else if (event.target.closest("[data-line-remove]")) {
      event.target.closest("[data-purchase-line]").remove();
      if (!form.querySelector("[data-purchase-line]")) {
        addLine(form);
      }
      updateTotals(form);
    }
  });

  document.addEventListener("change", (event) => {
    if (event.target.matches("[data-line-book]")) {
      const option = event.target.selectedOptions[0];
      const line = event.target.closest("[data-purchase-line]");
      line.querySelector("[data-line-price]").value = option.dataset.price || "";
      updateTotals(line.closest("form"));
    }
  });

  document.addEventListener("input", (event) => {
    const form = event.target.closest("[data-purchase-form]");
    if (form) {
      updateTotals(form);
    }
    if (event.target.matches("[data-count-input]")) {
      const cost = event.target.closest("td").querySelector("[data-count-cost]");
      if (cost) {
        cost.hidden = event.target.value.trim() === "";
      }
    }
  });

  //###################################################################################
  // (2) ENTER PASSA AO CAMPO SEGUINTE, EM VEZ DE GUARDAR A MEIO
  //###################################################################################

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !event.target.matches("[data-count-form] td input, [data-purchase-form] input")) {
      return;
    }
    event.preventDefault();
    // No fim da compra, Enter chega a "Juntar livro"; no fim da contagem, ao motivo.
    const fields = Array.from(event.target.form.elements).filter((field) =>
      field.matches("input:not([type=hidden]), select, textarea, [data-line-add]") && field.offsetParent !== null);
    const next = fields[fields.indexOf(event.target) + 1];
    if (next) {
      next.focus();
    }
  });

  //###################################################################################
  // (3) ENVIO UNICO: DOIS TOQUES NAO GRAVAM DUAS VEZES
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
    // So seguem as linhas contadas.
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
    document.querySelectorAll("[data-purchase-form]").forEach(updateTotals);
  });
})(document);
