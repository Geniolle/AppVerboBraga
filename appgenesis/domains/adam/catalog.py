"""Catálogo fechado. A disponibilidade e autorização são verificadas em cada pedido."""
from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Capability:
    key: str
    label: str
    phrases: tuple[str, ...]
    menu: str
    action: str = "exibir"
    inputs: tuple[str, ...] = ()
    writes: bool = False
    version: int = 1
    # Aproveitados se estiverem na frase; nunca pedidos ao utilizador.
    optional: tuple[str, ...] = ()


CAPABILITIES = (
    Capability("knowledge.explain", "Consultar ajuda funcional", ("ajuda", "como funciona", "consultar ajuda"), "", inputs=("topic",)),
    Capability("department.list", "Listar departamentos", ("listar departamentos", "quais departamentos"), "sessoes"),
    Capability("department.diagnose", "Exibir departamento", ("exibir departamento", "mostrar departamento", "dados do departamento", "diagnosticar departamento", "departamento nao aparece", "verificar departamento"), "sessoes", inputs=("department",)),
    Capability("department.memberships", "Exibir vínculos do departamento", ("exibir vinculo", "exibir vinculos", "exibir vinculos departamento", "mostrar vinculos", "vinculos do departamento", "quem esta no departamento", "membros do departamento", "pessoas do departamento", "colaboradores do departamento"), "sessoes", inputs=("department",)),
    Capability("department.leader", "Consultar líder do departamento", ("quem lidera", "quem lider", "qual lider", "quem responsavel", "quem manda"), "", inputs=("department",)),
    Capability("team.list", "Consultar a minha equipa", ("pessoas da minha equipa", "quem faz parte da minha equipa", "listar a minha equipa", "mostrar a minha equipa", "exibir a minha equipa", "meus liderados", "quem minha equipa", "ver a minha equipa", "pessoas lidero", "quem lidero"), ""),
    Capability("collaborator.count", "Contar colaboradores", ("quantos colaboradores", "quantas pessoas", "quantos somos", "numero de colaboradores", "numero de pessoas", "quantos colaboradores tem o departamento", "quantas pessoas tem o departamento"), "", optional=("department",)),
    Capability("role.list", "Listar cargos", ("listar cargos", "cargo nao esta disponivel", "quais cargos"), "sessoes"),
    Capability("role.diagnose", "Diagnosticar cargo", ("diagnosticar cargo", "verificar cargo", "mostrar cargo", "exibir cargo", "nao consigo selecionar um cargo", "cargo nao aparece"), "sessoes", inputs=("role",)),
    Capability("user.diagnose", "Diagnosticar colaborador", ("diagnosticar colaborador", "verificar utilizador", "mostrar colaborador", "exibir colaborador", "colaborador nao aparece", "nao aparece nas escalas"), "administrativo", inputs=("user",)),
    Capability("authorization.list", "Consultar autorizações do utilizador", ("que autorizacoes", "quais autorizacoes", "listar autorizacoes", "mostrar autorizacoes", "autorizacoes deste utilizador", "que permissoes", "quais permissoes", "listar permissoes", "mostrar permissoes", "que funcoes tem"), "administrativo", inputs=("user",)),
    Capability("authorization.diagnose", "Diagnosticar acesso", ("diagnosticar acesso", "nao consegue ver", "nao aparece o menu", "verificar acesso", "nao consegue eliminar", "nao consegue alterar", "nao consegue editar", "nao consegue criar", "porque nao consegue", "por que nao consegue", "nao pode eliminar", "nao pode alterar", "nao tem acesso", "nao ter acesso", "esta sem acesso", "ficou sem acesso"), "", inputs=("user", "menu")),
    Capability("authorization.scope", "Explicar que registos uma pessoa vê", ("so consegue ver", "so ve", "consegue ver so", "ve so", "apenas consegue ver", "consegue ver apenas", "apenas ve", "so pode ver", "nao ve todos", "nao consegue ver todos", "consegue ver todos", "ve todos", "so aparecem", "que registos ve", "quantos registos ve", "quais registos ve", "so tem acesso", "so ter acesso", "apenas tem acesso", "tem apenas acesso", "nao tem acesso a mais colaboradores", "nao tem acesso a mais pessoas", "nao tem acesso a mais contactos", "nao tem acesso a mais contatos", "nao tem acesso a mais registos", "nao ter acesso a mais colaboradores", "nao ter acesso a mais pessoas", "nao ter acesso a mais contactos", "nao ter acesso a mais contatos", "nao ter acesso a mais registos", "nao tem acesso a todos", "nao tem acesso a todas", "nao ter acesso a todos", "nao ter acesso a todas", "nao tem acesso a outros", "nao ter acesso a outros", "nao ve mais colaboradores", "nao ve mais pessoas", "nao ve mais contactos", "nao ve mais contatos", "nao ve mais registos", "nao ver mais colaboradores", "nao ver mais pessoas", "nao ver mais contactos", "nao ver mais contatos", "nao ver mais registos", "nao consegue ver mais colaboradores", "nao consegue ver mais pessoas", "nao consegue ver mais contactos", "nao consegue ver mais contatos", "nao consegue ver mais registos", "nao ver todos", "nao ver todas", "nao ve todas", "nao consegue ver todas", "nao ve outros", "nao consegue ver outros", "motivo so ver", "motivo ver so", "motivo ver apenas", "porque so ver", "so ve colaboradores", "so ve pessoas", "so ve contactos", "so ve contatos", "so ve departamento", "quantos consegue ver", "quantas consegue ver", "quantos colaboradores ve", "quantas pessoas ve", "quantos contactos ve", "quantos contatos ve", "quantos tem acesso", "quantas tem acesso", "ve so alguns", "ve so parte"), "", inputs=("user", "menu")),
    Capability("process.guide", "Explicar como usar um processo", ("como faco", "como posso", "como criar", "como registar", "como registo", "como lancar", "como preencher", "como editar", "como alterar", "como eliminar", "como apagar", "como usar", "explicar processo", "que campos tenho", "para que serve", "quero lancar", "preciso lancar", "onde lancar"), "", inputs=("menu",)),
    # Sem frases: o pedido reconhece-se em record_fill.requested, só quando a entidade liga a opção.
    Capability("record.fill", "Preencher um registo", (), "", "criar"),
    Capability("menu.list", "Listar menus disponíveis", ("listar menus", "quais menus", "mostrar menus", "que menus"), ""),
    Capability("session.list", "Listar sessões disponíveis", ("listar sessoes", "quais sessoes", "minhas sessoes", "ver sessoes", "mostrar sessoes"), ""),
    Capability("module.diagnose", "Diagnosticar módulo", ("diagnosticar modulo", "modulo indisponivel", "verificar modulo"), "administrativo", inputs=("module",)),
    Capability("menu.create", "Criar menu de âmbito Owner", ("criar menu", "criar pasta", "novo menu"), "sessoes", "criar", ("name",), True),
    Capability("field.create_text", "Criar campo de texto opcional", ("criar campo de texto", "adicionar campo de texto"), "sessoes", "editar", ("menu", "name"), True),
    Capability("condition.create_readonly", "Criar condição de só leitura", ("criar condicao de so leitura", "regra de so leitura"), "sessoes", "editar", ("menu", "trigger", "field", "value"), True),
    Capability("list.create_manual", "Criar lista manual", ("criar lista manual", "nova lista manual"), "sessoes", "editar", ("menu", "name", "value"), True),
    Capability("list.add_option", "Adicionar opção a lista manual", ("adicionar opcao a lista", "acrescentar opcao a lista"), "sessoes", "editar", ("menu", "list", "value"), True),
    Capability("list.diagnose", "Verificar opção de lista", ("diagnosticar lista", "verificar opcao de lista", "opcao nao aparece"), "sessoes", inputs=("menu","field","value")),
    Capability("menu.check_visibility", "Verificar o meu menu", ("verificar menu", "meu menu", "nao vejo o menu", "nao consigo ver", "nao consigo criar", "nao consigo editar", "nao consigo alterar", "nao consigo eliminar", "nao consigo apagar", "nao consigo abrir", "posso fazer", "nao posso ver", "nao posso criar", "nao posso editar", "nao posso alterar", "nao posso eliminar", "nao posso apagar", "posso editar", "posso alterar"), "", inputs=("menu",)),
    Capability("function.list", "Listar funções", ("listar funcoes", "quais funcoes", "mostrar funcoes", "exibir funcoes", "funcoes existem"), "administrativo"),
    Capability("field.diagnose_record", "Diagnosticar campo num registo", ("diagnosticar campo num registo", "verificar campo no registo", "diagnosticar campo registo", "verificar campo registo"), "", inputs=("menu", "record", "field")),
    Capability("field.diagnose", "Diagnosticar campo", ("diagnosticar campo", "verificar campo", "porque nao aparece este campo"), "sessoes", inputs=("menu", "field")),
    Capability("process.diagnose", "Consultar processo", ("diagnosticar processo", "verificar processo", "campos do processo"), "sessoes", inputs=("menu",)),
    Capability("transport.list", "Consultar requests próprias", ("listar requests", "listar minhas requests", "quais requests", "minhas requests", "consultar transportes"), "administrativo"),
    Capability("transport.create", "Criar request de configuração", ("criar request", "nova request"), "administrativo", "criar", ("description",), True),
    Capability("transport.select", "Selecionar request de configuração", ("selecionar request", "escolher request"), "administrativo", "editar", ("request",), True),
    Capability("configuration.check", "Verificar configurações", ("verificar configuracoes", "verificar configuracao", "monitorizacao preventiva", "alertas"), "administrativo"),
    Capability("department.set_status", "Alterar estado do departamento", ("alterar estado do departamento", "ativar departamento", "inativar departamento"), "sessoes", "editar", ("department","status"), True),
    Capability("department.update_description", "Alterar descrição do departamento", ("alterar descricao do departamento", "atualizar descricao do departamento"), "sessoes", "editar", ("department", "description"), True),
    Capability("profile.list", "Listar perfis de autorização", ("listar perfis", "quais perfis"), "administrativo"),
    Capability("profile.diagnose", "Diagnosticar perfil", ("diagnosticar perfil", "verificar perfil"), "administrativo", inputs=("profile",)),
    Capability("profile.set_status", "Alterar estado de perfil local", ("alterar estado do perfil", "inativar perfil", "ativar perfil"), "administrativo", "editar", ("profile","status"), True),
    Capability("profile.create", "Criar perfil de consulta dos próprios registos", ("criar perfil", "novo perfil de consulta"), "administrativo", "criar", ("name", "menu", "tab"), True),
    Capability("department.create", "Criar departamento", ("criar departamento", "criar um departamento", "novo departamento"), "sessoes", "criar", ("name", "description"), True),
    Capability("department.delete", "Eliminar departamento", ("eliminar departamento", "apagar departamento", "remover departamento"), "sessoes", "eliminar", ("department",), True),
    Capability("user.create", "Criar utilizador pendente", ("criar utilizador", "criar colaborador", "novo utilizador"), "administrativo", "criar", ("name", "email", "phone"), True),
    Capability("user.remove_department", "Retirar vínculo departamental", ("retirar vinculo", "remover vinculo departamental", "retirar do departamento"), "membresia", "editar", ("user","department","role"), True),
    Capability("user.assign_department", "Víncular colaborador a departamento", ("vincular departamento", "associar colaborador a departamento", "associar departamento", "atribuir departamento", "vincular colaborador", "adicionar ao departamento", "acrescentar ao departamento"), "membresia", "editar", ("user", "department", "role"), True),
    Capability("function.set_status", "Alterar estado da função", ("alterar estado da funcao", "ativar funcao", "inativar funcao"), "administrativo", "editar", ("function","status"), True),
    Capability("function.clear_binding", "Retirar associação automática da função", ("retirar associacao automatica", "remover regra de vinculo da funcao"), "administrativo", "editar", ("function",), True),
    Capability("function.bind_department_role", "Associar função a departamento e cargo", ("associar funcao a departamento", "funcao por departamento", "funcao automatica"), "administrativo", "editar", ("function","department","role"), True),
    Capability("function.remove_profile", "Retirar perfil de função", ("retirar perfil da funcao", "remover perfil da funcao"), "administrativo", "editar", ("function","profile"), True),
    Capability("function.remove_user", "Retirar atribuição manual de função", ("retirar funcao do utilizador", "remover funcao do utilizador"), "administrativo", "editar", ("user","function"), True),
    Capability("function.assign_user", "Atribuir função a utilizador", ("atribuir funcao a utilizador", "associar funcao ao utilizador"), "administrativo", "editar", ("user", "function"), True),
    Capability("function.assign_profile", "Acrescentar perfil a função", ("associar perfil a funcao", "atribuir perfil a funcao"), "administrativo", "editar", ("function", "profile"), True),
    Capability("function.create", "Criar função de utilizador", ("criar funcao", "criar uma funcao", "nova funcao", "configura uma funcao"), "administrativo", "criar", ("name", "profile"), True),
)
REGISTRY = {item.key: item for item in CAPABILITIES}
if len(REGISTRY) != len(CAPABILITIES):
    raise RuntimeError("Capacidade Adam duplicada")


