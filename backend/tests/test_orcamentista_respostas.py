"""Contratos da Responses API: incompletude, recusa e pesquisa realmente executada."""
import json
import httpx
import pytest
from test_politica_orcamentista import item,resposta
from app.agente_ia import chat_orcamentista as chat


def output(status='completed',web=False):
    dados={'status':status,'output':[{'type':'message','content':[{'type':'output_text','text':resposta(item()).model_dump_json()}]}]}
    if web:dados['output'].insert(0,{'type':'web_search_call','status':'completed'})
    return dados


@pytest.mark.parametrize('status',['incomplete','failed','in_progress',None])
def test_resposta_incompleta_nao_e_orcamento_mesmo_com_json_valido(status):
    with pytest.raises(ValueError,match='incompleta'):chat._ler_chat_estruturado(output(status))


def test_recusa_e_resposta_ambigua_nao_viram_orcamento():
    with pytest.raises(ValueError,match='recusada'):
        chat._ler_chat_estruturado({'status':'completed','output':[{'type':'message','content':[{'type':'refusal','refusal':'Não processado'}]}]})
    dados=output();dados['output']*=2
    with pytest.raises(ValueError,match='ambígua'):chat._ler_chat_estruturado(dados)


def test_resposta_nova_sem_ficha_tecnica_e_explicitamente_marcada_para_revisao():
    dados=chat._ler_chat_estruturado(output())
    assert any('ficha de evidências' in a for a in dados.divergencias_tecnicas)


def test_pesquisa_que_falhou_nao_e_apresentada_como_concluida():
    assert not chat._pesquisa_web_executada({'output':[{'type':'web_search_call','status':'failed'}]})


@pytest.mark.asyncio
@pytest.mark.parametrize('web',[False,True])
async def test_http_200_nao_significa_que_pesquisou_na_web(monkeypatch,web):
    requisicoes=[]
    def handle(request):
        requisicoes.append(request)
        return httpx.Response(200,json=output(web=web))
    original=httpx.AsyncClient
    monkeypatch.setattr(chat.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs))
    _,usou_web=await chat.executar_chat_openai(modelo='gpt-6.2-sol',chave='teste-sem-acesso',instrucoes_sistema='Teste',conteudo_usuario=[])
    assert usou_web is web and len(requisicoes)==1


@pytest.mark.asyncio
async def test_incompletude_nao_dispara_novas_chamadas_pagas(monkeypatch):
    requisicoes=[]
    def handle(request):
        requisicoes.append(request)
        return httpx.Response(200,json=output('incomplete'))
    original=httpx.AsyncClient
    monkeypatch.setattr(chat.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs))
    with pytest.raises(ValueError,match='incompleta'):
        await chat.executar_chat_openai(modelo='gpt-6.2-sol',chave='teste-sem-acesso',instrucoes_sistema='Teste',conteudo_usuario=[])
    assert len(requisicoes)==1


@pytest.mark.parametrize('rota',['chat-orcamento','extrair-orcamento-ia','analisar'])
def test_falha_na_memoria_nao_ignora_ensinamentos_nem_envia_desenhos(monkeypatch,rota):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router
    from unittest.mock import AsyncMock
    from types import SimpleNamespace
    monkeypatch.setenv('AGENTE_IA_HABILITADO','true')
    monkeypatch.setattr(router,'memoria_habilitada',lambda:True)
    monkeypatch.setattr(router,'obter_credencial_openai',lambda:('teste-sem-acesso','modelo-teste','local_file'))
    monkeypatch.setattr(router,'carregar_catalogo',lambda user_id:{})
    def indisponivel():raise RuntimeError('Memória sintética indisponível')
    monkeypatch.setattr(router,'MemoriaStore',lambda user_id:SimpleNamespace(listar_orientacoes_ativas=indisponivel))
    monkeypatch.setattr(router,'_ler_pdfs',AsyncMock(return_value=([('A1','sintetico.pdf',b'%PDF-teste')],[])))
    from app.agente_ia import extracao_local
    monkeypatch.setattr(extracao_local,'extrair_orcamento_local',lambda *a,**k:{})
    provedor=AsyncMock(side_effect=AssertionError('Não chamar a IA sem as orientações'))
    monkeypatch.setattr(chat,'executar_chat_openai',provedor)
    monkeypatch.setattr(router,'extrair',provedor)
    app=FastAPI();app.include_router(router.router,prefix='/agente-ia')
    app.dependency_overrides[router.get_current_user]=lambda:{'id':'conta-sintetica'}
    with TestClient(app) as client:
        if rota=='chat-orcamento':r=client.post('/agente-ia/'+rota,data={'mensagem':'Faça um ensaio.'})
        else:r=client.post('/agente-ia/'+rota,data={'autorizacao':'true'},files=[('arquivos',('sintetico.pdf',b'%PDF-teste','application/pdf'))])
    assert r.status_code==503
    assert 'orientações da sua empresa' in r.json()['detail']
    provedor.assert_not_called()
