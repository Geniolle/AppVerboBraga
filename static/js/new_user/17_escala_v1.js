// Escala de trabalho, fase 1 (docs/specs/escala-v1.md): painel do menu Escala.
// Escolhe departamento, ano e mês e mostra as datas de culto da entidade. Não grava nada.
// O servidor é a fonte: departamentos em /api/escala/opcoes e datas em /api/escala/datas.

// ###################################################################################
// (1) ESTADO E CONSTANTES DO PAINEL
// ###################################################################################
const ESCALA_MENU_KEY_V1 = "escala";
const ESCALA_PANEL_ID_V1 = "escala-panel-v1";
const ESCALA_MESES_V1 = [
  "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
  "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
];
let escalaOpcoesCarregadasV1 = false;

// ###################################################################################
// (2) CONSTRUÇÃO DO PAINEL (uma vez por página)
// ###################################################################################
function escalaCriarElementoV1(tag, attrs = {}, texto = "") {
  const el = document.createElement(tag);
  Object.entries(attrs).forEach(([nome, valor]) => el.setAttribute(nome, valor));
  if (texto) {
    el.textContent = texto;
  }
  return el;
}

function escalaGarantirPainelV1() {
  let painel = document.getElementById(ESCALA_PANEL_ID_V1);
  if (painel) {
    return painel;
  }
  const cartao = document.getElementById("dynamic-process-card");
  if (!cartao) {
    return null;
  }
  painel = escalaCriarElementoV1("div", { id: ESCALA_PANEL_ID_V1, class: "escala-panel-v1", hidden: "" });

  const linha = escalaCriarElementoV1("div", { class: "escala-panel-linha-v1" });
  const campoDepartamento = escalaCriarElementoV1("label", { class: "escala-panel-campo-v1" }, "Departamento");
  const selectDepartamento = escalaCriarElementoV1("select", { id: "escala-departamento-v1", name: "department_id" });
  campoDepartamento.appendChild(selectDepartamento);

  const campoAno = escalaCriarElementoV1("label", { class: "escala-panel-campo-v1" }, "Ano");
  campoAno.appendChild(escalaCriarElementoV1("input", {
    id: "escala-ano-v1", name: "year", type: "number", min: "2000", max: "2100",
    value: String(new Date().getFullYear()),
  }));

  const campoMes = escalaCriarElementoV1("label", { class: "escala-panel-campo-v1" }, "Mês");
  const selectMes = escalaCriarElementoV1("select", { id: "escala-mes-v1", name: "month" });
  ESCALA_MESES_V1.forEach((nome, indice) => {
    const opcao = escalaCriarElementoV1("option", { value: String(indice + 1) }, nome);
    if (indice === new Date().getMonth()) {
      opcao.selected = true;
    }
    selectMes.appendChild(opcao);
  });
  campoMes.appendChild(selectMes);

  const botao = escalaCriarElementoV1("button", { type: "button", class: "escala-panel-consultar-v1" }, "Ver datas");
  botao.addEventListener("click", escalaConsultarDatasV1);

  linha.append(campoDepartamento, campoAno, campoMes, botao);
  const mensagem = escalaCriarElementoV1("p", { id: "escala-mensagem-v1", class: "escala-panel-mensagem-v1", role: "status" });
  const resultado = escalaCriarElementoV1("div", { id: "escala-resultado-v1" });
  painel.append(linha, mensagem, resultado);

  const cabecalho = cartao.querySelector(".profile-card-header");
  if (cabecalho) {
    cabecalho.insertAdjacentElement("afterend", painel);
  } else {
    cartao.prepend(painel);
  }
  return painel;
}

// ###################################################################################
// (3) DEPARTAMENTOS E CONSULTA
// ###################################################################################
function escalaMostrarMensagemV1(texto) {
  const el = document.getElementById("escala-mensagem-v1");
  if (el) {
    el.textContent = texto || "";
  }
}

async function escalaCarregarOpcoesV1() {
  if (escalaOpcoesCarregadasV1) {
    return;
  }
  const select = document.getElementById("escala-departamento-v1");
  try {
    const resposta = await fetch("/api/escala/opcoes", { headers: { Accept: "application/json" } });
    if (!resposta.ok) {
      escalaMostrarMensagemV1("Não tem acesso ao menu Escala.");
      return;
    }
    const dados = await resposta.json();
    select.textContent = "";
    (dados.departamentos || []).forEach((dep) => {
      select.appendChild(escalaCriarElementoV1("option", { value: String(dep.id) }, dep.nome));
    });
    if (!select.options.length) {
      escalaMostrarMensagemV1("Não tem departamentos disponíveis para a Escala.");
      return;
    }
    escalaOpcoesCarregadasV1 = true;
  } catch (erro) {
    escalaMostrarMensagemV1("Não foi possível carregar os departamentos.");
  }
}

