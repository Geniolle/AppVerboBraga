// Confirmacao antes de gravar uma configuracao de processo que apaga dados ocultos.
// O servidor simula a gravacao (?purge_preview=1, nada fica gravado) e diz quantas fichas/registos
// perdem dados. Sem dados a apagar (ou se a simulacao falhar) a gravacao segue como antes.
// Regra: docs/specs/limpeza-dados-ocultos-v1.md
(function (global) {
  "use strict";

  const ACTIONS_V1 = [
    "/settings/menu/process-additional-fields",
    "/settings/menu/process-fields",
    "/settings/menu/process-subsequent-fields"
  ];
  const CONFIRMED_FLAG_V1 = "purgeConfirmedV1";

  function isTargetForm_v1(form) {
    if (!form || !form.action) {
      return false;
    }
    try {
      return ACTIONS_V1.indexOf(new URL(form.action, global.location.href).pathname) !== -1;
    } catch (error) {
      return false;
    }
  }

  function buildMessage_v1(data) {
    const people = Number(data.affected_people) || 0;
    const records = Number(data.affected_records) || 0;
    const parts = [];
    if (people) {
      parts.push(people === 1 ? "1 utilizador" : people + " utilizadores");
    }
    if (records) {
      parts.push(records === 1 ? "1 registo" : records + " registos");
    }
    return "Esta alteração apaga dados de " + parts.join(" e ") +
      " (campos que deixam de estar visíveis). Não é possível anular. Continuar?";
  }

  async function confirmPurge_v1(form, submitter) {
    if (!isTargetForm_v1(form)) {
      return true;
    }
    let data = null;
    try {
      const body = new FormData(form);
      if (submitter && submitter.name) {
        body.append(submitter.name, submitter.value || "");
      }
      const url = new URL(form.action, global.location.href);
      url.searchParams.set("purge_preview", "1");
      const response = await fetch(url.toString(), {
        method: "POST",
        body: body,
        credentials: "same-origin",
        headers: { "Accept": "application/json" }
      });
      data = response.ok ? await response.json() : null;
    } catch (error) {
      data = null;
    }
    if (!data || (!Number(data.affected_people) && !Number(data.affected_records))) {
      return true;
    }
    const shell = global.AppGenesisProcessShell || {};
    if (typeof shell.createConfirmDialogController !== "function") {
      return global.confirm(buildMessage_v1(data));
    }
    return shell.createConfirmDialogController({
      title: "Apagar dados",
      message: buildMessage_v1(data),
      confirmLabel: "Continuar",
      cancelLabel: "Cancelar",
      danger: true
    });
  }

  // Envio nativo (form.submit / HTMLFormElement.prototype.submit.call): nao dispara o evento submit.
  const proto = global.HTMLFormElement && global.HTMLFormElement.prototype;
  if (proto && !proto.__appgenesisPurgeConfirmPatchedV1) {
    const previousSubmit = proto.submit;
    proto.submit = function submitWithPurgeConfirmV1() {
      const form = this;
      if (!isTargetForm_v1(form) || form.dataset[CONFIRMED_FLAG_V1] === "1") {
        delete form.dataset[CONFIRMED_FLAG_V1];
        return previousSubmit.call(form);
      }
      confirmPurge_v1(form, null).then(function (confirmed) {
        if (confirmed) {
          form.dataset[CONFIRMED_FLAG_V1] = "1";
          proto.submit.call(form);
        }
      });
      return undefined;
    };
    proto.__appgenesisPurgeConfirmPatchedV1 = true;
  }

  // Envio por botao/requestSubmit: corre depois dos handlers do formulario (fase de bolha no documento).
  global.document.addEventListener("submit", function (event) {
    const form = event.target;
    if (event.defaultPrevented || !isTargetForm_v1(form)) {
      return;
    }
    if (form.dataset[CONFIRMED_FLAG_V1] === "1") {
      delete form.dataset[CONFIRMED_FLAG_V1];
      return;
    }
    event.preventDefault();
    const submitter = event.submitter || null;
    confirmPurge_v1(form, submitter).then(function (confirmed) {
      if (!confirmed) {
        return;
      }
      if (submitter && submitter.name) {
        const hidden = global.document.createElement("input");
        hidden.type = "hidden";
        hidden.name = submitter.name;
        hidden.value = submitter.value || "";
        form.appendChild(hidden);
      }
      form.dataset[CONFIRMED_FLAG_V1] = "1";
      proto.submit.call(form);
    });
  });

  global.AppGenesisHiddenDataPurgeConfirmV1 = { confirmPurge: confirmPurge_v1 };
})(window);
