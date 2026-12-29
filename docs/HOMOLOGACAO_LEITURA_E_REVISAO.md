# Homologação de leitura e revisão técnica

## Escopo

Ensaio autorizado com quatro PDFs reais rasterizados, pela API local autenticada e pelo provedor configurado no backend. Foi usado um lote de uma unidade por código, identificado como homologação e salvo em rascunho. Não houve nova chamada paga para os testes de persistência, edição ou documentos. Arquivos dos clientes, respostas completas do provedor e preços do caso não fazem parte deste repositório.

## Correções motivadas pelo ensaio

- OCR local não interpreta a abreviação COD como prefixo de CODIGO para extrair o sufixo como código de peça. Um nome numérico de arquivo não é substituído por palavras do carimbo. Cabeçalhos como DATA, APROVADO e DO MATERIAL não viram descrições.
- Divergências técnicas e componentes com custo zerado recebem ressalvas nos metadados dos itens. Elas permanecem após reabrir o orçamento, aparecem na tela e no relatório interno e geram aviso de estimativa em revisão no documento comercial. O detalhe interno não é publicado no comercial.
- Acrescentar ou alterar essas ressalvas não recalcula os custos de itens preservados; a mudança continua registrada no histórico transacional.
- Orçamentos do chat passam a respeitar Exibir processos. Descrição, material, dimensão e preços permanecem nas duas opções. Conjuntos não exibem como espessura real o valor técnico de compatibilidade exigido pelo schema legado.
- O motor financeiro, as fórmulas e os valores existentes não foram alterados. Não houve migração adicional de banco.

## Evidências de validação

- Regressão completa de backend: 519 testes aprovados, 32 skips e 4 subtestes aprovados. Após a inclusão da proteção específica para edição de ressalvas, a suíte focada de 28 testes também passou, incluindo o novo caso.
- Frontend: 64 testes aprovados, tipos sem erros e build de produção concluído.
- Ensaio real: quatro itens criados e recuperados, valores conferidos com a memória de cálculo, salvamento sem alterações preservando itens e cálculos, ressalvas persistidas sem alterar valores e histórico confirmado.
- HTML comercial com processos marcados/desmarcados: códigos, material, dimensões e preços preservados; processos presentes apenas na opção marcada; aviso de revisão presente nas duas.
- Relatório interno contém as ressalvas e identifica o componente com custo zerado.

## Limites

A leitura visual identificou informações relevantes em vistas e tabelas que o OCR local não recuperou. O modo local continua sendo uma prévia com sugestões não confirmadas; seus padrões não são evidência técnica. O resultado da IA é uma estimativa que exige revisão: preço de material de outra parede não autoriza substituição, falta de preço de um fixador não representa gratuidade, pesos de carimbo podem ter unidades inconsistentes e tempos estimados não são medições de produção. Uma conferência pontual de algumas fontes de preços revelou referências ainda não confirmadas.

A geração automática de arquivos PDF por Chrome/Edge não produziu arquivos, e a automação de navegação não concluiu a conferência visual do documento. A validação funcional do HTML não equivale à aprovação visual da impressão; conferir manualmente paginação, legibilidade e quebras no navegador antes da liberação comercial.

Não houve push, publicação ou alteração de produção nesta etapa. Continuam pendentes a revisão dos custos e premissas do caso real, a conferência visual de impressão e a preparação coordenada da migração de contas/backend/frontend para produção. Não declarar o produto inteiro pronto para venda com base somente neste ensaio.
