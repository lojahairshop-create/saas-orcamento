# Calibração de tempos — Chat Orçamentista FF

## Referência inicial

Caso anonimizado de placa guia pequena em inox AISI 304 com dois pinos roscados, bisel e
acabamento escovado/polido, lote unitário: referência conservadora de **96 min**.
A alternativa eficiente de 72 min não é uma cronometragem e depende das condições
da produção. Não utilizar 96 min nem um multiplicador de 33% para todos os desenhos.

A referência de 96 min é composta por preparação/programação 12, laser 4, serra 5,
fresamento 18, furação/ajuste 6, acabamento dos pinos 4, montagem 6, TIG 7,
acabamento da placa 20, marcação 3, inspeção 8, embalagem 3.

Com MP R$ 26,30 e consumíveis R$ 17,55, a regressão usando os minutos acima
e as taxas de referência da memória comparada retorna R$ 570,16 (R$ 0,01 a mais
que R$ 570,15 devido ao cálculo sem arredondar custos intermediários).
Não é tabela fixa de preço nem cotação atualizada dos materiais.

## Convenção de tempo

- preparação fixa por lote: P (min);
- execução por unidade: E (min);
- quantidade: Q;
- total do processo: P + E × Q;
- média unitária para o CalculoEngine existente: (P + E × Q) / Q.

A IA informa as duas parcelas e o backend calcula a média/total. Respostas antigas
sem parcelas continuam funcionando com a média unitária legada. A memória do chat
e os metadados do item registram parcelas, critério, origem e quantidade.
O PDF de tempos existente permanece compatível com a convenção unitária.
Uma alteração de quantidade exige novo cálculo comercial pelo chat (inclusive
compras mínimas, retalhos e consumíveis), não a mera multiplicação do orçamento.

## Como calibrar com dados reais

Para cada processo, registrar máquina, operação, material, espessura, geometria,
quantidade produzida, preparação cronometrada do lote e execução cronometrada.
Informar ao chat a medição e a referência da OP, distinguindo retrabalho/ociosidade.
Só reutilizar como orientação após autorização explícita do operador no recurso
de memória já existente e quando o contexto for comparável. A IA deve identificar
medição informada versus estimativa técnica; não se trata de telemetria automática.

Não modifica impostos, fórmula FF, motores de nesting, formato comercial,
cadastro de materiais ou OP. Os valores/hora cadastrados prevalecem.
