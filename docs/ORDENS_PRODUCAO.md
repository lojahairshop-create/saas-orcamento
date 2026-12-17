# Aprovação em um clique e ordem de produção

Em homologação, aplicar 013_ordens_producao.sql após as migrações anteriores e habilitar ORDENS_PRODUCAO_HABILITADAS=true no backend e NEXT_PUBLIC_ORDENS_PRODUCAO_HABILITADAS=true no frontend.

A transição para aprovado aciona trigger transacional, com uma OP única por orçamento e snapshot técnico, sem custos ou preços. A reprovação não cria OP. Não há backfill de orçamentos antigos. A OP permanece aguardando conferência; não inicia fabricação. Por segurança, reversão de aprovação e exclusão de orçamento com OP ficam bloqueadas até implementação de fluxo próprio. Códigos/revisões/arquivos podem estar ausentes nos dados históricos; a OP indica pendência. Os tempos mantêm a unidade registrada e exigem conferência quanto a unitário/lote. Não inclui arquivos CAD anexados, roteiro validado ou tolerâncias ainda não persistidos.

A baixa de estoque preexistente é posterior ao update e não é transacional com a OP: precisa de homologação específica, especialmente retalhos e concorrência. Não liberar produção antes disso. A interface oferece impressão/salvar PDF da OP sem mudar o template comercial.

## Matriz de homologação
- Aprovar rascunho com itens: status aprovado e exatamente uma OP, dados congelados.
- Repetir/clique concorrente: sem segunda OP.
- Reprovar: nenhuma OP.
- Falha na inserção da OP: status anterior preservado.
- Orçamento vazio: aprovação bloqueada.
- Usuários distintos: nenhum acesso cruzado.
- Orçamento anterior à migração: não gera OP retroativa.
- Conferir materiais, quantidades, processos, tempos, impressão e estoque. Testar reedição de aprovado; a OP preserva o snapshot inicial.
- Executar build, regressão e validar RLS/grants em ambiente isolado.

## Prazo operacional obrigatório
Na aprovação, o operador informa manualmente a data de entrega (calendário, hoje ou futuro em America/Sao_Paulo). A confirmação envia status e prazo_op no mesmo update, e a OP guarda data_entrega; prazo_entrega comercial fica intacto. Cancelar o diálogo não altera status. Reprovar não pede data. A migração 013 ainda não foi aplicada; aplicar esta versão revisada apenas em homologação. Habilitar as flags de OP em conjunto com a migração. Testar falta de prazo, passado, data válida, cancelamento, concorrência e impressão.