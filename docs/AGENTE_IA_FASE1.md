# Agente IA — fase 1

Núcleo isolado de pré-análise de pedido e PDF. Não calcula preço final, não cria orçamentos e não modifica documentos comerciais ou dados existentes. Rota ainda não montada no aplicativo: a duplicação existente em app/main.py requer correção e teste de integração. Não habilitar em produção.

- Conferência determinística de códigos, quantidades, materiais, espessuras, revisões e omissões; extrações exigem revisão.
- Regra isolada para chapa física com sobra sem aproveitamento: cobrar aquisição integral. Depende de alocação geométrica validada e classificação do retalho; não ligada ao nesting.
- Provedor externo com resposta estruturada e store:false (não garante retenção zero); requer autorização para envio. Antes da ativação: validar modelos, limites e controle de acesso e custos.
- Testes: cd backend; PYTHONPATH=. python -m pytest -q tests/test_agente_ia_fase1.py.
- Próximos passos: montar rota, interface, homologação, DXF e BOM, integração de precificação e nesting, memória persistente com escopo das correções, chat contextual, rascunhos e testes de regressão do PDF original.