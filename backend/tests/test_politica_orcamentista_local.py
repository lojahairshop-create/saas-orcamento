"""Persistência e relatório da ficha nova em Supabase exclusivamente local."""
import asyncio,json,os,re,subprocess
from pathlib import Path
from uuid import uuid4
import pytest


@pytest.mark.skipif(os.getenv('METALCUT_POLITICA_LOCAL')!='1',reason='Requer Supabase exclusivamente local.')
def test_base_e_evidencias_persistem_na_edicao_e_saem_escapadas_no_relatorio(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from supabase import create_client
    from app.orcamentos import service,router
    from app.orcamentos.schemas import OrcamentoCreate
    from app.auth.dependencies import get_current_user
    from app.agente_ia.chat_orcamentista import consolidar_calculo_ff
    from test_politica_orcamentista import item,resposta,evidencia
    import app.database as database
    runtime=Path(os.environ['LOCALAPPDATA'])/'MetalCutPro/homologacao-local'
    status=subprocess.run(['npx.cmd','--offline','supabase@3.7.0','status','-o','env'],cwd=runtime,capture_output=True,text=True,check=True,timeout=45).stdout
    valores=dict(re.findall(r'^([A-Z_]+)="([^"\n]*)"',status,re.M))
    assert valores['API_URL']=='http://127.0.0.1:55321'
    db=create_client(valores['API_URL'],valores['SERVICE_ROLE_KEY'])
    monkeypatch.setattr(service,'get_supabase_service_client',lambda:db)
    monkeypatch.setattr(database,'get_supabase_service_client',lambda:db)
    criado=db.auth.admin.create_user(dict(email=f'politica-{uuid4()}@example.invalid',password=uuid4().hex+'Aa9!',email_confirm=True))
    uid=str(criado.user.id);oid=None
    try:
        assert db.rpc('preparar_cadastros_da_conta',{'p_user':uid}).execute().data is True
        evidencias=[evidencia(c) for c in ('material','espessura','dimensoes')]
        evidencias[0]['valor']='<script>naoexecutar</script>'
        it=item(leitura_tecnica=dict(tipo_peca='chapa_plana',origem_blank='cotado',evidencias=evidencias,pendencias=[]))
        payload,memoria=consolidar_calculo_ff(resposta(it))
        registro=asyncio.run(service.create_orcamento(OrcamentoCreate(**payload),uid));oid=registro.id
        app=FastAPI();app.include_router(router.router,prefix='/orcamentos')
        app.dependency_overrides[get_current_user]=lambda:{'id':uid}
        with TestClient(app) as client:
            base=client.get(f'/orcamentos/{oid}').json()
            assert abs(base['total_preco']-memoria['totais']['preco_venda_total'])<.011
            meta=base['itens'][0]['source_metadata']
            assert meta['leitura_tecnica_ff']['evidencias']==evidencias
            assert meta['componentes_mp'][0]['base_custo']['quantidade_lote']==2.75
            assert meta['componentes_mp'][0]['custo_lote']==55
            atualizado=client.put(f'/orcamentos/{oid}',json={'versao':base['updated_at'],'itens':base['itens']})
            assert atualizado.status_code==200
            assert atualizado.json()['itens']==base['itens']
            relatorio=client.get(f'/orcamentos/{oid}/relatorio-html')
            assert relatorio.status_code==200
            assert 'Base do lote:' in relatorio.text and 'Evidências técnicas declaradas' in relatorio.text
            assert '&lt;script&gt;naoexecutar&lt;/script&gt;' in relatorio.text
            assert '<script>naoexecutar</script>' not in relatorio.text
    finally:
        if oid:db.table('orcamentos').delete().eq('id',oid).eq('created_by',uid).execute()
        db.auth.admin.delete_user(uid)
