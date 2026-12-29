// Livraria, Caixa > Campanhas: o formulario mostra so os campos do tipo escolhido.
(function (document) {
  "use strict";

  const LABELS = { discount: "Desconto (%) *", points: "Multiplicar os pontos por (2 a 10) *" };

  function sync(form) {
    const kind = form.elements.tipo.value;
    form.querySelectorAll("[data-campaign-for]").forEach((field) => {
      field.hidden = !field.dataset.campaignFor.split(" ").includes(kind);
    });
    if (LABELS[kind]) {
      form.querySelector("[data-campaign-value]").textContent = LABELS[kind];
    }
    form.elements.valor.required = kind !== "notice";
    form.elements.mensagem.required = kind === "notice";
  }

  // No documento: ao editar, o formulario muda de lugar para baixo da linha.
  document.addEventListener("change", (event) => {
    if (event.target.name === "tipo" && event.target.form && event.target.form.matches("[data-campaign-form]")) {
      sync(event.target.form);
    }
  });
  // Cancelar repoe os valores; o evento chega antes de eles mudarem.
  document.addEventListener("reset", (event) => {
    if (event.target.matches("[data-campaign-form]")) {
      window.setTimeout(sync, 0, event.target);
    }
  });
  document.querySelectorAll("[data-campaign-form]").forEach(sync);
})(document);
