# Padrão de leitura, custos e avaliação do orçamentista

## O que é aperfeiçoado

A política `industrial-evidencias-3` é versionada no backend e integrada à leitura visual e ao chat, inclusive com prompt personalizado da empresa. É uma configuração de instruções, exemplos e validações da aplicação; não foi iniciado treinamento de pesos, fine-tuning ou troca de modelo. Uma regra permanente não garante acerto de todas as leituras.

Na versão 2, campo de material ausente ou declarado como hipótese é preservado como NÃO ESPECIFICADO na conversão. O padrão não o converte em aço carbono, e uma categoria não reconhecida permanece com seu texto declarado. A ausência gera ressalva de revisão. Essa correção foi motivada por um ensaio novo em que o modelo leu a ausência corretamente, mas o conversor antigo aplicou a categoria padrão. As regras também orientam a conferir visualmente texto CID/rotacionado, preservar a escrita de tolerâncias e separar preço informado no prompt de preço efetivamente cadastrado.

O operador continua podendo registrar orientações autorizadas na memória da própria conta. O contexto, material e espessura dessas orientações acompanham a instrução; uma cronometragem ou regra específica não pode ser generalizada a outra condição. Respostas da própria IA não são gravadas automaticamente como correções, preços confirmados ou medições de fábrica.

## Leitura técnica

Novas respostas devem trazer `leitura_tecnica`: tipo de construção, origem do blank, evidências localizadas e pendências. Cada evidência distingue desenho, solicitação, cálculo ou estimativa. Uma informação atribuída ao desenho exige arquivo, página e localização da cota/texto. Trata-se de evidência declarada pelo modelo, sujeita à revisão; o servidor verifica o contrato, não comprova que os pixels correspondem à cota.

As regras cobrem, entre outros: material misto de conjuntos; quantidade comercial versus quantidade de componente; rugosidade versus espessura; raio versus parede; desenvolvimento cotado versus dimensão final; inconsistência de unidades de massa; impossibilidade de presumir solda ou retenção; e documentos/páginas externas como dados de referência, sem autoridade para alterar instruções ou revelar credenciais.

Conjuntos, tubos e usinados não exigem um blank de chapa ou uma espessura única. Para chapa, ausência de espessura ou desenvolvimento confirmado gera pendência; não cria valor padrão. Quando um dado realmente faltar, a solicitação deve citar arquivo, vista e informação necessária.

## Custo auditável

Cada matéria-prima pode trazer `base_custo`: quantidade faturável para todo o lote, preço unitário, unidade, origem, compatibilidade da referência e fonte. O backend calcula quantidade × preço; não confia na soma narrada nem multiplica o lote comercial novamente. As parcelas não são arredondadas antes da consolidação financeira.

As origens separam cadastro, operador, pesquisa, estimativa, pendência e material fornecido pelo cliente. Estimativas e referências aproximadas exigem revisão. Preço pendente não pode ser positivo; material fornecido deve ter preço zero e referência à informação do operador. Uma URL declarada não é comprovação independente de preço, especificação, estoque ou certificado. Catálogo sem preço, parcela ou referência de outra parede não são cotação confirmada.

Preços de pesquisa web recebem aviso explícito de confirmação pendente mesmo quando o modelo declara compatibilidade exata e fornece URL. Essa classificação não é prova de que o preço e a variante foram verificados pelo servidor.

As bases, evidências, versão da política e ressalvas acompanham os itens salvos. O relatório interno permite auditar a multiplicação e a localização das evidências. O documento comercial mantém o aviso de revisão já existente. O código de fórmulas comerciais e os orçamentos antigos não são reprecificados por esta entrega.

## Compatibilidade e respostas do provedor

Estados legados sem ficha ou base estruturada continuam legíveis com seus custos registrados. Uma nova resposta do provedor que omita a ficha é explicitamente marcada para revisão. `status=incomplete`, recusa ou saída ambígua não é aceita como orçamento. Uma resposta HTTP 200 não basta para afirmar que houve pesquisa web: o indicador considera a presença de chamada de pesquisa na resposta do provedor.

Quando a memória da empresa estiver habilitada mas sua leitura falhar, o sistema retorna indisponibilidade antes de enviar os arquivos à IA. As orientações salvas não são silenciosamente descartadas para continuar a análise.

## Avaliação contínua

Os testes de contrato e cálculo usam casos sintéticos versionados em `tests/fixtures/casos_orcamentista.json`. Eles avaliam as validações do sistema e não devem ser apresentados como taxa de acerto da visão do modelo. Casos reais ficam em artefatos locais privados, separados dos arquivos públicos do projeto; valores e respostas da IA não são gabarito automaticamente.

Para cada novo erro: confirmar a correção com o desenho/operador, registrar condição e revisão, acrescentar um caso independente à avaliação e comparar a próxima leitura com esse gabarito. Medições reais exigem máquina, material, geometria, quantidade e condição de produção. Só depois uma referência deve orientar outros casos comparáveis.

## Validação anterior — versão 1

