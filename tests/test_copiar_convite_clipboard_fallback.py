"""Copiar link de convite: se navigator.clipboard recusar, tenta execCommand('copy') antes de mostrar 'Falhou'."""

import subprocess
from pathlib import Path

JS = Path("static/js/new_user/11_admin_users.js").read_text(encoding="utf-8")


def _copy_body() -> str:
    return JS.split("function setupGeneratedInviteLinkCopy() {", 1)[1].split("\n}\n", 1)[0]


def _run(clipboard_ok: bool, exec_ok: bool) -> str:
    script = (
        """
const btn = { textContent: "Copiar", getAttribute: () => "generated-invite-link-link", addEventListener(t, fn) { this.fn = fn; } };
const input = { value: "https://x/login?mode=signup", removeAttribute() {}, setAttribute() {}, select() {} };
const document = {
  getElementById: (id) => (id === "generated-invite-link-copy-btn" ? btn : input),
  execCommand: () => """
        + ("true" if exec_ok else "false")
        + """,
};
const navigator = { clipboard: { writeText: async () => { if (!"""
        + ("true" if clipboard_ok else "false")
        + """) throw new Error("Write permission denied"); } } };
const window = { setTimeout: () => 0 };
function setupGeneratedInviteLinkCopy() {"""
        + _copy_body()
        + """
}
setupGeneratedInviteLinkCopy();
(async () => {
  await btn.fn();
  process.stdout.write(btn.textContent);
})();
"""
    )
    return subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout


def test_clipboard_ok_mostra_copiado():
    assert _run(clipboard_ok=True, exec_ok=True) == "Copiado"


def test_clipboard_recusado_usa_execcommand():
    assert _run(clipboard_ok=False, exec_ok=True) == "Copiado"


def test_clipboard_e_execcommand_falham_mostra_falhou():
    assert _run(clipboard_ok=False, exec_ok=False) == "Falhou"


def test_js_valido_para_node():
    subprocess.run(["node", "--check", "static/js/new_user/11_admin_users.js"], check=True)
