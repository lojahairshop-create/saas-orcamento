# Reserva de material por ordem de produção

## Regras aprovadas
- Material do cliente: apenas serviços, sem reservar material próprio ou registrar sobras da empresa.
- Material próprio (inteira/retalho): valor de reposição atual por kg; a precificação continua no motor comercial. Esta etapa não calcula preço.
- Aprovação + criação da OP: reserva transacional de **uma unidade física por chapa do arranjo confirmado**.
- Corte realizado e sobras físicas conferidas: baixa definitiva; retalhos medidos e confirmados entram no estoque. Nenhuma sobra teórica é cadastrada.
- Reserva não cortada pode ser devolvida exatamente uma vez. A devolução não cancela a OP nem autoriza fabricação; revisão/cancelamento formal da OP é outra etapa.

## Homologação, não produção

Aplicar `backend/sql/016_reserva_estoque_producao.sql` depois das migrações anteriores, em banco de homologação. Habilitar no backend `ORDENS_PRODUCAO_HABILITADAS=true` e `ESTOQUE_RESERVA_HABILITADA=true`; no frontend, as equivalentes `NEXT_PUBLIC_ORDENS_PRODUCAO_HABILITADAS=true` e `NEXT_PUBLIC_ESTOQUE_RESERVA_HABILITADA=true` durante o build. Flags padrão desligadas. Não aplicar em produção sem homologação. Não desligar o fluxo novo para realizar baixa pelo legado após iniciar OPs controladas.

`quantidade` = disponível; `quantidade_reservada` = comprometida. Saldo físico antes do corte = soma. Ex.: 3 disponíveis + 0 reservadas → aprovar 1 → 2 disponíveis + 1 reservada → cortar → 2 disponíveis + 0 reservadas. Não há segunda dedução. Saldo exibido na tela Estoque. Edição/exclusão direta de um registro com reserva ativa é travada até encerrar. O plano de orçamento aprovado permanece imutável. RLS de estoque passa a filtrar pelo proprietário, e RPCs antigas de estoque só ficam disponíveis ao service_role do backend.

## Fluxo e contrato
1. `GET /orcamentos/{id}/plano-reserva`: lê snapshot canônico do banco e reconstrói uma chapa por bin. Exige layout inteligente retangular ou de contorno real completo e IDs de origem de cada item. Cada chapa deve conter material, liga, espessura e origem cliente/próprio homogêneos.
2. `PATCH /orcamentos/{id}/status`: status aprovado, prazo_op e `plano_estoque={fingerprint,chapas:[{indice,origem,estoque_id}]}`. As dimensões e quantidades são reconstruídas no backend, jamais aceitas do navegador. Se houver ID de estoque no layout salvo, ele é fixo; caso contrário, o operador escolhe entre estoque compatível e compra. Cliente é fixo. As orientações de largura/comprimento devem corresponder exatamente; não se troca orientação implicitamente.
3. RPC `aprovar_reserva_op` trava orçamento, revalida snapshot e linhas de estoque em ordem determinística, impede saldo negativo, aprova e cria OP via trigger 013, insere as chapas físicas; qualquer falha reverte toda a transação. Retry com plano e prazo iguais devolve a mesma OP. Estoque projetado não entra no saldo. O fluxo de baixa antigo não é executado nesta aprovação.
4. `GET /producao/{id}/chapas`: mostra status e material por chapa. Compra permanece pendente até confirmação de recebimento. Cliente nunca gera retalho próprio.
5. `POST /producao/{id}/chapas/{chapa_id}/confirmar`: `{acao:"corte"|"liberar",confirmado:true,compra_recebida:false,retalhos:[{x,y,largura,comprimento}]}`. Serviço confirma cabeçalho/tenant e trava chapa da OP. Somente medidas reais, dentro da mesma faixa externa conservadora da prévia comercial e sem sobreposição, com dimensão até duas casas decimais. As faixas são um limite conservador, não uma sugestão automática de peças recuperadas. Sobras de cliente permanecem fora do estoque. Compra exige confirmação física do recebimento. Repetição idêntica não gera nova baixa/retalho; divergência devolve 409.
6. Layout legado que reserva sobras antes de aprovar é bloqueado com a flag nova; sem flag continua o fluxo anterior. Orçamentos antigos com reservas/sobras legadas precisam revisão, não se migram automaticamente.

