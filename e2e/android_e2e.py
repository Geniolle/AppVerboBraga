"""Prova o app num Android simulado, por adb. Grava imagens e um resumo em resultado/.

uso: android_e2e.py <apk de producao> <apk de demonstracao>
"""
import re
import subprocess
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

PROD, DEMO = sys.argv[1], sys.argv[2]
OUT = Path("resultado")
OUT.mkdir(exist_ok=True)
APP = "pt.appgenesis.teste"
MONTHS = "Janeiro Fevereiro Março Abril Maio Junho Julho Agosto Setembro Outubro Novembro Dezembro".split()
results, shots = [], [0]


def adb(*args, timeout=60, raw=False):
    done = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
    return done.stdout if raw else (done.stdout + done.stderr).decode(errors="replace")


def shot(name):
    shots[0] += 1
    (OUT / f"{shots[0]:02d}-{name}.png").write_bytes(adb("exec-out", "screencap", "-p", raw=True))


def nodes():
    for _ in range(20):
        adb("shell", "rm", "-f", "/sdcard/ui.xml")
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
        text = adb("exec-out", "cat", "/sdcard/ui.xml", raw=True).decode(errors="replace")
        if text.startswith("<?xml"):
            found = []
            for item in ET.fromstring(text).iter("node"):
                x1, y1, x2, y2 = map(int, re.findall(r"-?\d+", item.get("bounds")))
                if x2 > x1 and y2 > y1:
                    found.append({"text": item.get("text"), "desc": item.get("content-desc"), "cls": item.get("class"),
                                  "checked": item.get("checked"), "box": (x1, y1, x2, y2)})
            # Aviso do proprio simulador (o lancador, nao o app): carrega em "Wait" e volta a ler.
            if any("isn't responding" in (n["text"] or "") and "nesis" not in n["text"] for n in found):
                button = next((n for n in found if n["text"] == "Wait"), None)
                if button:
                    x1, y1, x2, y2 = button["box"]
                    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
                time.sleep(3)
                continue
            return found
        time.sleep(1)
    raise AssertionError("não consegui ler o ecrã")


def matches(label, items, part=False):
    def hit(value):
        value = value or ""
        return label in value if part else value == label
    return [n for n in items if hit(n["text"]) or hit(n["desc"])]


def wait(label, seconds=25, part=False):
    end = time.time() + seconds
    while True:
        items = nodes()
        hits = matches(label, items, part)
        if hits:
            return hits
        if time.time() > end:
            seen = [n["text"] or n["desc"] for n in items if n["text"] or n["desc"]]
            raise AssertionError(f"não apareceu «{label}». No ecrã: {seen[:40]}")
        time.sleep(1)


def gone(label, part=False):
    hits = matches(label, nodes(), part)
    assert not hits, f"«{label}» não devia aparecer"


def tap(label, part=False, seconds=15, scroll=True):
    for attempt in range(6):
        try:
            hit = max(wait(label, seconds if attempt == 0 else 2, part), key=lambda n: n["box"][1])
            break
        except AssertionError:
            if not scroll or attempt == 5:
                raise
            adb("shell", "input", "swipe", "540", "1500", "540", "800", "300")
            time.sleep(1)
    x1, y1, x2, y2 = hit["box"]
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(1.2)


def write(label, text):
    fields = [n for n in wait(label) if "EditText" in n["cls"]]
    assert fields, f"sem campo «{label}»"
    x1, y1, x2, y2 = fields[0]["box"]
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(1)
    adb("shell", "input", "text", text.replace(" ", "%s"))
    time.sleep(1)


def hide_keyboard():
    if "mInputShown=true" in adb("shell", "dumpsys", "input_method"):
        adb("shell", "input", "keyevent", "4")
        time.sleep(1)


def back():
    adb("shell", "input", "keyevent", "4")
    time.sleep(1.5)


def launch():
    adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")


def step(name, fn):
    try:
        fn()
        results.append(("OK", name, ""))
    except Exception as error:
        detail = str(error) if isinstance(error, AssertionError) else traceback.format_exc()
        results.append(("FALHOU", name, detail))
        try:
            shot("FALHOU-" + re.sub(r"[^a-z0-9]+", "-", name.lower())[:40])
        except Exception:
            pass
    print(*results[-1], flush=True)


def install(apk):
    adb("uninstall", APP)
    text = adb("install", "-r", apk, timeout=300)
    assert "Success" in text, text
    adb("logcat", "-c")


def no_crash():
    log = adb("logcat", "-d", "-v", "brief", "AndroidRuntime:E", "ReactNativeJS:E", "*:S")
    lines = [line for line in log.splitlines() if line and not line.startswith("-----")]
    assert not lines, "\n".join(lines[:30])
    assert adb("shell", "pidof", APP).strip(), "o app fechou-se"


def sign_in(email, password):
    write("Email", email)
    write("Palavra-passe", password)
    hide_keyboard()
    tap("Entrar")


# ---------------------------------------------------------------- APK verdadeiro
def prod_open():
    launch()
    wait("Entrar", 90)
    shot("apk-real-entrar")


