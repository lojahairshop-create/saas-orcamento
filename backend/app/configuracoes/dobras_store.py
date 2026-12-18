"""Persistência isolada por usuário/tenant para parâmetros calibrados de dobra.

Reutiliza diretamente CondicaoDobra, TabelaDobra e _norm_key do motor de planificação.
Nenhuma consulta é executada sem user_id explícito, sem arredondamento silencioso e
sem truncamento de resultados por limites de página.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Iterable, Optional

from app.calculo.planificacao import (
    CondicaoDobra,
    TabelaDobra,
    _norm_key,
    decimal_compativel_dobra,
    decimal_exato_dobra,
)
from app.database import get_supabase_service_client

TABELA_PARAMETROS_DOBRA = 'parametros_dobra'
TAMANHO_PAGINA_CONSULTA = 500


class ParametroDobraDuplicadoError(ValueError):
    """Lançado quando já existe condição calibrada idêntica para o mesmo usuário."""


def _is_unique_violation(exc: Exception) -> bool:
    txt = str(exc).lower()
    return (
        '23505' in txt
        or 'duplicate key' in txt
        or 'parametros_dobra_usuario_condicao_uidx' in txt
    )


def _formatar_decimal_db(valor: Decimal) -> str:
    """Formata Decimal exato sem notação científica e sem arredondar."""
    return format(valor, 'f')


def _para_float_exato(valor, campo: str) -> float:
    return float(decimal_exato_dobra(valor, campo))


def _para_float_opcional(valor, campo: str) -> Optional[float]:
    if valor is None:
        return None
    return _para_float_exato(valor, campo)


def para_registro(condicao: CondicaoDobra, user_id: str) -> dict:
    """Converte CondicaoDobra validada no payload de persistência com chaves normalizadas e precisão exata."""
    material = condicao.material.strip()
    ferramenta = condicao.ferramenta.strip()
    origem = condicao.origem_calibracao.strip()
    esp = decimal_exato_dobra(condicao.espessura_mm, 'espessura_mm')
    raio = decimal_exato_dobra(condicao.raio_interno_mm, 'raio_interno_mm')
    k = decimal_exato_dobra(condicao.fator_k, 'fator_k')
    mv = (
        decimal_exato_dobra(condicao.matriz_v_mm, 'matriz_v_mm')
        if condicao.matriz_v_mm is not None
        else None
    )
    bd90 = (
        decimal_exato_dobra(condicao.deducao_dobra_90_mm, 'deducao_dobra_90_mm')
        if condicao.deducao_dobra_90_mm is not None
        else None
    )
    return {
        'user_id': str(user_id),
        'material': material,
        'material_norm': _norm_key(material),
        'espessura_mm': float(esp),
        'raio_interno_mm': float(raio),
        'ferramenta': ferramenta,
        'ferramenta_norm': _norm_key(ferramenta),
        'fator_k': float(k),
        'metodo': condicao.metodo,
        'matriz_v_mm': float(mv) if mv is not None else None,
        'deducao_dobra_90_mm': float(bd90) if bd90 is not None else None,
        'origem_calibracao': origem,
    }


def de_registro_para_condicao(row: dict) -> CondicaoDobra:
    """Reconstrói CondicaoDobra a partir de uma linha persistida sem arredondamento silencioso."""
    return CondicaoDobra(
        material=str(row['material']),
        espessura_mm=_para_float_exato(row['espessura_mm'], 'espessura_mm'),
        raio_interno_mm=_para_float_exato(row['raio_interno_mm'], 'raio_interno_mm'),
        ferramenta=str(row['ferramenta']),
        fator_k=_para_float_exato(row['fator_k'], 'fator_k'),
        metodo=row.get('metodo') or 'air_bending',
        matriz_v_mm=_para_float_opcional(row.get('matriz_v_mm'), 'matriz_v_mm'),
        deducao_dobra_90_mm=_para_float_opcional(row.get('deducao_dobra_90_mm'), 'deducao_dobra_90_mm'),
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

    def __init__(self, user_id: str, client=None, page_size: int = TAMANHO_PAGINA_CONSULTA):
        if not user_id or not str(user_id).strip():
            raise ValueError('Usuário obrigatório.')
        if page_size < 1:
            raise ValueError('Tamanho de página deve ser positivo.')
        self.user_id = str(user_id).strip()
        self.client = client if client is not None else get_supabase_service_client()
        self.page_size = int(page_size)

    def tabela(self):
        return self.client.table(TABELA_PARAMETROS_DOBRA)

    def _coletar_paginas(self, criar_query: Callable[[], object]) -> list[dict]:
        """Coleta todas as páginas via .range() com ordenação determinística por id (nunca trunca).

        Respeita também cenários em que o PostgREST impõe db-max-rows menor que page_size:
        quando a resposta informa count exato, continua avançando pelo tamanho efetivo do lote
        até alcançar o total ou esgotar os registros.
        """
        resultados: list[dict] = []
        vistos: set[str] = set()
        offset = 0
        total_esperado: Optional[int] = None
        while True:
            query = criar_query()
            resp = query.range(offset, offset + self.page_size - 1).execute()
            lote = resp.data or []
            if total_esperado is None and getattr(resp, 'count', None) is not None:
                total_esperado = int(resp.count)
            novos = 0
            for row in lote:
                row_id = str(row.get('id', ''))
                if row_id and row_id in vistos:
                    continue
                if row_id:
                    vistos.add(row_id)
                resultados.append(row)
                novos += 1
            if not lote or novos == 0:
                break
            offset += len(lote)
            if total_esperado is not None:
                if offset >= total_esperado:
                    break
            elif len(lote) < self.page_size:
                break
        return resultados

    def listar(
        self,
        material: Optional[str] = None,
        espessura_mm: Optional[float] = None,
    ) -> list[dict]:
        esp_dec = (
            decimal_exato_dobra(espessura_mm, 'espessura_mm')
            if espessura_mm is not None
            else None
        )
        mat_norm = _norm_key(material) if material and material.strip() else None

        def _query():
            q = self.tabela().select('*', count='exact').eq('user_id', self.user_id)
            if mat_norm:
                q = q.eq('material_norm', mat_norm)
            if esp_dec is not None:
                q = q.eq('espessura_mm', float(esp_dec))
            return (
                q.order('material_norm')
                .order('espessura_mm')
                .order('raio_interno_mm')
                .order('ferramenta_norm')
                .order('id')
            )

        rows = self._coletar_paginas(_query)
        return [de_registro_para_resposta(r) for r in rows]

    def carregar_tabela(
        self,
        material: Optional[str] = None,
        espessura_mm: Optional[float] = None,
        materiais: Optional[Iterable[str]] = None,
    ) -> TabelaDobra:
        """Carrega todas as condições relevantes do usuário sem truncamento de página."""
        esp_dec: Optional[Decimal] = None
        if espessura_mm is not None:
            esp_dec = decimal_compativel_dobra(espessura_mm)
            if esp_dec is None:
                # Espessura com >4 casas decimais nunca corresponde a nenhuma calibração válida;
                # não arredondamos para tentar "casar".
                return TabelaDobra(condicoes=[])

        mat_norm = _norm_key(material) if material and material.strip() else None
        mats_norm: Optional[list[str]] = None
        if mat_norm is None and materiais is not None:
            mats_norm = sorted({_norm_key(m) for m in materiais if _norm_key(m)})
            if not mats_norm:
                return TabelaDobra(condicoes=[])

        def _query():
            q = self.tabela().select('*', count='exact').eq('user_id', self.user_id)
            if mat_norm:
                q = q.eq('material_norm', mat_norm)
            elif mats_norm is not None:
                q = q.in_('material_norm', mats_norm)
            if esp_dec is not None:
                q = q.eq('espessura_mm', float(esp_dec))
            return q.order('id')

        rows = self._coletar_paginas(_query)
        return TabelaDobra(condicoes=[de_registro_para_condicao(r) for r in rows])

    def _verificar_duplicidade(
        self,
        condicao: CondicaoDobra,
        ignorar_id: Optional[str] = None,
    ) -> None:
        mat_norm = _norm_key(condicao.material)
        ferr_norm = _norm_key(condicao.ferramenta)
        esp = decimal_exato_dobra(condicao.espessura_mm, 'espessura_mm')
        raio = decimal_exato_dobra(condicao.raio_interno_mm, 'raio_interno_mm')

        def _query():
            return (
                self.tabela()
                .select('id,espessura_mm,raio_interno_mm', count='exact')
                .eq('user_id', self.user_id)
                .eq('material_norm', mat_norm)
                .eq('espessura_mm', float(esp))
                .eq('raio_interno_mm', float(raio))
                .eq('ferramenta_norm', ferr_norm)
                .order('id')
            )

        existentes = self._coletar_paginas(_query)
        for row in existentes:
            if ignorar_id and str(row.get('id')) == str(ignorar_id):
                continue
            if (
                decimal_compativel_dobra(row['espessura_mm']) == esp
                and decimal_compativel_dobra(row['raio_interno_mm']) == raio
            ):
                raise ParametroDobraDuplicadoError(
                    'Já existe parâmetro de dobra cadastrado para esta combinação de '
                    f'material ({condicao.material.strip()}), espessura ({_formatar_decimal_db(esp)} mm), '
                    f'raio interno ({_formatar_decimal_db(raio)} mm) e ferramenta ({condicao.ferramenta.strip()}).'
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
