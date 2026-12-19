"""Criação explícita e idempotente de rascunho a partir de prévia conferida."""
import hashlib
import json
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from fastapi import HTTPException
from .catalogo import Simulacao, preparar
from .contorno_comercial import SimulacaoContorno, simular_contorno_com_contexto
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
    dados = pedido.model_dump(mode='json')
    # Preserva chaves idempotentes de rascunhos anteriores ao novo registro opcional.
    for item in dados['simulacao']['itens']:
        if item.get('conferencia_divergencias') is None:
            item.pop('conferencia_divergencias', None)
        if item.get('cotas_confirmadas') is None:
            item.pop('cotas_confirmadas', None)
    return hashlib.sha256(json.dumps(dados,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def montar(pedido,catalogo,engine, *, resolver_planificacao=None):
    if not all(x.strip() for x in (pedido.cliente_nome,pedido.condicao_pagamento,pedido.prazo_entrega)):
        raise ValueError('Preencha os dados comerciais.')
    itens,cfg,_=preparar(pedido.simulacao,catalogo,engine,resolver_planificacao=resolver_planificacao)
    data=OrcamentoCreate(
        cliente=ClienteInfo(nome=pedido.cliente_nome.strip(),estado=pedido.simulacao.estado),
        itens=[ItemCreate(**it) for it in itens],tipo_venda='pecas',ipi_rate=pedido.simulacao.ipi,
        taxa_comissao=pedido.simulacao.comissao,modo_cobranca_nesting='inteligente',
        comparison_validation_required=True,simulation_fingerprint=pedido.fingerprint,
        condicao_pagamento=pedido.condicao_pagamento.strip(),prazo_entrega=pedido.prazo_entrega.strip(),
        frete=pedido.frete,validade=pedido.validade,usar_nesting_2d=False)
    return data,dict(itens=itens,config=cfg,chave=str(pedido.chave),hash=hash_pedido(pedido))

async def criar(pedido,user_id,carregar_catalogo, *, resolver_planificacao=None):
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
    data,ctx=montar(pedido,carregar_catalogo(),CalculoEngine(),resolver_planificacao=resolver_planificacao)
    return await service.create_orcamento(data,user_id,agente_contexto=ctx)


class CriarRascunhoContorno(BaseModel):
    model_config = ConfigDict(extra='forbid')
    chave: UUID
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    simulacao: SimulacaoContorno
    cliente_nome: str = Field(min_length=1, max_length=200)
    condicao_pagamento: str = Field(min_length=1, max_length=200)
    prazo_entrega: str = Field(min_length=1, max_length=200)
    frete: Literal['FOB', 'CIF']
    validade: int = Field(ge=1, le=365)
    confirmado: Literal[True]


def montar_contorno(pedido: CriarRascunhoContorno, catalogo, *, estoque_rows=None, user_id=None):
    """Monta orçamento real a partir de contornos True Shape validados, sem converter em retângulos."""
    if not all(x.strip() for x in (pedido.cliente_nome, pedido.condicao_pagamento, pedido.prazo_entrega)):
        raise ValueError('Preencha os dados comerciais.')
    resultado, itens, cfg = simular_contorno_com_contexto(
        pedido.simulacao, catalogo, estoque_rows=estoque_rows, user_id=user_id
    )
    if not resultado.get('completo'):
        raise ValueError('Arranjo de contornos incompleto.')
    if resultado.get('fingerprint') != pedido.fingerprint:
        raise HTTPException(409, 'O arranjo de contornos ou os custos mudaram. Recalcule a prévia antes de salvar.')

    # Remove chaves auxiliares não pertencentes ao ItemCreate preservando toda geometria em source_metadata/vetor_svg
    item_creates = []
    for it in itens:
        item_payload = {
            k: v for k, v in it.items()
            if k not in ('area_liquida_mm2', 'densidade_contorno', 'custo_mp_override', 'taxa_comissao')
        }
        item_creates.append(ItemCreate(**item_payload))

    data = OrcamentoCreate(
        cliente=ClienteInfo(nome=pedido.cliente_nome.strip(), estado=pedido.simulacao.estado),
        itens=item_creates,
        tipo_venda='pecas',
        ipi_rate=pedido.simulacao.ipi,
        taxa_comissao=pedido.simulacao.comissao,
        modo_cobranca_nesting='inteligente',
        comparison_validation_required=True,
        simulation_fingerprint=pedido.fingerprint,
        condicao_pagamento=pedido.condicao_pagamento.strip(),
        prazo_entrega=pedido.prazo_entrega.strip(),
        frete=pedido.frete,
        validade=pedido.validade,
        usar_nesting_2d=False,
    )
    ctx = dict(
        itens=itens,
        config=cfg,
        chave=str(pedido.chave),
        hash=hash_pedido(pedido),
        resultado_contorno=resultado,
    )
    return data, ctx


async def criar_contorno(pedido: CriarRascunhoContorno, user_id: str, carregar_catalogo, *, carregar_estoque=None):
    """Criação idempotente de orçamento rascunho preservando contornos reais True Shape (sem reserva/baixa de estoque)."""
    from app.database import get_supabase_service_client
    from app.orcamentos import service
    db = get_supabase_service_client()
    rows = (
        db.table('agente_ia_criacoes')
        .select('orcamento_id,payload_hash')
        .eq('user_id', user_id)
        .eq('chave', str(pedido.chave))
        .limit(1)
        .execute()
        .data
        or []
    )
    if rows:
        if rows[0]['payload_hash'] != hash_pedido(pedido) or not rows[0]['orcamento_id']:
            raise HTTPException(409, 'Solicitação já utilizada ou orçamento excluído.')
        return await service.get_orcamento(rows[0]['orcamento_id'], user_id)
    catalogo = carregar_catalogo()
    estoque_rows = carregar_estoque(pedido.simulacao, catalogo) if carregar_estoque else None
    data, ctx = montar_contorno(pedido, catalogo, estoque_rows=estoque_rows, user_id=user_id)
    return await service.create_orcamento(data, user_id, agente_contexto=ctx)
