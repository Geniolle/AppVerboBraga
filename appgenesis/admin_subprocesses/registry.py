
from __future__ import annotations

from dataclasses import replace

from .models import (
    AdminActionConfig,
    AdminColumnConfig,
    AdminFieldConfig,
    AdminSubprocessConfig,
)


ENTITY_FIELDS = (
    AdminFieldConfig(
        key="name",
        label="Nome da entidade",
        input_name="entity_name",
        field_type="text",
        required=True,
        max_length=160,
    ),
    AdminFieldConfig(
        key="status",
        label="Estado",
        input_name="entity_status",
        field_type="select",
        required=True,
        options=(
            ("active", "Ativa"),
            ("inactive", "Inativa"),
        ),
    ),
)


SIDEBAR_SECTION_FIELDS = (
    AdminFieldConfig(
        key="status",
        label="Estado",
        input_name="section_status",
        field_type="select",
        required=True,
        options=(
            ("ativo", "Ativo"),
            ("inativo", "Inativo"),
        ),
    ),
    AdminFieldConfig(
        key="entity_number",
        label="Nº DA ENTIDADE",
        input_name="section_entity_number",
        field_type="readonly",
    ),
    AdminFieldConfig(
        key="visibility_scope_mode",
        label="Sistema",
        input_name="section_visibility_scope_mode",
        field_type="select",
        required=True,
        options=(
            ("all", "Default"),
            ("owner", "Owner"),
            ("legado", "Legado"),
        ),
    ),
)


DEFAULT_COLUMNS = (
    AdminColumnConfig(key="label", label="NOME", source="label", css_class="admin-col-main-v1", always_visible=True),
    AdminColumnConfig(key="entity_number", label="Nº DA ENTIDADE", source="entity_number", css_class="admin-col-number-v1"),
    AdminColumnConfig(key="system", label="SISTEMA", source="visibility_scope_label", css_class="admin-col-system-v1", sortable=True, sort_type="text", default_sort="desc"),
    AdminColumnConfig(key="status", label="ESTADO", source="status_label", css_class="admin-col-status-v1", always_visible=True),
)


DEFAULT_ACTIVE_ACTIONS = (
    AdminActionConfig(
        key="move_up",
        label="Subir",
        icon="↑",
        action_type="post",
        visible_when=("ativo",),
    ),
    AdminActionConfig(
        key="move_down",
        label="Descer",
        icon="↓",
        action_type="post",
        visible_when=("ativo",),
    ),
    AdminActionConfig(
        key="view",
        label="Visualizar",
        icon="👁",
        action_type="button",
        visible_when=("ativo", "inativo"),
    ),
    AdminActionConfig(
        key="edit",
        label="Editar",
        icon="✎",
        action_type="link",
        visible_when=("ativo", "inativo"),
    ),
)


SIDEBAR_SECTION_DELETE_ACTION = AdminActionConfig(
    key="delete",
    label="Eliminar",
    icon="🗑",
    action_type="post_delete",
    visible_when=("inativo",),
    condition_field="can_delete",
    requires_confirmation=True,
    confirmation_message="Tem a certeza que pretende eliminar esta sessão?",
)


ENTITY_DELETE_ACTION = AdminActionConfig(
    key="delete",
    label="Eliminar",
    icon="🗑",
    action_type="post_delete",
    visible_when=("inactive",),
    requires_confirmation=True,
    confirmation_message="Tem a certeza que pretende eliminar esta entidade?",
)

