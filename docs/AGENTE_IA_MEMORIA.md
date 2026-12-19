# Fase 2 — memória de correções

Memória persistente por usuário autenticado (não compartilhada entre empresas ou contas). Sem retreinamento do modelo.

- Pontual: histórico, não reutilizado. Por peça: código + revisão + material + espessura. Referência: material + espessura; não implica geometria equivalente.
- Regras relativas a material, espessura e quantidade comercial são registradas somente como pontuais. Nunca alteram o desenho vigente.
- Correções explícitas com valor anterior, novo e motivo. Registros ativos podem ser desativados. Nenhuma alteração automática de preço, cadastro ou desenho.
- A busca ocorre após extração e conferência, usando o contexto técnico encontrado. Referências aparecem ao operador, não são instruções para o modelo e não mudam o cálculo.
- Migração aditiva `backend/sql/012_agente_ia_memoria.sql`: RLS, acesso somente pelo backend service-role; filtro de usuário em toda leitura/atualização. Não foi aplicada em produção.
- Habilitar `AGENTE_IA_MEMORIA_HABILITADA=true` somente no backend de homologação depois da migração. Frontend usa `NEXT_PUBLIC_AGENTE_IA_MEMORIA_HABILITADA=true`.
- Executar testes unitários, de isolamento com dois usuários reais de homologação, validar grants e RLS, revisar índices/limites e executar regressão. Não publicar antes desses testes.
- Próxima evolução: contexto de cliente e geometria, evidência de tempo medido, confirmação de regra por processo, deduplicação e auditoria completa, uso de referências aprovadas para estimativas e integração com o nesting e motor de preço.