def normalize(value: str) -> str:
    # "Cf" são caracteres invisíveis (hífen oculto, espaço de largura zero) colados com o texto.
    return " ".join(re.sub(r"[^\w@.]+", " ", "".join(
        char for char in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(char) and unicodedata.category(char) != "Cf"
    )).split())


# Formas de tratamento e imperativos: "crie", "elimine", "diagnostique", "liste" (E4, catálogo).
VERB_FORMS = {
    "crie": "criar", "crio": "criar", "cria": "criar",
    "registe": "registar", "regista": "registar", "lanco": "lancar", "lance": "lancar", "lanca": "lancar",
    "preencho": "preencher", "preencha": "preencher", "preenche": "preencher", "uso": "usar", "utilizo": "usar", "utilizar": "usar",
    "explique": "explicar", "explica": "explicar",
    "elimine": "eliminar", "elimina": "eliminar", "apague": "apagar",
    "diagnostique": "diagnosticar", "diagnostico": "diagnosticar",
    "liste": "listar", "lista": "listar",
    "altere": "alterar", "altera": "alterar",
    "edite": "editar", "edita": "editar",
    "mostre": "mostrar", "mostra": "mostrar",
    "verifique": "verificar", "verifica": "verificar",
    "vincule": "vincular", "vincula": "vincular",
    "ative": "ativar", "inative": "inativar",
    "remova": "remover", "retire": "retirar", "atribua": "atribuir",
    "adicione": "adicionar", "acrescente": "acrescentar", "associe": "associar",
    "selecione": "selecionar", "escolha": "escolher", "exiba": "exibir", "atualize": "atualizar",
    "adiciona": "adicionar", "acrescenta": "acrescentar", "associa": "associar", "atribui": "atribuir",
    "remove": "remover", "retira": "retirar", "tira": "retirar", "tire": "retirar", "tirar": "retirar",
    "corrigir": "editar", "corrijo": "editar",
    "apaga": "apagar", "desativar": "inativar", "desative": "inativar", "desativa": "inativar",
}


