import pytest
from app.agente_ia.contorno_comercial import SimulacaoContorno, simular_contorno
from app.calculo.engine import CalculoEngine
from app.calculo.formulas import calcular_custo_mp, calcular_tempo_corte_laser
from test_agente_catalogo import cat


def entrada(cliente=False):
    common=dict(material_desenho='INOX A 304',material_id='m1',chapa_id='c1',espessura=3.,
                setup_lote_min=0.,material_cliente=cliente,desenho_conferido=True,
                preco_chapa_conferido=True,contorno_conferido=True,quantidade=1)
    frame=common|dict(codigo='frame',descricao='Moldura',outer=[[0,0],[100,0],[100,100],[0,100]],
                      holes=[[[20,20],[80,20],[80,80],[20,80]]])
    insert=common|dict(codigo='insert',descricao='Inserto',outer=[[0,0],[50,0],[50,50],[0,50]])
    return dict(itens=[frame,insert],estado='SP',margem=.35,ipi=.05,comissao=.03,gap=2.1,
                rotacoes=[0.,180.],chapas=[dict(placements=[
                    dict(part_id='frame_0',x=2.1,y=2.1,rotation=0.),
                    dict(part_id='insert_0',x=27.1,y=27.1,rotation=0.)])])


def catalogo(w=105,h=105):
    c=cat()
    c['chapas'][0].update(largura=w,comprimento=h)
    # Densidade real cadastrada, distinta do default por categoria do legado.
    c['materiais'][0]['densidade']=7.9
    return c


def simular(p=None,c=None):
    return simular_contorno(SimulacaoContorno.model_validate(p or entrada()),c or catalogo())


def test_contorno_miolo_peso_perimetro_rateio():
    r=simular()
    assert r['completo'] and not r['liberado_para_rascunho'] and not r['liberado_para_fabricacao']
    a,b=r['items_calculados']
    assert a['area']==pytest.approx(.0064) and b['area']==pytest.approx(.0025)
    assert a['peso_total']==pytest.approx(6400*3*7.9/1e6)
    assert r['total_peso']==pytest.approx(8900*3*7.9/1e6)
    assert a['peso_chapa']==pytest.approx(105*105*3*7.9/1e6)
    assert a['pecas_por_chapa'] is None
    assert r['fontes_cadastro'][0]['perimetro_mm']==640
    assert r['fontes_cadastro'][0]['entradas']==2
    assert a['tempo_corte_laser']==calcular_tempo_corte_laser(640,3000,2,.2,1)
    assert r['total_peso_cobrado_kg']==pytest.approx(105*105*3*8.2/1e6)
    assert r['total_peso_fisico_kg']==pytest.approx(r['total_peso'])
    assert a['pesos']['peso_fisico_total_kg']==pytest.approx(a['peso_total'])
    assert a['pesos']['coeficiente_comercial_kg_dm3']==8.2
    assert sum(it['pesos']['peso_cobrado_kg'] for it in (a,b))==pytest.approx(r['total_peso_cobrado_kg'])
    esperado=calcular_custo_mp(r['total_peso_cobrado_kg'],30,.05)
    assert r['total_custo_mp']==pytest.approx(esperado)
    assert a['custo_mp']==pytest.approx(esperado*6400/8900)
    assert b['custo_mp']==pytest.approx(esperado*2500/8900)
    assert r['bins_utilizados'][0]['aproveitamento_percentual']==pytest.approx(100*8900/11025)


def test_contorno_densidade_altera_peso_fisico_e_compra_nao_cobranca():
    c=catalogo()
    r=simular(c=c)
    c['materiais'][0]['densidade']=7.86
    outro=simular(c=c)
    assert outro['total_peso_fisico_kg']<r['total_peso_fisico_kg']
    assert outro['desembolso_compra_bruto']<r['desembolso_compra_bruto']
    assert outro['total_peso_cobrado_kg']==r['total_peso_cobrado_kg']
    assert outro['total_custo_mp']==r['total_custo_mp']
    assert outro['total_nf']==r['total_nf']
    assert outro['fingerprint']!=r['fingerprint']


def test_cliente_sem_materia_prima():
    r=simular(entrada(cliente=True))
    assert r['total_custo_mp']==0 and r['total_peso_cobrado_kg']==0
    assert r['total_peso']>0 and r['total_fabricacao']>0
    assert r['bins_utilizados'][0]['analise_cobranca']['decisao']=='material_cliente'


def test_credito_apenas_sobras_externas():
    r=simular(c=catalogo(1000,1000))
    a=r['bins_utilizados'][0]['analise_cobranca']
    assert a['area_credito_mm2']>0
    assert a['area_cobrada_mm2']>=10000
    assert a['area_cobrada_mm2']+a['area_credito_mm2']==pytest.approx(1000000)
    assert sum(b['custo_mp'] for b in r['items_calculados'])==pytest.approx(a['custo_mp_chapa'])


