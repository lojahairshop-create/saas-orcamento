"""Duas contas reais no PostgREST local; não chama provedores de IA."""
import asyncio,json,os,re,subprocess
from pathlib import Path
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from supabase import create_client

@pytest.mark.skipif(os.getenv('METALCUT_ISOLAMENTO_API_LOCAL')!='1',reason='Requer migração022 aplicada localmente.')
def test_api_cadastros_calculo_catalogo_e_documento_por_conta(monkeypatch):
    from app.configuracoes import router as config
    from app.orcamentos import router as orc_router,service
    from app.agente_ia import router as agente
    from app.estoque import service as estoque
    from app.auth.dependencies import get_current_user
    from app.orcamentos.schemas import OrcamentoCreate,ItemCreate
    import app.database as database
    runtime=Path(os.environ['LOCALAPPDATA'])/'MetalCutPro/homologacao-local'
    status=subprocess.run(['npx.cmd','--offline','supabase@3.7.0','status','-o','env'],cwd=runtime,capture_output=True,text=True,check=True,timeout=45).stdout
    valores=dict(re.findall(r'^([A-Z_]+)="([^"\n]*)"',status,re.M))
    db=create_client('http://127.0.0.1:55321',valores['SERVICE_ROLE_KEY'])
    for modulo in (database,config,service,estoque):monkeypatch.setattr(modulo,'get_supabase_service_client',lambda:db)
    for flag in ('AGENTE_IA_HABILITADO','AGENTE_IA_SIMULACAO_HABILITADA'):monkeypatch.setenv(flag,'true')
    a,b=[str(uuid4()) for _ in range(2)]
    def sql(txt):
        r=subprocess.run(['docker','exec','-i','supabase_db_metalcut_homologacao_local','psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1'],input=txt,capture_output=True,text=True,encoding='utf-8',timeout=30)
        assert r.returncode==0,'Falha na preparação ou limpeza local'
    sql(f"insert into auth.users(id) values ('{a}'),('{b}');")
    quem={'id':a}
    app=FastAPI();app.include_router(config.router,prefix='/configuracoes');app.include_router(orc_router.router,prefix='/orcamentos');app.include_router(agente.router,prefix='/agente-ia')
    app.dependency_overrides[get_current_user]=lambda:quem
    try:
        for user_id in (a,b):assert db.rpc('preparar_cadastros_da_conta',{'p_user':user_id}).execute().data is True
        with TestClient(app) as client:
            ids={};orcs={}
            for uid,nome,custo in ((a,'EMPRESA-A-SYN',123),(b,'EMPRESA-B-SYN',456)):
                quem['id']=uid
                base=client.get('/configuracoes/globais');assert base.status_code==200,base.text
                r=client.post('/configuracoes/globais',json={**base.json(),'empresa_nome':nome})
                assert r.status_code==200,r.text
                custos=client.get('/configuracoes/custos-operacao').json()
                dobra=next(c for c in custos if c['operacao']=='DOBRA')
                assert client.put('/configuracoes/custos-operacao/'+dobra['id'],json=dict(operacao='DOBRA',custo_hora=custo)).status_code==200
                ids[uid]=client.get('/configuracoes/materiais').json()[0]['id']
                item=ItemCreate(descricao='SYN-ISOLAMENTO',material='AÇO CARBONO',quantidade=1,margem_lucro=0,
                    operacoes=[dict(nome='DOBRA',tempo_min=60)],source_metadata=dict(codigo='SYN',modo_calculo='chat_ff_caldeiraria',custo_mp_lote_ff=100,impostos_pct_override=0))
                orc=asyncio.run(service.create_orcamento(OrcamentoCreate(numero='SYN-'+str(uuid4()),cliente=dict(nome='Cliente sintético',estado='SP'),itens=[item],ipi_rate=0,taxa_comissao=0),uid))
                assert orc.total_fabricacao==custo
                assert orc.total_preco==100+custo
                orcs[uid]=orc.id
                html=client.get('/orcamentos/'+orc.id+'/html').text
                assert nome in html and ('EMPRESA-B-SYN' if uid==a else 'EMPRESA-A-SYN') not in html
                assert '29.391.618' not in html
            quem['id']=b
            assert ids[a] not in {x['id'] for x in client.get('/configuracoes/materiais').json()}
            assert client.delete('/configuracoes/materiais/'+ids[a]).status_code==404
            assert client.put('/configuracoes/materiais/'+ids[a],json=dict(nome='AÇO CARBONO',tipo='SYN',preco_kg=1,densidade=7.86)).status_code==404
            catalogo=client.get('/agente-ia/catalogo')
            assert catalogo.status_code==200,catalogo.text
            assert ids[a] not in {x['id'] for x in catalogo.json()['materiais']}
            with pytest.raises(ValueError):estoque.consultar_material_reposicao(ids[a],b)
            # Mesmo nome de operação em contas diferentes não conflita.
            for uid in (a,b):
                quem['id']=uid
                assert client.post('/configuracoes/custos-operacao',json=dict(operacao='SYN-IGUAL',custo_hora=99)).status_code==201
            assert db.table('materiais').select('id').eq('id',ids[a]).execute().data
    finally:
        sql(f"delete from public.orcamentos where created_by in ('{a}','{b}'); delete from auth.users where id in ('{a}','{b}');")
