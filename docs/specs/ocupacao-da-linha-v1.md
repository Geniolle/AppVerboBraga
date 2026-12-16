# Ocupação da linha (regra global dos formulários de processo) — v1

Vale para os formulários de edição e para a **visualização** de **todos os processos, existentes e futuros**, incluindo **Meus dados**.
Configura-se em *Configuração dos campos → Layout do campo*.

## Regra

1. O formulário usa uma grelha de 12 colunas.
2. **Ocupação da linha = Padrão**: os campos entram de 3 em 3, pela ordem da configuração, na próxima linha livre.
3. **Ocupação da linha = Linha N**: o campo fica na linha N, junto com os outros campos da mesma linha N.
4. A largura de cada campo é 12 colunas divididas pelos campos dessa linha. Uma linha com 2 campos dá metade a
   cada um; uma linha com 1 campo ocupa a largura toda.
5. **Ocupação no formulário**:
   - *Linha sozinha*: o campo ocupa uma linha própria.
   - *Linha inteira*: o campo vai do seu lugar até ao fim da linha.
   - *Multiplicar*: o bloco de itens ocupa uma linha própria.
   Com estas ocupações a Ocupação da linha não se aplica (o servidor recusa a combinação).
6. Só contam os campos **visíveis**: campos de outra aba (secção) ou ocultos por Campos subsequentes não ocupam
   lugar. A distribuição é recalculada ao trocar de aba, ao entrar em edição, ao mudar valores e ao redimensionar.
7. Até 1100px manda a regra global de colunas responsivas (`docs/specs/colunas-responsivas-v1.md`); até 720px,
   uma coluna.

## Implementação

- `applyProcessRowSizesV1` / `relayoutProcessGridV1` em `static/js/new_user/06_dynamic_process_card.js`
  (ordem visual pelo CSS `order` quando existe).
- Processos: `#dynamic-process-card` e editor em linha. Meus dados: `#perfil-pessoal-card .profile-edit-form`
  (`setupMeuPerfilRowLayoutV1` em `static/js/new_user/08_meu_perfil.js`; `occupation` e `row_size` vêm de
  `profile_personal_custom_field_meta` em `appgenesis/services/page.py`).
- Um processo novo não precisa de nada: usa o mesmo formulário e a mesma função. Um formulário de processo novo
  com grelha própria tem de chamar `relayoutProcessGridV1` na sua grelha.
