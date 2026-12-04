(function () {
  // Cancelar dos formularios de suporte fecha o painel aberto (desmarca o toggle).
  // O controller global de cancelar limpa o formulario; este listener so fecha o toggle.
  var TOGGLE_BY_TRIGGER = {
    "[data-support-new-cancel]": "support-new-toggle",
    "[data-support-reply-cancel]": "support-reply-toggle"
  };
  document.addEventListener("click", function (event) {
    var target = event.target;
    if (!target || !target.closest) {
      return;
    }
    Object.keys(TOGGLE_BY_TRIGGER).forEach(function (selector) {
      if (!target.closest(selector)) {
        return;
      }
      var toggle = document.getElementById(TOGGLE_BY_TRIGGER[selector]);
      if (toggle) {
        toggle.checked = false;
      }
    });
  });
})();
