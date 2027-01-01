// Cantina: linhas de artigos de um menu combinado.
(function (document) {
  "use strict";

  function addLine(box) {
    const lines = box.querySelector("[data-pack-lines]");
    lines.append(box.querySelector("[data-pack-template]").content.cloneNode(true));
    lines.lastElementChild.querySelector("select").focus();
  }

  document.addEventListener("click", (event) => {
    const box = event.target.closest("[data-pack]");
    if (!box) {
      return;
    }
    if (event.target.closest("[data-pack-add]")) {
      addLine(box);
    } else if (event.target.closest("[data-pack-remove]")) {
      event.target.closest("[data-pack-line]").remove();
      if (!box.querySelector("[data-pack-line]")) {
        addLine(box);
      }
    }
  });
})(document);
