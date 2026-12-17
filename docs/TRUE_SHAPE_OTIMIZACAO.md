# True Shape — revisão do núcleo existente

Um único motor StrategyBNfp, sem criar outro algoritmo paralelo. Pesquisa em todos os quadrantes, orientações de 15° e alinhamentos de arestas (até 96 ângulos), três ordens de peças dentro de orçamento de tempo. NFP via triangulação restrita Shapely >=2.1; candidatos dentro de miolos e colisões checadas por contornos reais, folga e bordas. Não espelha automaticamente. Utilização por área líquida. O resultado é heurístico, não prova ótimo global; não é programa CNC.

O adaptador legado só suporta retângulos e flag de rotação, por isso continua explicitamente retangular, sem ângulos arbitrários; a prévia canônica recebe polígonos já validados. Não remover modos comerciais antigos antes de homologar DXF, visualização, alocação multi-chapa, rateio, retalhos e OP. Verificar restrições de sentido de laminação, acabamento, corte interno antes do externo, microjuntas e tolerância de curvas. Não liberar fabricação com a prévia.

Testes isolados: pytest tests/test_true_shape_otimizacao.py. Executar build, regressão e casos reais antes de substituição.