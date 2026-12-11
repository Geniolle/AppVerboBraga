"""Lê a aba AppAgendaDepartamentos e devolve os EVENTOS do mês atual com data >= hoje.

Uso: python eventos_do_mes.py
Variáveis de ambiente:
  AGENDA_SPREADSHEET_ID   id do Google Sheet
  AGENDA_SHEET_NAME       aba (default AppAgendaDepartamentos)
  GOOGLE_SERVICE_ACCOUNT_FILE  caminho do JSON da conta de serviço (fora do repo)
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

COL_TIPO = "TIPO DE AGENDAMENTO"
COL_DATA = "DATA DO AGENDAMENTO"
COL_ORGANIZADOR = "ORGANIZADOR"
# Organizadores (sem espaços, maiúsculas) cuja próxima data de EVENTO sai no JSON público.
ORGANIZADORES_DESTAQUE = ("D.CENTRODECURA",)
TIPO_EVENTO = "EVENTO"
# Só estes campos vão para o JSON público (sem IDUSER, morada).
CAMPOS_PUBLICOS = ("TÍTULO DA AGENDA", "DATA DO AGENDAMENTO", "HORA DE INÍCIO", "HORA DE FIM", "LOCALIZAÇÃO", "DETALHES DO AGENDAMENTO", "ID_DA_IMAGEM")
SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
SCOPES_DRIVE = ["https://www.googleapis.com/auth/drive.readonly"]


def parse_data(valor: str) -> date | None:
    """Aceita dd/mm/aaaa (formato da folha)."""
    try:
        return datetime.strptime(valor.strip(), "%d/%m/%Y").date()
    except (ValueError, AttributeError):
        return None


def filtrar_eventos_do_mes(linhas: list[list[str]], hoje: date) -> list[dict]:
    """linhas[0] é o cabeçalho; devolve eventos do mês de `hoje` com data >= `hoje`."""
    if not linhas:
        return []
    cabecalho = [c.strip() for c in linhas[0]]
    i_tipo = cabecalho.index(COL_TIPO)
    i_data = cabecalho.index(COL_DATA)

    proximo_mes = (hoje.replace(day=1) + timedelta(days=32)).replace(day=1)
    meses_validos = {(hoje.year, hoje.month), (proximo_mes.year, proximo_mes.month)}

    resultado = []
    for linha in linhas[1:]:
        if len(linha) <= max(i_tipo, i_data):
            continue
        if linha[i_tipo].strip().upper() != TIPO_EVENTO:
            continue
        data = parse_data(linha[i_data])
        if data is None or (data.year, data.month) not in meses_validos or data < hoje:
            continue
        linha_dict = dict(zip(cabecalho, linha))
        resultado.append({c: linha_dict.get(c, "") for c in CAMPOS_PUBLICOS} | {"data": data.isoformat()})
    return sorted(resultado, key=lambda r: r["data"])


def normalizar_organizador(valor: str) -> str:
    """'D. CENTRO DE CURA' e 'D. CENTRODECURA' dão o mesmo valor."""
    return "".join((valor or "").split()).upper()


def proximas_por_organizador(linhas: list[list[str]], hoje: date) -> dict[str, dict]:
    """Para cada organizador em ORGANIZADORES_DESTAQUE, o EVENTO mais próximo com data >= `hoje`.

    Só datas e horas: o título e os detalhes podem ser internos (reuniões, testes).
    """
    if not linhas:
        return {}
    cabecalho = [c.strip() for c in linhas[0]]
    indice = {nome: i for i, nome in enumerate(cabecalho)}
    i_org = cabecalho.index(COL_ORGANIZADOR)
    i_data = cabecalho.index(COL_DATA)

    def campo(linha: list[str], nome: str) -> str:
        i = indice.get(nome)
        return linha[i].strip() if i is not None and i < len(linha) else ""

    resultado: dict[str, dict] = {}
    for linha in linhas[1:]:
        if len(linha) <= max(i_org, i_data):
            continue
        organizador = normalizar_organizador(linha[i_org])
        if organizador not in ORGANIZADORES_DESTAQUE or campo(linha, COL_TIPO).upper() != TIPO_EVENTO:
            continue
        data = parse_data(linha[i_data])
        if data is None or data < hoje:
            continue
        atual = resultado.get(organizador)
        if atual is not None and atual["data"] <= data.isoformat():
            continue
        fim = parse_data(campo(linha, "DATA FIM"))
        resultado[organizador] = {
            "data": data.isoformat(),
            "data_fim": fim.isoformat() if fim and fim >= data else data.isoformat(),
            "hora_inicio": campo(linha, "HORA DE INÍCIO")[:5],
            "hora_fim": campo(linha, "HORA DE FIM")[:5],
        }
    return resultado


def ler_linhas_da_folha() -> list[list[str]]:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"], scopes=SCOPES
    )
    servico = build("sheets", "v4", credentials=creds, cache_discovery=False)
    aba = os.environ.get("AGENDA_SHEET_NAME", "AppAgendaDepartamentos")
    resposta = (
        servico.spreadsheets()
        .values()
        .get(spreadsheetId=os.environ["AGENDA_SPREADSHEET_ID"], range=f"'{aba}'!A:ZZ")
        .execute()
    )
    return resposta.get("values", [])


def mapa_imagens_da_pasta(pasta_id: str) -> dict[str, str]:
    """Nome do ficheiro -> URL pública (lh3) para as imagens da pasta do Drive."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"], scopes=SCOPES_DRIVE
    )
    servico = build("drive", "v3", credentials=creds, cache_discovery=False)
    mapa: dict[str, str] = {}
    token = None
    while True:
        resposta = (
            servico.files()
            .list(
                q=f"'{pasta_id}' in parents and trashed = false",
                fields="nextPageToken, files(id, name)",
                pageSize=1000,
                pageToken=token,
            )
            .execute()
        )
        for ficheiro in resposta.get("files", []):
            mapa.setdefault(ficheiro["name"], f"https://lh3.googleusercontent.com/d/{ficheiro['id']}")
        token = resposta.get("nextPageToken")
        if not token:
            return mapa


