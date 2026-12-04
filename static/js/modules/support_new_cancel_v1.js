(function () {
  // Cancelar do formulario "Nova solicitacao" fecha o formulario (desmarca o toggle).
  // O controller global de cancelar limpa o formulario; este listener so fecha o toggle.
  document.addEventListener("click", function (event) {
    var target = event.target;
    if (!target || !target.closest) {
      return;
    }
    if (!target.closest("[data-support-new-cancel]")) {
      return;
    }
    var toggle = document.getElementById("support-new-toggle");
    if (toggle) {
      toggle.checked = false;
    }
  });
})();
