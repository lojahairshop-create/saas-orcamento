import io
import math
import pytest
from reportlab.pdfgen.canvas import Canvas
from shapely.geometry import Polygon
from app.engenharia.pdf_contorno import previa_pdf,processar_pdf
from app.calculo.true_shape.models import CanonicalPartGeometry
from app.calculo.true_shape.strategy_b import StrategyBNfp
from app.calculo.true_shape.validator import PlacementValidator


def pdf(tipo='moldura', extras=False, paginas=1):
    b=io.BytesIO()
    c=Canvas(b,pagesize=(300,300))
    for _ in range(paginas):
        if tipo=='moldura':
            c.rect(20,30,100,100)
            c.rect(40,50,60,60)
        elif tipo=='circular':
            c.rect(20,30,100,100)
            c.circle(70,80,20)
        elif tipo=='inserto':
            c.rect(20,30,50,50)
        elif tipo=='assimetrica':
            p=c.beginPath()
            p.moveTo(20,30);p.lineTo(120,30);p.lineTo(120,50)
            p.lineTo(50,50);p.lineTo(50,100);p.lineTo(20,100);p.close()
            c.drawPath(p)
        elif tipo=='aberto':
            c.line(20,30,120,30)
            c.line(120,30,120,130)
            c.line(120,130,20,130)
        elif tipo=='ilha':
            c.rect(20,30,100,100);c.rect(40,50,60,60);c.rect(60,70,20,20)
        elif tipo=='dois':
            c.rect(20,30,100,100);c.rect(140,30,50,50)
        elif tipo=='vazio':
            c.drawString(20,30,'SEM VETORES')
        if extras:
            c.line(10,150,150,150)
            c.setDash(3,3);c.line(10,160,150,160);c.setDash()
            c.drawString(20,170,'100 mm')
        c.showPage()
    c.save()
    return b.getvalue()


def converter(dados, largura=100, comprimento=100, ids=None, **kw):
    p=previa_pdf(dados,kw.get('pagina',1))
    params=dict(pagina=1,selecionados=ids if ids is not None else [x['id'] for x in p['paths']],
                largura_mm=largura,comprimento_mm=comprimento,sha256=p['sha256'],confirmar_blank=True)
    return processar_pdf(dados,**(params|kw))


def test_pdf_moldura_calibrada():
    r=converter(pdf(),200,200)
    assert r['largura']==200 and r['comprimento']==200
    assert r['area_liquida_mm2']==25600 and r['num_entradas']==2
    assert r['perimetro']==1280 and len(r['holes'])==1
    assert r['escala_mm_por_pt']==2


def test_pdf_furo_curvo():
    r=converter(pdf('circular'))
    assert len(r['holes'])==1
    assert r['area_liquida_mm2']==pytest.approx(10000-400*math.pi,abs=5)
    assert r['perimetro']==pytest.approx(400+40*math.pi,abs=.5)


def test_pdf_assimetrico_preserva_mao():
    r=converter(pdf('assimetrica'),100,70)
    geom=Polygon(r['outer'],r['holes'])
    from shapely.geometry import Point
    assert geom.covers(Point(90,10)) and not geom.covers(Point(90,60))


def test_selecao_exclui_cota_e_linha_tracejada():
    dados=pdf(extras=True)
    p=previa_pdf(dados,1)
    assert p['imagem_png'].startswith('iVBOR') and len(p['paths'])==3
    assert p['largura_pt']==300
    # Retângulos vêm depois das linhas. Excluir a linha sólida de anotação.
    r=converter(dados,ids=[x['id'] for x in p['paths'][1:]])
    assert r['area_liquida_mm2']==6400
    with pytest.raises(ValueError): converter(dados)


@pytest.mark.parametrize('tipo',['aberto','ilha','dois','vazio'])
def test_topologia_rejeitada(tipo):
    with pytest.raises(ValueError):
        converter(pdf(tipo))


@pytest.mark.parametrize('kw',[{'confirmar_blank':False},{'sha256':'x'},{'selecionados':['999']},
                              {'selecionados':['1','1']},{'largura_mm':101},{'comprimento_mm':float('inf')}])
def test_dados_invalidos(kw):
    with pytest.raises(ValueError):
        converter(pdf(),**kw)


def test_selecao_pagina():
    d=pdf(paginas=2)
    assert previa_pdf(d,2)['paginas']==2
    r=converter(d,pagina=2)
    assert r['pagina']==2
    with pytest.raises(ValueError): previa_pdf(d,3)


def test_pdf_encaixe_em_miolo_true_shape():
    moldura=converter(pdf())
    inserto=converter(pdf('inserto'),50,50)
    parts=[]
    for id,r in [('moldura',moldura),('inserto',inserto)]:
        g=Polygon(r['outer'],r['holes'])
        parts.append(CanonicalPartGeometry(id=id,outer=r['outer'],holes=r['holes'],area=g.area,
                      bounds=g.bounds,geometry_tolerance=r['tolerancia_mm'],source_metadata={}))
    # Juntos só cabem se o inserto estiver no miolo.
    placements=StrategyBNfp(105,105,2.1).execute(parts,timeout_budget=5)
    assert PlacementValidator(105,105,2.1).validate(placements,parts).complete


def test_endpoint_pdf_contorno(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.engenharia import router as modulo
    app=FastAPI()
    app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user]=lambda: {'id':'teste'}
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','true')
    dados=pdf()
    with TestClient(app) as c:
        r=c.post('/pdf-previa',files={'file':('peca.pdf',dados,'application/pdf')})
        assert r.status_code==200,r.text
        p=r.json()
        import json
        form={'pagina':1,'selecionados':json.dumps([x['id'] for x in p['paths']]),'largura_mm':100,
              'comprimento_mm':100,'sha256':p['sha256'],'confirmar_blank':'true'}
        q=c.post('/processar-pdf',data=form,files={'file':('peca.pdf',dados,'application/pdf')})
        assert q.status_code==200,q.text
        assert q.json()['num_entradas']==2
        moldura=q.json()
        inserto=converter(pdf('inserto'),50,50)
        itens=[dict(id=id,outer=g['outer'],holes=g['holes'],quantidade=1)
               for id,g in [('moldura',moldura),('inserto',inserto)]]
        n=c.post('/nesting-contorno',json=dict(itens=itens,chapa_l=105,chapa_c=105,gap=2.1,
                                              formatos=[[105,105]],tolerancia_mm=.05))
        assert n.status_code==200,n.text
        assert n.json()['resultado']['completo']
        assert n.json()['resultado']['cenarios'][0]['quantidade_chapas']==1
        assert not n.json()['liberado_para_fabricacao']
        form['confirmar_blank']='false'
        assert c.post('/processar-pdf',data=form,files={'file':('peca.pdf',dados,'application/pdf')}).status_code==422