ENTIDADE_CONFIG = AdminSubprocessConfig(
    key="entidade",
    label="Entidade",
    singular_label="Entidade",
    plural_label="Entidades",
    edit_param="entity_edit_id",
    row_click_edit=True,
    default_target="recent-entities-card",
    edit_target="edit-entity-card",
    create_title="Criar entidade",
    edit_title="Editar entidade",
    active_title="Entidade ativa",
    inactive_title="Entidade inativa",
    create_endpoint="/entities/new",
    update_endpoint="/entities/update",
    save_endpoint="/entities/update",
    delete_endpoint="/entities/delete",
    repository_name="entity",
    repository_class="appgenesis.admin_subprocesses.repositories.entity_repository.EntityAdminRepository",
    status_field="entity_status",
    active_value="active",
    inactive_value="inactive",
    identity_field="id",
    label_field="name",
    enabled=True,
    migration_status="native",
    fields=ENTITY_FIELDS,
    columns=(
        AdminColumnConfig(
            key="entity_number",
            label="Nº DA ENTIDADE",
            source="entity_number",
            css_class="admin-col-number-v1",
            sortable=True,
            sort_type="number",
            default_sort="asc",
            responsive_priority=2,
            sort_value_source="entity_number_sort_value",
        ),
        AdminColumnConfig(
            key="name",
            label="NOME",
            source="name",
            css_class="admin-col-main-v1",
            always_visible=True,
        ),
        AdminColumnConfig(
            key="email",
            label="EMAIL",
            source="email",
            css_class="admin-col-email-v1",
            responsive_priority=4,
        ),
        AdminColumnConfig(
            key="phone",
            label="TELEFONE",
            source="phone",
            css_class="admin-col-phone-v1",
            responsive_priority=2,
        ),
        AdminColumnConfig(
            key="responsible_name",
            label="NOME DO RESPONSÁVEL",
            source="responsible_name",
            css_class="admin-col-text-v1",
            responsive_priority=3,
        ),
        AdminColumnConfig(
            key="address",
            label="MORADA",
            source="address",
            css_class="admin-col-text-v1 admin-col-address-v1",
            responsive_priority=7,
        ),
        AdminColumnConfig(
            key="country",
            label="PAÍS",
            source="country",
            css_class="admin-col-country-v1",
            responsive_priority=5,
        ),
        AdminColumnConfig(
            key="created_at",
            label="CRIADO EM",
            source="created_at",
            css_class="admin-col-date-v1",
            responsive_priority=6,
        ),
        AdminColumnConfig(
            key="status",
            label="ESTADO",
            source="status_label",
            css_class="admin-col-status-v1",
            always_visible=True,
        ),
    ),
    actions=(
        AdminActionConfig(key="view", label="Visualizar", icon="👁", action_type="link", visible_when=("active", "inactive")),
        AdminActionConfig(key="edit", label="Editar", icon="✎", action_type="link", visible_when=("active", "inactive")),
        ENTITY_DELETE_ACTION,
    ),
    menu_scope="administrativo",
    table_css_class="admin-entity-table-v1",
    empty_active_message="Sem entidades ativas.",
    empty_inactive_message="Sem entidades inativas.",
    edit_url_extra_params="admin_tab=entidade",
    action_form_key_field="entity_id",
    view_link_param="entity_view",
    status_badge_class="entity-status",
    active_card_id="recent-entities-card",
    inactive_card_id="inactive-entities-card",
    active_table_id="recent-entities-table",
    inactive_table_id="inactive-entities-table",
    active_limiter_id="recent-entities-limiter",
    inactive_limiter_id="inactive-entities-limiter",
    create_toggle_in_active_header=True,
)


SESSOES_CONFIG = AdminSubprocessConfig(
    key="sessoes",
    label="Sessões",
    singular_label="Sessão",
    plural_label="Sessões",
    edit_param="sidebar_section_edit_key",
    default_target="admin-sidebar-sections-card",
    row_click_edit=True,
    form_grid_css_class="admin-sessoes-form-grid-v1",
    # Cartoes reais da lista (o "admin-sidebar-sections-card" nao existe no DOM):
    # o Cancelar do formulario de edicao precisa do alvo de retorno correto.
    active_card_id="admin-sidebar-sections-card-active",
    inactive_card_id="admin-sidebar-sections-card-inactive",
    edit_target="admin-sidebar-sections-form-card",
    create_title="Nova sessão",
    edit_title="Editar sessão",
    active_title="Sessões ativas",
    inactive_title="Sessões inativas",
    create_endpoint="/settings/menu/sidebar-section-save",
    update_endpoint="/settings/menu/sidebar-section-save",
    save_endpoint="/settings/menu/sidebar-section-save",
    move_endpoint="/settings/menu/sidebar-section-move-one",
    delete_endpoint="/settings/menu/sidebar-section-delete",
    repository_name="sidebar_section",
    repository_class="appgenesis.admin_subprocesses.repositories.sidebar_section_repository.SidebarSectionAdminRepository",
    status_field="status",
    active_value="ativo",
    inactive_value="inativo",
    identity_field="key",
    label_field="label",
    mode_field="section_mode",
    edit_key_field="original_section_key",
    return_url_field="sidebar_section_return_url",
    create_mode_value="create",
    edit_mode_value="edit",
    enabled=True,
    migration_status="native_next",
    fields=SIDEBAR_SECTION_FIELDS,
    columns=DEFAULT_COLUMNS,
    table_css_class="admin-sessoes-table-v1",
    actions=DEFAULT_ACTIVE_ACTIONS + (SIDEBAR_SECTION_DELETE_ACTION,),
    menu_scope="administrativo,sessoes",
    empty_active_message="Sem sessões ativas.",
    empty_inactive_message="Sem sessões inativas.",
    edit_url_extra_params="admin_tab=sessoes&sidebar_sections_tab=sessoes",
    create_toggle_in_active_header=True,
    uses_dynamic_fields=True,
    dynamic_fields_menu_key="sessoes",
    dynamic_fields_section_header_key="custom_sessao",
)


