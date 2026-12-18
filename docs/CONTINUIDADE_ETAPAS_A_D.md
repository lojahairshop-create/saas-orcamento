# Continuidade MetalCut Pro — Etapas A, B, C e D (`feature/antigravity-continuacao`)

Documento de rastreabilidade técnica para continuidade do desenvolvimento (baseado em `feature/agente-ia-orcamentista` commit `8f8aa761148ef53a897ead71a89fa7556b581b4b`).

## 1. Resumo das Etapas Concluídas

### Etapa A — Otimização Econômica Multi-Formato
- **Backend:**
  - [`backend/app/agente_ia/contorno_comercial.py`](../backend/app/agente_ia/contorno_comercial.py): `ComparacaoFormatosContorno`, `comparar_formatos_economico()` reutilizando `simular_contorno`, `PlacementValidator`, `avaliar_chapa` e `CalculoEngine`.
  - [`backend/app/agente_ia/catalogo.py`](../backend/app/agente_ia/catalogo.py): `ComparacaoFormatosRetangular`, `comparar_formatos_retangulares()` para lotes retangulares homogêneos.
  - [`backend/app/agente_ia/router.py`](../backend/app/agente_ia/router.py): `POST /agente-ia/comparar-formatos-contorno` e `POST /agente-ia/comparar-formatos` (atrás das feature flags existentes).
- **Frontend:**
  - [`frontend/src/components/nesting/ImportarContornos.tsx`](../frontend/src/components/nesting/ImportarContornos.tsx) e [`frontend/src/components/orcamento/SimulacaoAgente.tsx`](../frontend/src/components/orcamento/SimulacaoAgente.tsx): exibição de área bruta vs área efetivamente cobrada e tabela comparativa econômica entre todos os formatos completos com destaque explícito de divergência (`divergencia_menor_area_bruta`).
- **Testes:** [`backend/tests/test_otimizacao_economica.py`](../backend/tests/test_otimizacao_economica.py).

### Etapa B — True Shape Avançado
- **Backend:**
  - [`backend/app/calculo/true_shape/nfp_real.py`](../backend/app/calculo/true_shape/nfp_real.py): Minkowski convexo exato $O(n+m)$, decomposição convexa com merge Hertel-Mehlhorn e poda exata de furos inalcançáveis (Teorema da Curva de Jordan).
  - [`backend/app/calculo/true_shape/strategy_b.py`](../backend/app/calculo/true_shape/strategy_b.py): `_GeometryCache` invariante a translação, atualização incremental de `free_reg`, alinhamento OBB + poda de simetria rotacional, busca progressiva em 3 níveis de ângulos, branch-and-bound otimista, ranqueamento compacto de múltiplos inserts em miolos, heurística `wall_hug` por centroide para côncavos, priorização por área em múltiplas chapas e crédito conservador de retalhos externos (`avaliar_chapa`) em `otimizar_formatos`.
  - [`backend/app/calculo/true_shape/orchestrator.py`](../backend/app/calculo/true_shape/orchestrator.py): importação opcional de `psutil` com fallback para `process.kill()`.
- **Benchmarks e Testes:** [`backend/tests/benchmark_true_shape.py`](../backend/tests/benchmark_true_shape.py) (13/13 cenários completos e válidos, 60,39s → 7,45s = **8,11x** speedup) e [`backend/tests/test_true_shape_avancado.py`](../backend/tests/test_true_shape_avancado.py) (15 testes).

### Etapa C — Planificação Avançada
- **Backend:**
  - [`backend/app/calculo/planificacao.py`](../backend/app/calculo/planificacao.py): `CondicaoDobra`, `TabelaDobra` (correspondência exata única por material, espessura, raio e ferramenta — nunca interpola nem presume K), `RecorteFuroBlank`, cálculo de múltiplas dobras por abas externas (perfis L, U, C, cartola e Z com trava em dobras opostas sem confirmação), coordenadas de linhas de dobra (`linhas_dobra_mm`) e alerta de deformação em recortes/furos (`distancia < 2t + R`).
  - [`backend/app/agente_ia/regras.py`](../backend/app/agente_ia/regras.py) e [`backend/app/agente_ia/router.py`](../backend/app/agente_ia/router.py): `avaliar_blank()` estendido mantendo 100% de retrocompatibilidade e novo endpoint `POST /agente-ia/planificar`.
