from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from appgenesis.web.templates import templates

router = APIRouter()

_VAZIO = {"atualizado_em": None, "eventos": []}
_cache: dict = {"mtime": None, "dados": _VAZIO}

# Departamentos da landing. Páginas fixas no código: alterar aqui e fazer deploy.
# "imagem" (ficheiro em static/img) tem prioridade sobre "svg" (caminho d de um ícone).
DEPARTAMENTOS = [
    {
        "slug": "centro-de-cura",
        "nome": "Centro de Cura",
        # Próxima data vem da agenda (coluna ORGANIZADOR, sem espaços); ver scripts/agenda.
        "organizador_agenda": "D.CENTRODECURA",
        "imagem": "/static/img/icon-centro-de-cura.png",
        "resumo": "Ensinar · Acreditar · Orar · Curar.",
        "descricao": [
            "O Centro de Cura Rhema acolhe homens e mulheres com todo o tipo de enfermidades, com o propósito de ensinar que a vontade do Senhor é manifestar a cura conquistada por Jesus Cristo.",
            "Ao longo de cada edição, os participantes ouvem ensinamentos da Palavra de Deus, recebem aconselhamento pessoal e, no último dia, recebem oração com imposição de mãos.",
            "São muitos os testemunhos de curas e milagres em cada edição do Centro de Cura Rhema. Afinal, «não há impossíveis para o Senhor em nenhuma das Suas promessas».",
        ],
        "acoes": [
            {"texto": "Inscrição", "url": "https://forms.gle/qVLuDgFuJf8znRfg7", "principal": True},
            {"texto": "WhatsApp", "url": "https://api.whatsapp.com/send/?phone=351913489133&text=Ola.+Quero+participar+da+proxima+edi%C3%A7%C3%A3o+do+centro+de+cura.+Como+devo+fazer%3F&type=phone_number&app_absent=0", "principal": False},
            {"texto": "Ver trailer", "url": "https://www.youtube.com/watch?v=dfpbPAMCMzU", "principal": False},
        ],
        "fotos": [],
        "noticias": [
            {"titulo": "Aula - Amor Curador de Deus", "texto": "Deus é bom e deseja curar-te. A Palavra de Deus é um remédio infalível, e Jesus, o restaurador, torna a cura nossa.", "url": "#", "imagem": "/static/img/noticias/aula-amor-curador-de-deus.jpg"},
            {"titulo": "Aula - Somos Curados em Cristo", "texto": "Cristo levou sobre si a maldição da Lei, que inclui doenças. A cura é um facto já estabelecido na cruz, não só uma promessa.", "url": "#", "imagem": "/static/img/noticias/aula-somos-curados-em-cristo.jpg"},
            {"titulo": "Aula - Fé para a Cura", "texto": "A fé alimenta-se, vence a passividade e recebe a cura antes dos sentimentos. Crer e confessar são essenciais.", "url": "#", "imagem": "/static/img/noticias/aula-fe-para-a-cura.jpg"},
            {"titulo": "Aula - Como Manter a sua Cura", "texto": "A cura recebida pela fé mantém-se pela fé: pela perseverança e por um reservatório espiritual cheio da Palavra de Deus.", "url": "#", "imagem": "/static/img/noticias/aula-como-manter-a-sua-cura.jpg"},
            {"titulo": "Aula - A Unção da Cura", "texto": "A Palavra de Deus é ungida para curar. A fé é o gatilho para o poder curador, e Deus traz cura, seja instantânea ou progressiva.", "url": "#", "imagem": "/static/img/noticias/aula-a-uncao-da-cura.jpg"},
            {"titulo": "Oração - Imposição de mãos", "texto": "A Palavra de Deus é ungida para curar. A fé é o gatilho para o poder curador, e Deus traz cura, seja instantânea ou progressiva.", "url": "#", "imagem": "/static/img/noticias/oracao-imposicao-de-maos.jpg"},
        ],
    },
    {
        "slug": "jovens",
        "nome": "Jovens",
        "svg": "M12 3l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.4 6.8 19.1l1-5.8-4.3-4.1 5.9-.9z",
        "resumo": "Um espaço de comunhão, crescimento e serviço para os jovens.",
        "descricao": ["Em breve, mais informações sobre este departamento."],
        "acoes": [],
        "fotos": [],
    },
    {
        "slug": "departamento-infantil",
        "nome": "Departamento Infantil",
        "imagem": "/static/img/icon-criancas.png",
        "resumo": "Conectar o coração das crianças ao coração de Deus.",
        "descricao": [],
        "secoes": [
            {"titulo": "Ministério Infantil", "paragrafos": [
                "O Ministério Infantil da Igreja Verbo da Vida existe para ensinar a Palavra de Deus às crianças, proporcionando um ambiente acolhedor, seguro e de crescimento espiritual.",
                "Acreditamos que as crianças não são apenas a Igreja do futuro, mas também parte da Igreja de hoje.",
            ], "fotos": [76]},
            {"titulo": "A nossa missão", "paragrafos": [
                "Conduzir as crianças a um relacionamento pessoal com Deus, ensinando os princípios da Sua Palavra e fortalecendo a sua identidade em Cristo.",
            ], "fotos": [77, 78]},
            {"titulo": "A nossa visão", "paragrafos": [
                "Formar uma geração que conheça a Deus e o Seu amor, desenvolva um relacionamento com o Espírito Santo, viva a Palavra e seja capaz de impactar as nações.",
            ], "fotos": [79, 80]},
            {"titulo": "Os nossos valores", "lista": [
                "Proteger — Preservar os princípios e valores cristãos.",
                "Preparar — Fundamentar as crianças na Palavra de Deus.",
                "Promover — Incentivar um relacionamento pessoal com Deus.",
                "Perseverar — Investir no crescimento espiritual de cada criança.",
                "Potencializar — Desenvolver os seus dons e talentos.",
            ], "fotos": [81, 82]},
            {"titulo": "Público-alvo", "paragrafos": [
                "Recebemos crianças de 1 a 12 anos, com um ensino adaptado a cada faixa etária e etapa do seu desenvolvimento.",
            ], "fotos": [83, 84]},
            {"titulo": "As nossas atividades", "paragrafos": [
                "Desenvolvemos momentos de louvor, adoração, oração, ensino bíblico, histórias, jogos e atividades criativas, tornando a aprendizagem da Palavra de Deus uma experiência significativa e participativa.",
            ], "fotos": [85, 86]},
            {"titulo": "Parceria com as famílias", "paragrafos": [
                "Trabalhamos em parceria com as famílias, contribuindo para a formação espiritual das crianças e fortalecendo os valores cristãos no seu quotidiano.",
            ], "fotos": [87, 88]},
            {"titulo": "Os nossos espaços", "paragrafos": [
                "Salas organizadas por idades, com professores e monitores que acompanham cada turma.",
            ], "fotos": [89, 90, 91, 92, 93, 94]},
            {"titulo": "A nossa fundamentação bíblica", "citacoes": [
                ("«Ensina a criança no caminho em que deve andar, e, ainda quando for velho, não se desviará dele.»", "Provérbios 22:6"),
                ("«Deixai vir a mim os pequeninos, não os embaraceis, porque dos tais é o Reino dos Céus.»", "Mateus 19:14"),
            ], "fotos": []},
        ],
        "acoes": [],
        "fotos": [],
    },
    {
        "slug": "a-livraria",
        "nome": "Verbo Shop",
        "imagem": "/static/img/icon-verboshop.png",
        "resumo": "Leituras que edificam. Conhecimento que transforma.",
        "descricao": [
            "Na nossa livraria, encontras uma ampla variedade de livros cristãos edificantes, Bíblias e literatura infantil, com ensinamentos fundamentados na Palavra de Deus.",
            "São obras que te ajudam a fortalecer a tua fé, aprofundar o teu conhecimento das Escrituras, crescer espiritualmente e aplicar os princípios bíblicos no teu dia a dia.",
            "Descobre títulos para todas as idades e diferentes etapas da tua caminhada com Deus.",
        ],
        "acoes": [],
        "fotos": [
            {"url": "/static/img/verbo-shop/2.jpg", "alt": "Vista lateral das estantes da Verbo Shop"},
            {"url": "/static/img/verbo-shop/1.jpg", "alt": "Estante da Verbo Shop com livros, bonés e a promoção"},
            {"url": "/static/img/verbo-shop/3.jpg", "alt": "Estantes em arco com livros na Verbo Shop"},
        ],
        "livros": [
            {"titulo": "Princesinha Lilica em: O Reino do Rei Amor – Vol. 1", "autor": "Ana Paula França", "capa": "/static/img/livros/princesinha-lilica-reino-do-rei-amor-vol-1.jpg"},
            {"titulo": "Princesinha Lilica em: Eu Sou Curada – Vol. 2", "autor": "Ana Paula França", "capa": "/static/img/livros/princesinha-lilica-eu-sou-curada-vol-2.jpg"},
            {"titulo": "Ushuaia", "autor": "Simon Potter", "capa": "/static/img/livros/ushuaia.jpg"},
            {"titulo": "Uma Vida Cheia do Espírito", "autor": "Smith Wigglesworth", "capa": "/static/img/livros/uma-vida-cheia-do-espirito.jpg"},
            {"titulo": "Somos Ungidos", "autor": "Bud Wright", "capa": "/static/img/livros/somos-ungidos.jpg"},
            {"titulo": "Transbordar", "autor": "Kenneth W. Hagin", "capa": "/static/img/livros/transbordar.jpg"},
            {"titulo": "Totalmente Pago", "autor": "Rick Renner", "capa": "/static/img/livros/totalmente-pago.jpg"},
            {"titulo": "Testando o Sobrenatural", "autor": "Rick Renner", "capa": "/static/img/livros/testando-o-sobrenatural.jpg"},
            {"titulo": "Vivendo na Zona de Combate", "autor": "Rick Renner", "capa": "/static/img/livros/vivendo-na-zona-de-combate.jpg"},
            {"titulo": "Oração Eficaz", "autor": "Bud Wright", "capa": "/static/img/livros/oracao-eficaz.jpg"},
            {"titulo": "Segredos para uma Poderosa Oração", "autor": "Patsy Cameneti", "capa": "/static/img/livros/segredos-poderosa-oracao.jpg"},
            {"titulo": "O Poder Secreto da Alegria", "autor": "Mark Hankins", "capa": "/static/img/livros/poder-secreto-da-alegria.jpg"},
            {"titulo": "Seu Lugar no Time dos Sonhos de Deus", "autor": "Tony Cooke", "capa": "/static/img/livros/seu-lugar-time-dos-sonhos-de-deus.jpg"},
            {"titulo": "Sete Passos para Julgar a Profecia", "autor": "Kenneth E. Hagin", "capa": "/static/img/livros/sete-passos-julgar-a-profecia.jpg"},
        ],
    },
    {
        "slug": "verbo-cafe",
        "nome": "Verbo café",
        "imagem": "/static/img/icon-verbo-cafe.png",
        "resumo": "Um espaço de comunhão, crescimento e serviço para a família.",
        "descricao": ["Em breve, mais informações sobre este departamento."],
        "acoes": [],
        "fotos": [],
    },
    {
        "slug": "verbo-compartilhar",
        "nome": "Verbo Compartilhar",
        "imagem": "/static/img/icon-verbo-compartilhar.png",
        "resumo": "Assistência social com roupa, alimentos e apoio a quem precisa.",
        "descricao": [
            "O Verbo Compartilhar é o departamento de assistência social da Igreja Verbo da Vida Braga.",
            "Realizamos um bazar beneficente de roupas, onde qualquer pessoa pode encontrar peças a preços solidários.",
            "Também fazemos a distribuição de cabazes a famílias que precisam de apoio.",
        ],
        "acoes": [],
        "fotos": [],
    },
]


