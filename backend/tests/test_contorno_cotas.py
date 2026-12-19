"""Cotas sintéticas; nenhum desenho de cliente faz parte da suíte."""
import copy
import math
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from shapely.geometry import Polygon

from app.engenharia import router as engenharia
from app.engenharia.contorno_cotas import ContornoPorCotas, gerar_contorno_cotas
from app.engenharia.contornos import ContornoInput, construir_partes
from test_agente_contorno_comercial import entrada, catalogo, simular
from test_rascunho_contorno import _pedido_rascunho, _FakeSupabase
from app.agente_ia.rascunho import criar_contorno, hash_pedido
from app.orcamentos import service


def cotas(**kw):
    return dict(referencia='MOLDURA-TESTE', evidencia='Desenho sintético p. 1, rev A',
                confirmar_blank=True, confirmar_recortes=True, largura_mm=100,
                comprimento_mm=100, raios_cantos_mm=[0,0,0,0], recortes=[]) | kw


def gerar(**kw):
    return gerar_contorno_cotas(ContornoPorCotas.model_validate(cotas(**kw)))


def furo(x=50, y=50, d=20):
    return dict(tipo='circulo', x_mm=x, y_mm=y, diametro_mm=d)


def retangulo(w=60, h=60, a=0, r=0, x=50, y=50):
    return dict(tipo='retangulo', x_mm=x, y_mm=y, largura_mm=w, altura_mm=h, raio_mm=r, angulo_graus=a)


def oblong():
    return dict(tipo='oblongo', x_mm=70,y_mm=70,comprimento_total_mm=20,largura_mm=6,angulo_graus=45)


def item(r, codigo='frame'):
    return ContornoInput(id=codigo, outer=r['outer'],holes=r['holes'],cotas_confirmadas=r['cotas_confirmadas'])


def test_retangulo_e_raios_independentes():
    r=gerar()
    assert r['area_liquida_mm2']==10000 and r['perimetro']==400 and r['num_entradas']==1
    assert not r['liberado_para_fabricacao']
    r=gerar(raios_cantos_mm=[2,4,6,8])
    exato=10000-(1-math.pi/4)*(4+16+36+64)
    assert r['area_liquida_mm2']==pytest.approx(exato,abs=2)
    assert Polygon(r['outer']).bounds==(0,0,100,100)


def test_furo_oblongo_e_recorte_rotacionado():
    r=gerar(recortes=[furo(20,20,10),retangulo(20,8,30,2,30,65),oblong()])
    assert r['num_entradas']==4
    area_furo=math.pi*25
    area_ret=20*8-4*(1-math.pi/4)*4
    area_oblongo=14*6+math.pi*9
    assert r['area_liquida_mm2']==pytest.approx(10000-area_furo-area_ret-area_oblongo,abs=3)
    assert Polygon(r['outer'],r['holes']).is_valid
    assert r['perimetro']>400


def test_raios_maximos_sem_ponto_duplicado():
    r=gerar(raios_cantos_mm=[50]*4)
    assert len(r['outer'])==len(set(r['outer']))
    assert r['area_liquida_mm2']==pytest.approx(math.pi*2500,rel=.002)
    assert Polygon(r['outer']).bounds==(0,0,100,100)


@pytest.mark.parametrize('kw', [
    {'confirmar_blank':False}, {'confirmar_recortes':False}, {'referencia':' '},
    {'evidencia':' '}, {'raios_cantos_mm':[0,0,0]}, {'raios_cantos_mm':[60,60,0,0]},
    {'largura_mm':0}, {'comprimento_mm':float('inf')},
    {'recortes':[furo(x=5,d=10)]}, {'recortes':[furo(x=5.05,d=10)]},
    {'recortes':[furo(x=1,d=8)]}, {'recortes':[furo(), furo(70,50,20)]},
    {'recortes':[furo(), furo(70.05,50,20)]}, {'recortes':[furo(), furo(50,50,1)]},
    {'recortes':[retangulo(5,6,0,3)]}, {'recortes':[retangulo(a=360)]},
    {'recortes':[oblong()|{'comprimento_total_mm':6}]},
    {'recortes':[furo(x=float('nan'))]}, {'recortes':[furo()]*31},
])
def test_bloqueios(kw):
    with pytest.raises(ValueError):
        gerar(**kw)


def test_sem_cotas_ou_recortes_implicitos():
    for campo in ['raios_cantos_mm','recortes','confirmar_recortes','confirmar_blank']:
        p=cotas()
        del p[campo]
        with pytest.raises(ValueError):
            ContornoPorCotas.model_validate(p)


