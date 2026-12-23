"""Executar no ambiente existente do Tesouraria-SOMA, fora do servidor web."""
import argparse
import csv
import os
from pathlib import Path
import sys
import tempfile

from dotenv import load_dotenv
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from appgenesis.modules.treasury.report import build as report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--destino", type=Path, help="Diretório privado novo. Sem destino apenas valida.")
    args = parser.parse_args()
    load_dotenv(Path.cwd() / ".env")
    credentials = Credentials.from_service_account_file(
        os.environ["SHEETS_SERVICE_ACCOUNT_PATH"],
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    client = build("sheets", "v4", credentials=credentials)
    columns = {
        "CONTAORDEM": ["DATA MOV.", "TIPO", "IMPORTÂNCIA", "STATUS", "ID_INTERNO", "PLANO DE CONTA"],
        "T_EXTRATO": ["ID_INTERNO", "IMPORTÂNCIA"],
    }
    tables = client.spreadsheets().values().batchGet(
        spreadsheetId=os.environ["SHEETS_SPREADSHEET_ID"],
        ranges=[f"'{name}'!A:AZ" for name in columns],
        valueRenderOption="FORMATTED_VALUE",
    ).execute()["valueRanges"]
    dest = args.destino
    with tempfile.TemporaryDirectory(dir=dest.parent if dest else None) as tmp:
        folder = Path(tmp) / "snapshot"
        folder.mkdir(mode=0o700)
        for (name, keys), table in zip(columns.items(), tables, strict=True):
            rows = iter(table["values"])
            headers = [str(h).strip() for h in next(rows)]
            indices = [headers.index(k) for k in keys]
            with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(keys)
                for row in rows:
                    values = [row[i] if i < len(row) else "" for i in indices]
                    if any(values):
                        writer.writerow(values)
        result = report(folder, "")
        if not result:
            raise ValueError("Sem movimentos")
        if dest:
            if dest.exists():
                raise FileExistsError("Destino já utilizado")
            folder.rename(dest)
        print("Exportação validada." if dest else "Leitura e cálculo validados. Sem exportação permanente.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Falha na leitura ou validação: {type(exc).__name__}")
