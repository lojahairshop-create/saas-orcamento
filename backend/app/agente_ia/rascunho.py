"""Criação explícita e idempotente de rascunho a partir de prévia conferida."""
import hashlib
import json
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from fastapi import HTTPException
from .catalogo import Simulacao, preparar
from app.orcamentos.schemas import OrcamentoCreate, ClienteInfo, ItemCreate

class CriarRascunho(BaseModel):
    model_config = ConfigDict(extra='forbid')
    chave: UUID
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    simulacao: Simulacao
    cliente_nome: str = Field(min_length=1,max_length=200)
    condicao_pagamento: str = Field(min_length=1,max_length=200)
    prazo_entrega: str = Field(min_length=1,max_length=200)
    frete: Literal['FOB','CIF']
    validade: int = Field(ge=1,le=365)
    confirmado: Literal[True]

def hash_pedido(pedido):
    return hashlib.sha256(json.dumps(pedido.model_dump(mode='json'),sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def montar(pedido,catalogo,engine):
    if not all(x.strip() for x in (pedido.cliente_nome,pedido.condicao_pagamento,pedido.prazo_entrega)):
        raise ValueError('Preencha os dados comerciais.')
    itens,cfg,_=preparar(pedido.simulacao,catalogo,engine)
    data=OrcamentoCreate(
        cliente=ClienteInfo(nome=pedido.cliente_nome.strip(),estado=pedido.simulacao.estado),
        itens=[ItemCreate(**it) for it in itens],tipo_venda='pecas',ipi_rate=pedido.simulacao.ipi,
        taxa_comissao=pedido.simulacao.comissao,modo_cobranca_nesting='inteligente',
        comparison_validation_required=True,simulation_fingerprint=pedido.fingerprint,
        condicao_pagamento=pedido.condicao_pagamento.strip(),prazo_entrega=pedido.prazo_entrega.strip(),
        frete=pedido.frete,validade=pedido.validade,usar_nesting_2d=False)
    return data,dict(itens=itens,config=cfg,chave=str(pedido.chave),hash=hash_pedido(pedido))

async def criar(pedido,user_id,carregar_catalogo):
    from app.database import get_supabase_service_client
    from app.calculo.engine import CalculoEngine
    from app.orcamentos import service
    db=get_supabase_service_client()
    # Retry após uma resposta perdida recupera a mesma criação mesmo se o cadastro mudou.
    rows=db.table('agente_ia_criacoes').select('orcamento_id,payload_hash').eq('user_id',user_id).eq('chave',str(pedido.chave)).limit(1).execute().data or []
    if rows:
        if rows[0]['payload_hash']!=hash_pedido(pedido) or not rows[0]['orcamento_id']:
            raise HTTPException(409,'Solicitação já utilizada ou orçamento excluído.')
        return await service.get_orcamento(rows[0]['orcamento_id'],user_id)
    data,ctx=montar(pedido,carregar_catalogo(),CalculoEngine())
    return await service.create_orcamento(data,user_id,agente_contexto=ctx)
