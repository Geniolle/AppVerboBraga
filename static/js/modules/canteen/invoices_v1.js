// Faturas enviadas da Cantina: reduzir as fotografias, esperar pela leitura e rever as linhas.
(function (document) {
  "use strict";

  //###################################################################################
  // (1) ENVIAR: AS FOTOGRAFIAS DO TELEMOVEL SAO MAIORES DO QUE O SERVIDOR ACEITA
  //###################################################################################

  const MAX_SIDE = 2400;
  // O servidor recusa pedidos acima de 6 MB, todos os ficheiros juntos.
  const MAX_BYTES = 5.5 * 1024 * 1024;

  async function shrink(file, quality) {
    if (!file.type.startsWith("image/")) {
      return file;
    }
    try {
      const image = await createImageBitmap(file);
      const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.width * scale);
      canvas.height = Math.round(image.height * scale);
      const context = canvas.getContext("2d");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", quality));
      return blob ? new File([blob], "fatura.jpg", { type: "image/jpeg" }) : file;
    } catch (error) {
      // O browser nao sabe abrir esta imagem: quem diz o que esta mal e o servidor.
      return file;
    }
  }

  async function prepare(files) {
    for (const quality of [0.82, 0.65, 0.5]) {
      const ready = await Promise.all(files.map((file) => shrink(file, quality)));
      if (ready.reduce((total, file) => total + file.size, 0) <= MAX_BYTES) {
        return ready;
      }
    }
    return null;
  }

  function fail(form, message) {
    const box = form.querySelector("[data-invoice-send-error]");
    box.textContent = message;
    box.hidden = false;
    delete form.dataset.preparing;
    form.querySelector("button[type=submit]").textContent = "Guardar";
  }

  // Na captura, antes do envio unico de stock_v1.js: so o envio final conta.
  document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form.matches("[data-invoice-send]") || form.dataset.ready) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    if (form.dataset.preparing) {
      return;
    }
    form.dataset.preparing = "1";
    form.querySelector("[data-invoice-send-error]").hidden = true;
    form.querySelector("button[type=submit]").textContent = "A enviar...";
    const input = form.querySelector("input[type=file]");
    const files = Array.from(input.files);
    const limit = Number(form.dataset.maxFiles);
    if (files.length > limit) {
      fail(form, `Uma fatura leva no máximo ${limit} fotografias.`);
      return;
    }
    const ready = await prepare(files);
    if (!ready) {
      fail(form, "Os ficheiros são demasiado grandes. Envie menos fotografias ou um PDF até 5 MB.");
      return;
    }
    const transfer = new DataTransfer();
    ready.forEach((file) => transfer.items.add(file));
    input.files = transfer.files;
    form.dataset.ready = "1";
    form.requestSubmit();
  }, true);

  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      document.querySelectorAll("[data-invoice-send]").forEach((form) => {
        delete form.dataset.ready;
        delete form.dataset.preparing;
        form.querySelector("button[type=submit]").textContent = "Guardar";
      });
    }
  });

  //###################################################################################
  // (2) ESPERAR PELA LEITURA
  //###################################################################################

  async function watch(row) {
    let state = "reading";
    try {
      const answer = await fetch(row.dataset.invoiceReading, { headers: { Accept: "application/json" } });
      state = answer.ok ? (await answer.json()).state : "reading";
    } catch (error) {
      // Sem rede: tenta outra vez.
    }
    if (state === "reading") {
      window.setTimeout(() => watch(row), 3000);
    } else if (!document.querySelector("[data-invoice-form]") && !document.querySelector("[data-invoice-send] input[type=file]").value) {
      window.location.reload();
    } else {
      // Ha um formulario a meio: nao se perde o que a pessoa escreveu.
      const label = row.querySelector("[data-admin-column-key=status] span");
      if (label) {
        label.textContent = "Lida";
      }
    }
  }

  //###################################################################################
  // (3) REVER
  //###################################################################################

  const euros = new Intl.NumberFormat("pt-PT", { style: "currency", currency: "EUR" });

  function numberOf(input) {
    const text = input.value.trim().replace(",", ".");
    return text === "" ? NaN : Number(text);
  }

  // So para a pessoa comparar com a fatura: quem calcula o custo gravado e o servidor.
  function update(form) {
    let kept = 0;
    let ignored = 0;
    form.querySelectorAll("[data-invoice-line]").forEach((line, index) => {
      const choice = line.querySelector("[data-line-choice]").value;
      const paid = numberOf(line.querySelector("[data-line-paid]"));
      const units = numberOf(line.querySelector("[data-line-packages]")) * numberOf(line.querySelector("[data-line-units]"));
      line.querySelector("[data-line-number]").textContent = `${index + 1}.`;
      line.classList.toggle("is-ignored", choice === "ignorar");
      line.querySelector("[data-line-new]").hidden = choice !== "novo";
      line.querySelector("[data-line-price]").hidden = line.querySelector("[data-line-final]").value === "nao";
      line.querySelector("[data-line-cost]").textContent = units > 0 && paid >= 0 && choice !== "ignorar" ? euros.format(paid / units) : "-";
      if (Number.isFinite(paid)) {
        if (choice === "ignorar") {
          ignored += paid;
        } else {
          kept += paid;
        }
      }
    });
    const total = numberOf(form.querySelector("[data-invoice-total]"));
    const difference = Math.round((total - kept - ignored) * 100) / 100;
    const known = Number.isFinite(difference);
    form.querySelector("[data-sum-total]").textContent = Number.isFinite(total) ? euros.format(total) : "-";
    form.querySelector("[data-sum-kept]").textContent = euros.format(kept);
    form.querySelector("[data-sum-ignored]").textContent = euros.format(ignored);
    form.querySelector("[data-sum-difference]").textContent = known ? euros.format(difference || 0) : "-";
    form.querySelector("[data-sum-difference-row]").classList.toggle("is-wrong", known && difference !== 0);
    form.querySelector("[data-sum-warning]").hidden = !known || difference === 0;
  }

  ["input", "change"].forEach((kind) => document.addEventListener(kind, (event) => {
    const form = event.target.closest("[data-invoice-form]");
    if (!form) {
      return;
    }
    if (event.target.matches("[data-line-choice]")) {
      // A pessoa escolheu: deixou de ser uma sugestao.
      event.target.closest("[data-invoice-line]").querySelector("[data-line-source]")?.remove();
    }
    update(form);
  }));

  document.addEventListener("click", (event) => {
    const form = event.target.closest("[data-invoice-form]");
    if (form && event.target.closest("[data-line-add]")) {
      const lines = form.querySelector("[data-invoice-lines]");
      lines.append(form.querySelector("[data-invoice-line-template]").content.cloneNode(true));
      lines.lastElementChild.querySelector("[data-line-choice]").focus();
      update(form);
    }
  });

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-invoice-form]").forEach(update);
    document.querySelectorAll("[data-invoice-reading]").forEach(watch);
  });
})(document);