AUTHORIZATION_PROFILE_TECHNICAL_FIELDS = (
    AdminFieldConfig(
        key="label",
        label="Nome de perfil",
        input_name="auth_profile_label",
        field_type="text",
        required=True,
        max_length=80,
    ),
    AdminFieldConfig(
        key="session_origin",
        label="Definição da origem",
        input_name="auth_profile_session_origin",
        field_type="select",
        required=True,
        options=(),
    ),
    AdminFieldConfig(
        key="menu_origin",
        label="Menu de origem",
        input_name="auth_profile_menu_origin",
        field_type="select",
        required=True,
        options=(),
    ),
    AdminFieldConfig(
        key="tab_origin",
        label="Cabeçalho (aba)",
        input_name="auth_profile_tab_origin",
        field_type="select",
        required=True,
        options=(),
    ),
    AdminFieldConfig(
        key="authorization_level",
        label="Autorização",
        input_name="auth_profile_authorization_level",
        field_type="select",
        required=True,
        multiple=True,
        options=(
            ("exibir", "Exibir"),
            ("editar", "Editar"),
            ("criar", "Criar"),
            ("eliminar", "Eliminar"),
        ),
    ),
    AdminFieldConfig(
        key="condicao",
        label="Condição",
        input_name="auth_profile_condicao",
        field_type="select",
        required=True,
        options=(
            ("todos_registos", "Todos os registos"),
            ("registo_utilizador", "Registo do utilizador"),
            ("departamento_funcao", "Registos do departamento da função"),
        ),
    ),
    AdminFieldConfig(
        key="objeto",
        label="Objeto de autorização",
        input_name="auth_profile_objeto",
        field_type="select",
        required=False,
        options=(),
        depends_on_input="auth_profile_tab_origin",
        multiple=True,
        default_all=True,
        object_levels=True,
    ),
    AdminFieldConfig(
        key="abas_ocultas",
        label="Ocultar",
        input_name="auth_profile_abas_ocultas",
        field_type="select",
        required=False,
        options=(),
        depends_on_input="auth_profile_tab_origin",
        multiple=True,
    ),
    AdminFieldConfig(
        key="visibility_scope_mode",
        label="Sistema",
        input_name="auth_profile_visibility_scope_mode",
        field_type="select",
        required=True,
        options=(
            ("all", "Default"),
            ("owner", "Owner"),
            ("legado", "Legado"),
        ),
    ),
    AdminFieldConfig(
        key="status",
        label="Estado",
        input_name="auth_profile_status",
        field_type="select",
        required=True,
        options=(
            ("ativo", "Ativo"),
            ("inativo", "Inativo"),
        ),
    ),
    AdminFieldConfig(
        key="entity_number",
        label="Entidade",
        input_name="auth_profile_entity_number_display",
        field_type="readonly",
    ),
)


AUTH_PROFILE_DELETE_ACTION = AdminActionConfig(
    key="delete",
    label="Eliminar",
    icon="X",
    action_type="post_delete",
    visible_when=("inativo",),
    requires_confirmation=True,
    confirmation_message="Tem a certeza que pretende eliminar este perfil?",
)


