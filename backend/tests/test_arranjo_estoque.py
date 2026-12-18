from collections import Counter
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.calculo.true_shape.strategy_b import otimizar_estoque
from app.calculo.true_shape.models import Placement
from app.calculo.true_shape.validator import PlacementValidator
from app.engenharia.contornos import construir_partes
from app.estoque.arranjo import ArranjoEstoqueInput, preparar_candidatos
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
                espessura=3.,largura=w,comprimento=h,quantidade=q,tipo_registro='retalho')|kw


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
            assert n in ('table','select','eq','gt','in_','order','limit','execute'),n
            def step(*a):
                self.ops.append((n,a))
                return self
            return step
    q=Query()
    monkeypatch.setattr(service,'get_supabase_service_client',lambda:q)
    assert service.consultar_estoque_arranjo(USER,'AÇO CARBONO','SAE 1020',3.,[UUID(A)])==[row()]
    for e in [('eq',('created_by',USER)),('eq',('tipo_material','SAE 1020')),
              ('eq',('espessura',3.)),('gt',('quantidade',0)),('in_',('id',[A])),('limit',(13,))]:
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
