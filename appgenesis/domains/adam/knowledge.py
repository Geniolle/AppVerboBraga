"""Conhecimento funcional e grafo de dependências das capacidades disponíveis."""
from .catalog import REGISTRY, normalize
from .context import permitted

TOPICS = {
    "departamentos": {
        "guide": "Consulte Definições e confirme o estado do departamento e os cargos disponíveis. A criação e associação exigem permissões e confirmação.",
        "edges": [("Departamento", "Cargo"), ("Departamento + Cargo", "Vínculo")],
        "capabilities": ["department.list", "department.diagnose", "department.memberships", "department.leader", "team.list", "collaborator.count", "role.list", "role.diagnose", "department.create", "department.update_description", "department.set_status", "department.delete", "user.assign_department", "user.remove_department"],
    },
    "autorizações": {
        "guide": "As funções efetivas reúnem atribuições base, manuais e por vínculo quando suportado. Perfis ativos determinam menus, ações, condições e objetos.",
        "edges": [("Entidade", "Utilizador"), ("Vínculo", "Função efetiva"), ("Função efetiva", "Perfil"), ("Perfil", "Menu e ações")],
        "capabilities": ["user.diagnose", "user.create", "authorization.diagnose", "authorization.scope", "authorization.list", "profile.list", "profile.diagnose", "profile.create", "profile.set_status", "function.list", "function.create", "function.assign_user", "function.remove_user", "function.assign_profile", "function.remove_profile", "function.set_status", "function.bind_department_role", "function.clear_binding", "configuration.check", "transport.list", "transport.create", "transport.select"],
    },
    "processos": {
        "guide": "O processo usa a configuração atual do menu, os campos, as condições e os objetos de autorização. A visibilidade e as ações dependem das autorizações efetivas.",
        "edges": [("Menu", "Processo"), ("Processo", "Campos"), ("Condições", "Visibilidade")],
        "capabilities": ["menu.list", "menu.create", "field.create_text", "condition.create_readonly", "list.create_manual", "list.add_option", "session.list", "module.diagnose", "list.diagnose", "process.guide", "process.diagnose", "field.diagnose", "field.diagnose_record", "menu.check_visibility", "configuration.check"],
    },
}


def explain(session, ctx, topic):
    candidates = [(name, data) for name, data in TOPICS.items() if normalize(topic) == normalize(name)]
    if not candidates:
        return {"state":"INCONCLUSIVO", "message":"Escolha um assunto.", "options": list(TOPICS), "option_field": "topic"}
    _, data = candidates[0]
    available = [REGISTRY[key] for key in data["capabilities"] if permitted(session, ctx, REGISTRY[key])]
    return {"state":"VALIDADO", "message":data["guide"], "evidence":[{"dependencies": data["edges"]}],
            "capabilities":[{"key": cap.key, "label": cap.label, "fields": list(cap.inputs), "writes":cap.writes}
                            for cap in available]}


assert all(key in REGISTRY for topic in TOPICS.values() for key in topic["capabilities"])