AUTHORIZATION_PROFILE_CONFIG = AdminSubprocessConfig(
    key="perfil_de_autorizacao",
    label="Perfil de autorização",
    singular_label="Perfil",
    plural_label="Perfis",
    edit_param="auth_profile_edit_key",
    copy_param="auth_profile_copy_key",
    default_target="auth-profile-card",
    edit_target="auth-profile-form-card",
    edit_url_extra_params="admin_tab=perfil_de_autorizacao",
    create_title="Criar perfil",
    edit_title="Editar perfil",
    active_title="Perfis ativos",
    inactive_title="Perfis inativos",
    save_endpoint="/users/profile/auth-profile-save",
    create_endpoint="/users/profile/auth-profile-save",
    update_endpoint="/users/profile/auth-profile-save",
    delete_endpoint="/users/profile/auth-profile-delete",
    repository_name="auth_profile",
    repository_class="appgenesis.admin_subprocesses.repositories.auth_profile_repository.AuthorizationProfileAdminRepository",
    status_field="status",
    active_value="ativo",
    inactive_value="inativo",
    identity_field="key",
    label_field="label",
    mode_field="auth_profile_mode",
    edit_key_field="original_auth_profile_key",
    return_url_field="auth_profile_return_url",
    create_mode_value="create",
    edit_mode_value="edit",
    enabled=True,
    migration_status="native",
    uses_dynamic_fields=True,
    dynamic_fields_menu_key="perfil_de_autorizacao",
    dynamic_fields_section_header_key="custom_perfil",
    form_grid_css_class="admin-subprocess-grid-auth-profile-v1",
    fields=AUTHORIZATION_PROFILE_TECHNICAL_FIELDS,
    columns=(
        AdminColumnConfig(
            key="label",
            label="PERFIL",
            source="label",
            css_class="admin-col-main-v1",
            always_visible=True,
            sortable=True,
            default_sort="asc",
        ),
        AdminColumnConfig(
            key="session_origin",
            label="DEFINIÇÃO DA ORIGEM",
            source="session_origin_label",
            css_class="admin-col-text-v1",
        ),
        AdminColumnConfig(
            key="menu_origin",
            label="MENU DE ORIGEM",
            source="menu_origin_label",
            css_class="admin-col-text-v1",
        ),
        AdminColumnConfig(
            key="tab_origin",
            label="CABEÇALHO (ABA)",
            source="tab_origin_label",
            css_class="admin-col-text-v1",
        ),
        AdminColumnConfig(
            key="authorization",
            label="AUTORIZAÇÃO",
            source="authorization_label",
            css_class="admin-col-text-v1",
        ),
        AdminColumnConfig(
            key="system",
            label="SISTEMA",
            source="visibility_scope_label",
            css_class="admin-col-system-v1",
        ),
        AdminColumnConfig(
            key="status",
            label="ESTADO",
            source="status_label",
            css_class="admin-col-status-v1",
            always_visible=True,
        ),
    ),
    actions=(
        AdminActionConfig(
            key="view",
            label="Visualizar",
            icon="👁",
            action_type="button",
            visible_when=("ativo", "inativo"),
        ),
        AdminActionConfig(
            key="edit",
            label="Editar",
            icon="✎",
            action_type="link",
            visible_when=("ativo", "inativo"),
        ),
        AUTH_PROFILE_DELETE_ACTION,
    ),
    menu_scope="administrativo,perfil_de_autorizacao",
    empty_active_message="Sem perfis ativos.",
    empty_inactive_message="Sem perfis inativos.",
    action_form_key_field="auth_profile_key",
    create_toggle_in_active_header=True,
    active_card_id="auth-profile-active-card",
    inactive_card_id="auth-profile-inactive-card",
    active_table_id="auth-profile-active-table",
    inactive_table_id="auth-profile-inactive-table",
    active_limiter_id="auth-profile-active-limiter",
    inactive_limiter_id="auth-profile-inactive-limiter",
)


USER_DELETE_ACTION = AdminActionConfig(
    key="delete",
    label="Eliminar",
    icon="🗑",
    action_type="post_delete",
    visible_when=("inactive",),
    requires_confirmation=True,
    confirmation_message="Tem a certeza que pretende eliminar este utilizador?",
)

