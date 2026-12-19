"""Reporte mensal de leitura. As origens são exportações privadas por entidade."""
import csv
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path


def money(raw):
    value = str(raw).replace("€", "").replace(" ", "").replace("\xa0", "")
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    amount = Decimal(value)
    if not amount.is_finite() or amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Montante inválido")
    return amount


def eur(amount):
    if amount is None:
        return "Por apurar"
    return f"{amount:,.2f}".translate(str.maketrans(",.", " .")).replace(".", ",") + " €"


def read(folder, name, columns):
    with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if not set(columns.split("|")).issubset(rows.fieldnames or []):
            raise ValueError(name)
        return [{k: v.strip() for k, v in row.items()} for row in rows]


def movement_date(raw):
    if "/" in raw:
        return datetime.strptime(raw, "%d/%m/%Y").date()
    return date.fromisoformat(raw)


def percent(part, total):
    return f"{100 * part / total:.2f}%".replace(".", ",") if total else "—"


# (1) Normalização da CONTAORDEM e ligação ao extrato
def build(folder: Path, selected: str):
    rows = read(folder, "CONTAORDEM", "DATA MOV.|TIPO|IMPORTÂNCIA|STATUS|ID_INTERNO|PLANO DE CONTA")
    extracts = {}
    if (folder / "T_EXTRATO.csv").exists():
        for item in read(folder, "T_EXTRATO", "ID_INTERNO|IMPORTÂNCIA"):
            key = item["ID_INTERNO"]
            if key:
                extracts[key] = money(item["IMPORTÂNCIA"]) if key not in extracts else None
    ids = Counter(r["ID_INTERNO"] for r in rows if r["ID_INTERNO"])
    periods = {}
    for r in rows:
        day = movement_date(r["DATA MOV."])
        key, kind = r["ID_INTERNO"], r["TIPO"].upper()
        value = None
        if kind == "MVV":
            value = extracts.get(key) if key else None
        elif kind in ("ENTRADA", "SAÍDA", "SAIDA"):
            value = abs(money(r["IMPORTÂNCIA"])) * (1 if kind == "ENTRADA" else -1)
        issues = []
        if not key:
            issues.append("Sem identificador")
        elif ids[key] > 1:
            issues.append("ID repetido")
        if value is None:
            issues.append("Verificar extrato ou tipo")
        valid = r["STATUS"].upper() == "VALIDADO"
        if not valid:
            issues.append("Por validar")
        periods.setdefault(day.strftime("%Y-%m"), []).append(
            dict(day=day, key=key, plan=r["PLANO DE CONTA"], value=value, valid=valid, issues=issues)
        )
    months = sorted(periods, reverse=True)
    if not months:
        return None
    month = selected or months[0]
    if month not in periods:
        raise ValueError("Período indisponível")
    records = periods[month]
    pending = sorted((r for r in records if r["issues"]), key=lambda r: abs(r["value"] or 0), reverse=True)

    def totals(items):
        values = [r["value"] for r in items]
        if None in values:
            return [None] * 3
        return [sum(v for v in values if v > 0), -sum(v for v in values if v < 0), sum(values)]

    valid = [r for r in records if r["valid"]]
    all_values = totals(records)
    confirmed = totals(valid)
    unverified = totals([r for r in records if not r["valid"]])
    volume = percent(confirmed[0] + confirmed[1], all_values[0] + all_values[1]) if None not in all_values else "Por apurar"
    history = [(m, totals(periods[m])) for m in months if m <= month][:12]

    # (2) Compromissos e disponibilidade
    costs = []
    if (folder / "compromissos.csv").exists():
        plans = set()
        for row in read(folder, "compromissos", "mes|plano|previsto|vencimento"):
            if row["mes"] != month:
                continue
            plan = row["plano"]
            expected = money(row["previsto"])
            due = date.fromisoformat(row["vencimento"])
            if not plan or plan in plans or expected <= 0:
                raise ValueError("Plano inválido ou repetido")
            plans.add(plan)
            matched = [r for r in records if r["plan"] == plan]
            paid = -sum(r["value"] for r in matched if not r["issues"] and r["value"] < 0)
            missing = max(0, expected - paid)
            state = "Pago" if paid == expected else "Divergente" if paid > expected else "Parcial" if paid else "A vencer"
            if missing and due < date.today():
                state = "Parcial vencido" if paid else "Vencido"
            if any(r["issues"] or r["value"] >= 0 for r in matched):
                state = "Por confirmar"
            costs.append((plan, due, expected, paid, missing, state))

    available = autonomy = coverage = None
    if (folder / "posicao.csv").exists() and costs and not pending and all(
        c[-1] not in ("Divergente", "Por confirmar") for c in costs
    ):
        positions = [r for r in read(folder, "posicao", "mes|saldo_final|reservas|outros_compromissos|media_essencial|recorrente") if r["mes"] == month]
        if positions:
            pos, = positions
            reserve, other, essential, recurring = (money(pos[k]) for k in ("reservas", "outros_compromissos", "media_essencial", "recorrente"))
            if min(reserve, other, essential, recurring) < 0 or recurring > all_values[0]:
                raise ValueError("Posição inválida")
            available = money(pos["saldo_final"]) - reserve - other - sum(c[4] for c in costs)
            autonomy = f"{max(available, 0) / essential:.1f}".replace(".", ",") if essential else None
            coverage = percent(recurring, sum(c[2] for c in costs))
    return dict(month=month, months=months, count=len(records), pending=pending, costs=costs,
                valid=len(valid), quantity=percent(len(valid), len(records)), volume=volume,
                totals=list(zip(("Entradas", "Saídas", "Resultado do mês"), confirmed, unverified, all_values)),
                history=history, eur=eur, available=available, autonomy=autonomy, coverage=coverage,
                updated=datetime.fromtimestamp((folder / "CONTAORDEM.csv").stat().st_mtime).strftime("%d/%m/%Y %H:%M"))
