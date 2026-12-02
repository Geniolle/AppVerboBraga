"""Catalogo de icones do menu lateral (Lucide, ISC). Paths SVG copiados; ver sugerir_icone_por_tema."""

import re
import unicodedata

from markupsafe import Markup

ICON_CATALOG: dict[str, dict[str, object]] = {
    "baby": {
        "label": "Infantil",
        "keywords": ['infantil', 'crianca', 'criancas', 'kids', 'bercario'],
        "svg": '<path d="M9 12h.01" /> <path d="M15 12h.01" /> <path d="M10 16c.5.3 1.2.5 2 .5s1.5-.2 2-.5" /> <path d="M19 6.3a9 9 0 0 1 1.8 3.9 2 2 0 0 1 0 3.6 9 9 0 0 1-17.6 0 2 2 0 0 1 0-3.6A9 9 0 0 1 12 3c2 0 3.5 1.1 3.5 2.5s-.9 2.5-2 2.5c-.8 0-1.5-.4-1.5-1" />',
    },
    "music": {
        "label": "Música",
        "keywords": ['musica', 'louvor', 'ensaio', 'canto', 'cantor'],
        "svg": '<path d="M9 18V5l12-2v13" /> <circle cx="6" cy="18" r="3" /> <circle cx="18" cy="16" r="3" />',
    },
    "church": {
        "label": "Igreja",
        "keywords": ['igreja', 'culto', 'templo', 'comunhao'],
        "svg": '<path d="M10 9h4" /> <path d="M12 7v5" /> <path d="M14 22v-4a2 2 0 0 0-4 0v4" /> <path d="M18 22V5.618a1 1 0 0 0-.553-.894l-4.553-2.277a2 2 0 0 0-1.788 0L6.553 4.724A1 1 0 0 0 6 5.618V22" /> <path d="m18 7 3.447 1.724a1 1 0 0 1 .553.894V20a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9.618a1 1 0 0 1 .553-.894L6 7" />',
    },
    "calendar-days": {
        "label": "Calendário",
        "keywords": ['agenda', 'evento', 'calendario', 'reuniao'],
        "svg": '<path d="M8 2v4" /> <path d="M16 2v4" /> <rect width="18" height="18" x="3" y="4" rx="2" /> <path d="M3 10h18" /> <path d="M8 14h.01" /> <path d="M12 14h.01" /> <path d="M16 14h.01" /> <path d="M8 18h.01" /> <path d="M12 18h.01" /> <path d="M16 18h.01" />',
    },
    "file-text": {
        "label": "Relatório",
        "keywords": ['relatorio', 'reporte', 'report'],
        "svg": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z" /> <path d="M14 2v4a2 2 0 0 0 2 2h4" /> <path d="M10 9H8" /> <path d="M16 13H8" /> <path d="M16 17H8" />',
    },
    "chart-bar": {
        "label": "Estatísticas",
        "keywords": ['estatistica', 'indicador', 'dashboard', 'grafico'],
        "svg": '<path d="M3 3v16a2 2 0 0 0 2 2h16" /> <path d="M7 16h8" /> <path d="M7 11h12" /> <path d="M7 6h3" />',
    },
    "users": {
        "label": "Pessoas",
        "keywords": ['membresia', 'membro', 'pessoas', 'utilizador', 'lideranca'],
        "svg": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /> <circle cx="9" cy="7" r="4" /> <path d="M22 21v-2a4 4 0 0 0-3-3.87" /> <path d="M16 3.13a4 4 0 0 1 0 7.75" />',
    },
    "wallet": {
        "label": "Finanças",
        "keywords": ['tesouraria', 'entrada', 'saida', 'financeiro', 'dinheiro'],
        "svg": '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1" /> <path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4" />',
    },
    "heart-handshake": {
        "label": "Doação",
        "keywords": ['doacao', 'dizimo', 'oferta'],
        "svg": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z" /> <path d="M12 5 9.04 7.96a2.17 2.17 0 0 0 0 3.08c.82.82 2.13.85 3 .07l2.07-1.9a2.82 2.82 0 0 1 3.79 0l2.96 2.66" /> <path d="m18 15-2-2" /> <path d="m15 18-2-2" />',
    },
    "book-open": {
        "label": "Ensino",
        "keywords": ['escola', 'estudo', 'ensino', 'biblia', 'formacao'],
        "svg": '<path d="M12 7v14" /> <path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z" />',
    },
    "megaphone": {
        "label": "Comunicação",
        "keywords": ['comunicacao', 'anuncio', 'divulgacao'],
        "svg": '<path d="m3 11 18-5v12L3 14v-3z" /> <path d="M11.6 16.8a3 3 0 1 1-5.8-1.6" />',
    },
    "hand-heart": {
        "label": "Voluntariado",
        "keywords": ['voluntario', 'servico', 'ministerio', 'oracao'],
        "svg": '<path d="M11 14h2a2 2 0 1 0 0-4h-3c-.6 0-1.1.2-1.4.6L3 16" /> <path d="m7 20 1.6-1.4c.3-.4.8-.6 1.4-.6h4c1.1 0 2.1-.4 2.8-1.2l4.6-4.4a2 2 0 0 0-2.75-2.91l-4.2 3.9" /> <path d="m2 15 6 6" /> <path d="M19.5 8.5c.7-.7 1.5-1.6 1.5-2.7A2.73 2.73 0 0 0 16 4a2.78 2.78 0 0 0-5 1.8c0 1.2.8 2 1.5 2.8L16 12Z" />',
    },
    "package": {
        "label": "Stock",
        "keywords": ['stock', 'inventario', 'material', 'equipamento'],
        "svg": '<path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z" /> <path d="M12 22V12" /> <path d="m3.3 7 7.703 4.734a2 2 0 0 0 1.994 0L20.7 7" /> <path d="m7.5 4.27 9 5.15" />',
    },
    "clipboard-check": {
        "label": "Presença",
        "keywords": ['frequencia', 'presenca', 'checklist', 'tarefa'],
        "svg": '<rect width="8" height="4" x="8" y="2" rx="1" ry="1" /> <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" /> <path d="m9 14 2 2 4-4" />',
    },
    "settings": {
        "label": "Configuração",
        "keywords": ['configuracao', 'definicao', 'sistema'],
        "svg": '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" /> <circle cx="12" cy="12" r="3" />',
    },
    "message-circle": {
        "label": "Mensagens",
        "keywords": ['mensagem', 'chat', 'whatsapp'],
        "svg": '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z" />',
    },
    "user-round": {
        "label": "Perfil",
        "keywords": ['perfil', 'conta'],
        "svg": '<circle cx="12" cy="8" r="5" /> <path d="M20 21a8 8 0 0 0-16 0" />',
    },
    "house": {
        "label": "Casa",
        "keywords": ['casa', 'lar'],
        "svg": '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8" /> <path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />',
    },
}


def _normalize(text: str) -> str:
    base = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9 ]", " ", base.lower())


def sidebar_icon_custom_svg(icon_key: str | None) -> Markup | None:
    entry = ICON_CATALOG.get(str(icon_key or "").strip())
    if not entry:
        return None
    return Markup(
        '<svg class="sidebar-icon-svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
        + str(entry["svg"]) + "</svg>"
    )


def sugerir_icone_por_tema(label: str) -> str:
    """Chave do icone cujo tema bate com o nome do menu (primeira palavra-chave encontrada), ou "" se nenhum."""
    text = _normalize(label)
    for key, entry in ICON_CATALOG.items():
        if any(kw in text for kw in entry["keywords"]):
            return key
    return ""
