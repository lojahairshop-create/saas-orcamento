from unittest.mock import MagicMock
import json
import os
import pytest
from app.orcamentos.preservacao import iguais, recalcular_ff
from app.orcamentos.schemas import ItemCreate


def item():
    d=ItemCreate(descricao='SYN',quantidade=2,margem_lucro=0,chapa_l=0,chapa_c=0,operacoes=[dict(nome='SOLDAGEM TIG',tempo_min=3,custo_hora=123)],source_metadata={'codigo':'SYN','modo_calculo':'chat_ff_caldeiraria','custo_mp_lote_ff':50}).model_dump()
    d.update(preco_total=200,total_nf=200,total_tributos=20,comissao=0,peso_total=3,custo_mp=50,total_fabricacao=30)
    return d


def test_sem_alteracao_preserva_todos_os_calculos_e_operacoes():
    antigo=item();novo=ItemCreate.model_validate(antigo)
    assert iguais([antigo],[novo])
    engine=MagicMock();engine.calcular_item.side_effect=AssertionError('Não recalcular item intacto')
    r=recalcular_ff(engine,[antigo],[novo.model_dump()],{'custos_operacao':{'SOLDAGEM TIG':999}})
    assert r['total_preco']==200 and r['items_calculados'][0]['total_fabricacao']==30
    assert r['items_calculados'][0]['operacoes'][0]['custo_hora']==123
    engine.calcular_item.assert_not_called()


def test_descricao_nao_muda_preco_e_item_alterado_recalcula():
    velho=item();novo=ItemCreate.model_validate(velho).model_dump();novo['descricao']='Nome corrigido'
    engine=MagicMock();engine.calcular_item.return_value=dict(preco_total=300,total_nf=300)
    assert recalcular_ff(engine,[velho],[novo],{})['total_preco']==200
    engine.calcular_item.assert_not_called()
    novo['quantidade']=3
    assert recalcular_ff(engine,[velho],[novo],{})['total_preco']==300
    engine.calcular_item.assert_called_once()


def test_cliente_antigo_sem_id_preserva_calculo_pelo_codigo_unico():
    antigo=item();antigo['id']='item-existente'
    novo=ItemCreate.model_validate(antigo).model_dump();novo['id']=None
    engine=MagicMock();engine.calcular_item.side_effect=AssertionError('Não recalcular item intacto')
    assert recalcular_ff(engine,[antigo],[novo],{})['total_preco']==200
    engine.calcular_item.assert_not_called()


def test_ressalva_nao_recalcula_custos_mas_fica_na_entrada_a_salvar():
    antigo=item()
    novo=ItemCreate.model_validate(antigo).model_dump()
    novo['source_metadata']['avisos_revisao_tecnica_ff']=['Cotação pendente.']
    engine=MagicMock();engine.calcular_item.side_effect=AssertionError('Ressalva não muda o cálculo')
    assert not iguais([antigo],[novo])
    assert recalcular_ff(engine,[antigo],[novo],{})['total_preco']==200
    assert novo['source_metadata']['avisos_revisao_tecnica_ff']==['Cotação pendente.']
    engine.calcular_item.assert_not_called()
