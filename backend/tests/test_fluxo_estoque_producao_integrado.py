"""Regressão cruzada: motor comercial real → rascunho → contrato de reserva por OP."""
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.agente_ia.contorno_comercial import SimulacaoContorno, simular_contorno
from app.agente_ia.rascunho import CriarRascunhoContorno, criar_contorno
from app.estoque import reservas
from app.orcamentos import service
from test_orcamento_estoque_integrado import (
    USER_A, EST_RETALHO, EST_INTEIRA, catalogo_base, cenario_misto_real, peca_payload,
)
from test_rascunho_contorno import _FakeSupabase


async def persistir(monkeypatch, payload, rows):
    db = _FakeSupabase()
    monkeypatch.setattr(service, 'get_supabase_service_client', lambda: db)
    monkeypatch.setattr('app.database.get_supabase_service_client', lambda: db)
    monkeypatch.setenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', 'true')
    sim = SimulacaoContorno.model_validate(payload)
    previa = simular_contorno(sim, catalogo_base(), estoque_rows=rows, user_id=USER_A)
    req = CriarRascunhoContorno(chave=uuid4(), fingerprint=previa['fingerprint'],
        simulacao=sim, cliente_nome='Cliente de teste', condicao_pagamento='30 dias',
        prazo_entrega='10 dias', frete='FOB', validade=15, confirmado=True)
    resultado = await criar_contorno(req, USER_A, catalogo_base,
        carregar_estoque=lambda *_: rows)
    assert resultado.id == db.store['orcamentos'][0]['id']
    return previa, db, {
        'status': 'rascunho',
        'nesting': db.store['orcamentos'][0]['nesting_json'],
        'itens': db.store['orcamento_itens'],
    }


def payload_cliente():
    return {'estado':'SP','margem':.3,'ipi':.05,'comissao':.03,'gap':5,'rotacoes':[0],
        'itens':[peca_payload('CLI',[[0,0],[200,0],[200,100],[0,100]],
                              chapa_id='ch_media',material_cliente=True)],
        'chapas':[{'origem':'compra','chapa_id':'ch_media','placements':[
            {'part_id':'CLI_0','x':5,'y':5,'rotation':0}]}]}


def preparar_reserva(monkeypatch, snapshot, rows):
    chamadas = []
    monkeypatch.setenv('ESTOQUE_RESERVA_HABILITADA','true')
    monkeypatch.setenv('ORDENS_PRODUCAO_HABILITADAS','true')
    class Query:
        def __init__(self):
            self.rows = list(rows)
        def select(self, *_): return self
        def eq(self, key, value):
            self.rows = [r for r in self.rows if r.get(key)==value]
            return self
        def is_(self, key, value):
            assert value=='null'
            return self.eq(key, None)
        def gt(self, key, value):
            self.rows = [r for r in self.rows if r[key]>value]
            return self
        def in_(self, key, values):
            self.rows = [r for r in self.rows if r[key] in values]
            return self
        def order(self, *_): return self
        def range(self, a, b):
            self.rows = self.rows[a:b+1]
            return self
        def execute(self): return SimpleNamespace(data=self.rows)
    class DB:
        def table(self, nome):
            assert nome=='estoque_chapas'
            return Query()
        def rpc(self, nome, args):
            chamadas.append((nome,args))
            return SimpleNamespace(execute=lambda:SimpleNamespace(
                data=deepcopy(snapshot) if nome=='snapshot_reserva_op' else 'op-id'))
    monkeypatch.setattr(reservas,'get_supabase_service_client',lambda:DB())
    return chamadas


def escolha(preview):
    return reservas.PlanoReserva(fingerprint=preview['fingerprint'],chapas=[
        {'indice':c['indice'],'origem':c['origem_fixa'],'estoque_id':c['estoque_id_fixo']}
        for c in preview['chapas']])


@pytest.mark.asyncio
async def test_miolo_rotacao_retalho_inteira_compra_ao_rascunho_e_reserva(monkeypatch):
    payload, rows = cenario_misto_real()
    previa, db, s = await persistir(monkeypatch,payload,rows)
    assert previa['reserva_realizada'] is False
    assert 'estoque_chapas' not in db.store
    chamadas = preparar_reserva(monkeypatch,s,rows)
    plano = reservas.consultar_plano('orc-id',USER_A)
    assert len(plano['chapas'])==3
    estoque = {c['estoque_id_fixo']:c for c in plano['chapas'] if c['origem_fixa']=='estoque'}
    assert set(estoque)=={EST_RETALHO,EST_INTEIRA}
    for row in rows:
        c=estoque[row['id']]
        assert c['material']==row['material']=='Inox'
        assert c['tipo_material']==row['tipo_material']=='a 304'
        assert c['tipo_registro_estoque']==row['tipo_registro']
        assert [o['id'] for o in c['opcoes']]==[row['id']]
    compra=next(c for c in plano['chapas'] if c['origem_fixa']=='compra')
    assert compra['estoque_id_fixo'] is None and compra['opcoes']==[]
    assert (compra['largura'],compra['comprimento'])==(400,300)
    assert reservas.aprovar('orc-id',USER_A,'2030-01-01',escolha(plano))=='op-id'
    rpc=chamadas[-1]
    assert rpc[0]=='aprovar_reserva_op' and rpc[1]['p_snapshot']==s
    assert sum(c['origem']=='estoque' for c in rpc[1]['p_chapas'])==2
    assert sum(c['origem']=='compra' for c in rpc[1]['p_chapas'])==1
    assert {c['estoque_id'] for c in rpc[1]['p_chapas'] if c['origem']=='estoque'}==set(estoque)
    # Mudança de liga ou de classificação entre rascunho e aprovação tira a opção.
    dados=deepcopy(rows)
    dados[0]['tipo_registro']='inteira'
    preparar_reserva(monkeypatch,s,dados)
    alterado=reservas.consultar_plano('orc-id',USER_A)
    assert next(c for c in alterado['chapas'] if c['estoque_id_fixo']==EST_RETALHO)['opcoes']==[]


