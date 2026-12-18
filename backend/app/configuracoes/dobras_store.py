"""Persistência isolada por usuário/tenant para parâmetros calibrados de dobra.

Reutiliza diretamente CondicaoDobra, TabelaDobra e _norm_key do motor de planificação.
Nenhuma consulta é executada sem user_id explícito.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional

from app.calculo.planificacao import CondicaoDobra, TabelaDobra, _norm_key
from app.database import get_supabase_service_client

TABELA_PARAMETROS_DOBRA = 'parametros_dobra'
MAX_CONDICOES_POR_USUARIO = 500
_TOLERANCIA_MM = 1e-4


class ParametroDobraDuplicadoError(ValueError):
    """Lançado quando já existe condição calibrada idêntica para o mesmo usuário."""


def _is_unique_violation(exc: Exception) -> bool:
    txt = str(exc).lower()
    return (
        '23505' in txt
        or 'duplicate key' in txt
        or 'parametros_dobra_usuario_condicao_uidx' in txt
    )


def _arredondar_dim(valor: float) -> float:
    return round(float(valor), 4)


def _para_float_opcional(valor) -> Optional[float]:
    if valor is None:
        return None
    return float(valor)


def para_registro(condicao: CondicaoDobra, user_id: str) -> dict:
    """Converte CondicaoDobra validada no payload de persistência com chaves normalizadas."""
    material = condicao.material.strip()
    ferramenta = condicao.ferramenta.strip()
    origem = condicao.origem_calibracao.strip()
    return {
        'user_id': str(user_id),
        'material': material,
        'material_norm': _norm_key(material),
        'espessura_mm': _arredondar_dim(condicao.espessura_mm),
        'raio_interno_mm': _arredondar_dim(condicao.raio_interno_mm),
        'ferramenta': ferramenta,
        'ferramenta_norm': _norm_key(ferramenta),
        'fator_k': round(float(condicao.fator_k), 4),
        'metodo': condicao.metodo,
        'matriz_v_mm': _arredondar_dim(condicao.matriz_v_mm) if condicao.matriz_v_mm is not None else None,
        'deducao_dobra_90_mm': (
            _arredondar_dim(condicao.deducao_dobra_90_mm)
            if condicao.deducao_dobra_90_mm is not None
            else None
        ),
        'origem_calibracao': origem,
    }


def de_registro_para_condicao(row: dict) -> CondicaoDobra:
    """Reconstrói CondicaoDobra a partir de uma linha persistida."""
    return CondicaoDobra(
        material=str(row['material']),
        espessura_mm=float(row['espessura_mm']),
        raio_interno_mm=float(row['raio_interno_mm']),
        ferramenta=str(row['ferramenta']),
        fator_k=float(row['fator_k']),
        metodo=row.get('metodo') or 'air_bending',
        matriz_v_mm=_para_float_opcional(row.get('matriz_v_mm')),
        deducao_dobra_90_mm=_para_float_opcional(row.get('deducao_dobra_90_mm')),
        origem_calibracao=str(row['origem_calibracao']),
    )


def de_registro_para_resposta(row: dict) -> dict:
    """Normaliza linha persistida para resposta da API sem expor colunas internas."""
    cond = de_registro_para_condicao(row)
    return {
        'id': str(row['id']),
        **cond.model_dump(),
        'created_at': str(row['created_at']) if row.get('created_at') is not None else None,
        'updated_at': str(row['updated_at']) if row.get('updated_at') is not None else None,
    }


class ParametrosDobraStore:
    """Repositório autenticado e isolado por user_id para parametros_dobra."""

    def __init__(self, user_id: str, client=None):
        if not user_id or not str(user_id).strip():
            raise ValueError('Usuário obrigatório.')
        self.user_id = str(user_id).strip()
        self.client = client if client is not None else get_supabase_service_client()

    def tabela(self):
        return self.client.table(TABELA_PARAMETROS_DOBRA)

    def listar(
        self,
        material: Optional[str] = None,
        espessura_mm: Optional[float] = None,
    ) -> list[dict]:
        query = self.tabela().select('*').eq('user_id', self.user_id)
        if material and material.strip():
            query = query.eq('material_norm', _norm_key(material))
        if espessura_mm is not None:
            query = query.eq('espessura_mm', _arredondar_dim(espessura_mm))
        rows = (
            query.order('material_norm')
            .order('espessura_mm')
            .order('raio_interno_mm')
            .order('ferramenta_norm')
            .limit(MAX_CONDICOES_POR_USUARIO)
            .execute()
            .data
            or []
        )
        return [de_registro_para_resposta(r) for r in rows]

    def carregar_tabela(
        self,
        material: Optional[str] = None,
    ) -> TabelaDobra:
        """Carrega TabelaDobra isolada do usuário para uso direto no motor de planificação."""
        query = self.tabela().select('*').eq('user_id', self.user_id)
        if material and material.strip():
            query = query.eq('material_norm', _norm_key(material))
        rows = query.limit(MAX_CONDICOES_POR_USUARIO).execute().data or []
        return TabelaDobra(condicoes=[de_registro_para_condicao(r) for r in rows])

    def _verificar_duplicidade(
        self,
        condicao: CondicaoDobra,
        ignorar_id: Optional[str] = None,
    ) -> None:
        mat_norm = _norm_key(condicao.material)
        ferr_norm = _norm_key(condicao.ferramenta)
        esp = _arredondar_dim(condicao.espessura_mm)
        raio = _arredondar_dim(condicao.raio_interno_mm)

        existentes = (
            self.tabela()
            .select('id,espessura_mm,raio_interno_mm')
            .eq('user_id', self.user_id)
            .eq('material_norm', mat_norm)
            .eq('ferramenta_norm', ferr_norm)
            .execute()
            .data
            or []
        )
        for row in existentes:
            if ignorar_id and str(row.get('id')) == str(ignorar_id):
                continue
            if (
                math.isclose(float(row['espessura_mm']), esp, rel_tol=0.0, abs_tol=_TOLERANCIA_MM)
                and math.isclose(float(row['raio_interno_mm']), raio, rel_tol=0.0, abs_tol=_TOLERANCIA_MM)
            ):
                raise ParametroDobraDuplicadoError(
                    'Já existe parâmetro de dobra cadastrado para esta combinação de '
                    f'material ({condicao.material.strip()}), espessura ({esp} mm), '
                    f'raio interno ({raio} mm) e ferramenta ({condicao.ferramenta.strip()}).'
                )

    def criar(self, condicao: CondicaoDobra) -> dict:
        self._verificar_duplicidade(condicao)
        registro = para_registro(condicao, self.user_id)
        try:
            rows = self.tabela().insert(registro).execute().data or []
        except Exception as exc:
            if _is_unique_violation(exc):
                raise ParametroDobraDuplicadoError(
                    'Já existe parâmetro de dobra cadastrado para esta combinação de '
                    'material, espessura, raio interno e ferramenta.'
                ) from None
            raise
        if not rows:
            raise RuntimeError('Registro de parâmetro de dobra não confirmado.')
        return de_registro_para_resposta(rows[0])

    def atualizar(self, param_id: str, condicao: CondicaoDobra) -> Optional[dict]:
        atual = (
            self.tabela()
            .select('id')
            .eq('user_id', self.user_id)
            .eq('id', str(param_id))
            .execute()
            .data
            or []
        )
        if not atual:
            return None

        self._verificar_duplicidade(condicao, ignorar_id=str(param_id))
        payload = para_registro(condicao, self.user_id)
        payload.pop('user_id', None)
        payload['updated_at'] = datetime.now(timezone.utc).isoformat()
        try:
            rows = (
                self.tabela()
                .update(payload)
                .eq('user_id', self.user_id)
                .eq('id', str(param_id))
                .execute()
                .data
                or []
            )
        except Exception as exc:
            if _is_unique_violation(exc):
                raise ParametroDobraDuplicadoError(
                    'Já existe parâmetro de dobra cadastrado para esta combinação de '
                    'material, espessura, raio interno e ferramenta.'
                ) from None
            raise
        if not rows:
            return None
        return de_registro_para_resposta(rows[0])

    def deletar(self, param_id: str) -> bool:
        rows = (
            self.tabela()
            .delete()
            .eq('user_id', self.user_id)
            .eq('id', str(param_id))
            .execute()
            .data
            or []
        )
        return bool(rows)
