"""Persistência transacional e histórico das edições técnicas."""
from datetime import datetime

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder


def conferir_versao(informada, atual):
    if informada is None:
        return  # Compatibilidade com integrações antigas; a RPC ainda confere a versão lida.
    def data(valor):
        return valor if isinstance(valor, datetime) else datetime.fromisoformat(valor.replace('Z', '+00:00'))
    if atual is None or data(informada) != data(atual):
        raise HTTPException(409, 'Este orçamento foi alterado em outra sessão. Reabra a edição para conferir a versão atual.')


def salvar_edicao(db, orcamento_id, user_id, versao, base_itens, alteracoes, itens):
    if not alteracoes and itens is None:
        return
    try:
        confirmado = db.rpc('salvar_edicao_orcamento', jsonable_encoder({
            'p_orcamento': orcamento_id, 'p_user': user_id, 'p_versao': versao,
            'p_base_itens': base_itens, 'p_alteracoes': alteracoes, 'p_itens': itens,
        })).execute().data
        if confirmado is not True:
            raise HTTPException(503, 'A gravação não foi confirmada. Reabra o orçamento para conferir antes de repetir.')
    except HTTPException:
        raise
    except Exception as exc:
        codigo = getattr(exc, 'code', '')
        if codigo == '23505':
            raise HTTPException(409, 'Já existe um orçamento com esse número. Escolha outro número.') from None
        if codigo == '40001':
            raise HTTPException(409, 'O orçamento mudou durante a edição. Reabra para conferir a versão atual.') from None
        if codigo == '42501':
            raise HTTPException(404, 'Orçamento não encontrado ou acesso negado.') from None
        raise HTTPException(503, 'Não foi possível confirmar o salvamento. Reabra o orçamento e confira os dados; seus itens não são removidos em uma gravação incompleta.') from None