@router.get("/", response_class=HTMLResponse)
async def landing_page(request: Request):
    """Public landing page for Verbo da Vida Braga."""
    return templates.TemplateResponse(
        request, "landing.html", {"request": request, "departamentos": DEPARTAMENTOS}
    )


DIZIMOS = {
    "titulo": "Dízimos e Ofertas",
    "resumo": "Contribuir é participar na obra de Deus.",
    "descricao": [
        "Os dízimos e as ofertas sustentam o trabalho da igreja: os cultos, os departamentos e as missões.",
        "Podes contribuir por transferência bancária ou por MB Way. Agradecemos a tua fidelidade.",
    ],
    "iban": "PT50 0036 0085 9910 0058 9412 3",
    "titular": "IGREJA VERBO VIDA BRAGA",
    "mbway": "+351 936 945 580",
}


@router.get("/dizimos-e-ofertas", response_class=HTMLResponse)
async def dizimos_page(request: Request):
    """Página de dízimos e ofertas (dados fixos em DIZIMOS)."""
    return templates.TemplateResponse(
        request, "dizimos.html", {"request": request, "p": DIZIMOS}
    )


@router.get("/departamentos/{slug}", response_class=HTMLResponse)
async def departamento_page(request: Request, slug: str):
    """Página de um departamento (dados fixos em DEPARTAMENTOS)."""
    departamento = next((d for d in DEPARTAMENTOS if d["slug"] == slug), None)
    if departamento is None:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        request,
        "departamento.html",
        {"request": request, "d": departamento, "proxima": _proxima_data(departamento.get("organizador_agenda"))},
    )


