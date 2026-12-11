# Multiplicar ligado a um campo de quantidade

Configuração dos campos → Layout do campo → Ocupação = Multiplicar → **Campo de quantidade** (opcional,
campos numéricos do mesmo menu, fora do grupo). Vale para todos os processos, Meus dados incluído.

- Vazio: manual, com "+" e "−".
- Com campo ligado: o número indicado manda no número de linhas (até ao máximo do grupo); sem "+" nem "−".
- Baixar o número com dados gravados nas linhas a mais é recusado. Para diminuir: limpar essas linhas,
  gravar e só depois baixar o número.
- Número igual ao gravado: linhas gravadas acima dele (anteriores à ligação) ficam intactas.
- Campo de quantidade oculto por campos subsequentes: a ligação não se aplica.

Implementação: `appgenesis/services/process_settings/multiply_link.py` (servidor),
`05_dynamic_process_quantity.js` (processos) e `13_meu_perfil_runtime.js` (Meus dados).
