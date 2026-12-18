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

## Consolidação dos PRs #14 e #15 — fluxo industrial integrado

A rotação adaptativa e a homologação transacional passam a coexistir na mesma árvore. O teste de integração usa os serviços reais de orçamento, rascunho e reserva, substituindo **somente o transporte PostgREST** por consultas e chamadas às RPCs no PostgreSQL 16.2 descartável. Não usa os dicionários de estoque simulados para efetuar/resolver a reserva.

Casos sintéticos executados de ponta a ponta:
- Barra de 1080 × 10 mm em retalho 1000 × 500 mm com 2 mm de folga, exigindo rotação fora da grade de 15°.
- Moldura 300 × 300 mm com miolo inclinado 23°, inserto 210 × 20 mm efetivamente contido no miolo, retalho externo medido e cadastrado.
- Motor → catálogo/preço de reposição → prévia sem escrita → RPC real de criação do rascunho → leitura do contorno persistido → prévia de reserva → aprovação com prazo → reserva atômica → corte confirmado → baixa e cadastro das sobras medidas, com repetição idempotente de rascunho, aprovação e corte. O saldo antes/depois (disponível, reservado) é verificado diretamente no banco: (1,0) → (0,1) → (0,0).

**Proteção de banco de testes:** o fixture por padrão usa `pgserver` descartável. Para uma instância TCP local criada exclusivamente para teste, defina `TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:PORTA/postgres` e `METALCUT_PG_DESCARTAVEL=1`; a conexão explícita rejeita nomes/hosts remotos, redirecionamento via hostaddr/serviço e banco local já inicializado com tabelas ou papéis operacionais. O teste cria roles e aplica as migrações: nunca apontá-lo para staging ou produção, mesmo com o prefixo de teste. Não reutilizar instância após a suíte. Em ambiente sem suporte a socket Unix, foi usado servidor local TCP com `unix_socket_directories=''`; nenhuma credencial remota, porta pública ou conexão com banco existente.

**Validações locais da consolidação:** 411 testes principais (incluindo 24 de homologação PostgreSQL e proteção da URI), 5 QA scripts, 45 Vitest, TypeScript sem erros, build Next.js com 12 rotas e benchmark True Shape 18/18 completos e válidos (2,641 s). A suíte de concorrência foi executada com conexões TCP reais ao PostgreSQL 16.2; shims apenas para extensões ausentes conforme fixture. Os arquivos industriais utilizados nos novos casos são geometrias sintéticas; não houve corte físico. A ponte de testes não homologa PostgREST/GoTrue nativos.

**Próxima homologação:** verificar primeiro, em modo somente leitura, o histórico e o estado do schema de um ambiente staging separado e autorizado. Não reaplicar indiscriminadamente migrações previamente instaladas; se uma revisão antiga de 011–016 já estiver aplicada, preparar uma migração aditiva específica após verificar as diferenças. Confirmar backup e autorização antes de qualquer alteração nesse ambiente. Validar login real, RLS via JWT/PostgREST, flags desabilitadas/habilitadas, PDFs/DXFs reais anonimizados, planificação calibrada e fluxo comercial no navegador. Nenhuma alteração de banco remoto, ativação de flags ou deploy faz parte desta consolidação.
