// Mercadorias: reduz a foto do telemovel antes de a enviar. Uma foto atual passa facilmente o limite do servidor.
(function (document) {
  "use strict";

  const MAX_EDGE = 1600;

  async function shrink(file) {
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      const scale = Math.min(1, MAX_EDGE / Math.max(image.naturalWidth, image.naturalHeight));
      if (scale === 1) {
        return file;
      }
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.naturalWidth * scale);
      canvas.height = Math.round(image.naturalHeight * scale);
      const context = canvas.getContext("2d");
      // Um PNG transparente ficava com fundo preto em JPEG.
      context.fillStyle = "#fff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) => { canvas.toBlob(resolve, "image/jpeg", 0.88); });
      return blob ? new File([blob], "foto.jpg", { type: "image/jpeg" }) : file;
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  // Na fase de captura, antes de catalog_v1.js medir o ficheiro. O segundo "change" ja traz a foto reduzida.
  document.addEventListener("change", async (event) => {
    const input = event.target;
    if (!input.matches("[data-supplies-photo]") || !input.files[0] || input.dataset.shrunk) {
      delete input.dataset.shrunk;
      return;
    }
    event.stopPropagation();
    const original = input.files[0];
    const button = input.form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const file = await shrink(original);
      if (input.files[0] === original) {
        const transfer = new DataTransfer();
        transfer.items.add(file);
        input.files = transfer.files;
      }
    } catch (error) {
      // O browser nao conseguiu abrir a foto: segue como esta e o servidor diz o que ha de errado.
    } finally {
      button.disabled = false;
    }
    input.dataset.shrunk = "1";
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }, true);
})(document);