@router.get("/robots.txt")
async def robots_txt():
    body = "User-agent: *\nAllow: /\nSitemap: https://verbodavidabraga.pt/sitemap.xml\n"
    return Response(body, media_type="text/plain; charset=utf-8")


INDEXNOW_KEY = "0681d2c9e9f543dcb65ed95fb125e187"


@router.get(f"/{INDEXNOW_KEY}.txt")
async def indexnow_key_file():
    return Response(INDEXNOW_KEY, media_type="text/plain; charset=utf-8")


@router.get("/sitemap.xml")
async def sitemap_xml():
    base = "https://verbodavidabraga.pt"
    paths = ["/", "/dizimos-e-ofertas"] + [f"/departamentos/{d['slug']}" for d in DEPARTAMENTOS]
    urls = "".join(f"  <url><loc>{base}{p}</loc></url>\n" for p in paths)
    body = f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'
    return Response(body, media_type="application/xml; charset=utf-8")


def _ler_agenda() -> dict | None:
    """eventos.json gerado por scripts/agenda, com cache por mtime; None se faltar ou for inválido."""
    caminho = Path(os.environ.get("AGENDA_OUTPUT_FILE", "eventos.json"))
    try:
        mtime = caminho.stat().st_mtime
    except OSError:
        return None
    if _cache["mtime"] != mtime:
        try:
            _cache["dados"] = json.loads(caminho.read_text(encoding="utf-8"))
            _cache["mtime"] = mtime
        except (OSError, ValueError):
            return None
    return _cache["dados"]


