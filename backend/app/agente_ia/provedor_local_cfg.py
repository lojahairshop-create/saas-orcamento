"""Configuração local segura do provedor OpenAI (fora do repositório Git, restrita ao ambiente local)."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlparse


MODELO_PADRAO = "gpt-6.2-sol"
_MODELO_REGEX = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{1,79}$")

CATALOGO_MODELOS_OPENAI = [
    {
        "id": "gpt-6.2-sol",
        "nome": "GPT-6.2 Sol (Recomendado · Equilíbrio Atual)",
        "tier": "recomendado",
        "custo_input_1m_usd": 2.00,
        "custo_output_1m_usd": 10.00,
        "resumo": "20% mais barato na entrada que o 4o e mesmo preço na saída, com inteligência de geração 6.2.",
    },
    {
        "id": "gpt-6.1-sol",
        "nome": "GPT-6.1 Sol (Equilibrado · Geração 6.1)",
        "tier": "recomendado",
        "custo_input_1m_usd": 2.00,
        "custo_output_1m_usd": 10.00,
        "resumo": "Alta precisão em desenhos técnicos e regras comerciais, mais barato na entrada que o 4o.",
    },
    {
        "id": "gpt-6.1-terra",
        "nome": "GPT-6.1 Terra (Rápido e Econômico)",
        "tier": "economico",
        "custo_input_1m_usd": 1.00,
        "custo_output_1m_usd": 5.00,
        "resumo": "Metade do custo do 4o, ideal para alto volume de cotações com geração 6.1.",
    },
    {
        "id": "gpt-6.3-astra",
        "nome": "GPT-6.3 Astra (Flagship · Máxima Precisão)",
        "tier": "premium",
        "custo_input_1m_usd": 8.00,
        "custo_output_1m_usd": 40.00,
        "resumo": "Topo de linha absoluto para conjuntos soldados muito complexos (~3,5x o custo do 4o).",
    },
    {
        "id": "gpt-6.2-astra",
        "nome": "GPT-6.2 Astra (Alta Precisão · Geração 6.2)",
        "tier": "premium",
        "custo_input_1m_usd": 8.00,
        "custo_output_1m_usd": 40.00,
        "resumo": "Raciocínio avançado de geração 6.2 para projetos críticos (~3,5x o custo do 4o).",
    },
    {
        "id": "gpt-6-luna",
        "nome": "GPT-6 Luna (Ultra Econômico)",
        "tier": "economico",
        "custo_input_1m_usd": 0.10,
        "custo_output_1m_usd": 0.50,
        "resumo": "Custo mínimo da geração 6 para listas simples e alto volume.",
    },
    {
        "id": "gpt-5.4",
        "nome": "GPT-5.4 (Avançado · Geração 5.4)",
        "tier": "avancado",
        "custo_input_1m_usd": 2.50,
        "custo_output_1m_usd": 15.00,
        "resumo": "Excelente alternativa caso a geração 6 ainda não esteja liberada na sua conta OpenAI.",
    },
    {
        "id": "gpt-5.4-mini",
        "nome": "GPT-5.4 Mini (Econômico · Geração 5.4)",
        "tier": "economico",
        "custo_input_1m_usd": 0.75,
        "custo_output_1m_usd": 4.50,
        "resumo": "Cerca de 60% mais barato que o 4o, rápido para o dia a dia.",
    },
    {
        "id": "gpt-5.2",
        "nome": "GPT-5.2 (Raciocínio Profissional)",
        "tier": "avancado",
        "custo_input_1m_usd": 1.75,
        "custo_output_1m_usd": 14.00,
        "resumo": "30% mais barato na entrada que o 4o, forte em análise técnica.",
    },
    {
        "id": "gpt-5",
        "nome": "GPT-5 (Equilibrado · Geração 5)",
        "tier": "padrao",
        "custo_input_1m_usd": 1.25,
        "custo_output_1m_usd": 10.00,
        "resumo": "50% mais barato na leitura de PDFs/imagens que o 4o.",
    },
    {
        "id": "gpt-5-mini",
        "nome": "GPT-5 Mini (Ultra Econômico)",
        "tier": "economico",
        "custo_input_1m_usd": 0.25,
        "custo_output_1m_usd": 2.00,
        "resumo": "Até 5x–10x mais barato que o 4o.",
    },
    {
        "id": "gpt-4.1",
        "nome": "GPT-4.1 (Rápido · Sem Reasoning Longo)",
        "tier": "padrao",
        "custo_input_1m_usd": 2.00,
        "custo_output_1m_usd": 8.00,
        "resumo": "20% mais barato que o 4o e segue prompts longos com alta fidelidade.",
    },
    {
        "id": "gpt-4.1-mini",
        "nome": "GPT-4.1 Mini (Econômico)",
        "tier": "economico",
        "custo_input_1m_usd": 0.70,
        "custo_output_1m_usd": 2.80,
        "resumo": "Baixo custo e resposta rápida.",
    },
    {
        "id": "o4-mini",
        "nome": "o4-mini (Raciocínio Compacto)",
        "tier": "padrao",
        "custo_input_1m_usd": 1.10,
        "custo_output_1m_usd": 4.40,
        "resumo": "Raciocínio matemático/lógico com custo controlado.",
    },
    {
        "id": "gpt-4o",
        "nome": "GPT-4o (Legado)",
        "tier": "legado",
        "custo_input_1m_usd": 2.50,
        "custo_output_1m_usd": 10.00,
        "resumo": "Geração anterior mantida apenas para compatibilidade.",
    },
    {
        "id": "gpt-4o-mini",
        "nome": "GPT-4o Mini (Legado Econômico)",
        "tier": "legado",
        "custo_input_1m_usd": 0.15,
        "custo_output_1m_usd": 0.60,
        "resumo": "Opção legada de menor custo.",
    },
]

MODELOS_PERMITIDOS = {item["id"] for item in CATALOGO_MODELOS_OPENAI}


def validar_modelo_openai(modelo: Optional[str]) -> str:
    mod = (modelo or MODELO_PADRAO).strip()
    if not mod:
        return MODELO_PADRAO
    if not _MODELO_REGEX.match(mod):
        raise ValueError("Identificador de modelo OpenAI inválido.")
    return mod


def ambiente_local_homologacao() -> bool:
    """Garante que a gravação local de chave só exista em homologação local (nunca em produção)."""
    supa = os.getenv("SUPABASE_URL", "").strip()
    if not supa:
        return False
    host = (urlparse(supa).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def _caminho_config_local() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        return base / "MetalCutPro" / "homologacao-local" / "openai_provider.json"
    base = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
    return base / "metalcut-pro" / "homologacao-local" / "openai_provider.json"


def mascarar_chave(chave: str) -> str:
    """Nunca expõe prefixo, sufixo ou caracteres reais da chave da API ao frontend."""
    return "protegida" if (chave or "").strip() else ""


def _chave_local(dados: dict) -> str:
    if dados.get('api_key_dpapi'):
        if os.name != 'nt':
            return ''
        from .vault import revelar
        return revelar(dados['api_key_dpapi'])
    return str(dados.get('api_key') or '').strip()


def obter_credencial_openai() -> Tuple[Optional[str], Optional[str], str]:
    """Retorna (api_key, modelo, origem) priorizando env var e depois config local."""
    env_key = os.getenv("OPENAI_API_KEY", "").strip()
    env_mod = os.getenv("AGENTE_IA_MODELO", "").strip() or MODELO_PADRAO
    if env_key:
        return env_key, env_mod, "env"

    if ambiente_local_homologacao():
        arq = _caminho_config_local()
        if arq.is_file():
            try:
                dados = json.loads(arq.read_text(encoding="utf-8"))
                k = _chave_local(dados)
                m = str(dados.get("modelo") or MODELO_PADRAO).strip() or MODELO_PADRAO
                if k:
                    if os.name == 'nt' and not dados.get('api_key_dpapi'):
                        salvar_credencial_local(k, m)
                    return k, m, "local_file"
            except Exception:
                pass
    return None, None, "ausente"


def salvar_credencial_local(api_key: Optional[str] = None, modelo: str = MODELO_PADRAO) -> dict:
    if not ambiente_local_homologacao():
        raise PermissionError("Configuração local de chave só é permitida no ambiente local de homologação.")
    mod = validar_modelo_openai(modelo)

    arq = _caminho_config_local()
    chave_atual = ""
    if arq.is_file():
        try:
            chave_atual = _chave_local(json.loads(arq.read_text(encoding="utf-8")))
        except Exception:
            chave_atual = ""

    limpa = (api_key or "").strip() if api_key is not None else ""
    if not limpa:
        if not chave_atual:
            raise ValueError("Informe uma chave válida da OpenAI (iniciada por 'sk-').")
        limpa = chave_atual
    elif len(limpa) < 20 or not limpa.startswith("sk-") or any(c.isspace() for c in limpa):
        raise ValueError("Informe uma chave válida da OpenAI (iniciada por 'sk-').")

    arq.parent.mkdir(parents=True, exist_ok=True)
    dados = {'api_key': limpa, 'modelo': mod}
    if os.name == 'nt':
        from .vault import proteger
        dados = {'api_key_dpapi': proteger(limpa), 'modelo': mod}
    fd, temporario = tempfile.mkstemp(dir=arq.parent, prefix='.provider-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as arquivo:
            json.dump(dados, arquivo, ensure_ascii=False)
        os.replace(temporario, arq)
    finally:
        if os.path.exists(temporario): os.unlink(temporario)
    if os.name != "nt":
        try:
            os.chmod(arq, 0o600)
        except OSError:
            pass
    return {
        "openai_configurada": True,
        "modelo": mod,
        "chave_mascarada": mascarar_chave(limpa),
        "origem": "local_file",
    }


def remover_credencial_local() -> dict:
    if not ambiente_local_homologacao():
        raise PermissionError("Operação restrita ao ambiente local de homologação.")
    arq = _caminho_config_local()
    if arq.is_file():
        arq.unlink()
    chave, mod, origem = obter_credencial_openai()
    return {
        "openai_configurada": bool(chave and mod),
        "modelo": mod,
        "chave_mascarada": mascarar_chave(chave) if chave else None,
        "origem": origem,
    }