- **Testes:** [`backend/tests/test_planificacao_avancada.py`](../backend/tests/test_planificacao_avancada.py).

### Etapa D — Orçamento Inteligente Integrado (Contornos Reais)
- **Backend:**
  - [`backend/app/agente_ia/contorno_comercial.py`](../backend/app/agente_ia/contorno_comercial.py): fingerprint SHA-256 determinístico, geração de `vetor_svg` real, metadados canônicos (`outer`, `holes`, `area_liquida_mm2`, `densidade_contorno`) e flag `AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO`.
  - [`backend/app/agente_ia/rascunho.py`](../backend/app/agente_ia/rascunho.py), [`backend/app/orcamentos/service.py`](../backend/app/orcamentos/service.py) e [`backend/app/agente_ia/router.py`](../backend/app/agente_ia/router.py): `POST /agente-ia/rascunho-contorno` com idempotência via `salvar_rascunho_agente`, validação de fingerprint (HTTP 409 sem escrita em divergência), preservação exata de contornos em `orcamento_itens` + `nesting_json` sem conversão para retângulos, leitura fiel em `get_orcamento` e compatibilidade comprovada com `PDFGenerator`.
- **Frontend:**
  - [`frontend/src/components/orcamento/SalvarRascunhoAgente.tsx`](../frontend/src/components/orcamento/SalvarRascunhoAgente.tsx) e [`frontend/src/components/orcamento/SimulacaoAgente.tsx`](../frontend/src/components/orcamento/SimulacaoAgente.tsx): suporte a `endpoint="rascunho-contorno"` protegido por `NEXT_PUBLIC_AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO=true`.
- **Testes:** [`backend/tests/test_rascunho_contorno.py`](../backend/tests/test_rascunho_contorno.py).

## 2. Feature Flags Adicionadas / Preservadas
- Preservadas todas as flags existentes: `AGENTE_IA_HABILITADO`, `AGENTE_IA_SIMULACAO_HABILITADA`, `AGENTE_IA_CHAT_HABILITADO`, `AGENTE_IA_MEMORIA_HABILITADA`, `AGENTE_IA_RASCUNHO_HABILITADO`, `TRUE_SHAPE_ENABLED`, `TRUE_SHAPE_PREVIEW_HABILITADO`.
- Nova flag opt-in (default `false`):
  - Backend: `AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO=true`
  - Frontend: `NEXT_PUBLIC_AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO=true`

## 3. Limitações Conhecidas e Próximas Etapas
- **Testes não executados neste ambiente:** `test_pdf_contorno.py` e `test_fluxo_pdf_arranjo_preco_real` requerem `pdfplumber` (listado em `backend/requirements.txt`, ausente no Python local); `vitest` ausente no `node_modules` de `main` (TypeScript e build Next.js validados).
- **Ainda pendente de homologação real (Etapa F):** PDFs industriais reais (vetoriais e escaneados), validação interativa no navegador, banco de staging com cadastros reais, chamada real ao provedor OpenAI e aplicação de migrações em ambiente controlado.
- **Próxima etapa técnica recomendada — Etapa E (Integração com estoque e produção):**
  - Integrar consulta de chapas e retalhos reais do estoque (`estoque_chapas`, com isolamento por usuário/tenant) ao comparador econômico e ao True Shape sem baixa automática antes da aprovação técnica.
  - Persistir tabela calibrada de dobra (`TabelaDobra`) em cadastro próprio no banco (com UI em `/configuracoes`) para uso direto no fluxo de planificação do agente.
  - Garantir rastreabilidade de reservas/retalhos e bloqueio explícito de liberação para produção/OP sem conferência técnica.
