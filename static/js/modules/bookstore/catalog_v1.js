// Livraria: mostra a capa ou o logotipo antes de guardar.
(function (document) {
  "use strict";

  document.addEventListener("change", (event) => {
    const input = event.target.closest("[data-cover-input]");
    if (!input) {
      return;
    }
    const preview = input.closest("[data-cover-field]").querySelector("[data-cover-preview]");
    const file = input.files[0];
    const maxMb = Number(input.dataset.maxMb);
    // Antes de enviar: acima do limite do servidor web a resposta seria uma pagina de erro sem o formulario.
    input.setCustomValidity(file && file.size > maxMb * 1024 * 1024 ? `${input.dataset.label || "A capa"} é demasiado grande. O limite é ${maxMb} MB.` : "");
    input.reportValidity();
    if (preview.dataset.original === undefined) {
      preview.dataset.original = preview.getAttribute("src") || "";
    }
    if (preview.src.startsWith("blob:")) {
      URL.revokeObjectURL(preview.src);
    }
    const source = file ? URL.createObjectURL(file) : preview.dataset.original;
    preview.hidden = !source;
    if (source) {
      preview.src = source;
    } else {
      preview.removeAttribute("src");
    }
  });
})(document);