def prod_reaches_server():
    # Conta inventada, uma so tentativa: basta o servidor recusar para provar a ligacao segura.
    sign_in("teste-app@exemplo.invalid", "nao-existe")
    time.sleep(6)
    text = " | ".join(n["text"] for n in nodes() if n["text"])
    shot("apk-real-resposta")
    (OUT / "resposta-producao.txt").write_text(text, encoding="utf-8")
    assert "internet" not in text.lower() and "ligação" not in text.lower(), text


adb("shell", "settings", "put", "global", "hide_error_dialogs", "1")
time.sleep(60)  # o simulador ainda se esta a arrumar

step("APK real: instala", lambda: install(PROD))
step("APK real: abre no ecrã de entrada", prod_open)
step("APK real: fala com o servidor de produção", prod_reaches_server)
step("APK real: não falha", no_crash)


# ---------------------------------------------------------------- demonstracao, com dados inventados
def demo_open():
    launch()
    wait("Entrar", 90)


def login_leader():
    write("Email", "tiago@exemplo.test")
    shot("teclado")
    write("Palavra-passe", "senha-forte-1")
    hide_keyboard()
    tap("Entrar")
    wait("Olá, Tiago", 40)
    wait("Para resolver", 20)
    time.sleep(2)
    shot("inicio")


def swipe(times=1):
    for _ in range(times):
        adb("shell", "input", "swipe", "540", "1700", "540", "600", "400")
        time.sleep(1.2)


def home_cards():
    order, seen = ["Para resolver", "Escalas por confirmar", "A seguir (14 dias)", "A minha equipa"], []
    for part in range(1, 8):
        for name in order:
            if name not in seen and matches(name, nodes()):
                seen.append(name)
        if part > 1:
            shot(f"inicio-parte-{part}")
        if len(seen) == len(order):
            break
        swipe()
    assert seen == order, f"ordem no ecrã: {seen}"
    adb("shell", "am", "force-stop", APP)
    launch()
    wait("Para resolver", 60)


def home_open():
    tap("Abrir Bruno Sales", part=True)
    wait("Editar", 20)
    shot("cartao-abre-registo")
    back()
    wait("Para resolver", 20)


def home_replace():
    tap("sugestão", part=True)
    wait("Decidir depois")
    shot("escolher-substituto")
    tap("Decidir depois")
    tap("Decidir depois", part=True)
    tap("sugestão", part=True)
    tap("Substituir e confirmar: Marta Reis")
    wait("Escala alterada.", 25, part=True)
    time.sleep(2)
    shot("ausencia-resolvida")


def open_menu(label):
    tap("Menu", seconds=20)
    tap(label)


def list_absences():
    open_menu("Ausências")
    wait("Novo registo")
    shot("ausencias")
    tap("Anteriores")
    time.sleep(2)
    shot("ausencias-anteriores")
    tap("A seguir")
    time.sleep(2)
    shot("ausencias-a-seguir")


def required():
    tap("Novo registo")
    wait("Gravar", 20)
    shot("formulario")
    tap("Gravar")
    time.sleep(1)
    wait("obrigat", part=True)
    shot("obrigatorio")


def fill():
    month = date.today().month % 12
    year = date.today().year + (1 if month == 0 else 0)
    tap("Data início: ", part=True)
    tap("Mês seguinte")
    shot("calendario")
    tap(f"15 de {MONTHS[month]} {year}")
    tap("Motivo: ", part=True)
    shot("escolher-motivo")
    tap("Outro")
    wait("Explique o motivo")
    write("Explique o motivo", "Apoio a um familiar")
    shot("campo-condicional-com-teclado")
    hide_keyboard()
    tap("Cultos em que falta: ", part=True)
    tap("Domingo de manhã")
    tap("Quarta à noite")
    shot("varias-escolhas")
    tap("Concluir")
    adb("shell", "input", "swipe", "540", "1500", "540", "700", "300")
    time.sleep(1)
    switch = next(n for n in wait("Já avisei o líder") if "Switch" in n["cls"])
    x1, y1, x2, y2 = switch["box"]
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(1)
    switch = next(n for n in wait("Já avisei o líder") if "Switch" in n["cls"])
    assert switch["checked"] == "true", "o interruptor não ligou"
    write("Hora", "0930")
    shot("hora-com-teclado")


def save():
    # Com o teclado aberto: o Gravar tem de se ver por cima dele.
    assert "mInputShown=true" in adb("shell", "dumpsys", "input_method"), "o teclado devia estar aberto"
    tap("Gravar", scroll=False)
    wait("Registo criado com sucesso.", 20)
    shot("criado")


def edit():
    tap("Outro", part=True)
    tap("Editar")
    wait("Gravar", 20)
    tap("Motivo: ", part=True)
    tap("Trabalho")
    time.sleep(2)
    back()
    wait("Sair sem gravar?")
    shot("sair-sem-gravar")
    tap("Cancelar")
    tap("Gravar")
    wait("Registo atualizado com sucesso.", 20)
    wait("Trabalho")
    wait("Sim")
    shot("editado")
    gone("Apoio a um familiar", part=True)


