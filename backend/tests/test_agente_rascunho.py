from uuid import uuid4
import pytest
from app.agente_ia.rascunho import CriarRascunho, hash_pedido, montar
from test_agente_catalogo import entrada, cat, Engine

def pedido():
    return CriarRascunho(chave=uuid4(),fingerprint='a'*64,simulacao=entrada(),cliente_nome='Cliente',
                        condicao_pagamento='30 dias',prazo_entrega='10 dias úteis',frete='FOB',validade=30,confirmado=True)

def test_mesma_previa_e_hash():
    p=pedido()
    data,ctx=montar(p,cat(),Engine())
    assert data.simulation_fingerprint==p.fingerprint
    assert data.comparison_validation_required and data.modo_cobranca_nesting=='inteligente'
    assert ctx['itens'][0]['source_metadata']['codigo']=='P1'
    assert ctx['hash']==hash_pedido(p)
    assert data.cliente.nome=='Cliente'

def test_hash_muda_com_cliente():
    p=pedido()
    assert hash_pedido(p)!=hash_pedido(p.model_copy(update={'cliente_nome':'Outro'}))

def test_cliente_em_branco():
    with pytest.raises(ValueError): montar(pedido().model_copy(update={'cliente_nome':' '}),cat(),Engine())
