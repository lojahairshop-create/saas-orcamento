"""Edição de número em Supabase local real, sem alteração financeira ou dos itens."""
import asyncio,json,os,re,subprocess
from pathlib import Path
from uuid import uuid4
import pytest


@pytest.mark.skipif(os.getenv('METALCUT_NUMERO_LOCAL')!='1',reason='Exige Supabase exclusivamente local.')
def test_numero_persistido_duplicidade_concorrencia_e_pdf(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from supabase import create_client
    from app.orcamentos import service,router
    from app.orcamentos.schemas import OrcamentoCreate
    from app.auth.dependencies import get_current_user
    import app.database as database
    from app.agente_ia.chat_orcamentista import consolidar_calculo_ff
    from test_politica_orcamentista import item,resposta
    runtime=Path(os.environ['LOCALAPPDATA'])/'MetalCutPro/homologacao-local'
    raw=subprocess.run(['npx.cmd','--offline','supabase@3.7.0','status','-o','env'],cwd=runtime,text=True,capture_output=True,check=True,timeout=45).stdout
    env=dict(re.findall(r'^([A-Z_]+)="([^"\n]*)"',raw,re.M))
    assert env['API_URL']=='http://127.0.0.1:55321'
    db=create_client(env['API_URL'],env['SERVICE_ROLE_KEY'])
    monkeypatch.setattr(service,'get_supabase_service_client',lambda:db)
    monkeypatch.setattr(database,'get_supabase_service_client',lambda:db)
    usuarios=[];orcs=[]
    try:
        for _ in range(2):
            u=db.auth.admin.create_user(dict(email=f'numero-{uuid4()}@example.invalid',password=uuid4().hex+'Aa9!',email_confirm=True))
            usuarios.append(str(u.user.id))
        dono,outro=usuarios
        assert db.rpc('preparar_cadastros_da_conta',{'p_user':dono}).execute().data is True
        payload,_=consolidar_calculo_ff(resposta(item()))
        for _ in range(2):
            criado=asyncio.run(service.create_orcamento(OrcamentoCreate(**payload),dono));orcs.append(criado.id)
        app=FastAPI();app.include_router(router.router,prefix='/orcamentos')
        app.dependency_overrides[get_current_user]=lambda:{'id':dono}
        with TestClient(app) as client:
            base=client.get('/orcamentos/'+orcs[0]).json()
            conflito=client.get('/orcamentos/'+orcs[1]).json()
            numero='MANUAL-'+uuid4().hex[:8]+'/26'
            r=client.put('/orcamentos/'+orcs[0],json={'numero':numero,'versao':base['updated_at']})
            assert r.status_code==200,r.text
            atual=r.json()
            assert atual['numero']==numero and atual['itens']==base['itens']
            for k in ('total_preco','total_nf','total_tributos','total_custo_mp','total_fabricacao','total_comissao'):
                assert atual[k]==base[k]
            assert client.get('/orcamentos/'+orcs[0]).json()['numero']==numero
            duplicado=client.put('/orcamentos/'+orcs[0],json={'numero':conflito['numero'],'versao':atual['updated_at']})
            assert duplicado.status_code==409,duplicado.text
            obsoleto=client.put('/orcamentos/'+orcs[0],json={'numero':'OBSOLETO','versao':base['updated_at']})
            assert obsoleto.status_code==409
            preservado=client.get('/orcamentos/'+orcs[0]).json()
            assert preservado['numero']==numero and preservado['itens']==base['itens']
            historico=client.get('/orcamentos/'+orcs[0]+'/revisoes').json()
            assert len(historico)==1
            for mostrar in ('true','false'):
                pdf=client.get('/orcamentos/'+orcs[0]+'/html?exibir_processos='+mostrar)
                assert pdf.status_code==200
                assert numero in pdf.text and 'IPI de 3,25% a incluir no valor' in pdf.text
                assert 'ESTIMATIVA EM REVISÃO' not in pdf.text
            app.dependency_overrides[get_current_user]=lambda:{'id':outro}
            negado=client.put('/orcamentos/'+orcs[0],json={'numero':'OUTRO'})
            assert negado.status_code in (400,403,404)
            assert set(negado.json())=={'detail'} and numero not in negado.text
            app.dependency_overrides[get_current_user]=lambda:{'id':dono}
            final=client.get('/orcamentos/'+orcs[0]).json()
            assert final['numero']==numero and final['itens']==base['itens']
    finally:
        for oid in orcs:db.table('orcamentos').delete().eq('id',oid).eq('created_by',usuarios[0]).execute()
        for uid in usuarios:db.auth.admin.delete_user(uid)