def remove():
    back()
    back()
    tap("Agenda", seconds=20)
    tap("Encontro de Natal", part=True)
    tap("Inativar")
    wait("Inativar este registo?")
    shot("inativar")
    tap("Inativar")
    wait("Registo inativo", 20)
    tap("Eliminar")
    wait("Eliminar este registo?")
    shot("eliminar")
    tap("Eliminar")
    time.sleep(4)
    gone("Encontro de Natal", part=True)
    shot("eliminado")


def songs():
    tap("Menu", seconds=20)
    shot("menu")
    tap("Músicas")
    wait("Repertório")
    shot("musicas")
    write("Pesquisar em Músicas", "07")
    time.sleep(3)
    wait("Cântico 07", part=True)
    gone("Cântico 08", part=True)
    shot("musicas-pesquisa")
    hide_keyboard()
    back()


def restart():
    adb("shell", "am", "force-stop", APP)
    time.sleep(2)
    launch()
    wait("Olá, Tiago", 60)


def offline():
    adb("shell", "svc", "wifi", "disable")
    adb("shell", "svc", "data", "disable")
    time.sleep(4)
    adb("shell", "am", "force-stop", APP)
    launch()
    time.sleep(25)
    shot("sem-internet")
    wait("Tentar de novo", 20)
    adb("shell", "svc", "wifi", "enable")
    adb("shell", "svc", "data", "enable")
    time.sleep(12)
    tap("Tentar de novo")
    wait("Olá, Tiago", 60)


def looks():
    adb("shell", "cmd", "uimode", "night", "yes")
    time.sleep(1)
    shot("escuro-1s")
    time.sleep(5)
    shot("escuro-6s")
    adb("shell", "am", "force-stop", APP)
    launch()
    wait("Olá, Tiago", 60)
    time.sleep(3)
    shot("escuro-aberto-de-novo")
    adb("shell", "cmd", "uimode", "night", "no")
    adb("shell", "settings", "put", "system", "font_scale", "1.3")
    time.sleep(4)
    wait("Olá, Tiago", 60)
    shot("letra-grande-inicio")
    open_menu("Ausências")
    tap("Novo registo")
    wait("Gravar", 20)
    shot("letra-grande-formulario")
    adb("shell", "settings", "put", "system", "font_scale", "1.0")
    time.sleep(4)


def sign_out():
    adb("shell", "am", "force-stop", APP)
    launch()
    wait("Olá, Tiago", 60)
    tap("A minha conta")
    wait("Aparelhos ligados")
    time.sleep(2)
    shot("conta")
    tap("Sair")
    wait("Entrar", 30)


def worker():
    sign_in("marta@exemplo.test", "senha-forte-1")
    wait("Escolha a entidade", 30)
    shot("escolher-entidade")
    tap("Comunidade Exemplo")
    wait("Olá, Marta", 40)
    time.sleep(3)
    shot("colaborador-inicio")
    wait("Minhas Escalas")
    tap("Confirmar: ", part=True)
    wait("Resposta guardada com sucesso.", 20)
    time.sleep(2)
    shot("colaborador-confirmou")
    tap("Não posso: ", part=True)
    wait("terá de escolher outra pessoa", part=True)
    shot("colaborador-nao-posso")
    tap("Cancelar")
    adb("shell", "am", "force-stop", APP)
    launch()
    wait("Olá, Marta", 60)
    tap("Minhas Escalas")
    time.sleep(3)
    shot("colaborador-escala")
    gone("Chegar vinte minutos", part=True)


step("Demonstração: instala", lambda: install(DEMO))
step("Abre", demo_open)
step("Líder entra e vê o Início", login_leader)
step("Início: cartões do site pela mesma ordem", home_cards)
step("Início: abre um registo do cartão", home_open)
step("Início: o líder escolhe quem substitui", home_replace)
step("Lista de Ausências", list_absences)
step("Avisa o obrigatório em falta", required)
step("Preenche data, lista, várias escolhas, hora e interruptor", fill)
step("Grava um registo novo", save)
step("Edita, com o botão Voltar do Android protegido", edit)
step("Inativa e elimina", remove)
step("Músicas: abas e pesquisa", songs)
step("Fecha e volta a abrir sem pedir a palavra-passe", restart)
step("Sem internet avisa e recupera", offline)
step("Modo escuro e letra grande", looks)
step("Conta e sair", sign_out)
step("Colaborador com duas entidades não vê a nota do líder", worker)
step("Não houve falhas do app", no_crash)

(OUT / "logcat.txt").write_text(adb("logcat", "-d", "-t", "1500"), encoding="utf-8")
summary = "\n".join(f"{state}: {name}" + (f"\n    {detail}" if detail else "") for state, name, detail in results)
(OUT / "resumo.txt").write_text(summary + "\n", encoding="utf-8")
print("\n" + summary)
sys.exit(any(state != "OK" for state, *_ in results))
