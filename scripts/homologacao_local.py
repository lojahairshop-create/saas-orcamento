"""Inicia a versão real do MetalCut em um Supabase exclusivamente local.

Não vincula projetos remotos, não usa credenciais reais e não reseta o banco.
Execute em uma cópia limpa do release candidate, com Docker Desktop aberto.
"""
from __future__ import annotations

from contextlib import contextmanager
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "metalcut_homologacao_local"
NETWORK = "metalcut_homologacao_loopback"
CLI = "supabase@3.7.0"
SUPABASE_URL = "http://127.0.0.1:55321"
API_URL = "http://127.0.0.1:8011"
FRONT_URL = "http://127.0.0.1:3011"
EMAIL = "teste@metalcut.example.com"
FLAGS = (
    "AGENTE_IA_HABILITADO", "AGENTE_IA_MEMORIA_HABILITADA",
    "AGENTE_IA_SIMULACAO_HABILITADA", "AGENTE_IA_RASCUNHO_HABILITADO",
    "AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO", "TRUE_SHAPE_PREVIEW_HABILITADO",
    "TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO", "ESTOQUE_RESERVA_HABILITADA",
    "ORDENS_PRODUCAO_HABILITADAS",
)
# Namespace e portas diferentes dos projetos Supabase padrão (543xx).
CONFIG = f'''project_id = "{PROJECT}"
[api]
enabled = true
port = 55321
schemas = ["public", "graphql_public"]
extra_search_path = ["public", "extensions"]
max_rows = 1000
[db]
port = 55322
shadow_port = 55320
major_version = 17
[db.seed]
enabled = false
[db.pooler]
enabled = false
port = 55329
[studio]
enabled = true
port = 55323
[local_smtp]
enabled = true
port = 55324
[storage]
enabled = false
[realtime]
enabled = false
[edge_runtime]
enabled = false
[analytics]
enabled = false
port = 55327
[auth]
enabled = true
site_url = "{FRONT_URL}"
enable_signup = false
[auth.email]
enabled = true
enable_confirmations = false
'''
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())  # Sem proxy nem redirecionamento externo.


def runtime_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    return base / "MetalCutPro" / "homologacao-local"


def clean_env() -> dict[str, str]:
    # Não reutilizar chaves de produção/IA nem configurações de outros projetos.
    prefixes = ("SUPABASE_", "NEXT_PUBLIC_", "OPENAI_", "AGENTE_IA_", "TRUE_SHAPE_")
    exact = {"SECRET_KEY", "DATABASE_URL", "PGHOST", "PGPORT", "PGUSER", "PGPASSWORD",
             "PGDATABASE", "PYTHONPATH", "NODE_ENV", "NESTING_2D_HABILITADO",
             "ESTOQUE_RESERVA_HABILITADA", "ORDENS_PRODUCAO_HABILITADAS"}
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(prefixes) and k.upper() not in exact}
    env.update({"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
                "SUPABASE_TELEMETRY_DISABLED": "1", "SUPABASE_NO_UPDATE_NOTIFIER": "1"})
    return env


def ensure_clean_checkout(root: Path) -> None:
    for folder in (root, root / "backend", root / "frontend"):
        for path in folder.glob(".env*"):
            if path.is_file() and path.name not in {".env.example", ".env.sample", ".env.template"}:
                raise RuntimeError("Existe um arquivo de ambiente nesta cópia. "
                                   "Use uma cópia nova da branch, sem .env de produção.")
    if not (root / "backend/sql/001_initial_schema.sql").is_file():
        raise RuntimeError("Código incompleto: baixe a branch inteira do MetalCut.")


def executable(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} não encontrado. Consulte docs/HOMOLOGACAO_LOCAL.md.")
    return path