def test_reconstroi_e_rejeita_geometria_alterada():
    r=gerar(recortes=[furo()])
    p=item(r)
    parte=construir_partes([p],.01,gap=1)[0]
    assert parte.geometry_tolerance==.05
    assert parte.source_metadata['cotas_confirmadas']==r['cotas_confirmadas']
    assert parte.area==r['area_liquida_mm2']
    p.outer[0]=(1,0)
    with pytest.raises(ValueError,match='diverge'):
        construir_partes([p],.05)
    with pytest.raises(ValueError,match='folga'):
        construir_partes([item(r)],.05,gap=.05)


def test_endpoint_e_arranjo_real(monkeypatch):
    app=FastAPI()
    app.include_router(engenharia.router)
    app.dependency_overrides[engenharia.get_current_user]=lambda: {'id':'teste'}
    with TestClient(app) as c:
        monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','false')
        assert c.post('/contorno-por-cotas',json=cotas()).status_code==503
        monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','true')
        assert c.post('/contorno-por-cotas',json=cotas(confirmar_blank=False)).status_code==422
        frame=c.post('/contorno-por-cotas',json=cotas(recortes=[retangulo()]))
        assert frame.status_code==200,frame.text
        r=frame.json()
        insert=gerar(referencia='INSERTO-TESTE',largura_mm=50,comprimento_mm=50)
        req=dict(itens=[item(r).model_dump(mode='json'),item(insert,'insert').model_dump(mode='json')],
                 chapa_l=105,chapa_c=105,gap=2.1,rotacoes=[0.,180.],tolerancia_mm=.05)
        resposta=c.post('/nesting-contorno',json=req)
        assert resposta.status_code==200,resposta.text
        dados=resposta.json()
        assert dados['resultado']['completo']
        assert dados['resultado']['cenarios'][0]['quantidade_chapas']==1
        assert dados['geometrias'][0]['source_metadata']['cotas_confirmadas']==r['cotas_confirmadas']
        req['itens'][0]['holes']=[]
        assert c.post('/nesting-contorno',json=req).status_code==422


def comercial():
    pedido=entrada()
    r=gerar(recortes=[retangulo()])
    pedido['itens'][0].update(outer=[list(pt) for pt in r['outer']],holes=[[list(pt) for pt in ring] for ring in r['holes']],cotas_confirmadas=r['cotas_confirmadas'])
    return pedido


def test_preco_e_fingerprint():
    p=comercial()
    a=simular(p)
    b=simular()
    assert a['total_nf']==pytest.approx(b['total_nf'])
    assert a['total_peso']==pytest.approx(b['total_peso'])
    assert a['fingerprint']!=b['fingerprint']
    outro=copy.deepcopy(p)
    outro['itens'][0]['cotas_confirmadas']['evidencia']='Rev B conferida'
    assert simular(outro)['fingerprint']!=a['fingerprint']
    p['itens'][0]['holes']=[]
    with pytest.raises(ValueError,match='diverge'):
        simular(p)


@pytest.mark.asyncio
async def test_rascunho_preserva_cotas_e_idempotencia(monkeypatch):
    db=_FakeSupabase()
    monkeypatch.setattr(service,'get_supabase_service_client',lambda:db)
    monkeypatch.setattr('app.database.get_supabase_service_client',lambda:db)
    monkeypatch.setenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO','true')
    p=comercial()
    sim=simular(p)
    pedido=_pedido_rascunho(sim['fingerprint'],p)
    criado=await criar_contorno(pedido,'user-1',catalogo)
    meta=criado.itens[0].source_metadata
    assert meta['cotas_confirmadas']==p['itens'][0]['cotas_confirmadas']
    assert meta['origem_contorno']=='cotas_confirmadas'
    assert meta['tolerancia_contorno_mm']==.05
    assert meta['area_liquida_mm2']==6400
    assert (await criar_contorno(pedido,'user-1',catalogo)).id==criado.id
    outro=pedido.model_copy(deep=True)
    outro.simulacao.itens[0].cotas_confirmadas.evidencia='Outra revisão'
    assert hash_pedido(outro)!=hash_pedido(pedido)


def test_cotas_no_arranjo_de_retalhos():
    from app.estoque.arranjo import simular_arranjo_estoque
    from test_arranjo_estoque import pedido, row, USER
    r=gerar(recortes=[retangulo()])
    insert=gerar(largura_mm=50,comprimento_mm=50)
    p=pedido(itens=[item(r).model_dump(mode='json'), item(insert,'insert').model_dump(mode='json')],
             rotacoes=[0,180])
    rows=[row(w=106,h=106)]
    antes=copy.deepcopy(rows)
    resultado=simular_arranjo_estoque(p,rows,USER)
    assert resultado['resultado']['completo']
    melhor=resultado['resultado']['cenarios'][resultado['resultado']['melhor_indice']]
    assert melhor['quantidade_chapas']==1 and melhor['area_compra_mm2']==0
    assert resultado['geometrias'][0]['source_metadata']['cotas_confirmadas']==r['cotas_confirmadas']
    assert not resultado['reserva_realizada'] and rows==antes
