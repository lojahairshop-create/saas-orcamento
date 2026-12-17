# Agente IA — fase 1

Núcleo isolado de pré-análise de pedido e PDF. Não calcula preço final, não cria orçamentos e não modifica documentos comerciais ou dados existentes. Rota montada no aplicativo e interface vinculada por feature flag; duplicação textual de app/main.py removida na branch. Build e teste de integração ainda pendentes. Não habilitar em produção.

- Conferência determinística de códigos, quantidades, materiais, espessuras, revisões e omissões; extrações exigem revisão.
- Regra isolada para chapa física com sobra sem aproveitamento: cobrar aquisição integral. Depende de alocação geométrica validada e classificação do retalho; não ligada ao nesting.
- Provedor externo com resposta estruturada e store:false (não garante retenção zero); requer autorização para envio. Antes da ativação: validar modelos, limites e controle de acesso e custos.
- Testes: cd backend; PYTHONPATH=. python -m pytest -q tests/test_agente_ia_fase1.py.
- Próximos passos: validar rota e interface, homologação, DXF e BOM, integração de precificação e nesting, memória persistente com escopo das correções, chat contextual, rascunhos e testes de regressão do PDF original.

## Homologação
Backend: AGENTE_IA_HABILITADO=true, AGENTE_IA_MODELO e OPENAI_API_KEY (segredo). Frontend: NEXT_PUBLIC_AGENTE_IA_HABILITADO=true, NEXT_PUBLIC_API_URL apontando exclusivamente para o backend de homologação. Ambas as flags desligadas por padrão. Executar testes do backend, npm ci, npx tsc --noEmit, npm run build, e validar com PDF autorizado. Não usar credenciais ou banco de produção.
