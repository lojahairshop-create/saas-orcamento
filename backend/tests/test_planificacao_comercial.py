"""Integração do blank confirmado até prévia de corte, peso e rascunho real (DB simulado)."""
from copy import deepcopy
from uuid import uuid4
import math

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agente_ia import router as agente
from app.calculo.planificacao import TabelaDobra, CondicaoDobra, decimal_exato_dobra, decimal_compativel_dobra
from app.calculo.formulas import calcular_tempo_corte_laser
from app.orcamentos import service
from test_agente_catalogo import cat, entrada
from test_planificacao_avancada import _geom_u
from test_rascunho_contorno import _FakeSupabase


def catalogo():
    c = cat()
    c['materiais'][0]['densidade'] = 8.2  # mesma densidade do cálculo retangular existente
    c['chapas'].append(dict(id='c2',largura=1200,comprimento=2000))
    return c


@pytest.fixture
def ambiente(monkeypatch):
    db = _FakeSupabase()
    monkeypatch.setattr(service,'get_supabase_service_client',lambda:db)
    monkeypatch.setattr('app.database.get_supabase_service_client',lambda:db)
    monkeypatch.setattr(agente,'carregar_catalogo',lambda user_id: catalogo())
    for flag in ('AGENTE_IA_HABILITADO','AGENTE_IA_SIMULACAO_HABILITADA','AGENTE_IA_RASCUNHO_HABILITADO'):
        monkeypatch.setenv(flag,'true')
    tabela = [CondicaoDobra(material='INOX A 304',espessura_mm=3.,raio_interno_mm=3.,
        ferramenta='V16',fator_k=.38,origem_calibracao='Ensaio A')]
    def carregar(user_id, **kw):
        assert user_id == 'user-1' and kw == {'material':'INOX A 304','espessura_mm':3.}
        return TabelaDobra(condicoes=tabela)
    monkeypatch.setattr(agente,'carregar_tabela_dobra_usuario',carregar)
    app=FastAPI()
    app.include_router(agente.router)
    app.dependency_overrides[agente.get_current_user]=lambda:{'id':'user-1'}
    with TestClient(app) as client:
        yield client,db,tabela


def montar(client, *, furos=True, completos=True, cliente=False):
    p = dict(geometria=_geom_u(fator_k=None,evidencia_fator_k='').model_dump(mode='json'),
        espessura_mm=3.,material='INOX A 304',ferramenta='V16',
        recortes_furos=[dict(tipo='furo_circular',diametro_mm=20.,quantidade=2,evidencia='2x Ø20')] if furos else [])
    res = client.post('/planificar',json=p)
    assert res.status_code == 200,res.text
    r=res.json()
    assert r['status']=='conferir' and len(r['fingerprint_planificacao']) == 64
    perimetro = r.get('perimetro_blank_mm',round(2*(r['largura_mm']+r['comprimento_mm']),4))
    if not completos:
        perimetro += 10.  # operador ainda informa dados do corte separadamente
    req=entrada(
        largura=r['largura_mm'],comprimento=r['comprimento_mm'],perimetro=perimetro,
        entradas=r.get('entradas_laser',1),quantidade=2,blank_retangular_conferido=True,
        material_cliente=cliente).model_dump(mode='json')
    req['itens'][0]['planificacao_conferida']=dict(pedido=p,confirmado=True,recortes_completos=completos,
        fingerprint_planificacao=r['fingerprint_planificacao'])
    return req,r


@pytest.mark.parametrize('cliente',[False,True])
def test_planificado_corte_peso_e_arranjo_conservador(ambiente,cliente):
    client,db,_=ambiente
    req,plano=montar(client,cliente=cliente)
    r=client.post('/simular',json=req)
    assert r.status_code==200,r.text
    v=r.json()
    it=v['items_calculados'][0]
    area=plano['largura_mm']*plano['comprimento_mm']-2*math.pi*10**2
    assert it['area']==pytest.approx(area/1e6)
    assert it['peso_total']==pytest.approx(area*3*8.2*2/1e6)
    assert it['tempo_corte_laser']==calcular_tempo_corte_laser(plano['perimetro_blank_mm'],3000,3,.2,2)
    if cliente:
        assert v['total_custo_mp']==0 and v['total_fabricacao']>0
    else:
        assert v['total_custo_mp']>0
    # O retalho interno não é presumido aproveitável; a ocupação é o retângulo.
    pos=v['bins_utilizados'][0]['nesting_result']['pecas_posicionadas'][0]
    assert pos['w']*pos['h']==pytest.approx(plano['largura_mm']*plano['comprimento_mm'])
    assert db.store['orcamentos']==[]
    comparacao=client.post('/comparar-formatos',json={**req,'chapa_ids':['c1','c2']})
    assert comparacao.status_code==200,comparacao.text
    for c in comparacao.json()['cenarios']:
        assert c['area_liquida_mm2']==pytest.approx(area*2,abs=.02)


