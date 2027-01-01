// Cantina, Importar: envia a folha, mostra o relatorio e envia as imagens uma a uma.
(function (global) {
  "use strict";

  const document = global.document;
  const form = document.querySelector("[data-import-form]");
  const report = document.querySelector("[data-import-report]");
  const statusLine = document.querySelector("[data-import-status]");
  const FAILED = "Não foi possível falar com o servidor. Verifique a ligação e tente outra vez.";
  let busy = false;

  //###################################################################################
  // (1) SIMULAR E GRAVAR
  //###################################################################################

  function setBusy(value) {
    busy = value;
    document.querySelectorAll("[data-import-form] button, [data-import-report] button, [data-import-form] input, [data-cover-files]")
      .forEach((element) => { element.disabled = value; });
  }

  function clearReport() {
    report.replaceChildren();
    statusLine.textContent = "";
  }

  function showReport(html) {
    report.innerHTML = html;
    const shell = global.AppGenesisProcessShell;
    shell.enhanceSearchableTableCards({ root: report });
    shell.enhanceLoadMoreTables({ root: report });
  }

  async function send(fingerprint) {
    if (busy) {
      return;
    }
    const data = new FormData(form);
    if (fingerprint) {
      data.append("confirmar", fingerprint);
    }
    setBusy(true);
    statusLine.textContent = fingerprint ? "A gravar. Não feche esta página." : "A ler a folha.";
    try {
      const response = await fetch(form.action, { method: "POST", body: data });
      const isReport = response.ok || response.status === 422;
      if (response.redirected || !isReport) {
        // Sessao terminada ou sem acesso: a pagina mostra o motivo.
        busy = false;
        global.location.reload();
        return;
      }
      showReport(await response.text());
      statusLine.textContent = "";
      const heading = report.querySelector("h2, [role=alert]");
      if (heading) {
        heading.scrollIntoView({ block: "center" });
      }
    } catch (error) {
      // Tambem acontece quando o ficheiro muda no disco depois de escolhido.
      statusLine.textContent = fingerprint
        ? `${FAILED} Simule outra vez para ver se ficou gravado.`
        : `${FAILED} Se alterou a folha, escolha-a de novo.`;
    } finally {
      setBusy(false);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    send("");
  });

  form.elements.folha.addEventListener("change", (event) => {
    const input = event.target;
    const maxMb = Number(form.dataset.maxMb);
    const file = input.files[0];
    clearReport();
    input.setCustomValidity(file && file.size > maxMb * 1024 * 1024 ? `A folha é demasiado grande. O limite é ${maxMb} MB.` : "");
    input.reportValidity();
  });

  //###################################################################################
  // (2) IMAGENS: CADA UMA VAI PARA O ARTIGO COM O MESMO NOME DE FICHEIRO NA FOLHA
  //###################################################################################

  // A mesma conta de cover_key em appgenesis/modules/bookstore/importing.py.
  function coverKey(name) {
    const plain = name.replace(/\.[^.]*$/, "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    return (plain.match(/[a-z0-9]+/g) || []).join(" ");
  }

  async function sendCover(url, product, file) {
    const data = new FormData();
    data.append("artigo", String(product));
    data.append("capa", file);
    const response = await fetch(url, { method: "POST", body: data });
    const type = response.headers.get("content-type") || "";
    const answer = type.includes("json") ? await response.json() : { error: "O servidor recusou a imagem." };
    if (answer.error) {
      throw new Error(answer.error);
    }
  }

  async function sendCovers(card) {
    const input = card.querySelector("[data-cover-files]");
    const line = card.querySelector("[data-cover-status]");
    const problems = card.querySelector("[data-cover-problems]");
    const products = JSON.parse(card.dataset.importCovers);
    const maxMb = Number(input.dataset.maxMb);
    if (busy) {
      return;
    }
    if (!input.files.length) {
      line.textContent = "Escolha as imagens.";
      return;
    }
    const files = Array.from(input.files);
    const matched = files.filter((file) => products[coverKey(file.name)]);
    problems.replaceChildren();
    setBusy(true);
    let sent = 0;
    for (const [index, file] of matched.entries()) {
      line.textContent = `A enviar ${index + 1} de ${matched.length}. Não feche esta página.`;
      const key = coverKey(file.name);
      try {
        if (file.size > maxMb * 1024 * 1024) {
          throw new Error(`O limite é ${maxMb} MB.`);
        }
        while (products[key] && products[key].length) {
          await sendCover(report.dataset.coverUrl, products[key][0], file);
          products[key].shift();
          sent += 1;
        }
        delete products[key];
      } catch (error) {
        const item = document.createElement("li");
        item.textContent = `${file.name}: ${error instanceof TypeError ? FAILED : error.message}`;
        problems.append(item);
      }
    }
    setBusy(false);
    // O que falta fica pronto para outra tentativa.
    card.dataset.importCovers = JSON.stringify(products);
    const left = Object.values(products).reduce((total, numbers) => total + numbers.length, 0);
    line.textContent = `Imagens gravadas: ${sent}. Artigos ainda sem imagem: ${left}. Imagens sem artigo para elas: ${files.length - matched.length}.`;
  }

  //###################################################################################
  // (3) BOTOES
  //###################################################################################

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-import-confirm], [data-import-reset], [data-cover-send]");
    if (!button) {
      return;
    }
    if (button.matches("[data-import-confirm]")) {
      send(button.dataset.importConfirm);
    } else if (button.matches("[data-cover-send]")) {
      sendCovers(button.closest("[data-import-covers]"));
    } else {
      form.reset();
      clearReport();
    }
  });

  global.addEventListener("beforeunload", (event) => {
    if (busy) {
      event.preventDefault();
    }
  });
})(window);