@pytest.mark.asyncio
async def test_material_cliente_persistido_sem_compra_ou_reserva(monkeypatch):
    previa, _, s=await persistir(monkeypatch,payload_cliente(),[])
    assert previa['total_custo_mp']==0 and previa['area_compra_nova_mm2']==0
    assert previa['bins_utilizados'][0]['origem']=='cliente'
    chamadas=preparar_reserva(monkeypatch,s,[])
    plano=reservas.consultar_plano('orc-id',USER_A)
    assert plano['chapas'][0]['origem_fixa']=='cliente'
    assert plano['chapas'][0]['candidatos']==[]
    reservas.aprovar('orc-id',USER_A,'2030-01-01',escolha(plano))
    assert chamadas[-1][1]['p_chapas'][0]['origem']=='cliente'
    assert chamadas[-1][1]['p_chapas'][0]['estoque_id'] is None
    # Compatibilidade somente se ambos os dados salvos comprovam material cliente.
    s['nesting'][0]['origem']='compra'
    assert reservas.montar_chapas(s)[0]['origem_fixa']=='cliente'


@pytest.mark.asyncio
async def test_rascunho_novo_nao_cai_em_baixa_legada_quando_flag_desativada(monkeypatch):
    _,db,s=await persistir(monkeypatch,payload_cliente(),[])
    monkeypatch.delenv('ESTOQUE_RESERVA_HABILITADA',raising=False)
    oid=db.store['orcamentos'][0]['id']
    with pytest.raises(HTTPException) as exc:
        await service.update_status(oid,'aprovado',USER_A)
    assert exc.value.status_code==503
    assert db.store['orcamentos'][0]['status']=='rascunho'
    assert 'estoque_chapas' not in db.store


def test_identidade_divergente_ou_sem_snapshot_bloqueia_reserva():
    from test_reserva_estoque_producao import snapshot
    s=snapshot(contorno=True)
    b=s['nesting'][0]
    b.update(origem='estoque',estoque_id=EST_RETALHO,tipo_registro='retalho')
    with pytest.raises(HTTPException): reservas.montar_chapas(s)
    b['identidade_estoque']={'material':'ALUMINIO','tipo_material':'304'}
    with pytest.raises(HTTPException): reservas.montar_chapas(s)


@pytest.mark.asyncio
@pytest.mark.parametrize("reserva,op", [("true","false"),("false","true")])
async def test_flags_parciais_bloqueiam_aprovacao_antes_de_consulta(monkeypatch,reserva,op):
    monkeypatch.setenv("ESTOQUE_RESERVA_HABILITADA",reserva)
    monkeypatch.setenv("ORDENS_PRODUCAO_HABILITADAS",op)
    def sem_banco():
        pytest.fail("Configuração incompatível não pode iniciar acesso ao banco")
    monkeypatch.setattr(service,"get_supabase_service_client",sem_banco)
    with pytest.raises(HTTPException,match="Configuração inconsistente") as exc:
        await service.update_status("id","aprovado",USER_A)
    assert exc.value.status_code==503


@pytest.mark.asyncio
async def test_rascunho_retangular_agente_nao_cai_em_baixa_legada(monkeypatch):
    from app.agente_ia.catalogo import simular
    from app.agente_ia.rascunho import CriarRascunho, criar
    from test_agente_catalogo import entrada,cat
    db = _FakeSupabase()
    monkeypatch.setattr(service,"get_supabase_service_client",lambda:db)
    monkeypatch.setattr("app.database.get_supabase_service_client",lambda:db)
    monkeypatch.delenv("ESTOQUE_RESERVA_HABILITADA",raising=False)
    monkeypatch.delenv("ORDENS_PRODUCAO_HABILITADAS",raising=False)
    pedido=entrada()
    previa=simular(pedido,cat())
    req=CriarRascunho(chave=uuid4(),fingerprint=previa["fingerprint"],simulacao=pedido,
        cliente_nome="Cliente",condicao_pagamento="30 dias",prazo_entrega="10 dias",frete="FOB",validade=15,confirmado=True)
    r=await criar(req,USER_A,cat)
    assert all(b["origem_fluxo"]=="agente_ia" for b in r.nesting_json)
    with pytest.raises(HTTPException,match="Habilite a reserva") as exc:
        await service.update_status(r.id,"aprovado",USER_A)
    assert exc.value.status_code==503
    assert db.store["orcamentos"][0]["status"]=="rascunho"
    assert "estoque_chapas" not in db.store
