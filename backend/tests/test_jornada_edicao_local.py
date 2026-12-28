"""Jornada com PostgREST local; credenciais ficam somente na memória do teste."""
import asyncio
import json
import os
import subprocess
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from supabase import create_client

@pytest.mark.skipif(os.getenv('METALCUT_EDICAO_PG_LOCAL')!='1', reason='Requer stack exclusivamente local.')
def test_criar_abrir_editar_preservar_e_exportar(monkeypatch):
    from app.orcamentos import service, router
    from app.orcamentos.schemas import OrcamentoCreate, OrcamentoUpdate, ItemCreate
    from app.auth.dependencies import get_current_user
    import app.database as database
    container='supabase_db_metalcut_homologacao_local'
    from pathlib import Path
    import re
    runtime=Path(os.environ['LOCALAPPDATA'])/'MetalCutPro/homologacao-local'
    status=subprocess.run(['npx.cmd','--offline','supabase@3.7.0','status','-o','env'],cwd=runtime,capture_output=True,text=True,timeout=45)
    assert status.returncode==0, 'Não foi possível obter o status exclusivamente local'
    valores=dict(re.findall(r'^([A-Z_]+)="([^"\n]*)"',status.stdout,re.M))
    key=valores.get('SERVICE_ROLE_KEY')
    assert key, 'Chave exclusivamente local indisponível'
    db=create_client('http://127.0.0.1:55321',key)
    monkeypatch.setattr(service,'get_supabase_service_client',lambda:db)
    monkeypatch.setattr(database,'get_supabase_service_client',lambda:db)
    dono,outro=[str(uuid4()) for _ in range(2)]
    oid=None
    def sql(texto):
        r=subprocess.run(['docker','exec','-i',container,'psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1'],input=texto,capture_output=True,text=True,encoding='utf-8',timeout=25)
        assert r.returncode==0, 'Falha na preparação/limpeza do banco local'
    sql(f"insert into auth.users(id) values ('{dono}'),('{outro}');")
    app=FastAPI()
    app.include_router(router.router,prefix='/orcamentos')
    app.dependency_overrides[get_current_user]=lambda:dict(id=dono)
    try:
        entrada=ItemCreate(descricao='SYN-JORNADA',material='AÇO CARBONO',tipo_material='Chapa sintética',
            quantidade=2,espessura=2,largura=100,comprimento=200,chapa_l=0,chapa_c=0,margem_lucro=0,
            operacoes=[dict(nome='SERRA',tempo_min=3,custo_hora=120)],source_metadata=dict(
                codigo='SYN-JORNADA',modo_calculo='chat_ff_caldeiraria',custo_mp_lote_ff=100,
                impostos_pct_override=0,ocultar_detalhes_pdf_comercial=False,
                componentes_mp=[dict(especificacao='Chapa sintética',custo_lote=100)]))
        criado=asyncio.run(service.create_orcamento(OrcamentoCreate(cliente=dict(nome='Cliente sintético',estado='SP'),
            itens=[entrada],ipi_rate=0,taxa_comissao=0),dono))
        oid=criado.id
        with TestClient(app) as client:
            base=client.get(f'/orcamentos/{oid}').json()
            assert base['total_preco']==112
            assert base['itens'][0]['operacoes']==[dict(nome='SERRA',tempo_min=3,custo_hora=120)]
            r=client.put(f'/orcamentos/{oid}',json=dict(versao=base['updated_at'],itens=base['itens']))
            assert r.status_code==200,r.text
            assert r.json()['itens']==base['itens']
            assert client.get(f'/orcamentos/{oid}/revisoes').json()==[]
            alterados=[{**base['itens'][0],'descricao':'SYN-JORNADA descrição corrigida'}]
            r=client.put(f'/orcamentos/{oid}',json=dict(versao=base['updated_at'],itens=alterados))
            assert r.status_code==200,r.text
            atual=r.json()
            assert atual['itens'][0]['preco_total']==112
            assert atual['itens'][0]['custo_mp']==100
            assert atual['itens'][0]['total_fabricacao']==12
            assert atual['itens'][0]['id']==base['itens'][0]['id']
            assert client.put(f'/orcamentos/{oid}',json=dict(versao=base['updated_at'],observacoes='obsoleta')).status_code==409
            historico=client.get(f'/orcamentos/{oid}/revisoes').json()
            assert len(historico)==1
            snapshot=client.get(f"/orcamentos/{oid}/revisoes/{historico[0]['id']}").json()
            assert snapshot['itens'][0]['descricao']=='SYN-JORNADA'
            for mostrar in ('true','false'):
                html=client.get(f'/orcamentos/{oid}/html?exibir_processos={mostrar}')
                assert html.status_code==200,html.text[:200]
                assert 'SYN-JORNADA descrição corrigida' in html.text
                assert '112,00' in html.text
                assert ('Processos:' in html.text)==(mostrar=='true')
                assert ('Serra' in html.text)==(mostrar=='true')
            app.dependency_overrides[get_current_user]=lambda:dict(id=outro)
            assert client.get(f'/orcamentos/{oid}/revisoes').status_code in (403,404)
    finally:
        if oid: sql(f"delete from public.orcamentos where id='{oid}' and created_by='{dono}';")
        sql(f"delete from auth.users where id in ('{dono}','{outro}');")
