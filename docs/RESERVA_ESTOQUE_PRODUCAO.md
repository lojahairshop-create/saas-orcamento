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

## Implantação gradual: atualização a partir do legado e rollback seguro

O teste PostgreSQL também semeia orçamentos (inclusive aprovado), itens e estoque (inclusive retalho vinculado e reservado pelo modelo antigo) **após 011 e antes de 012**. Compara todos os campos preexistentes após aplicar 012–016, verifica ausência de OP/reserva retroativa e aprova um orçamento manual por meio do serviço de status com as flags desligadas. Não migra saldos antigos por tentativa de dedução; a nova coluna `quantidade_reservada` começa com zero.

Após instalar o schema, existem dois modos suportados para novas aprovações:

| Flags backend | Comportamento |
|---|---|
| `ORDENS_PRODUCAO_HABILITADAS=false` e `ESTOQUE_RESERVA_HABILITADA=false` | A API mantém o fluxo antigo de aprovação manual (sem OP nem prazo operacional, baixa legada). Rascunhos do agente/contornos e planos com origem explícita ficam bloqueados para evitar uma baixa incorreta. |
| Ambas `true` | Aprovação com prazo real e arranjo validado, via RPC transacional; reserva física, OP, baixa somente após corte conferido. Rascunhos antigos sem arranjo compatível precisam de nova revisão antes de aprovar. |
| Apenas uma `true` | HTTP 503 antes de qualquer alteração de status/estoque. Não usar OP isolada com a baixa legada. |

As flags frontend correspondentes (`NEXT_PUBLIC_ORDENS_PRODUCAO_HABILITADAS` e `NEXT_PUBLIC_ESTOQUE_RESERVA_HABILITADA`) têm de coincidir com o backend. Ambas são decididas no build. A interface informa quando estiverem inconsistentes; o backend e o banco mantêm as proteções mesmo se o cliente estiver desatualizado.

O banco não aceita INSERT já aprovado, nem UPDATE para aprovado com papel `authenticated`, mesmo sem prazo ou com marcador de movimento forjado. O serviço legado pode aprovar sem prazo apenas fora do fluxo comercial novo. A origem do fluxo do agente fica explícita em `nesting_json[*].origem_fluxo` (não confundir com a origem **física** da chapa). O trigger também reconhece a metadata de rascunhos do agente anteriores a esse campo. Não é possível desviar o arranjo comercial para a aprovação antiga usando apenas um prazo.

**Inspeção preliminar somente leitura em staging autorizado.** Antes de escolher migrações, conferir histórico, colunas e objetos já instalados, e contar inconsistências sem expor registros de clientes:
```sql
begin read only;
set local statement_timeout = '10s';
select relname, relrowsecurity from pg_class c join pg_namespace n on n.oid=c.relnamespace
where n.nspname='public' and relname in
 ('arranjos','orcamentos','orcamento_itens','estoque_chapas','agente_ia_memoria','ordens_producao',
  'agente_ia_criacoes','parametros_dobra','op_reserva_chapas');
select table_name,column_name,data_type,is_nullable from information_schema.columns
where table_schema='public' and (table_name,column_name) in
 (('orcamentos','nesting_json'),('orcamentos','prazo_op'),
  ('orcamento_itens','source_metadata'),('orcamento_itens','chapa_arranjada'),
  ('orcamento_itens','valor_pintura'),('orcamento_itens','valor_final'),('estoque_chapas','quantidade_reservada'));
select p.oid::regprocedure as assinatura,md5(pg_get_functiondef(p.oid)) as revisao
from pg_proc p join pg_namespace n on n.oid=p.pronamespace
where n.nspname='public' and p.proname in ('update_modified_column','gerar_op_na_aprovacao',
 'salvar_rascunho_agente','snapshot_reserva_op','aprovar_reserva_op','finalizar_chapa_op','proteger_orcamento_op_reservada');
select count(*) filter (where quantidade < 0) as saldo_negativo,
       count(*) filter (where created_by is null) as sem_responsavel,
       count(*) filter (where status='reservado' or orcamento_id is not null) as vinculos_legados
from public.estoque_chapas;
rollback;
```

Se 001–011 estiverem completos e 012–016 ainda não tiverem sido aplicados:
1. Confirmar que não é produção, fazer backup recuperável e acordar janela de manutenção. Conferir `update_modified_column`/trigger de 011; nunca recriar tabelas de arranjo já existentes.
2. Resolver manualmente eventuais saldos negativos, registros sem dono e divergências do histórico (não apagar nem atribuir material a usuários arbitrariamente). Aplicar somente 012–016, em ordem. Em banco vazio, aplicar 001–016. Se houver qualquer revisão anterior de 012–016 já instalada, parar e preparar uma migração incremental correspondente; os scripts dessas versões não são reexecutáveis.
3. Validar o aplicativo com flags desligadas e depois ligar as duas flags de reserva/OP em conjunto em backend e frontend de staging, além das demais flags do agente necessárias. Confirmar integração, autenticação/RLS reais e PDFs industriais anonimizados.
4. Antes de produção, exigir aceite do operador e teste de recuperação de backup. Não ativar flags automaticamente. Não prometer ótimo global, planificação complexa sem evidência ou saída CNC homologada.

**Rollback:** não remover tabelas, colunas, OPs ou reservas após uso. Desligar primeiro as entradas de novos fluxos, manter a tela e as rotas de produção/reserva disponíveis durante a drenagem, realizar corte/liberação com conferência, conferir o saldo reservado e encerrar os movimentos pendentes. Só depois voltar ao modo legado e sincronizar as duas flags no backend/frontend. Mesmo se alguém desligar as flags prematuramente, o banco bloqueia nova aprovação antiga enquanto houver chapa própria reservada naquele usuário. A proteção não torna a baixa legada atomicamente transacional e não substitui uma janela coordenada para mudanças de versão; não executar versões antigas e novas em paralelo escrevendo no mesmo banco.

**Evidência local da revisão de implantação:** 424 testes principais com PostgreSQL 16.2 e PDFs + 5 QA, 46 Vitest, TypeScript e build Next.js aprovados; benchmark 18/18 arranjos completos e válidos. Navegação Chromium headless com Next.js de produção local e FastAPI reais, usando PostgreSQL descartável e somente o transporte local de teste para SELECT/RPC e autenticação sintética. Com o seed 002 original, foram simulados, persistidos, visualizados, exportados em PDF, aprovados e encerrados quatro orçamentos sintéticos: inox de estoque, aço carbono comprado, alumínio comprado e alumínio do cliente. Conferência do peso físico e comercial na tela, somente peso físico na OP, seleção das origens, recebimento e corte explícitos, reserva do inox (2 livres → 1 livre + 1 reservado → 1 livre), retalho medido cadastrado e ausência de mudança de saldo próprio nas outras três operações. Zero erros JS ou HTTP não esperados (excluído favicon se ausente). Não substitui o teste com Supabase Auth/PostgREST nativos, arquivos reais ou corte industrial físico.