UTILIZADOR_CONFIG = AdminSubprocessConfig(
    key="utilizador",
    label="Utilizador",
    singular_label="Utilizador",
    plural_label="Utilizadores",
    edit_param="user_edit_id",
    default_target="create-user-card",
    edit_target="edit-user-card",
    row_click_edit=True,
    create_title="Criar utilizador",
    edit_title="Editar utilizador",
    active_title="Utilizador ativo",
    inactive_title="Utilizador inativo",
    save_endpoint="/users/update",
    delete_endpoint="/users/delete",
    repository_name="user",
    repository_class="",
    active_value="active",
    inactive_value="inactive",
    identity_field="id",
    label_field="full_name",
    enabled=True,
    migration_status="native",
    columns=(
        AdminColumnConfig(
            key="name",
            label="NOME",
            source="full_name",
            css_class="admin-col-main-v1",
            sortable=True,
            default_sort="asc",
            always_visible=True,
        ),
        AdminColumnConfig(
            key="email",
            label="EMAIL",
            source="login_email",
            css_class="admin-col-text-v1",
            responsive_priority=1,
        ),
        AdminColumnConfig(
            key="system_profile",
            label="PERFIL NO SISTEMA",
            source="system_type_label",
            css_class="admin-col-text-v1",
            responsive_priority=3,
        ),
        AdminColumnConfig(
            key="phone",
            label="TELEFONE",
            source="primary_phone",
            css_class="admin-col-text-v1",
            responsive_priority=4,
        ),
        AdminColumnConfig(
            key="entity_number",
            label="Nº DA ENTIDADE",
            source="entity_number",
            css_class="admin-col-number-v1",
            responsive_priority=3,
            sort_value_source="entity_number_sort_value",
        ),
        AdminColumnConfig(
            key="entity",
            label="ENTIDADE",
            source="entity_name",
            css_class="admin-col-text-v1",
            responsive_priority=2,
        ),
        AdminColumnConfig(
            key="created_at",
            label="CRIADO EM",
            source="created_at",
            css_class="admin-col-date-v1",
            responsive_priority=5,
        ),
        AdminColumnConfig(
            key="status",
            label="ESTADO",
            source="account_status_label",
            css_class="admin-col-status-v1",
            always_visible=True,
            status_class_source="account_status",
        ),
    ),
    actions=(
        AdminActionConfig(key="view", label="Visualizar", icon="👁", action_type="link", visible_when=("active", "inactive")),
        AdminActionConfig(key="edit", label="Editar", icon="✎", action_type="link", visible_when=("active", "inactive")),
        USER_DELETE_ACTION,
    ),
    menu_scope="administrativo",
    empty_active_message="Sem utilizadores ativos.",
    empty_inactive_message="Sem utilizadores inativos.",
    edit_url_extra_params="admin_tab=utilizador",
    action_form_key_field="user_id",
    view_link_param="user_view",
    status_badge_class="entity-status",
    active_card_id="admin-users-created-card",
    inactive_card_id="inactive-users-card",
    active_table_id="admin-users-table",
    inactive_table_id="inactive-users-table",
    active_limiter_id="admin-users-table-limiter",
    inactive_limiter_id="inactive-users-table-limiter",
    create_toggle_in_active_header=True,
)


# Separador Administradores do sistema (so owner): utilizadores com system_type='legado',
# criados pelo owner para entidades legadas. Reutiliza o config de Utilizador.
LEGACY_ADMIN_TAB_KEY = "admin_sistema"
ADMIN_SISTEMA_CONFIG = replace(
    UTILIZADOR_CONFIG,
    key=LEGACY_ADMIN_TAB_KEY,
    label="Administradores do sistema",
    singular_label="Administrador do sistema",
    plural_label="Administradores do sistema",
    default_target="system-admins-card",
    # Editar fica na aba Administradores do sistema; o formulario partilhado (#edit-user-card) abre
    # por baixo da linha pelo editor inline (data-admin-inline-edit-for="admin_sistema").
    edit_target="system-admins-card",
    create_title="Criar administrador do sistema",
    active_title="Administradores do sistema ativos",
    inactive_title="Administradores do sistema inativos",
    empty_active_message="Sem administradores do sistema ativos.",
    empty_inactive_message="Sem administradores do sistema inativos.",
    columns=tuple(c for c in UTILIZADOR_CONFIG.columns if c.key != "system_profile"),
    edit_url_extra_params="admin_tab=admin_sistema",
    active_card_id="admin-system-admins-card",
    inactive_card_id="inactive-system-admins-card",
    active_table_id="admin-system-admins-table",
    inactive_table_id="inactive-system-admins-table",
    active_limiter_id="admin-system-admins-table-limiter",
    inactive_limiter_id="inactive-system-admins-table-limiter",
)


MENU_FIELDS = (
    AdminFieldConfig(
        key="menu_visibility_scope",
        label="Sistema",
        input_name="menu_visibility_scope",
        field_type="select",
        required=True,
        options=(
            ("all", "Default"),
            ("owner", "Owner"),
            ("legado", "Legado"),
        ),
    ),
)


MENU_ACTIONS = (
    AdminActionConfig(
        key="move_up",
        label="Subir",
        icon="↑",
        action_type="post",
        visible_when=("ativo",),
    ),
    AdminActionConfig(
        key="move_down",
        label="Descer",
        icon="↓",
        action_type="post",
        visible_when=("ativo",),
    ),
    AdminActionConfig(
        key="view",
        label="Visualizar",
        icon="👁",
        action_type="button",
        visible_when=("ativo", "inativo"),
    ),
    AdminActionConfig(
        key="edit",
        label="Editar",
        icon="✎",
        action_type="link",
        visible_when=("ativo", "inativo"),
    ),
    AdminActionConfig(
        key="toggle",
        label="Alternar visibilidade",
        icon="👁",
        action_type="toggle_link",
        visible_when=("ativo",),
    ),
    AdminActionConfig(
        key="delete",
        label="Eliminar",
        icon="🗑",
        action_type="post_delete",
        visible_when=("inativo",),
        condition_field="can_delete",
        requires_confirmation=True,
        confirmation_message="Tem a certeza que pretende eliminar este menu?",
    ),
)


