# MetalCut Pro — teste no notebook (Windows)

Este ambiente usa o mesmo backend FastAPI, a mesma autenticação Supabase, o mesmo banco PostgreSQL e o mesmo frontend Next.js da branch de homologação. Não depende do Supabase online, não importa dados de clientes e não altera o sistema em produção.

## Preparação (apenas na primeira vez)

1. Instale o [Docker Desktop para Windows](https://docs.docker.com/desktop/setup/install/windows-install/) e abra-o. Aguarde o Docker Engine estar pronto (modo Linux/WSL 2). A ferramenta precisa estar apta a executar contêineres Linux; reinicie o Windows se solicitado. O uso gratuito do Docker Desktop depende da elegibilidade da sua empresa.
2. Instale [Python 3.12](https://www.python.org/downloads/) com o launcher `py` e [Node.js 22 LTS](https://nodejs.org/en/download) (ou LTS mais recente).
3. Baixe a branch [feature/metalcut-release-candidate](https://github.com/lojahairshop-create/saas-orcamento/tree/feature/metalcut-release-candidate) como ZIP (Code > Download ZIP) e extraia em uma **nova pasta**. Se já houver Git instalado, alternativa no terminal:

   ```powershell
   git clone --branch feature/metalcut-release-candidate https://github.com/lojahairshop-create/saas-orcamento.git MetalCut-Homologacao
   cd MetalCut-Homologacao
   ```

   Não reutilize a pasta de produção nem copie arquivos `.env`. O iniciador bloqueia esse cenário.

Para a primeira execução, é necessário internet para baixar as imagens Docker, o Supabase CLI e dependências. Reserve espaço livre no disco. A stack completa do Supabase recomenda pelo menos 7 GB de RAM para seus serviços; o iniciador exclui os serviços não utilizados pelo MetalCut. Uma máquina com 16 GB de RAM é preferível.

## Abrir o sistema

1. Mantenha o Docker Desktop aberto.
2. Dê dois cliques em **INICIAR_HOMOLOGACAO.cmd** na pasta extraída.
3. Aguarde. Na primeira vez pode demorar vários minutos; não feche a janela.
4. Quando solicitado, escolha uma senha exclusiva de teste, com mínimo de 8 caracteres (não utilize a senha do MetalCut de produção). Na primeira execução, confirme.
5. O iniciador verifica o login real, o token e o cadastro de materiais pelo backend antes de abrir o navegador.

**Endereço local:** http://127.0.0.1:3011/login

**E-mail de teste:** `teste@metalcut.example.com`

**Senha:** a que você escolheu no iniciador.

O navegador abre automaticamente. Em sessões seguintes, forneça a mesma senha. Nenhuma senha é escrita no repositório.

## O que testar

- **Configurações:** cadastre materiais, valores reais desejados apenas para simulação e parâmetros de dobra medidos. Os valores iniciais do catálogo são de exemplo e não devem ser usados para proposta comercial sem revisão.
- **Agente IA:** conferência local de PDF, visualização, seleção de regiões e contornos, planificação a partir de cotas confirmadas. Para OCR de desenho escaneado, instale também Tesseract OCR com idiomas português/inglês e adicione-o ao PATH; sem ele, a prévia visual e o OCR não disponível são tratados pelo sistema.
- **Arranjo de chapas:** DXF/PDF vetorial, rotação adaptativa, encaixe em miolos, comparação de estoque e formatos comerciais, simulação econômica.
- **Orçamentos e produção:** salve rascunhos, aprove com prazo, reserve a chapa, confirme o corte e cadastre a sobra real.

**Limitação intencional:** o provedor externo de IA fica desabilitado (nenhum desenho é transmitido). A análise generativa completa e o chat terão de ser homologados separadamente, com consentimento e credencial autorizada. Os valores iniciais e as contas são fictícios. Nenhum orçamento desta instalação é de produção.

## Encerrar e voltar outro dia

Na janela do iniciador, pressione Ctrl+C. O frontend, backend e Supabase local são encerrados sem apagar os volumes. Para retomar, abra o Docker Desktop e execute novamente o mesmo arquivo.

O banco e a venv ficam em `%LOCALAPPDATA%\MetalCutPro\homologacao-local`, e o Docker guarda os volumes do projeto `metalcut_homologacao_local`. Não apague essa pasta nem os volumes para atualizar o código. O iniciador aplica apenas as migrações pendentes, sem reset; se uma migração antiga mudar, ele bloqueia explicitamente em vez de sobrescrever a versão usada no banco.

## Se algo falhar

- 'docker não encontrado' / Docker não iniciado: instale ou inicie Docker Desktop. Teste `docker info` no PowerShell.
- 'Python' ou 'Node' não encontrado: instale as versões indicadas, feche e reabra o terminal. Se o Python já estiver no PATH, use `python scripts/homologacao_local.py` (Python 3.12 recomendado).
- 'porta ocupada': feche outra sessão de homologação. O iniciador usa 3011 (interface), 8011 (API) e 5532x (Supabase), sem alterar serviços existentes.
- 'HTTP 401': confira a senha de teste; o sistema não redefine automaticamente a senha existente. Não use a credencial de produção.
- Se o Supabase não encerrar normalmente, em PowerShell entre na pasta `%LOCALAPPDATA%\MetalCutPro\homologacao-local` (use `cd "$env:LOCALAPPDATA\MetalCutPro\homologacao-local"`) e execute `npx --yes supabase@3.7.0 stop`. Não use `--no-backup`, `--all` ou `db reset`.
- Para diagnóstico, envie a mensagem de erro da janela (sem senhas nem chaves). O iniciador não imprime as chaves retornadas pelo CLI.

## Controle técnico

O iniciador utiliza o CLI Supabase 3.7.0, migrações sequenciais originais em `backend/sql`, rede Docker com `com.docker.network.bridge.host_binding_ipv4=127.0.0.1` e processos locais (`127.0.0.1`). No Docker Desktop para Windows (Engine 29+/WSL 2), o engine pode publicar as portas locais permitidas do Supabase (`55321..55324`) em `0.0.0.0`/`::` mesmo com a rede loopback; nesse caso o iniciador exibe um aviso explícito e continua validando que apenas portas autorizadas sem `HostIp` explícito foram publicadas (recomenda-se rede confiável com Firewall do Windows ativo). Não executa `supabase link`, `db push`, não solicita login no Supabase online, não ativa o provedor de IA e evita reutilizar chaves herdadas do ambiente. Todas as flags industriais são habilitadas somente nos processos locais.

Validação automatizada do iniciador: `python -m unittest discover -s scripts -v`. Esses testes verificam o isolamento, a montagem das migrações, o controle de credenciais e a conta de teste sem depender da instalação Docker. A execução real em Windows + Docker Desktop (WSL 2) foi validada neste notebook, incluindo OCR local via Tesseract (`por+eng`), `tzdata` para validação de prazo de OP no Windows e jornada completa de ponta a ponta.
