from collections import Counter
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.calculo.true_shape.strategy_b import otimizar_estoque
from app.calculo.true_shape.models import Placement
from app.calculo.true_shape.validator import PlacementValidator
from app.engenharia.contornos import construir_partes
from app.estoque.arranjo import ArranjoEstoqueInput, preparar_candidatos, conferir_reposicao, valorar_cenarios
from app.estoque import router as estoque_router
from app.estoque import service

USER='user-A'
A='00000000-0000-0000-0000-000000000001'
B='00000000-0000-0000-0000-000000000002'


def pedido(**kw):
    base=dict(material='AÇO CARBONO',tipo_material='SAE 1020',espessura=3.,
              itens=[dict(id='p',outer=[[0,0],[70,0],[70,50],[0,50]],quantidade=3)],
              confirmar_lote=True,gap=2.,rotacoes=[0,90])
    return ArranjoEstoqueInput(**(base|kw))


def row(id_=A, q=1, w=80.,h=60., **kw):
    return dict(id=id_,created_by=USER,material='AÇO CARBONO',tipo_material='SAE 1020',
                espessura=3.,largura=w,comprimento=h,quantidade=q,tipo_registro='retalho',status='disponivel',orcamento_id=None)|kw


def melhor(p,rows):
    candidatos,_=preparar_candidatos(p,rows,USER)
    partes=construir_partes(p.itens,p.tolerancia_mm)
    r=otimizar_estoque(partes,candidatos,p.gap,p.rotacoes,timeout_budget=3)
    plano=r['cenarios'][r['melhor_indice']]
    vistos=[]
    by_id={p.id:p for p in partes}
    for ch in plano['chapas']:
        ps=[Placement(**x) for x in ch['placements']]
        ids=[x.part_id for x in ps]
        assert PlacementValidator(*ch['dimensao'],p.gap).validate(ps,[by_id[x] for x in ids]).complete
        assert all(any(abs(x.rotation%360-a)<1e-6 for a in p.rotacoes) for x in ps) if p.rotacoes else True
        vistos.extend(ids)
    assert len(vistos)==len(set(vistos))
    assert set(vistos)|set(plano['faltantes'])==set(by_id)
    assert not set(vistos)&set(plano['faltantes'])
    consumidos=Counter(ch['estoque_id'] for ch in plano['chapas'] if ch['origem']=='estoque')
    assert all(n<=next(row['quantidade'] for row in rows if row['id']==id_) for id_,n in consumidos.items())
    return plano


def test_mistura_formatos_finitos_completos_sem_compra():
    p=pedido()
    plano=melhor(p,[row(A,q=1),row(B,q=1,w=160,h=60,tipo_registro='inteira')])
    assert plano['completo']
    assert plano['area_compra_mm2']==0
    assert {ch['estoque_id'] for ch in plano['chapas']}=={A,B}
    assert sum(x['quantidade'] for x in plano['consumo_previsto'])==2


def test_quantidade_limitada_e_compra_opcional():
    p=pedido(formatos_compra=[(80,60)])
    plano=melhor(p,[row(q=1)])
    assert plano['completo']
    assert plano['area_compra_mm2']==2*80*60
    assert plano['consumo_previsto'][0]['quantidade']==1


def test_insuficiencia_nao_afirma_completude():
    plano=melhor(pedido(),[row(q=1)])
    assert not plano['completo']
    assert len(plano['faltantes'])==2


def test_sem_estoque_nem_compra():
    plano=melhor(pedido(),[])
    assert not plano['completo']
    assert len(plano['faltantes'])==3 and plano['chapas']==[]


def test_rotacao_permitida_em_retalho():
    p=pedido(itens=[dict(id='p',outer=[[0,0],[70,0],[70,50],[0,50]],quantidade=1)],rotacoes=[90])
    plano=melhor(p,[row(w=60,h=80)])
    assert plano['completo']


def test_reaproveita_miolo_sem_sobreposicao():
    p=pedido(itens=[
        dict(id='moldura',outer=[[0,0],[100,0],[100,100],[0,100]],holes=[[[20,20],[80,20],[80,80],[20,80]]]),
        dict(id='miolo',outer=[[0,0],[50,0],[50,50],[0,50]])],rotacoes=[0])
    plano=melhor(p,[row(w=106,h=106)])
    assert plano['completo'] and plano['quantidade_chapas']==1