def run(args, cwd: Path, env: dict, capture=False) -> str:
    p = subprocess.run(args, cwd=cwd, env=env, check=False,
                       stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.PIPE if capture else None,
                       text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        # Não imprimir stdout/stderr de comandos que possam conter chaves locais.
        label = " ".join(str(arg) for arg in args if str(arg) in
                         {"start", "stop", "migration", "up", "status", "ci", "install", "info", "network", "inspect"})
        raise RuntimeError(f"Falha em {Path(args[0]).name} {label} ({p.returncode}). Consulte as instruções.")
    return p.stdout or ""


def sync_migrations(source: Path, dest: Path) -> None:
    files = sorted(source.glob("[0-9][0-9][0-9]_*.sql"))
    if not files or [int(f.name[:3]) for f in files] != list(range(1, len(files) + 1)) or len(files) < 16:
        raise RuntimeError("Migrações 001..016 incompletas ou fora de ordem.")
    dest.mkdir(parents=True, exist_ok=True)
    for src in files:
        target = dest / (f"20260622{int(src.name[:3]):06d}_{src.name[4:]}")
        data = src.read_bytes().replace(b"\r\n", b"\n")
        if target.exists() and target.read_bytes() != data:
            raise RuntimeError(f"Migração {src.name} mudou. Não será sobrescrita; preserve seus dados de teste.")
        if not target.exists():
            target.write_bytes(data)


def prepare_runtime(work: Path) -> None:
    ensure_clean_checkout(ROOT)
    work.mkdir(parents=True, exist_ok=True)
    config = work / "supabase" / "config.toml"
    config.parent.mkdir(exist_ok=True)
    if config.exists() and config.read_text(encoding="utf-8") != CONFIG:
        raise RuntimeError("Configuração local foi alterada. Não será sobrescrita automaticamente.")
    for bad in (work / ".env", work / "supabase/.env", work / "supabase/.temp/project-ref"):
        if bad.exists():
            raise RuntimeError("Diretório local vinculado ou com credenciais externas. Operação bloqueada.")
    if not config.exists():
        config.write_text(CONFIG, encoding="utf-8")
    sync_migrations(ROOT / "backend/sql", work / "supabase/migrations")


@contextmanager
def session_lock(work: Path):
    """Bloqueio do processo, liberado automaticamente até se a sessão falhar."""
    work.mkdir(parents=True, exist_ok=True)
    with (work / "session.lock").open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Outra sessão local do MetalCut está aberta.") from None
        yield  # Fechar o descriptor libera o bloqueio.


def check_local_docker(docker: str, work: Path, env: dict) -> None:
    # Não publicar contêineres em um Docker remoto ou em interfaces de rede.
    host = env.get("DOCKER_HOST", "")
    if not host:
        contexts = json.loads(run([docker, "context", "inspect"], work, env, True))
        host = contexts[0]["Endpoints"]["docker"]["Host"]
    if not host.startswith(("npipe://", "unix://")):
        raise RuntimeError("Docker remoto não é permitido. Selecione o Docker Desktop local.")
    run([docker, "info", "--format", "{{.ServerVersion}}"], work, env, True)
    names = run([docker, "network", "ls", "--format", "{{.Name}}"], work, env, True).splitlines()
    if NETWORK not in names:
        run([docker, "network", "create", "--driver", "bridge", "-o",
             "com.docker.network.bridge.host_binding_ipv4=127.0.0.1", NETWORK], work, env, True)
    options = json.loads(run([docker, "network", "inspect", NETWORK], work, env, True))[0]
    if (options.get("Driver") != "bridge" or
        options.get("Options", {}).get("com.docker.network.bridge.host_binding_ipv4") != "127.0.0.1"):
        raise RuntimeError("A rede local não está restrita a 127.0.0.1.")


ALLOWED_SUPABASE_PORTS = {"55321", "55322", "55323", "55324"}


def verify_bindings(docker: str, work: Path, env: dict) -> None:
    network = json.loads(run([docker, "network", "inspect", NETWORK], work, env, True))[0]
    ids = list(network.get("Containers", {}))
    if not ids:
        raise RuntimeError("Rede local sem contêineres; Supabase não inicializado.")
    containers = json.loads(run([docker, "inspect", *ids], work, env, True))
    names = {c["Name"].lstrip("/") for c in containers}
    if not {f"supabase_kong_{PROJECT}", f"supabase_db_{PROJECT}"} <= names:
        raise RuntimeError("Os contêineres locais esperados não foram encontrados.")
    warned_windows_wildcard = False
    for container in containers:
        configured = (container.get("HostConfig") or {}).get("PortBindings") or {}
        for port_key, bindings in (container["NetworkSettings"].get("Ports") or {}).items():
            req_bindings = configured.get(port_key) or []
            implicit_host_ip = bool(req_bindings) and all(not (rb.get("HostIp") or "") for rb in req_bindings)
            for binding in bindings or []:
                host_ip = binding["HostIp"]
                if host_ip in {"127.0.0.1", "::1"}:
                    continue
                if (
                    os.name == "nt"
                    and host_ip in {"0.0.0.0", "::"}
                    and str(binding.get("HostPort") or "") in ALLOWED_SUPABASE_PORTS
                    and implicit_host_ip
                ):
                    if not warned_windows_wildcard:
                        print(
                            "Aviso: Docker Desktop no Windows publicou portas locais do Supabase em 0.0.0.0/:: "
                            "apesar da rede loopback; utilize em rede confiavel com o Firewall do Windows ativo.",
                            file=sys.stderr,
                            flush=True,
                        )
                        warned_windows_wildcard = True
                    continue
                raise RuntimeError("Contêiner com porta publicada fora de localhost. Bloqueado.")


def parse_status(status: str) -> tuple[str, str]:
    vars = dict(re.findall(r'^([A-Z_]+)="?([^"\r\n]+)"?\s*$', status, re.M))
    # A versão fixada do CLI fornece as chaves JWT legadas compatíveis com supabase-py.
    if vars.get("API_URL") not in {SUPABASE_URL, SUPABASE_URL.replace("127.0.0.1", "localhost")}:
        raise RuntimeError("Endereço do Supabase diferente do endereço local esperado.")
    if not vars.get("ANON_KEY") or not vars.get("SERVICE_ROLE_KEY"):
        raise RuntimeError("O CLI não retornou as chaves locais esperadas.")
    return vars["ANON_KEY"], vars["SERVICE_ROLE_KEY"]


def request(url: str, token=None, data=None, key=None):
    if not url.startswith((SUPABASE_URL + "/", API_URL + "/", FRONT_URL + "/")):
        raise RuntimeError("Requisição externa bloqueada.")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["apikey"] = key
    body = json.dumps(data).encode() if data is not None else None
    with HTTP.open(Request(url, data=body, headers=headers), timeout=20) as response:
        raw = response.read()
        if "json" in response.headers.get("Content-Type", ""):
            return json.loads(raw)
        return raw


def prepare_user(service_key: str) -> str:
    users = request(SUPABASE_URL + "/auth/v1/admin/users?page=1&per_page=100",
                    token=service_key, key=service_key)["users"]
    existing = any(u.get("email", "").lower() == EMAIL for u in users)
    print(f"Conta exclusiva de homologacao: {EMAIL}")
    password = getpass.getpass("Senha local (nova se for o primeiro acesso): ")
    if len(password) < 8:
        raise RuntimeError("Use uma senha local com no mínimo 8 caracteres; não reutilize a senha real.")
    if not existing:
        if password != getpass.getpass("Confirme a senha local: "):
            raise RuntimeError("As senhas não coincidem.")
        request(SUPABASE_URL + "/auth/v1/admin/users", token=service_key, key=service_key,
                data={"email": EMAIL, "password": password, "email_confirm": True,
                      "user_metadata": {"nome": "Teste MetalCut"}})
    return password


def install_if_changed(marker: Path, manifest: Path, args, cwd: Path, env: dict) -> None:
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    if not marker.exists() or marker.read_text() != digest:
        run(args, cwd, env)
        marker.write_text(digest)


def ensure_port_free(port: int) -> None:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            raise RuntimeError(f"Porta local {port} ocupada. Encerre a sessão anterior antes de iniciar.") from None


def wait_http(url: str, process: subprocess.Popen, timeout=150):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Servidor encerrou antes de ficar pronto; examine a mensagem acima.")
        try:
            return request(url)
        except (URLError, TimeoutError, OSError):
            time.sleep(1)
    raise RuntimeError("Servidor local não ficou pronto no tempo esperado.")


def main() -> None:
    if sys.version_info < (3, 12):
        raise RuntimeError("Instale Python 3.12 ou superior (recomendado: 3.12).")
    ensure_clean_checkout(ROOT)
    work, env = runtime_dir(), clean_env()
    docker, npx, npm, node = map(executable, ("docker", "npx", "npm", "node"))
    major = int(run([node, "--version"], ROOT, env, True).strip().lstrip("v").split(".")[0])
    if major < 22:
        raise RuntimeError("Instale Node.js 22 LTS ou superior.")
    with session_lock(work):
        ensure_port_free(8011)
        ensure_port_free(3011)
        prepare_runtime(work)
        check_local_docker(docker, work, env)
        cli = [npx, "--yes", CLI, "--workdir", str(work)]
        print("Iniciando Supabase local (na primeira vez baixa imagens; aguarde)...", flush=True)
        try:
            run(cli + ["start", "--network-id", NETWORK,
                       "-x", "realtime,storage-api,imgproxy,edge-runtime,logflare,vector,supavisor"], work, env, True)
            verify_bindings(docker, work, env)
            run_session(work, env, cli, npm, node)
        finally:
            print("Encerrando Supabase local e preservando os dados...", flush=True)
            # Stop preserva os volumes; nunca usar --no-backup ou db reset.
            try:
                run(cli + ["stop"], work, env, True)
            except RuntimeError:
                print("Nao foi possivel encerrar o Supabase local. Consulte o guia.", file=sys.stderr)


def credencial_local_configurada(work: Path) -> bool:
    """Somente disponibilidade; o backend lê e protege a credencial."""
    try:
        dados = json.loads((work / 'openai_provider.json').read_text(encoding='utf-8'))
        return bool(dados.get('api_key_dpapi') or dados.get('api_key'))
    except (OSError, ValueError):
        return False


def run_session(work: Path, env: dict, cli: list[str], npm: str, node: str) -> None:
    # CLI 3.7 só usa remoto quando se passa --remote, que jamais usamos.
    run(cli + ["migration", "up"], work, env, True)
    anon, service = parse_status(run(cli + ["status", "-o", "env", "--override-name",
                                            "api.url=API_URL", "--override-name", "auth.anon_key=ANON_KEY",
                                            "--override-name", "auth.service_role_key=SERVICE_ROLE_KEY"], work, env, True))
    venv = work / "venv"
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        run([sys.executable, "-m", "venv", str(venv)], work, env)
    print("Preparando dependencias da API e do frontend...", flush=True)
    install_if_changed(work / "python-requirements.sha256", ROOT / "backend/requirements.txt",
                       [str(py), "-m", "pip", "install", "-r", str(ROOT / "backend/requirements.txt")], work, env)
    frontend = ROOT / "frontend"
    node_marker = frontend / "node_modules/.metalcut-homologacao.sha256"
    install_if_changed(node_marker, frontend / "package-lock.json", [npm, "ci", "--no-audit", "--no-fund"], frontend, env)
    password = prepare_user(service)
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    openai_mod = os.environ.get("AGENTE_IA_MODELO", "").strip()
    chat_flag = "true" if openai_key or credencial_local_configurada(work) else "false"
    api_env = {**env, **dict.fromkeys(FLAGS, "true"), "TRUE_SHAPE_ENABLED": "true",
               "NESTING_2D_HABILITADO": "true", "SUPABASE_URL": SUPABASE_URL,
               "SUPABASE_KEY": anon, "SUPABASE_SERVICE_KEY": service,
               "AGENTE_IA_CHAT_HABILITADO": chat_flag, "OPENAI_API_KEY": openai_key, "AGENTE_IA_MODELO": openai_mod}
    front_env = {**env, **dict.fromkeys(("NEXT_PUBLIC_" + f for f in FLAGS), "true"),
                 "NEXT_PUBLIC_API_URL": API_URL, "NEXT_PUBLIC_AGENTE_IA_CHAT_HABILITADO": chat_flag}
    processes = []
    try:
        api = subprocess.Popen([str(py), "-m", "uvicorn", "app.main:app", "--app-dir",
                                str(ROOT / "backend"), "--host", "127.0.0.1", "--port", "8011"],
                               cwd=work, env=api_env)
        processes.append(api)
        wait_http(API_URL + "/", api)
        # Valida login REAL pelo mesmo endpoint que será usado na tela, sem mocks.
        auth = request(API_URL + "/auth/login", data={"email": EMAIL, "password": password})
        del password
        request(API_URL + "/auth/me", token=auth["access_token"])
        if not request(API_URL + "/configuracoes/materiais", token=auth["access_token"]):
            raise RuntimeError("Cadastro de materiais vazio; confira as migrações.")
        del auth
        print("Login e catalogo local validados. Abrindo interface...", flush=True)
        # Executar o binário JS diretamente para encerrar o processo filho de forma limpa.
        ui = subprocess.Popen([node, str(frontend / "node_modules/next/dist/bin/next"),
                               "dev", "--hostname", "127.0.0.1", "--port", "3011"],
                              cwd=frontend, env=front_env)
        processes.append(ui)
        wait_http(FRONT_URL + "/login", ui)
        print(f"\nMetalCut Pro - HOMOLOGACAO: {FRONT_URL}/login\nE-mail: {EMAIL}\n"
              "Use a senha local que acabou de escolher. Ctrl+C encerra a sessao.\n"
              f"Chat IA: {'disponivel' if chat_flag == 'true' else 'sem credencial configurada'}. Conferencia PDF local, DXF, arranjo e precificacao ativos.", flush=True)
        webbrowser.open(FRONT_URL + "/login")
        while all(p.poll() is None for p in processes):
            time.sleep(1)
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()
        for p in processes:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nSessao encerrada.")
    except HTTPError as exc:
        print(f"Falha HTTP {exc.code} no ambiente local. Confira a senha de teste e o banco.", file=sys.stderr)
        sys.exit(1)
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        sys.exit(1)