- Backend: 554 testes aprovados, 33 skips e 4 subtestes aprovados. Skips não são testes aprovados.
- Ensaio opt-in em Supabase local real: aprovado; base numérica e evidências preservadas ao criar, reabrir e salvar sem alterações; texto externo escapado no relatório interno. Dados sintéticos removidos ao final.
- Ensaio autorizado com quatro desenhos reais: quatro itens identificados, 43 critérios observados atendidos e dez componentes com base numérica. Custos ainda não determinados e referências provisórias foram sinalizados. Os critérios cobrem aspectos selecionados desses desenhos; não representam taxa geral de acerto industrial nem comprovação de preços ou fabricação.
- O ensaio real não alterou orçamentos existentes. O código e os testes públicos não incluem desenhos, respostas completas, preços, identificadores ou dados do cliente desse ensaio.
- Os testes do provedor simulam HTTP 200 sem pesquisa, pesquisa falha, resposta incompleta, recusa, saída ambígua e falta de ficha; as respostas inadequadas não são aceitas como orçamento completo. Falha no carregamento das orientações é testada nas três rotas de leitura, sem chamada ao provedor.
- Não houve alteração de frontend, fórmula comercial, banco de dados, credencial ou modelo configurado nesta etapa. Não houve push ou publicação em produção. A aprovação visual da impressão e as demais pendências de comercialização da etapa anterior continuam separadas.

Esta entrega não deve ser descrita como aprovação automática para fabricar ou como garantia de orçamento final sem revisão. As evidências e origens são declarações auditáveis; fonte externa, estoque, revisão, condições comerciais e produtividade exigem confirmação apropriada.

## Validação da versão 2 — novos desenhos

- Os novos arquivos foram inventariados localmente: 17 PDFs únicos e 14 DWGs associados. Foram examinados critérios de uma amostra de oito PDFs; nove PDFs permaneceram sem envio externo. DWGs e arquivos originais não foram enviados ao provedor nem alterados.
- A amostra foi dividida em dois lotes de quatro, com critérios registrados por leitura local antes das chamadas. O primeiro lote permitiu detectar a conversão indevida de material ausente em aço carbono: o modelo tinha registrado a ausência corretamente. A resposta original permanece preservada.
- A correção foi verificada reprocessando localmente essa mesma resposta, com rede desabilitada e sem nova chamada paga: 74 critérios observados atendidos e valores financeiros idênticos aos anteriores. Esse reprocessamento não é uma nova leitura da IA.
- O segundo lote, composto por quatro PDFs ainda não enviados e executado após a correção, atendeu aos seus 65 critérios observados. Os casos incluíram outro usinado sem material declarado, texto CID, desenvolvimento explícito de chapa e barra curva roscada.
- Regressão final: 570 testes de backend aprovados, 33 skips e 4 subtestes aprovados. Dois ensaios adicionais em Supabase local real aprovaram preservação da edição e persistência das evidências. Foram acrescentadas contraprovas para não confundir acabamento ausente com ausência de uma liga já declarada.
- Não houve novo esquema de banco, alteração de frontend, reprecificação de orçamentos existentes, troca de credencial/modelo ou publicação em produção. Dados dos desenhos e respostas integrais permanecem em artefatos locais privados, fora deste repositório.

Os números acima descrevem critérios selecionados de avaliação e testes de software; não demonstram precisão universal da IA, cotação firme ou validação de todos os requisitos de fabricação. Material não informado, preços, disponibilidade de estoque, condições de compra e tempos de fábrica continuam exigindo confirmação apropriada. Categorias de material não reconhecidas preservam sua descrição; essa preservação não cria parâmetros físicos ou de processo novos no motor.

Referências de implementação: [instruções e exemplos](https://developers.openai.com/api/docs/guides/prompt-engineering), [avaliações com critérios e revisão humana](https://developers.openai.com/api/docs/guides/evaluation-best-practices), [saída estruturada e validações de negócio](https://developers.openai.com/api/docs/guides/structured-outputs).

## Demonstrações de interpretação — versão 3

O contexto de leitura, inclusive com prompt personalizado, passa a incluir oito demonstrações sintéticas curtas e versionadas: rugosidade versus espessura; desenvolvimento cotado versus projeção final; parede de tubo derivada; conjunto misto; eixo sem material; complemento de material fornecido pelo operador; barra maciça versus tubo; e quantidade por conjunto versus lote. São saídas parciais de interpretação, sem preços ou tempos supostamente reais, integradas tanto ao chat quanto à leitura visual pela política comum. As medidas são fictícias e não devem ser copiadas para outros desenhos.

Trata-se de exemplos no contexto da inferência, não de treinamento de pesos ou de ajuste fino concluído. A documentação oficial consultada informa que não é mais possível criar novos jobs no serviço de fine-tuning self-service. Não foi feito upload para treinamento, troca de modelo ou nova chamada paga nesta versão. Os testes de contrato verificam compatibilidade e preservação; não medem ganho de acurácia do modelo depois desta mudança.

Confirmações explícitas de material devem ser registradas na memória privada da conta, com os códigos exatos e origem solicitação. Aço carbono genérico não confirma grau SAE/ASTM, tratamento, condição de fornecimento, preço ou tempo. O registro não reprecifica orçamentos antigos nem transforma carimbo vazio em evidência de desenho.

Os quatro desenhos do segundo lote já foram usados para avaliação e os erros observados orientam aperfeiçoamentos; seus resultados anteriores não serão anunciados como medição independente da versão 3. Os nove PDFs ainda não enviados permanecem reservados, sem inclusão nos exemplos de contexto. Preços confirmados, consumo e tempos reais de fábrica continuam sem gabarito econômico fornecido pelo operador.

Fonte consultada: [situação e fluxo de fine-tuning](https://developers.openai.com/api/docs/guides/supervised-fine-tuning).

Regressão da versão 3: 579 testes de backend aprovados, 33 skips e quatro subtestes aprovados. A verificação local confere que as orientações autorizadas são efetivamente carregadas pelo armazenamento da conta e incluídas no contexto, mantendo o orçamento anterior e a credencial protegida. Não houve nova inferência paga para medir o desempenho do modelo com os novos exemplos.