def _hoje_lisboa() -> str:
    return datetime.now(ZoneInfo("Europe/Lisbon")).date().isoformat()


_MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
          "agosto", "setembro", "outubro", "novembro", "dezembro")


def _proxima_data(organizador: str | None) -> dict | None:
    """Próxima data do organizador no JSON da agenda, pronta para o template; None se não houver."""
    if not organizador:
        return None
    p = ((_ler_agenda() or {}).get("proximas_por_organizador") or {}).get(organizador)
    try:
        inicio = date.fromisoformat(p["data"])
        fim = date.fromisoformat(p.get("data_fim") or p["data"])
    except (TypeError, KeyError, ValueError):
        return None
    if inicio.isoformat() < _hoje_lisboa():
        return None
    if fim <= inicio:
        texto = f"{inicio.day} de {_MESES[inicio.month - 1]}"
    elif fim.month == inicio.month:
        texto = f"{inicio.day} a {fim.day} de {_MESES[inicio.month - 1]}"
    else:
        texto = f"{inicio.day} de {_MESES[inicio.month - 1]} a {fim.day} de {_MESES[fim.month - 1]}"
    horas = "–".join(h for h in (p.get("hora_inicio", ""), p.get("hora_fim", "")) if h)
    return {
        "iso": inicio.isoformat(),
        "dia": inicio.day,
        "mes": _MESES[inicio.month - 1][:3].upper(),
        "texto": f"{texto} · {horas}" if horas else texto,
    }


@router.get("/api/eventos-agenda")
async def eventos_agenda():
    """Eventos do mês gerados por scripts/agenda, sem tocar na Google."""
    dados = _ler_agenda()
    if dados is None:
        return JSONResponse(_VAZIO, headers={"Cache-Control": "no-store"})
    # Filtra no serviço: o ficheiro só é regenerado pelo timer diário e pode ficar desatualizado.
    hoje = _hoje_lisboa()
    futuros = [e for e in dados.get("eventos", []) if e.get("data", "") >= hoje]
    return JSONResponse({**dados, "eventos": futuros}, headers={"Cache-Control": "public, max-age=300"})