def anexar_imagens(eventos: list[dict], mapa: dict[str, str]) -> None:
    """Põe imagem_url em cada evento e retira o caminho interno do Drive."""
    for evento in eventos:
        nome = evento.pop("ID_DA_IMAGEM", "").split("/")[-1]
        evento["imagem_url"] = mapa.get(nome, "")


def escrever_json_atomico(destino: Path, eventos: list[dict], proximas: dict[str, dict] | None = None) -> None:
    """Escreve num temporário e substitui; nunca deixa ficheiro meio escrito."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(destino.suffix + ".tmp")
    payload = {"atualizado_em": date.today().isoformat(), "eventos": eventos, "proximas_por_organizador": proximas or {}}
    temporario.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(temporario, destino)


if __name__ == "__main__":
    destino = Path(os.environ.get("AGENDA_OUTPUT_FILE", "eventos.json"))
    try:
        linhas = ler_linhas_da_folha()
        eventos = filtrar_eventos_do_mes(linhas, date.today())
        proximas = proximas_por_organizador(linhas, date.today())
    except Exception as erro:  # mantém o último ficheiro bom
        print(f"erro: {type(erro).__name__}; ficheiro anterior mantido", flush=True)
        raise SystemExit(1)
    try:  # sem imagens os eventos continuam a sair
        mapa = mapa_imagens_da_pasta(os.environ["AGENDA_IMAGENS_FOLDER_ID"])
    except Exception as erro:
        print(f"aviso: imagens não lidas ({type(erro).__name__})", flush=True)
        mapa = {}
    anexar_imagens(eventos, mapa)
    escrever_json_atomico(destino, eventos, proximas)
    print(f"ok: {len(eventos)} eventos -> {destino}", flush=True)
