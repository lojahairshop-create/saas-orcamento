"""Operações sugeridas não são tempos medidos nem autorização de produção."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class SugestaoOperacao(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)
    nome: str
    evidencia: str
    tempo_min: float | None
    base: Literal['unitario', 'lote'] | None
    justificativa: str


class OperacaoConferida(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)
    nome: str = Field(min_length=1, max_length=100)
    tempo_min: float = Field(gt=0, le=100000)
    base: Literal['unitario', 'lote']


def preparar_operacoes(operacoes, quantidade, cadastro):
    """Transforma tempos confirmados para a convenção unitária do engine legado."""
    from math import isfinite
    if quantidade <= 0:
        raise ValueError('Quantidade inválida.')
    usados = {'CORTE LASER', 'SET-UP', 'SETUP'}
    resultado, fontes = [], []
    for op in operacoes:
        nome = op.nome.strip().upper()
        if not nome or nome in usados:
            raise ValueError('Operação duplicada ou já calculada: ' + nome)
        # USINAGEM é alias legado; não permitir dois nomes para a mesma operação.
        if nome == 'USINAGEM':
            nome = 'USINAGEM INTERNA'
        if nome in usados:
            raise ValueError('Operação duplicada: ' + nome)
        usados.add(nome)
        rows = [r for r in cadastro if str(r.get('operacao','')).strip().upper() == nome]
        if len(rows) != 1:
            raise ValueError('Cadastre um único custo/hora para ' + nome)
        try:
            custo = float(rows[0]['custo_hora'])
        except (KeyError, TypeError, ValueError):
            raise ValueError('Custo/hora inválido para ' + nome) from None
        if not isfinite(custo) or custo <= 0:
            raise ValueError('Custo/hora inválido para ' + nome)
        unitario = op.tempo_min if op.base == 'unitario' else op.tempo_min / quantidade
        resultado.append(dict(nome=nome, tempo_min=unitario, custo_hora=custo))
        fontes.append(dict(nome=nome, tempo_informado_min=op.tempo_min, base=op.base,
                           tempo_lote_min=unitario*quantidade, custo_hora=custo,
                           custo_lote=unitario*quantidade*custo/60))
    return resultado, fontes