MENU_CONFIG = AdminSubprocessConfig(
    key="menu",
    label="Menu",
    singular_label="Menu",
    plural_label="Menus",
    edit_param="settings_edit_key",
    default_target="menu-subprocess-card",
    edit_target="settings-menu-edit-card",
    create_title="Criar menu",
    edit_title="Editar menu",
    active_title="Menus ativos",
    inactive_title="Menus inativos",
    save_endpoint="/settings/menu/menu-save",
    move_endpoint="/settings/menu/menu-move",
    delete_endpoint="/settings/menu/menu-delete",
    repository_name="menu",
    repository_class="appgenesis.admin_subprocesses.repositories.menu_repository.MenuAdminRepository",
    status_field="status",
    active_value="ativo",
    inactive_value="inativo",
    identity_field="key",
    label_field="label",
    mode_field="subprocess_mode",
    edit_key_field="subprocess_edit_key",
    return_url_field="subprocess_return_url",
    enabled=True,
    migration_status="native",
    uses_dynamic_fields=True,
    dynamic_fields_menu_key="sessoes",
    dynamic_fields_section_header_key="custom_menu",
    fields=MENU_FIELDS,
    columns=(
        AdminColumnConfig(key="label", label="MENU LATERAL", source="label", css_class="admin-col-main-v1", always_visible=True),
        AdminColumnConfig(key="entity_number", label="Nº DA ENTIDADE", source="entity_number", css_class="admin-col-number-v1"),
        AdminColumnConfig(key="sidebar_section", label="DEFINIÇÃO", source="sidebar_section_label", css_class="admin-col-section-v1"),
        AdminColumnConfig(key="system", label="SISTEMA", source="visibility_scope_label", css_class="admin-col-system-v1"),
        AdminColumnConfig(key="status", label="ESTADO", source="status_label", css_class="admin-col-status-v1", always_visible=True),
    ),
    table_css_class="admin-subprocess-table-menu-v1",
    actions=MENU_ACTIONS,
    menu_scope="administrativo,sessoes",
    empty_active_message="Sem menus ativos.",
    empty_inactive_message="Sem menus inativos.",
    edit_url_extra_params="admin_tab=contas&settings_action=edit",
    action_form_key_field="menu_key",
    toggle_url_extra_params="admin_tab=contas&settings_action=toggle",
    move_up_condition_field="can_move_up",
    move_down_condition_field="can_move_down",
    create_toggle_in_active_header=True,
)


CONTAS_CONFIG = AdminSubprocessConfig(
    key="contas",
    label="Contas",
    singular_label="Conta",
    plural_label="Contas",
    edit_param="account_edit_id",
    default_target="admin-account-status-card",
    edit_target="admin-account-status-card",
    create_title="Criar conta",
    edit_title="Editar conta",
    active_title="Contas ativas",
    inactive_title="Contas inativas",
    save_endpoint="",
    repository_name="account",
    repository_class="",
    enabled=False,
    migration_status="legacy_pending",
    menu_scope="administrativo,sessoes",
    empty_active_message="Sem contas ativas.",
    empty_inactive_message="Sem contas inativas.",
)