# Artigos e preposições não mudam a ação: "elimine o departamento" = "eliminar departamento".
STOP_TOKENS = frozenset({"o", "a", "os", "as", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "eu", "me", "no", "na", "nos", "nas", "num", "numa", "neste", "nesta", "em"})


def _canonical(text: str) -> str:
    return " ".join(VERB_FORMS.get(token, token) for token in text.split() if token not in STOP_TOKENS)


# Verbos que autorizam uma escrita (E4, plano §8.2 passos 7-8): sem eles nunca se escolhe uma escrita.
WRITE_VERBS = frozenset({
    "criar", "eliminar", "apagar", "alterar", "editar", "ativar", "inativar", "vincular", "desvincular",
    "retirar", "remover", "atribuir", "associar", "adicionar", "acrescentar", "selecionar", "escolher",
    "atualizar",
})
MAX_OPTIONS = 3
GUIDE_KEY = "process.guide"


def interpret(message: str) -> tuple[Capability | None, list[Capability]]:
    """Devolve (capacidade escolhida ou None, opções até três). Nunca escolhe escrita sem verbo de ação."""
    words = set(_canonical(normalize(message)).split())
    ranked = []
    for item in CAPABILITIES:
        best = 0
        for phrase in item.phrases:
            tokens = set(_canonical(normalize(phrase)).split())
            if tokens and tokens <= words:
                best = max(best, len(tokens))
        if best:
            ranked.append((best, item))
    if not ranked:
        return None, []
    # A ajuda sobre um processo cede sempre a um pedido concreto: "como faço para criar um departamento".
    # "Como posso fazer/editar" pede os passos; só com "não" se pergunta pelo acesso.
    if "como" in words and "nao" not in words and any(item.key == GUIDE_KEY for _, item in ranked):
        ranked = [pair for pair in ranked if pair[1].key != "menu.check_visibility"]
    ranked = [pair for pair in ranked if pair[1].key != GUIDE_KEY] or ranked
    ranked.sort(key=lambda pair: -pair[0])
    top = ranked[0][0]
    leaders = [item for score, item in ranked if score == top]
    if len(leaders) == 1:
        item = leaders[0]
        if not item.writes or words & WRITE_VERBS:
            return item, [item]
    return None, [item for _, item in ranked][:MAX_OPTIONS]
