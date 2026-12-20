"""Sugestões de provedor sintético, sem rede nem desenhos de clientes."""
import hashlib
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.agente_ia.regras import conferir, GeometriaChapa
from app.agente_ia.sugestao_contorno import SugestaoContorno, revisar_sugestao
from app.agente_ia.provedor import montar_payload, ler_resposta
from test_agente_ia_fase1 import dados


def c(v, ev='p. 1: cota explícita'):
    return dict(valor=v,evidencia=ev)


def sugestao(**kw):
    return dict(vista='plana',pagina=1,evidencia_vista='p. 1 vista plana X horizontal',
                formato_externo='retangular_arredondado',largura_mm=c(100),comprimento_mm=c(80),
                raio_inferior_esquerdo=c(0),raio_inferior_direito=c(0),
                raio_superior_direito=c(3),raio_superior_esquerdo=None,
                recortes=[dict(tipo='circulo',evidencia='p. 1 Ø10, centro cotado parcialmente',x_mm=c(20),
                              y_mm=None,largura_mm=c(10),altura_mm=None,raio_mm=None,angulo_graus=None)],
                avaliacao_recortes='indicados',pendencias=[]) | kw


def desenho(tipo='plana', **kw):
    d=dados().desenhos[0]
    d.geometria=GeometriaChapa(tipo=tipo,blank_retangular=True,largura_blank_mm=100.,
                               comprimento_blank_mm=80.,evidencia_blank='p. 1 cotas da vista plana',
                               perfil_simples=False,largura_constante_mm=None,trechos_tangentes_mm=[],
                               dobras=[],fator_k=None,evidencia_fator_k='')
    d.sugestao_contorno=SugestaoContorno.model_validate(sugestao(**kw))
    return d


def test_parcial_sem_confirmacao_automatica():
    d=desenho()
    r=revisar_sugestao(d,arquivo_sha256='a'*64)
    assert r['elegivel']
    assert r['raio_inferior_esquerdo']['valor']==0
    assert r['raio_superior_esquerdo'] is None
    assert r['recortes'][0]['y_mm'] is None
    assert r['recortes'][0]['largura_mm']['valor']==10
    assert r['arquivo_sha256']=='a'*64
    assert 'confirmar_blank' not in r and 'confirmar_recortes' not in r


def test_sem_evidencia_fora_dos_limites_e_divergencia():
    d=desenho(largura_mm=c(120),comprimento_mm=c(80,' '),
              raio_inferior_esquerdo=c(-1),raio_inferior_direito=c(0,''))
    r=revisar_sugestao(d)
    for k in ('largura_mm','comprimento_mm','raio_inferior_esquerdo','raio_inferior_direito'):
        assert r[k] is None
    assert len(r['pendencias'])==4


@pytest.mark.parametrize('tipo,kwargs', [
    ('conjunto',{}),('outra',{}),('dobrada',{}),('desconhecida',{}),
    ('plana',{'vista':'indeterminada'}),('plana',{'pagina':None}),
    ('plana',{'evidencia_vista':' '}),('plana',{'formato_externo':'outro'}),
    ('plana',{'avaliacao_recortes':'nao_suportados'}),
    ('plana',{'avaliacao_recortes':'nenhum_indicado'}),
    ('plana',{'recortes':[sugestao()['recortes'][0]|{'tipo':'outro'}]}),
    ('plana',{'recortes':sugestao()['recortes']*31}),
])
def test_geometria_nao_elegivel(tipo,kwargs):
    r=revisar_sugestao(desenho(tipo,**kwargs))
    assert not r['elegivel'] and r['motivos_bloqueio']


def test_dobrada_exige_desenvolvimento_documentado():
    d=desenho('dobrada',vista='desenvolvimento')
    assert revisar_sugestao(d)['elegivel']
    d.geometria.largura_blank_mm=None
    d.geometria.comprimento_blank_mm=None
    assert not revisar_sugestao(d)['elegivel']


def test_sem_recorte_descritos_nao_afirma_ausencia():
    r=revisar_sugestao(desenho(recortes=[],avaliacao_recortes='indicados'))
    assert r['elegivel'] and r['pendencias']


def test_provedor_schema_e_resposta_legada():
    p=montar_payload('teste','',[('A1','sintetico.pdf',b'%PDF-')])
    assert 'sugestao_contorno' in p['text']['format']['schema']['$defs']['Desenho']['required']
    assert 'Não use medidas de pixels' in p['instructions']
    old=dados().model_dump()
    old['desenhos'][0].pop('sugestao_contorno')
    r=ler_resposta({'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(old)}]}]})
    assert r.desenhos[0].sugestao_contorno is None


def test_integracao_conferencia_e_sem_quantidade_presumida():
    e=dados();e.desenhos=[desenho()]
    r=conferir(e,{'A1':'sintetico.pdf'},somente_desenhos=True,hashes_arquivos={'A1':'a'*64})
    assert r['itens'][0]['quantidade'] is None
    assert r['itens'][0]['desenho']['sugestao_contorno']['arquivo_sha256']=='a'*64
    assert r['itens'][0]['desenho']['sugestao_contorno']==r['desenhos'][0]['sugestao_contorno']
    e.desenhos.append(e.desenhos[0].model_copy(update={'arquivo_id':'A2'}))
    assert conferir(e,{'A1':'a.pdf','A2':'b.pdf'})['itens'][0]['desenho'] is None


def test_api_autorizacao_e_vinculo_arquivo(monkeypatch):
    from app.agente_ia import router as modulo
    app=FastAPI();app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user]=lambda:{'id':'teste'}
    for k,v in [('AGENTE_IA_HABILITADO','true'),('OPENAI_API_KEY','fake'),('AGENTE_IA_MODELO','fake')]:
        monkeypatch.setenv(k,v)
    monkeypatch.delenv('AGENTE_IA_MEMORIA_HABILITADA',raising=False)
    chamadas=[]
    async def extrair(*args):
        chamadas.append(args)
        e=dados();e.desenhos=[desenho()];return e
    monkeypatch.setattr(modulo,'extrair',extrair)
    conteudo=b'%PDF-sintetico'
    with TestClient(app) as c:
        def post(auth):
            return c.post('/analisar',data={'autorizacao':auth},files=[('arquivos',('teste.pdf',conteudo,'application/pdf'))])
        assert post('false').status_code==400 and not chamadas
        r=post('true')
        assert r.status_code==200,r.text
        assert len(chamadas)==1
        s=r.json()['itens'][0]['desenho']['sugestao_contorno']
        assert s['arquivo_sha256']==hashlib.sha256(conteudo).hexdigest()
        assert s['elegivel'] and r.json()['itens'][0]['quantidade'] is None
