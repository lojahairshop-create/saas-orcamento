# Edição segura — integração na cópia em uso

Base: branch feature/metalcut-2-0-unificado, commit860adc2, em C:/Users/delfi/New Projet/MetalCut-Homologacao. Esta pasta foi identificada pelo processo que serve a interface na porta3011. A API usa a porta8011 e o Supabase exclusivamente local.

A primeira auditoria e o desenvolvimento inicial ocorreram na branch feature/metalcut-pro-2-autonomo (81b289e), outra cópia. A integração aqui foi adaptada aos arquivos ativos, preservando interface, autenticação renovável, numeração/OP e calibração dos tempos por lote do Antigravity.

## Alterações

- Consultar orçamento preserva valores calculados, zeros, operações e metadados salvos. Não consulta preços atuais para refazer a conta durante uma leitura.
- Edição salva itens, cabeçalho, totais, arranjo e cópia anterior por uma única RPC transacional, com validação de dono, versão e base dos itens.
- As telas enviam a versão aberta. Versão antiga recebe conflito; uma falha intermediária não deixa os itens apagados.
- Editor de itens do chat preserva a composição integral e permite consultar/baixar revisões anteriores. Download é uma cópia JSON; não há restauração automática pela tela.
- Itens intactos preservam o cálculo registrado. Identidade por ID, com compatibilidade por código único para clientes antigos.
- Regras de preparação por lote permanecem. Mudança de quantidade em lote calibrado continua exigindo recálculo no chat ou preço final explicitamente fixado, conforme a regra existente. Não foi introduzida proporcionalidade fictícia para compras de barras/chapas.
- Roteiro FF sem tempo de corte a laser não ganha uma operação de laser por causa de uma entrada padrão.
- Credencial local reconhece DPAPI, migra arquivo legado em texto aberto na leitura e grava atomicamente. Trocar apenas o modelo preserva a chave. Produção continua usando variáveis privadas do backend; a máscara retorna apenas disponibilidade.

## Banco

O banco local já continha as migrações017 de clientes,018 de condições comerciais,019 de leitura automática e020 de OP. A cópia ativa tinha001..016 e o SQL da OP numerado017. Foram preservados os arquivos do histórico já aplicado, com a OP renumerada para020 sem mudança de conteúdo. As migrações001..016 das duas cópias eram iguais.

A021 acrescenta histórico e gravação de edição. Foi aplicado backup pg_dump custom e verificação do arquivo antes de sua aplicação local. Não houve migração ou publicação em produção.

## Validação

Os testes opt-in do banco local usam dados sintéticos. Um teste transacional confirma rollback em falha durante a segunda inserção, preservação do histórico, rejeição de versão antiga e isolamento do histórico por dono. A jornada com PostgREST confirma criar, ler, salvar sem alterar, editar descrição preservando preço e ID, consultar a revisão, negar acesso de outro dono e exportar HTML com processos marcados/desmarcados. As credenciais permanecem em memória no teste; os dados criados são removidos.

Regressão final da cópia ativa:500testes de backend aprovados,30skips e4subtestes aprovados;64testes de frontend aprovados;13testes do iniciador aprovados. Os ensaios opt-in do banco e da credencial também passaram. Compilação de produção e tipos aprovados. O ambiente herdado tinha NODE_ENV incompatível; a compilação foi repetida em production e o servidor local voltou em development. A tentativa de conferência visual pelo navegador não se conectou; não equivale a homologação visual interativa. Nenhum desenho real foi enviado à IA nesta entrega e não houve chamada paga ao provedor.

## Pendências para comercialização

Isolamento dos cadastros globais entre empresas, homologação dos desenhos reais e experiência completa de operação continuam sendo etapas separadas. Esta entrega trata integridade da edição e persistência da credencial, sem declarar o SaaS inteiro pronto para venda.

Catálogo atual de modelos foi preservado; existência do GPT-6.2 Sol foi conferida na [documentação oficial](https://developers.openai.com/api/docs/models/gpt-6.2-sol). Não trocar automaticamente modelos configurados com base em uma lista antiga.

Conferência dos serviços: API com rotas de histórico carregadas e interface disponível na porta3011. Chat local habilitado conforme a credencial já existente. Arquivo local conferido apenas por indicadores:protegida=True,texto_aberto=False. O iniciador reconhece a chave protegida nas próximas inicializações.

Atualização: a separação dos cadastros por conta foi concluída na etapa seguinte. Veja [Cadastros por empresa](CADASTROS_POR_EMPRESA.md) para escopo, testes e pendências de implantação.
