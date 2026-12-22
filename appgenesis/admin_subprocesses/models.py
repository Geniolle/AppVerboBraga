
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


AdminSubprocessMode = Literal["create", "edit"]
AdminSubprocessStatus = Literal["ativo", "inativo"]
AdminColumnSortType = Literal["text", "number"]
AdminColumnDefaultSort = Literal["", "asc", "desc"]


@dataclass(frozen=True)
class AdminFieldConfig:
    key: str
    label: str
    input_name: str
    field_type: str = "text"
    required: bool = False
    options: tuple[tuple[str, str], ...] = ()
    placeholder: str = ""
    max_length: int | None = None
    readonly_on_create: bool = False
    readonly_on_edit: bool = False
    css_class: str = ""
    default_value: str = ""
    # Select dependente: cada opcao pertence a um grupo; so aparecem as opcoes do grupo
    # escolhido no select indicado em depends_on_input (input_name).
    option_groups: tuple[tuple[str, str], ...] = ()
    depends_on_input: str = ""
    # Campo bloqueado (disabled) no formulario; o servidor aplica o mesmo valor.
    locked: bool = False
    # Select de selecao multipla (valores separados por virgula no armazenamento).
    multiple: bool = False
    # Todas as opcoes marcadas por defeito ao criar (o utilizador desmarca o que nao quer).
    default_all: bool = False
    # Objeto de autorizacao: por campo, dois interruptores (Visualizar e Alterar).
    object_levels: bool = False
    # Dados do campo montados pelo servidor (ex.: JSON dos processos e campos do editor de regras).
    source_json: str = ""


@dataclass(frozen=True)
class AdminColumnConfig:
    key: str
    label: str
    source: str
    align: str = "left"
    css_class: str = ""
    sortable: bool = False
    sort_type: AdminColumnSortType = "text"
    default_sort: AdminColumnDefaultSort = ""
    hide_order: int = 0
    responsive_priority: int = 0
    always_visible: bool = False
    status_class_source: str = ""
    sort_value_source: str = ""


@dataclass(frozen=True)
class AdminActionConfig:
    key: str
    label: str
    icon: str
    action_type: str = "link"
    route_name: str = ""
    visible_when: tuple[str, ...] = ("ativo", "inativo")
    requires_confirmation: bool = False
    confirmation_message: str = ""
    condition_field: str = ""


@dataclass(frozen=True)
class AdminSubprocessConfig:
    key: str
    label: str
    singular_label: str
    plural_label: str
    edit_param: str
    default_target: str
    edit_target: str
    create_title: str
    edit_title: str
    active_title: str
    inactive_title: str
    save_endpoint: str
    create_endpoint: str = ""
    update_endpoint: str = ""
    move_endpoint: str = ""
    delete_endpoint: str = ""
    repository_name: str = ""
    repository_class: str = ""
    status_field: str = "status"
    active_value: str = "ativo"
    inactive_value: str = "inativo"
    identity_field: str = "key"
    label_field: str = "label"
    mode_field: str = "subprocess_mode"
    edit_key_field: str = "subprocess_edit_key"
    return_url_field: str = "subprocess_return_url"
    create_mode_value: str = "create"
    edit_mode_value: str = "edit"
    enabled: bool = True
    migration_status: str = "native"
    fields: tuple[AdminFieldConfig, ...] = ()
    columns: tuple[AdminColumnConfig, ...] = ()
    actions: tuple[AdminActionConfig, ...] = ()
    empty_active_message: str = ""
    empty_inactive_message: str = ""
    searchable: bool = True
    paginated: bool = True
    page_size_options: tuple[int, ...] = (5, 10, 20)
    default_page_size: int = 5
    menu_scope: str = ""
    edit_url_extra_params: str = ""
    action_form_key_field: str = ""
    toggle_url_extra_params: str = ""
    move_up_condition_field: str = ""
    move_down_condition_field: str = ""
    table_css_class: str = ""
    active_card_id: str = ""
    inactive_card_id: str = ""
    active_table_id: str = ""
    inactive_table_id: str = ""
    active_limiter_id: str = ""
    inactive_limiter_id: str = ""
    status_badge_class: str = ""
    view_link_param: str = ""
    uses_dynamic_fields: bool = False
    dynamic_fields_menu_key: str = ""
    dynamic_fields_section_header_key: str = ""
    # O repositorio grava linhas quantity__*: campos com Ocupacao = Multiplicar abrem com + e -.
    supports_multiply_fields: bool = False
    create_toggle_in_active_header: bool = False
    form_grid_css_class: str = ""
    copy_param: str = ""
    row_click_edit: bool = False


@dataclass
class AdminSubprocessState:
    config: AdminSubprocessConfig
    mode: AdminSubprocessMode = "create"
    edit_key: str = ""
    edit_data: dict[str, Any] | None = None
    active_rows: list[dict[str, Any]] = field(default_factory=list)
    inactive_rows: list[dict[str, Any]] = field(default_factory=list)
    success: str = ""
    error: str = ""
    menu_key: str = "administrativo"
    menu_scope: str = "administrativo"
    return_url: str = ""
    resolved_dynamic_fields: list[dict[str, Any]] = field(default_factory=list)
    edit_values: dict[str, Any] = field(default_factory=dict)
    prefill_values: dict[str, Any] = field(default_factory=dict)

    @property
    def is_editing(self) -> bool:
        return self.mode == "edit" and bool(self.edit_data)

    @property
    def target_card_id(self) -> str:
        if self.is_editing:
            return self.config.edit_target
        return self.config.default_target
