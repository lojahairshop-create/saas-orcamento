from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.estoque import reservas


def snapshot(contorno=False, cliente=False):
    item = str(uuid4())
    p = dict(id=0, x=5, y=5, w=100, h=100)
    b = dict(source_item_ids=[item], modo_cobranca="contorno_inteligente" if contorno else "inteligente",
             dimensao=[1000, 2000], analise_cobranca=dict(decisao="material_cliente" if cliente else "chapa_menos_retalhos",
             retalhos_candidatos=[] if cliente else [dict(x=110,y=0,largura=890,comprimento=2000)]))
    if contorno:
        b["placements"] = [dict(part_id="PECA_A_0",x=5,y=5,rotation=0)]
    else:
        b["nesting_result"] = {"pecas_posicionadas":[p]}
    return dict(status="rascunho", nesting=[b], itens=[dict(id=item, quantidade=1,
                material="INOX",tipo_material="304",espessura=2,beneficiamento=cliente,
                origem_material="cliente" if cliente else "chapa_inteira",source_metadata={"codigo":"PECA_A"})])


@pytest.mark.parametrize("contorno", [False, True])
def test_plano_derivado_do_arranjo_persistido(contorno):
    c=reservas.montar_chapas(snapshot(contorno))[0]
    assert (c["material"],c["tipo_material"],c["espessura"],c["largura"],c["comprimento"])==("INOX","304",2,1000,2000)
    assert c["origem_fixa"] is None and c["candidatos"]


def test_cliente_nao_pode_usar_estoque_proprio(monkeypatch):
    s=snapshot(cliente=True)
    c=reservas.montar_chapas(s)[0]
    assert c["origem_fixa"]=="cliente" and c["candidatos"]==[]
    preparar_mock(monkeypatch,s)
    payload=reservas.PlanoReserva(fingerprint=reservas._fingerprint(s),
        chapas=[{"indice":0,"origem":"estoque","estoque_id":uuid4()}])
    with pytest.raises(HTTPException,match="origem confirmada"): reservas.aprovar("o","u","2027-12-01",payload)


@pytest.mark.parametrize("mutacao", ["legado","faltante","duplicado","id_invalido","retalho_legado","origem_divergente"])
def test_rejeita_inconsistencias(mutacao):
    s=snapshot()
    b=s["nesting"][0]
    if mutacao=="legado":b["modo_cobranca"]="legado"
    elif mutacao=="faltante":s["itens"][0]["quantidade"]=2
    elif mutacao=="duplicado":b["nesting_result"]["pecas_posicionadas"]*=2
    elif mutacao=="id_invalido":b["nesting_result"]["pecas_posicionadas"][0]["id"]=-1
    elif mutacao=="retalho_legado":s["itens"][0]["origem_material"]="retalho_"+str(uuid4())
    elif mutacao=="origem_divergente":b["analise_cobranca"]["decisao"]="material_cliente"
    with pytest.raises(HTTPException) as e: reservas.montar_chapas(s)
    assert e.value.status_code==409


def preparar_mock(monkeypatch,s):
    chamadas=[]
    monkeypatch.setenv("ESTOQUE_RESERVA_HABILITADA","true")
    monkeypatch.setenv("ORDENS_PRODUCAO_HABILITADAS","true")
    class DB:
        def rpc(self,nome,args):
            chamadas.append((nome,args))
            return SimpleNamespace(execute=lambda:SimpleNamespace(data=s if nome=="snapshot_reserva_op" else "op"))
    monkeypatch.setattr(reservas,"get_supabase_service_client",lambda:DB())
    return chamadas


def test_aprovar_envia_snapshot_e_chapas_sem_confiar_em_dimensoes(monkeypatch):
    s=snapshot()
    chamadas=preparar_mock(monkeypatch,s)
    eid=str(uuid4())
    plano=reservas.PlanoReserva(fingerprint=reservas._fingerprint(s),chapas=[dict(indice=0,origem="estoque",estoque_id=eid)])
    assert reservas.aprovar("o","u","2027-12-01",plano)=="op"
    args=chamadas[-1][1]
    assert args["p_snapshot"]==s and args["p_user"]=="u"
    assert args["p_chapas"][0]["estoque_id"]==eid and args["p_chapas"][0]["largura"]==1000


def test_aprovacao_layout_alterado_nao_movimenta(monkeypatch):
    s=snapshot()
    chamadas=preparar_mock(monkeypatch,s)
    plano=reservas.PlanoReserva(fingerprint="0"*64,chapas=[dict(indice=0,origem="compra")])
    with pytest.raises(HTTPException,match="alterado"):reservas.aprovar("o","u","2027-12-01",plano)
    assert len(chamadas)==1