@pytest.mark.parametrize('falha',['sobreposicao','folga','fora','repetida','ausente','desconhecida','rotacao','outra_liga','outro_material_cliente','espessura','espelho','origem','topologia'])
def test_bloqueios(falha):
    p=entrada(); ps=p['chapas'][0]['placements']
    if falha=='sobreposicao': ps[1].update(x=3,y=3)
    if falha=='folga': ps[1].update(x=22.2,y=22.2)
    if falha=='fora': ps[1].update(x=500)
    if falha=='repetida': p['chapas'].append({'placements':[ps[0].copy()]})
    if falha=='ausente': ps.pop()
    if falha=='desconhecida': ps[1]['part_id']='outra'
    if falha=='rotacao': ps[1]['rotation']=90
    if falha=='outra_liga': p['itens'][1]['material_id']='outra'
    if falha=='outro_material_cliente': p['itens'][1]['material_cliente']=True
    if falha=='espessura': p['itens'][1]['espessura']=4
    if falha=='espelho': ps[1]['mirror_x']=True
    if falha=='origem': p['itens'][1]['outer'][0]=[0]
    if falha=='topologia': p['itens'][1]['outer']=[[0,0],[50,50],[50,0],[0,50]]
    with pytest.raises(ValueError): simular(p)


def test_cotas_nao_sao_substituiveis_por_area_informada():
    p=entrada()
    p['itens'][0]['area_liquida_mm2']=1
    with pytest.raises(ValueError): simular(p)


def test_nao_calcula_contorno_sem_rateio():
    with pytest.raises(ValueError):
        CalculoEngine().calcular_item(dict(area_liquida_mm2=100,largura=10,comprimento=10,
                                         densidade_contorno=7.9,espessura=2))


def test_api_previa_contorno(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as modulo
    app=FastAPI()
    app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user]=lambda: {'id':'teste'}
    monkeypatch.setenv('AGENTE_IA_HABILITADO','true')
    monkeypatch.setenv('AGENTE_IA_SIMULACAO_HABILITADA','true')
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','true')
    monkeypatch.setattr(modulo,'carregar_catalogo',lambda user_id: catalogo())
    with TestClient(app) as cliente:
        res=cliente.post('/simular-contorno',json=entrada())
        assert res.status_code==200,res.text
        assert res.json()['completo']
        monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','false')
        assert cliente.post('/simular-contorno',json=entrada()).status_code==503


def test_fluxo_pdf_arranjo_preco_real(monkeypatch):
    """PDFs sintéticos → contornos → worker True Shape → serviço de preço."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.engenharia import router as engenharia
    from app.agente_ia import router as agente
    from test_pdf_contorno import pdf, converter
    app=FastAPI()
    app.include_router(engenharia.router,prefix='/engenharia')
    app.include_router(agente.router,prefix='/agente-ia')
    app.dependency_overrides[engenharia.get_current_user]=lambda: {'id':'teste'}
    monkeypatch.setenv('AGENTE_IA_HABILITADO','true')
    monkeypatch.setenv('AGENTE_IA_SIMULACAO_HABILITADA','true')
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','true')
    monkeypatch.setattr(agente,'carregar_catalogo',lambda user_id: catalogo())
    p=entrada()
    with TestClient(app) as cliente:
        linhas=[]
        for item,tipo,dim in [(p['itens'][0],'moldura',100),(p['itens'][1],'inserto',50)]:
            r=converter(pdf(tipo),dim,dim)
            item.update(outer=r['outer'],holes=r['holes'])
            linhas.append(dict(id=item['codigo'],outer=r['outer'],holes=r['holes'],quantidade=1))
        n=cliente.post('/engenharia/nesting-contorno',json=dict(itens=linhas,chapa_l=105,chapa_c=105,
                        formatos=[[105,105]],gap=2.1,rotacoes=[0,180],tolerancia_mm=.05))
        assert n.status_code==200,n.text
        result=n.json()['resultado']
        c=result['cenarios'][result['melhor_indice']]
        assert c['completo'] and len(c['chapas'])==1
        p['chapas']=[dict(placements=ch['placements']) for ch in c['chapas']]
        r=cliente.post('/agente-ia/simular-contorno',json=p)
        assert r.status_code==200,r.text
        assert r.json()['total_peso']==pytest.approx(8900*3*7.9/1e6)
        assert r.json()['total_custo_mp']==pytest.approx(calcular_custo_mp(105*105*3*8.2/1e6,30,.05))
        assert r.json()['total_nf']>0