FUNCTIONS_ADMIN_TECHNICAL_FIELDS = (
    # Modulo primeiro: a funcao so da acesso se o modulo estiver ativo na entidade (antes de ler perfis).
    AdminFieldConfig(
        key="module_key",
        label="Módulo",
        input_name="functions_module_key",
        field_type="select",
        required=False,
        options=(),
    ),
    AdminFieldConfig(
        key="label",
        label="Nome da função",
        input_name="functions_label",
        field_type="text",
        required=True,
        max_length=80,
    ),
    AdminFieldConfig(
        key="status",
        label="Estado",
        input_name="functions_status",
        field_type="select",
        required=True,
        options=(
            ("ativo", "Ativo"),
            ("inativo", "Inativo"),
        ),
    ),
    AdminFieldConfig(
        key="system_profile",
        label="Perfil no sistema",
        input_name="functions_system_profile",
        field_type="select",
        required=True,
        options=(
            ("default", "User"),
            ("super_user", "Super User"),
            ("legado", "Legado"),
        ),
    ),
    AdminFieldConfig(
        key="visibility_scope_mode",
        label="Sistema",
        input_name="functions_visibility_scope_mode",
        field_type="select",
        required=True,
        options=(
            ("all", "Default"),
            ("owner", "Owner"),
            ("legado", "Legado"),
        ),
    ),
    AdminFieldConfig(
        key="entity_number",
        label="Entidade",
        input_name="functions_entity_number_display",
        field_type="readonly",
    ),
    AdminFieldConfig(
        key="department_id",
        label="Departamento",
        input_name="functions_department_id",
        field_type="select",
        required=False,
    ),
    AdminFieldConfig(
        key="role_id",
        label="Cargo",
        input_name="functions_role_id",
        field_type="select",
        required=False,
    ),
    AdminFieldConfig(
        key="authorization_profiles",
        label="Perfil de autorização",
        input_name="functions_authorization_profiles",
        field_type="profile_multi",
        required=True,
    ),
    AdminFieldConfig(
        key="hidden_field_rules",
        label="Campos ocultos",
        input_name="functions_hidden_field_rules",
        field_type="hidden_rules",
    ),
)


_FUNCTIONS_ADMIN_COLUMNS = (
    AdminColumnConfig(
        key="label",
        label="FUNÇÕES",
        source="label",
        css_class="admin-col-main-v1",
        always_visible=True,
        sortable=True,
        default_sort="asc",
    ),
    AdminColumnConfig(
        key="system_profile",
        label="PERFIL NO SISTEMA",
        source="system_profile_label",
        css_class="admin-col-text-v1",
    ),
    AdminColumnConfig(
        key="department_id",
        label="DEPARTAMENTO",
        source="department_label",
        css_class="admin-col-text-v1",
    ),
    AdminColumnConfig(
        key="role_id",
        label="CARGO",
        source="role_label",
        css_class="admin-col-text-v1",
    ),
    AdminColumnConfig(
        key="status",
        label="ESTADO",
        source="status_label",
        css_class="admin-col-status-v1",
        always_visible=True,
    ),
)

FUNCTIONS_ADMIN_CONFIG = AdminSubprocessConfig(
    key="funcoes_administrativas",
    label="Funções administrativas",
    singular_label="Função",
    plural_label="Funções",
    edit_param="functions_edit_key",
    copy_param="functions_copy_key",
    row_click_edit=True,
    default_target="funcoes-administrativas-card",
    edit_target="funcoes-administrativas-form-card",
    edit_url_extra_params="admin_tab=funcoes_administrativas",
    create_title="Criar função",
    edit_title="Editar função",
    active_title="Funções ativas",
    inactive_title="Funções inativas",
    active_card_id="funcoes-administrativas-active-card",
    inactive_card_id="funcoes-administrativas-inactive-card",
    active_table_id="funcoes-administrativas-active-table",
    inactive_table_id="funcoes-administrativas-inactive-table",
    active_limiter_id="funcoes-administrativas-active-limiter",
    inactive_limiter_id="funcoes-administrativas-inactive-limiter",
    save_endpoint="/users/functions/save",
    create_endpoint="/users/functions/save",
    update_endpoint="/users/functions/save",
    delete_endpoint="/users/functions/delete",
    repository_name="functions",
    repository_class="appgenesis.admin_subprocesses.repositories.functions_repository.FunctionsAdminRepository",
    status_field="status",
    active_value="ativo",
    inactive_value="inativo",
    identity_field="key",
    label_field="label",
    mode_field="functions_mode",
    edit_key_field="original_functions_key",
    # O handler /users/functions/delete le a chave em functions_key.
    action_form_key_field="functions_key",
    return_url_field="functions_return_url",
    create_mode_value="create",
    edit_mode_value="edit",
    enabled=True,
    migration_status="native",
    form_grid_css_class="admin-subprocess-grid-auth-profile-v1",
    fields=FUNCTIONS_ADMIN_TECHNICAL_FIELDS,
    columns=_FUNCTIONS_ADMIN_COLUMNS,
    actions=AUTHORIZATION_PROFILE_CONFIG.actions,
    create_toggle_in_active_header=True,
    menu_scope="administrativo",
    empty_active_message="Sem funções ativas.",
    empty_inactive_message="Sem funções inativas.",
)


# Estado e nome do departamento vem dos campos adicionais (custom_estado, custom_nome_do_departamento).
DEPARTAMENTOS_ADMIN_TECHNICAL_FIELDS: tuple[AdminFieldConfig, ...] = ()