@pytest.mark.parametrize('alteracao',[dict(created_by='outro'),dict(tipo_material='SAE 1045'),
    dict(espessura=3.01),dict(tipo_registro='cliente'),dict(quantidade=0),dict(largura=float('nan'))])
def test_inventario_incompativel_rejeitado(alteracao):
    with pytest.raises(ValueError):
        preparar_candidatos(pedido(),[row()|alteracao],USER)


def test_ids_explicitamente_selecionados_e_excesso():
    with pytest.raises(ValueError):
        preparar_candidatos(pedido(estoque_ids=[UUID(B)]),[row(A)],USER)
    with pytest.raises(ValueError):
        preparar_candidatos(pedido(),[row(str(UUID(int=i+1))) for i in range(13)],USER)


def test_preserva_disponibilidade_real_e_ignora_retalho_sem_folga():
    candidatos,pequenos=preparar_candidatos(pedido(),[row(q=100),row(B,w=2,h=3)],USER)
    assert pequenos==1
    assert candidatos[0]['quantidade']==60 and candidatos[0]['disponibilidade_original']==100


def test_consulta_de_estoque_filtrada_sem_escrita(monkeypatch):
    class Query:
        def __init__(self): self.ops=[];self.data=[row()]
        def __getattr__(self,n):
            assert n in ('table','select','eq','gt','in_','is_','order','limit','execute'),n
            def step(*a):
                self.ops.append((n,a))
                return self
            return step
    q=Query()
    monkeypatch.setattr(service,'get_supabase_service_client',lambda:q)
    assert service.consultar_estoque_arranjo(USER,'AÇO CARBONO','SAE 1020',3.,[UUID(A)])==[row()]
    for e in [('eq',('created_by',USER)),('eq',('tipo_material','SAE 1020')),
              ('eq',('espessura',3.)),('gt',('quantidade',0)),('eq',('status','disponivel')),('is_',('orcamento_id','null')),('in_',('id',[A])),('limit',(13,))]:
        assert e in q.ops


def test_endpoint_autenticado_flags_e_worker_real(monkeypatch):
    app=FastAPI()
    app.include_router(estoque_router.router,prefix='/estoque')
    client=TestClient(app)
    payload=pedido().model_dump(mode='json')
    assert client.post('/estoque/arranjo-contornos',json=payload).status_code==401
    app.dependency_overrides[estoque_router.get_current_user]=lambda:{'id':USER}
    monkeypatch.setenv('TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO','false')
    assert client.post('/estoque/arranjo-contornos',json=payload).status_code==503
    monkeypatch.setenv('TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO','true')
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','true')
    def consulta(user_id,*args):
        assert user_id==USER
        return [row(q=3)]
    monkeypatch.setattr(estoque_router,'consultar_estoque_arranjo',consulta)
    res=client.post('/estoque/arranjo-contornos',json=payload)
    assert res.status_code==200,res.text
    r=res.json()
    assert r['resultado']['completo']
    assert r['simulacao_apenas'] and not r['reserva_realizada'] and not r['liberado_para_fabricacao']
    assert not r['custo_monetario_calculado']


def test_baseline_compra_comparavel_e_melhor_plano():
    p=pedido(formatos_compra=[(80,60)])
    candidatos,_=preparar_candidatos(p,[row()],USER)
    r=otimizar_estoque(construir_partes(p.itens,p.tolerancia_mm),candidatos,p.gap,p.rotacoes,timeout_budget=3)
    compra=next(c for c in r['cenarios'] if c['politica']=='compra')
    escolhido=r['cenarios'][r['melhor_indice']]
    assert compra['completo'] and escolhido['completo']
    assert compra['area_compra_mm2']==3*80*60
    assert escolhido['area_compra_mm2']==2*80*60

MAT = '00000000-0000-0000-0000-000000000003'


def cadastro(**alteracoes):
    return dict(id=MAT,nome='Aço Carbono',tipo='SAE 1020',preco_kg=10.,densidade=7.85)|alteracoes