def test_preserva_origem_e_id_fixos_do_arranjo_misto(monkeypatch):
    s=snapshot()
    eid=str(uuid4())
    s["nesting"][0].update(origem="estoque",estoque_id=eid,tipo_registro="retalho",
                           identidade_estoque={"material":"Inox","tipo_material":"304"})
    chamadas=preparar_mock(monkeypatch,s)
    for origem,id_ in (("compra",None),("estoque",str(uuid4()))):
        p=reservas.PlanoReserva(fingerprint=reservas._fingerprint(s),chapas=[dict(indice=0,origem=origem,estoque_id=id_)])
        with pytest.raises(HTTPException,match="origem confirmada"):reservas.aprovar("o","u","2027-12-01",p)
    assert all(n=="snapshot_reserva_op" for n,_ in chamadas)


def test_flag_desligada_nao_acessa_banco(monkeypatch):
    monkeypatch.delenv("ESTOQUE_RESERVA_HABILITADA",raising=False)
    monkeypatch.setattr(reservas,"get_supabase_service_client",lambda:pytest.fail("acesso indevido"))
    with pytest.raises(HTTPException) as e:reservas.consultar_plano("o","u")
    assert e.value.status_code==503


@pytest.mark.asyncio
async def test_arranjo_real_persistido_pelo_agente_gera_plano_sem_recalcular(monkeypatch):
    from app.orcamentos import service
    from app.agente_ia.contorno_comercial import SimulacaoContorno, simular_contorno
    from app.agente_ia.rascunho import criar_contorno
    from test_agente_contorno_comercial import entrada, catalogo
    from test_rascunho_contorno import _FakeSupabase, _pedido_rascunho
    db = _FakeSupabase()
    monkeypatch.setattr(service,"get_supabase_service_client",lambda:db)
    monkeypatch.setattr("app.database.get_supabase_service_client",lambda:db)
    monkeypatch.setenv("AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO","true")
    sim=simular_contorno(SimulacaoContorno.model_validate(entrada()),catalogo())
    await criar_contorno(_pedido_rascunho(sim["fingerprint"]),"user-1",catalogo)
    s={"status":"rascunho","nesting":db.store["orcamentos"][0]["nesting_json"],
       "itens":db.store["orcamento_itens"]}
    chapas=reservas.montar_chapas(s)
    assert len(chapas)==len(sim["bins_utilizados"])
    assert chapas[0]["largura"]==sim["bins_utilizados"][0]["dimensao"][0]


def test_consultar_plano_sem_arranjo_libera_op_direta(monkeypatch):
    s = {
        "status": "rascunho",
        "nesting": [],
        "itens": [{
            "id": str(uuid4()),
            "quantidade": 2,
            "material": "INOX",
            "tipo_material": "INOX 304",
            "espessura": 3.0,
            "source_metadata": {"codigo": "735740069349", "dimensao_exibicao": "190 X 110 X 34,5"},
        }],
    }
    preparar_mock(monkeypatch, s)
    plano = reservas.consultar_plano("o", "u")
    assert plano["sem_arranjo"] is True
    assert plano["chapas"] == []
    assert plano["fingerprint"] == reservas._fingerprint(s)


def test_aprovar_sem_arranjo_gera_op_direta_com_numero_editado(monkeypatch):
    s = {
        "status": "rascunho",
        "nesting": [],
        "itens": [{"id": str(uuid4()), "quantidade": 1, "material": "INOX", "espessura": 4.0}],
    }
    chamadas = preparar_mock(monkeypatch, s)
    assert reservas.aprovar("o", "u", "2027-01-11", None, numero_orcamento="  PED-2026-900  ") == "op"
    assert chamadas[-1] == (
        "aprovar_op_direta",
        {"p_orcamento": "o", "p_user": "u", "p_prazo": "2027-01-11", "p_numero": "PED-2026-900"},
    )


def test_aprovar_com_arranjo_e_numero_editado_usa_rpc_atomica(monkeypatch):
    s = snapshot()
    chamadas = preparar_mock(monkeypatch, s)
    plano = reservas.PlanoReserva(
        fingerprint=reservas._fingerprint(s),
        chapas=[dict(indice=0, origem="compra")],
    )
    assert reservas.aprovar("o", "u", "2027-12-01", plano, numero_orcamento="ORC-EDITADO-01") == "op"
    assert chamadas[-1][0] == "aprovar_reserva_op_numero"
    assert chamadas[-1][1]["p_numero"] == "ORC-EDITADO-01"


def test_numero_orcamento_vazio_rejeitado_com_422(monkeypatch):
    s = {"status": "rascunho", "nesting": [], "itens": [{"id": str(uuid4()), "quantidade": 1}]}
    preparar_mock(monkeypatch, s)
    with pytest.raises(HTTPException) as exc:
        reservas.aprovar("o", "u", "2027-01-11", None, numero_orcamento="   ")
    assert exc.value.status_code == 422
