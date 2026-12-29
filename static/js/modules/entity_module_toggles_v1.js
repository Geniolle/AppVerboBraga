//###################################################################################
// APPGENESIS - PROCESSOS ADICIONAIS DA ENTIDADE V1
//###################################################################################

(function (window) {
  "use strict";

  //###################################################################################
  // (1) CONFIRMAR ANTES DE DESLIGAR UM PROCESSO QUE ESTAVA LIGADO
  //###################################################################################

  function turnedOffNames_v1(form) {
    return Array.from(form.querySelectorAll("input[name='enabled_module_keys']"))
      .filter(function (input) { return input.defaultChecked && !input.checked; })
      .map(function (input) {
        const name = input.closest("label").querySelector(".entity-module-toggle-name-v1");
        return name.textContent.trim();
      });
  }

  // No window: corre antes do dialogo de process_shell_runtime_v1, que le estes atributos no document.
  window.addEventListener("submit", function (event) {
    const form = event.target;
    if (!form || !form.querySelector || !form.querySelector("input[name='module_toggles_present']")) {
      return;
    }
    const names = turnedOffNames_v1(form);
    if (!names.length) {
      form.removeAttribute("data-appgenesis-confirm");
      return;
    }
    form.setAttribute("data-appgenesis-confirm", "1");
    form.setAttribute("data-appgenesis-confirm-title", "Desativar processos");
    form.setAttribute(
      "data-appgenesis-confirm-message",
      "Vai desativar nesta entidade: " + names.join(", ") + ". Os menus deixam de aparecer. Os dados ficam guardados."
    );
    form.setAttribute("data-appgenesis-confirm-action-label", "Desativar");
  }, true);
})(window);