async function escalaConsultarDatasV1() {
  const departamento = document.getElementById("escala-departamento-v1");
  const ano = document.getElementById("escala-ano-v1");
  const mes = document.getElementById("escala-mes-v1");
  const resultado = document.getElementById("escala-resultado-v1");
  resultado.textContent = "";
  if (!departamento || !departamento.value) {
    escalaMostrarMensagemV1("Escolha um departamento.");
    return;
  }
  const parametros = new URLSearchParams({
    department_id: departamento.value,
    year: ano.value,
    month: mes.value,
  });
  try {
    const resposta = await fetch(`/api/escala/datas?${parametros.toString()}`, {
      headers: { Accept: "application/json" },
    });
    if (!resposta.ok) {
      escalaMostrarMensagemV1(resposta.status === 403 ? "Sem acesso a este departamento." : "Verifique o ano e o mês.");
      return;
    }
    const dados = await resposta.json();
    escalaMostrarMensagemV1(dados.mensagem || "");
    if (!dados.datas.length) {
      return;
    }
    const tabela = escalaCriarElementoV1("table", { class: "escala-panel-tabela-v1" });
    const cabeca = escalaCriarElementoV1("tr");
    ["Data", "Dia da semana"].forEach((titulo) => cabeca.appendChild(escalaCriarElementoV1("th", {}, titulo)));
    tabela.appendChild(escalaCriarElementoV1("thead")).appendChild(cabeca);
    const corpo = escalaCriarElementoV1("tbody");
    dados.datas.forEach((item) => {
      const linha = escalaCriarElementoV1("tr");
      linha.appendChild(escalaCriarElementoV1("td", {}, item.data_formatada));
      linha.appendChild(escalaCriarElementoV1("td", {}, item.dia_semana));
      corpo.appendChild(linha);
    });
    tabela.appendChild(corpo);
    resultado.appendChild(tabela);
  } catch (erro) {
    escalaMostrarMensagemV1("Não foi possível consultar as datas.");
  }
}

// ###################################################################################
// (4) MOSTRAR O PAINEL SÓ NO MENU ESCALA
// ###################################################################################
// Chamado quando o menu ativo muda (10_runtime_wiring.js). No menu Escala esconde a lista genérica
// do processo e o botão Editar (a Escala não grava registos nesta fase).
function escalaPanelSyncV1(menuKey) {
  const cartao = document.getElementById("dynamic-process-card");
  const ativo = String(menuKey || "").trim().toLowerCase() === ESCALA_MENU_KEY_V1;
  const painel = ativo ? escalaGarantirPainelV1() : document.getElementById(ESCALA_PANEL_ID_V1);
  if (!cartao || !painel) {
    return;
  }
  Array.from(cartao.children).forEach((filho) => {
    if (filho.classList.contains("profile-card-header") || filho === painel) {
      return;
    }
    if (ativo && !filho.hidden) {
      filho.hidden = true;
      filho.dataset.escalaOculto = "1";
    } else if (!ativo && filho.dataset.escalaOculto === "1") {
      filho.hidden = false;
      delete filho.dataset.escalaOculto;
    }
  });
  const editar = document.getElementById("dynamic-process-edit-toggle");
  if (editar) {
    // O CSS define display com !important no botao: so setProperty com "important" o esconde.
    if (ativo) {
      editar.style.setProperty("display", "none", "important");
    } else {
      editar.style.removeProperty("display");
    }
  }
  painel.hidden = !ativo;
  if (ativo) {
    // Abrir a pagina com ?menu=escala deixa o cartao escondido pelo servidor (alvo inicial diferente).
    if (cartao.style.display === "none") {
      cartao.style.removeProperty("display");
    }
    escalaCarregarOpcoesV1();
  }
}

window.escalaPanelSyncV1 = escalaPanelSyncV1;

// Abrir /users/new?menu=escala diretamente nao passa por setActiveMenuKey: sincroniza no arranque.
document.addEventListener("DOMContentLoaded", () => {
  const menuDaUrl = new URLSearchParams(window.location.search).get("menu");
  if (menuDaUrl) {
    escalaPanelSyncV1(menuDaUrl);
  }
});