## Integração com arranjo misto (PRs #11 e #12)
O motor comercial deve salvar `nesting_json` como uma lista de bins físicos completos com:
- `modo_cobranca`: `inteligente` (retangular) ou `contorno_inteligente` (True Shape); `source_item_ids` ordenado por índice do layout; `dimensao:[largura,comprimento]`.
- `nesting_result.pecas_posicionadas[*].id` (índice inteiro) ou `placements[*].part_id` (`codigo_indiceDaInstancia`, índice a partir de zero).
- `origem:"estoque"|"compra"|"cliente"` e `estoque_id` somente para estoque — jamais trocar uma origem já confirmada. `analise_cobranca.decisao` deve ser `material_cliente` se cliente; `analise_cobranca.retalhos_candidatos` contém os retângulos externos conservadores (x,y,largura,comprimento).
- Para estoque fixo: `tipo_registro` e `identidade_estoque:{material,tipo_material}` guardam a classificação e grafia exata da linha retornada pelo banco, com equivalência normalizada ao catálogo. A aprovação compara os dados exatos sob lock, incluindo `tipo_registro_estoque`, sem aceitar troca silenciosa da chapa. Estoque antes vinculado a orçamento ou com status legado reservado/consumido não participa da prévia.
- Itens persistidos com liga/material/espessura e quantidades correspondentes. Não usar marcador legado `origem_material=retalho_<uuid>`.
A integração mista é testada em conjunto: True Shape + custos → rascunho → reconstrução do plano → RPC. Somente os itens e bins persistidos determinam o plano. Material do cliente tem origem `cliente` no resultado e área de compra zero. Para rascunhos transitórios rotulados compra, cuja cobrança e itens confirmam fornecimento do cliente, a aprovação reconhece o cliente; rascunho misto anterior sem identidade do estoque deve ser recalculado e salvo novamente. Aprovação de arranjo com origem explícita é bloqueada quando a flag de reserva está desligada, evitando a baixa legada incorreta. A tela de estoque diferencia saldo livre e registros indisponíveis do legado.
Nenhuma migração 016 foi aplicada em ambiente remoto; a versão integrada acrescenta `tipo_registro_estoque` à própria migração ainda não publicada em banco.

## Testes
`pytest tests/test_reserva_estoque_producao.py tests/test_fluxo_estoque_producao_integrado.py`; regressão geral `pytest tests/ --ignore=tests/qa_scripts`. O teste SQL `backend/tests/sql/test_reserva_estoque_producao.sql` usa um usuário de teste e reverte todos os seus fixtures:
```
psql -v usuario_id=UUID -f backend/tests/sql/test_reserva_estoque_producao.sql
```
Validação local em PostgreSQL 16.2 multi-sessão descartável (`backend/tests/test_homologacao_fluxo_industrial_pg.py`) aplicando sequencialmente `001`..`016` (com shim apenas para extensões `uuid-ossp`/`pg_cron` ausentes no binário embarcado), além dos scripts `backend/tests/sql/test_ordens_producao.sql` e `backend/tests/sql/test_reserva_estoque_producao.sql`. Cobertura executada com conexões TCP concorrentes reais:
- 6 aprovações simultâneas disputando a última chapa disponível (exatamente 1 vence; 5 revertidas sem OP e sem saldo negativo).
- Reserva multi-chapas concorrente em ordem inversa (`[e1,e2]` vs `[e2,e1]`) sem deadlock e com rollback atômico da reserva parcial.
- Idempotência concorrente (5× aprovação simultânea do mesmo orçamento, 5× corte idêntico, 5× devolução idêntica, 5× `salvar_rascunho_agente` com mesma chave) e conflito de ações (`corte` vs `liberar`, planos divergentes, mutação concorrente de itens vs aprovação).
- Confirmações simultâneas em duas chapas distintas do mesmo `estoque_id`, corrida `liberar` vs `aprovar`, validação de sobras (sobreposição, casas decimais, faixas externas) e reúso de retalho gerado em nova OP.
- Isolamento entre usuários, políticas RLS (`authenticated`, `anon`), bloqueio de bypass do marcador `metalcut.movimento_op`, privilégios mínimos efetivos de `service_role` sob `ALTER DEFAULT PRIVILEGES` do Supabase e bloqueio de saldo negativo em banco (`estoque_chapas_quantidade_nao_negativa`) e API (`EstoqueChapaUpdate`).
- Pendências antes de produção: homologação em Supabase staging real com PostgREST/JWT reais, extensão `pg_cron` nativa, validação interativa no navegador e PDFs/DXFs industriais reais. Fazer backup de staging antes de aplicar migrações. Somente retalhos retangulares externos são registrados aqui; retalho irregular requer geometria e cadastro próprio futuro.