@pytest.mark.parametrize('campo,alteracao,status',[('perimetro',1000.,409),('entradas',1,409),
    ('largura',100.,409),('espessura',4.,422),('material_desenho','INOX A 316',422)])
def test_dados_divergentes_bloqueiam(ambiente,campo,alteracao,status):
    client,_,_=ambiente
    req,_=montar(client)
    req['itens'][0][campo]=alteracao
    assert client.post('/simular',json=req).status_code==status


def test_sem_recortes_requer_confirmacao_explicita(ambiente):
    client,_,_=ambiente
    req,plano=montar(client,furos=False)
    r=client.post('/simular',json=req)
    assert r.status_code==200,r.text
    area=plano['largura_mm']*plano['comprimento_mm']
    assert r.json()['items_calculados'][0]['area']==pytest.approx(area/1e6)
    manual,_=montar(client,furos=False,completos=False)
    r2=client.post('/simular',json=manual)
    assert r2.status_code==200,r2.text
    assert r2.json()['items_calculados'][0]['area']!=pytest.approx(area/1e6)
    req,_=montar(client)
    req['itens'][0]['planificacao_conferida']['recortes_completos']=False
    assert client.post('/simular',json=req).status_code==422


def test_calibracao_mudou_bloqueia_ate_recalcular_mesmo_com_mesmo_k(ambiente):
    client,_,tabela=ambiente
    req,_=montar(client)
    tabela[0]=tabela[0].model_copy(update={'origem_calibracao':'Ensaio B'})
    r=client.post('/simular',json=req)
    assert r.status_code==409,r.text
    novo,_=montar(client)
    assert client.post('/simular',json=novo).status_code==200


def test_rascunho_preserva_peso_e_evidencias_e_bloqueia_recalibracao(ambiente):
    client,db,tabela=ambiente
    req,plano=montar(client)
    sim=client.post('/simular',json=req).json()
    draft=dict(chave=str(uuid4()),fingerprint=sim['fingerprint'],simulacao=req,
        cliente_nome='Cliente industrial',condicao_pagamento='30ddl',prazo_entrega='10 dias',
        frete='FOB',validade=30,confirmado=True)
    tabela[0]=tabela[0].model_copy(update={'fator_k':.4})
    assert client.post('/rascunho',json=draft).status_code==409
    assert db.store['orcamentos']==[]
    tabela[0]=tabela[0].model_copy(update={'fator_k':.38})
    r=client.post('/rascunho',json=draft)
    assert r.status_code==201,r.text
    criado=r.json()
    assert criado['status']=='rascunho' and criado['total_peso']==pytest.approx(sim['total_peso'])
    assert criado['total_nf']==pytest.approx(sim['total_nf'])
    item=db.store['orcamento_itens'][0]
    assert item['source_metadata']['geometria']=='blank_planificado_analitico'
    assert item['source_metadata']['posicionamento_recortes_validado'] is False
    assert item['source_metadata']['resultado_planificacao']['entradas_laser']==3
    assert not item.get('vetor_svg')
    assert client.post('/rascunho',json=draft).json()['id']==criado['id']
    assert len(db.store['orcamentos'])==1


def test_recorte_impossivel_e_decimal_extremo(ambiente):
    client,_,_=ambiente
    req,_=montar(client)
    p=deepcopy(req['itens'][0]['planificacao_conferida']['pedido'])
    p['recortes_furos']=[dict(tipo='furo_circular',quantidade=1,diametro_mm=190.,evidencia='Ø190')]
    assert client.post('/planificar',json=p).json()['status']=='pendente'
    with pytest.raises(ValueError):
        decimal_exato_dobra(1e100,'espessura')
    assert decimal_compativel_dobra(1e100) is None
