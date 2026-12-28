"""Configuração local segura do provedor OpenAI (fora do repositório Git, restrita ao ambiente local)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlparse


MODELO_PADRAO = "gpt-5"

CATALOGO_MODELOS_OPENAI = [
    {
        "id": "gpt-5",
        "nome": "GPT-5 (Recomendado · Melhor Equilíbrio)",
        "tier": "recomendado",
        "custo_input_1m_usd": 1.25,
        "custo_output_1m_usd": 10.00,
        "resumo": "50% mais barato na leitura de PDFs/imagens que o 4o, com raciocínio muito superior.",
    },
    {
        "id": "gpt-5.4",
        "nome": "GPT-5.4 (Máxima Precisão · Flagship)",
        "tier": "premium",
        "custo_input_1m_usd": 2.50,
        "custo_output_1m_usd": 15.00,
        "resumo": "Modelo mais avançado da OpenAI para conjuntos soldados complexos e leitura técnica pesada.",
    },
    {
        "id": "gpt-5.4-mini",
        "nome": "GPT-5.4 Mini (Rápido e Econômico)",
        "tier": "economico",
        "custo_input_1m_usd": 0.75,
        "custo_output_1m_usd": 4.50,
        "resumo": "Cerca de 60% mais barato que o 4o, ótimo para orçamentos ágeis do dia a dia.",
    },
    {
        "id": "gpt-5.2",
        "nome": "GPT-5.2 (Raciocínio Profissional)",
        "tier": "avancado",
        "custo_input_1m_usd": 1.75,
        "custo_output_1m_usd": 14.00,
        "resumo": "30% mais barato na entrada que o 4o, excelente em análise técnica e pesquisa web.",
    },
    {
        "id": "gpt-5-mini",
        "nome": "GPT-5 Mini (Ultra Econômico)",
        "tier": "economico",
        "custo_input_1m_usd": 0.25,
        "custo_output_1m_usd": 2.00,
        "resumo": "Até 5x–10x mais barato que o 4o para peças simples e listas grandes.",
    },
    {
        "id": "gpt-4.1",
        "nome": "GPT-4.1 (Alta Fidelidade a Regras)",
        "tier": "padrao",
        "custo_input_1m_usd": 2.00,
        "custo_output_1m_usd": 8.00,
        "resumo": "20% mais barato que o 4o, rápido (sem raciocínio longo) e segue prompts longos à risca.",
    },
    {
        "id": "gpt-4.1-mini",
        "nome": "GPT-4.1 Mini (Econômico Sem Reasoning)",
        "tier": "economico",
        "custo_input_1m_usd": 0.70,
        "custo_output_1m_usd": 2.80,
        "resumo": "Baixo custo e resposta rápida mantendo boa leitura visual.",
    },
    {
        "id": "o4-mini",
        "nome": "o4-mini (Raciocínio Compacto)",
        "tier": "padrao",
        "custo_input_1m_usd": 1.10,
        "custo_output_1m_usd": 4.40,
        "resumo": "Focado em raciocínio lógico e matemático com custo controlado.",
    },
    {
        "id": "gpt-4o",
        "nome": "GPT-4o (Geração Anterior)",
        "tier": "legado",
        "custo_input_1m_usd": 2.50,
        "custo_output_1m_usd": 10.00,
        "resumo": "Modelo anterior mantido apenas para compatibilidade.",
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
                k = str(dados.get("api_key") or "").strip()
                m = str(dados.get("modelo") or MODELO_PADRAO).strip() or MODELO_PADRAO
                if k:
                    return k, m, "local_file"
            except Exception:
                pass
    return None, None, "ausente"


def salvar_credencial_local(api_key: Optional[str] = None, modelo: str = MODELO_PADRAO) -> dict:
    if not ambiente_local_homologacao():
        raise PermissionError("Configuração local de chave só é permitida no ambiente local de homologação.")
    mod = (modelo or MODELO_PADRAO).strip()
    if mod not in MODELOS_PERMITIDOS:
        mod = MODELO_PADRAO

    arq = _caminho_config_local()
    chave_atual = ""
    if arq.is_file():
        try:
            chave_atual = str(json.loads(arq.read_text(encoding="utf-8")).get("api_key") or "").strip()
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
    arq.write_text(json.dumps({"api_key": limpa, "modelo": mod}, ensure_ascii=False), encoding="utf-8")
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