def pedido_valorizado(**kw):
    return pedido(material_id=MAT,confirmar_material_proprio=True,**kw)


def test_valorizacao_separa_consumo_de_desembolso_e_recomenda_menor_custo():
    reposicao=conferir_reposicao(pedido_valorizado(),cadastro())
    # Cenário com menor compra nova pode consumir muito mais matéria-prima própria.
    def c(origem, bruta, cobrada, completo=True):
        return dict(completo=completo,chapas=[dict(origem=origem,area_cobrada_mm2=cobrada)],
                    area_compra_mm2=bruta if origem=='compra' else 0.,
                    area_bruta_total_mm2=bruta,area_cobrada_mm2=cobrada,quantidade_chapas=1)
    r=dict(cenarios=[c('estoque',2e6,1.8e6),c('compra',1e6,.8e6),c('estoque',.1e6,.1e6,False)],
           melhor_indice=0,completo=True)
    valorar_cenarios(r,reposicao)
    assert reposicao['densidade']==7.85 and reposicao['coeficiente_comercial_kg_dm3']==7.86
    assert r['melhor_indice_compra']==0
    assert r['melhor_indice']==1
    assert r['cenarios'][0]['valorizacao']['custo_reposicao_estoque']==424.44
    v=r['cenarios'][1]['valorizacao']
    assert v['peso_cobrado_kg']==pytest.approx(18.864)
    assert v['custo_reposicao_total']==188.64
    assert v['desembolso_compra_bruto']==235.50
    assert v['custo_reposicao_estoque']==0
    assert r['cenarios'][2]['valorizacao'] is None


@pytest.mark.parametrize('alteracao',[dict(tipo='SAE 1045'),dict(nome='INOX'),dict(id=B),
    dict(preco_kg=0),dict(preco_kg=-1),dict(preco_kg=float('nan')),
    dict(densidade=0),dict(densidade=None),dict(densidade=float('inf'))])
def test_valorizacao_rejeita_cadastro_incompativel(alteracao):
    with pytest.raises(ValueError):
        conferir_reposicao(pedido_valorizado(),cadastro(**alteracao))


def test_valorizacao_exige_confirmacao_material_proprio_e_preco_do_servidor():
    from pydantic import ValidationError
    for kw in (dict(material_id=MAT),dict(confirmar_material_proprio=True),
               dict(material_id=MAT,confirmar_material_proprio=False),
               dict(material_id=MAT,confirmar_material_proprio=True,preco_kg=0)):
        with pytest.raises(ValidationError):
            pedido(**kw)


def test_valorizacao_endpoint_worker_real_sem_reservar(monkeypatch):
    app=FastAPI()
    app.include_router(estoque_router.router,prefix='/estoque')
    app.dependency_overrides[estoque_router.get_current_user]=lambda:{'id':USER}
    client=TestClient(app)
    monkeypatch.setenv('TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO','true')
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO','true')
    monkeypatch.setattr(estoque_router,'consultar_estoque_arranjo',lambda user,*args:[row(q=1)])
    monkeypatch.setattr(estoque_router,'consultar_material_reposicao',lambda id_, user_id:cadastro())
    payload=pedido_valorizado(formatos_compra=[(80,60)]).model_dump(mode='json')
    res=client.post('/estoque/arranjo-contornos',json=payload)
    assert res.status_code==200,res.text
    r=res.json()
    assert r['custo_monetario_calculado'] and not r['reserva_realizada']
    assert not r['liberado_para_fabricacao'] and r['simulacao_apenas']
    plano=r['resultado']['cenarios'][r['resultado']['melhor_indice']]
    v=plano['valorizacao']
    assert v['custo_reposicao_total']==round(plano['area_cobrada_mm2']*3*7.86*10/1e6,2)
    for c in r['resultado']['cenarios']:
        if c['completo'] and c['area_estoque_mm2']>0:
            assert c['valorizacao']['custo_reposicao_estoque']>0
    monkeypatch.setattr(estoque_router,'consultar_material_reposicao',lambda id_, user_id:cadastro(preco_kg=20.))
    r2=client.post('/estoque/arranjo-contornos',json=payload)
    assert r2.status_code==200
    assert r2.json()['fonte_reposicao']['preco_kg']==20