_DEPARTAMENTOS_ADMIN_COLUMNS = tuple(
    replace(column, label="DEPARTAMENTO") if column.key == "label" else column
    for column in AUTHORIZATION_PROFILE_CONFIG.columns
    if column.key in {"label", "status"}
)

# Eliminar departamento usa o texto do departamento, não o do perfil de autorização.
DEPARTAMENTOS_ADMIN_ACTIONS: tuple[AdminActionConfig, ...] = tuple(
    replace(action, confirmation_message="Tem a certeza que pretende eliminar este departamento?")
    if action.key == "delete"
    else action
    for action in AUTHORIZATION_PROFILE_CONFIG.actions
)

DEPARTAMENTOS_ADMIN_CONFIG = AdminSubprocessConfig(
    key="departamentos",
    label="Departamentos",
    singular_label="Departamento",
    plural_label="Departamentos",
    edit_param="departments_edit_key",
    row_click_edit=True,
    # Sem o target o servidor abre a aba Sessoes (menu=sessoes).
    edit_url_extra_params="admin_tab=departamentos&target=departamentos-form-card",
    default_target="departamentos-card",
    edit_target="departamentos-form-card",
    create_title="Criar departamento",
    edit_title="Editar departamento",
    active_title="Departamentos ativos",
    inactive_title="Departamentos inativos",
    active_card_id="departamentos-active-card",
    inactive_card_id="departamentos-inactive-card",
    active_table_id="departamentos-active-table",
    inactive_table_id="departamentos-inactive-table",
    active_limiter_id="departamentos-active-limiter",
    inactive_limiter_id="departamentos-inactive-limiter",
    save_endpoint="/users/departments/save",
    create_endpoint="/users/departments/save",
    update_endpoint="/users/departments/save",
    delete_endpoint="/users/departments/delete",
    repository_name="departments",
    repository_class="appgenesis.admin_subprocesses.repositories.departments_repository.DepartmentsAdminRepository",
    status_field="status",
    active_value="ativo",
    inactive_value="inativo",
    identity_field="key",
    label_field="label",
    mode_field="departments_mode",
    edit_key_field="original_departments_key",
    return_url_field="departments_return_url",
    create_mode_value="create",
    edit_mode_value="edit",
    enabled=True,
    migration_status="native",
    form_grid_css_class="",
    uses_dynamic_fields=True,
    dynamic_fields_menu_key="sessoes",
    dynamic_fields_section_header_key="custom_departamentos",
    supports_multiply_fields=True,
    fields=DEPARTAMENTOS_ADMIN_TECHNICAL_FIELDS,
    columns=_DEPARTAMENTOS_ADMIN_COLUMNS,
    actions=DEPARTAMENTOS_ADMIN_ACTIONS,
    create_toggle_in_active_header=True,
    menu_scope="sessoes",
    empty_active_message="Sem departamentos ativos.",
    empty_inactive_message="Sem departamentos inativos.",
)


ADMIN_SUBPROCESS_REGISTRY = {
    ENTIDADE_CONFIG.key: ENTIDADE_CONFIG,
    SESSOES_CONFIG.key: SESSOES_CONFIG,
    AUTHORIZATION_PROFILE_CONFIG.key: AUTHORIZATION_PROFILE_CONFIG,
    FUNCTIONS_ADMIN_CONFIG.key: FUNCTIONS_ADMIN_CONFIG,
    DEPARTAMENTOS_ADMIN_CONFIG.key: DEPARTAMENTOS_ADMIN_CONFIG,
    UTILIZADOR_CONFIG.key: UTILIZADOR_CONFIG,
    ADMIN_SISTEMA_CONFIG.key: ADMIN_SISTEMA_CONFIG,
    MENU_CONFIG.key: MENU_CONFIG,
    CONTAS_CONFIG.key: CONTAS_CONFIG,
}


def get_admin_subprocess_config(key: str) -> AdminSubprocessConfig | None:
    return ADMIN_SUBPROCESS_REGISTRY.get(str(key or "").strip().lower())


def require_admin_subprocess_config(key: str) -> AdminSubprocessConfig:
    config = get_admin_subprocess_config(key)

    if config is None:
        raise KeyError(f"Subprocesso administrativo não configurado: {key}")

    return config


def list_admin_subprocess_configs() -> tuple[AdminSubprocessConfig, ...]:
    return tuple(ADMIN_SUBPROCESS_REGISTRY.values())


def list_enabled_admin_subprocess_configs() -> tuple[AdminSubprocessConfig, ...]:
    return tuple(
        config
        for config in ADMIN_SUBPROCESS_REGISTRY.values()
        if config.enabled
    )
