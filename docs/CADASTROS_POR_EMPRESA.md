# Cadastros por empresa — isolamento por conta

## Modelo desta entrega

Cada conta autenticada representa uma empresa, acompanhando o modelo já usado em orçamentos e estoque. Esta entrega não implementa equipes com vários usuários compartilhando uma empresa nem troca de empresa na mesma sessão.

Materiais, custos/hora, impostos cadastrados, parâmetros de laser, formatos de chapa e dados da empresa recebem user_id. A API obtém a identidade verificada pelo Supabase; não usa um identificador fornecido no corpo ou nos metadados do usuário para escolher a conta.

## Proteções

- Leituras, inserções, alterações e exclusões dos seis cadastros passam pelo filtro obrigatório da conta, inclusive catálogo da IA, consultas de reposição, simulações e documentos.
- RLS permite ao usuário autenticado consultar somente seus registros. Escritas diretas pelo cliente foram revogadas; alterações passam pelas rotas autenticadas e suas validações.
- O banco bloqueia a transferência de um cadastro para outra conta. Nomes iguais de operações, estados e combinações de laser podem existir em contas diferentes.
- O primeiro acesso prepara os dados iniciais próprios em uma transação idempotente. O bloqueio no banco impede duplicação em acessos simultâneos. Não há cópia de preços personalizados, nome, contatos ou logotipo de outra conta.
- Os dados iniciais seguem as referências versionadas de002_seed_data.sql. São referências iniciais, não cotações atuais de mercado; a empresa deve revisar seus preços e condições.
- Os documentos deixam de usar identificação fixa da empresa legada em novas contas. A apresentação da conta existente é preservada por uma marcação interna, sem disponibilizar esse comportamento para contas novas.
- As consultas legadas de retalhos usadas nas simulações também passam a filtrar o responsável.

## Migração022

Aplicada somente no Supabase local metalcut_homologacao_local. Antes da mudança foram verificados:uma conta, um dono dos orçamentos e um dono do estoque. Foi feito backup pg_dump custom e conferido seu índice. Os registros e valores dos seis cadastros foram comparados antes/depois, desconsiderando apenas as novas colunas de identificação e apresentação.

A migração preserva IDs e valores. Em uma base com mais de uma conta, ela exige a definição explícita do responsável pelos cadastros legados e aborta sem confirmação de dados se houver ambiguidade. Em instalação vazia, seeds antigos sem dono ficam inacessíveis; cada conta nova recebe seus próprios seeds.

A022 também adiciona as colunas de nome, CNPJ, endereço, telefone, e-mail e logotipo previstas na interface, mas ausentes no banco local examinado.

O SQL da migração foi sincronizado com o histórico local. Não houve aplicação em produção.

## Validação

- Regressão:505testes de backend aprovados,32skips e4subtestes aprovados. Os skips não contam como testes aprovados.
- Frontend:64testes e verificação de tipos aprovados. Compilação de produção concluída.
- Iniciador:13testes aprovados.
- Ensaios específicos:7testes aprovados, incluindo banco real e API com duas contas sintéticas.
- Banco real:leitura cruzada bloqueada por RLS; escrita direta negada; transferência de cadastro rejeitada; preparação repetida sem duplicar cadastros; marca de uma conta não copiada à outra.
- API real:duas contas com a operação DOBRA a123/h e456/h geraram preços distintos conforme seus próprios custos. Materiais de outra conta não puderam ser alterados/excluídos ou usados para consulta de reposição. O catálogo da IA e o cabeçalho dos documentos ficaram separados.
- Os dados sintéticos foram removidos ao final. Não houve chamada paga à IA nem envio de desenhos nesta entrega.

## Próximas verificações para comercialização

Homologar o fluxo com desenhos reais, validar a experiência visual e preparar implantação coordenada do banco/backend/frontend. Equipes e permissões dentro de uma mesma empresa, faturamento e limites de uso não estão incluídos nesta entrega. Numeração comercial por empresa e demais regras de operação continuam merecendo validação própria antes da abertura ampla do SaaS.

Após a retomada do computador, o Docker local estava desligado. Foi iniciada a instalação existente, sem recriar volumes; a migração022 e a única conta original permaneceram no banco. API e interface foram reabertas em segundo plano e responderam HTTP200.
