from decimal import Decimal
import json
import pytest
from app.agente_ia.regras import ChapaValidada, custo_chapa, conferir, Extracao, Pedido, Desenho
from app.agente_ia.provedor import montar_payload, ler_resposta


def dados(material='INOX 304', esp=3.0, qtd=10, codigo='P-01'):
    p = Pedido(codigo=codigo, quantidade=qtd, material='INOX 304', espessura_mm=3.0, evidencia='P-01 10')
    d = Desenho(arquivo_id='A1', codigo='P-01', revisao='A', descricao='Suporte', material=material, espessura_mm=esp,
                largura_mm=1000.0, comprimento_mm=1890.0, evidencia='p.1 carimbo', observacoes=[])
    return Extracao(pedidos=[p], desenhos=[d], pendencias=[])


def chapa(retalho, consumo=1890000, politica=None):
    return ChapaValidada(area_chapa_mm2=2000000.0, area_consumida_mm2=float(consumo), custo_aquisicao=1500.0, retalho=retalho, politica_reutilizavel=politica)


def test_exemplo_chapa_inteira():
    r = custo_chapa(chapa('sem_aproveitamento'))
    assert r['custo'] == Decimal('1500') and r['aproveitamento'] == Decimal('.945')


def test_retalho_indefinido_nao_inventa_regra():
    assert custo_chapa(chapa('indefinido'))['custo'] is None


def test_reutilizavel_proporcional_autorizado():
    assert custo_chapa(chapa('reutilizavel', politica='proporcional'))['custo'] == Decimal('1417.5')


def test_geometria_impossivel():
    with pytest.raises(ValueError): custo_chapa(chapa('sem_aproveitamento', 2000001))


def test_conferencia_nao_aprova_modelo_sozinho():
    r = conferir(dados(), {'A1':'p.pdf'})
    assert r['itens'][0]['status'] == 'revisar_extracao' and not r['liberado_para_orcamento']


def test_desenho_prevalece_e_bloqueia():
    r = conferir(dados(material='A36', esp=2.0), {'A1':'p.pdf'})['itens'][0]
    assert r['desenho']['material'] == 'A36' and r['quantidade'] == 10 and r['status'] == 'bloqueado'
    assert len(r['pendencias']) == 2


def test_quantidade_ausente_nao_usa_um():
    assert conferir(dados(qtd=None), {'A1':'p.pdf'})['itens'][0]['status'] == 'bloqueado'


def test_codigo_nao_correspondente():
    assert conferir(dados(codigo='P-02'), {'A1':'p.pdf'})['itens'][0]['desenho'] is None


def test_arquivo_omitido():
    assert any('outro.pdf' in p for p in conferir(dados(), {'A1':'p.pdf','A2':'outro.pdf'})['pendencias'])


def test_revisao_ambigua():
    e = dados(); e.desenhos.append(e.desenhos[0].model_copy(update={'revisao':'B', 'arquivo_id':'A2'}))
    assert conferir(e, {'A1':'p.pdf','A2':'p2.pdf'})['itens'][0]['status'] == 'bloqueado'


def test_codigo_duplicado():
    e = dados(); e.pedidos.append(e.pedidos[0]); assert all(i['status']=='bloqueado' for i in conferir(e, {'A1':'p.pdf'})['itens'])


def test_payload_sem_store_e_schema_estrito():
    p = montar_payload('modelo-teste','P-01 10',[('A1','p.pdf',b'%PDF-')]); assert not p['store']
    assert p['text']['format']['strict'] and p['input'][0]['content'][2]['file_data'].startswith('data:application/pdf;base64,')


def test_resposta_estruturada():
    result = ler_resposta({'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':dados().model_dump_json()}]}]})
    assert result.pedidos[0].quantidade == 10


def test_resposta_incompleta_ou_recusada():
    with pytest.raises(ValueError): ler_resposta({'status':'incomplete'})
    with pytest.raises(ValueError): ler_resposta({'status':'completed','output':[{'type':'message','content':[{'type':'refusal'}]}]})


def test_schema_roteiro_obrigatorio_no_provedor():
    from app.agente_ia.provedor import schema_estrito
    d=schema_estrito()['$defs']['Desenho']
    assert 'roteiro' in d['required']
    assert d['additionalProperties'] is False


def test_pdf_sem_pedido_nao_presume_quantidade():
    e = dados(qtd=99)
    r = conferir(e, {'A1':'p.pdf'}, somente_desenhos=True)
    assert r['somente_desenhos'] is True
    assert r['itens'][0]['quantidade'] is None
    assert r['itens'][0]['pedido']['quantidade'] is None
    assert r['itens'][0]['status'] == 'quantidade_pendente'
    assert not r['liberado_para_orcamento'] and not r['pendencias']


def test_pdf_sem_pedido_recupera_desenho_sem_candidato_da_ia():
    e = dados()
    e.pedidos.clear()
    r = conferir(e, {'A1':'p.pdf'}, somente_desenhos=True)
    assert r['itens'][0]['codigo'] == 'P-01'


def test_pdf_sem_pedido_mantem_bloqueios_tecnicos():
    e = dados(material=None, esp=None)
    r = conferir(e, {'A1':'p.pdf'}, somente_desenhos=True)
    assert r['itens'][0]['status'] == 'bloqueado'
    assert len(r['itens'][0]['pendencias']) == 2


def test_pdf_sem_pedido_nao_escolhe_revisao():
    e = dados()
    e.desenhos.append(e.desenhos[0].model_copy(update={'revisao':'B', 'arquivo_id':'A2'}))
    r = conferir(e, {'A1':'p.pdf','A2':'p2.pdf'}, somente_desenhos=True)
    assert len(r['itens']) == 1
    assert r['itens'][0]['status'] == 'bloqueado'
    assert r['itens'][0]['desenho'] is None


def test_pdf_sem_codigo_nao_cria_identificador_falso():
    e = dados()
    e.desenhos[0].codigo = None
    r = conferir(e, {'A1':'p.pdf'}, somente_desenhos=True)
    assert not r['itens']
    assert any('Código não identificado' in p for p in r['pendencias'])


def test_pdf_sem_pedido_ignora_arquivo_invalido():
    r = conferir(dados(), {'A2':'real.pdf'}, somente_desenhos=True)
    assert not r['itens'] and r['pendencias']


def test_payload_sem_pedido_especifica_modo():
    p = montar_payload('modelo-teste', '  ', [('A1','p.pdf',b'%PDF-')])
    assert json.loads(p['input'][0]['content'][0]['text'])['somente_desenhos']
    assert 'Retorne pedidos=[]' in p['instructions']


@pytest.fixture
def cliente_analise(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as modulo

    async def extracao_mock(modelo, chave, pedido, arquivos):
        assert arquivos[0][0] == 'A1'
        assert arquivos[0][2].startswith(b'%PDF-')
        return dados()

    monkeypatch.setenv('AGENTE_IA_HABILITADO','true')
    monkeypatch.setenv('OPENAI_API_KEY','teste-sem-rede')
    monkeypatch.setenv('AGENTE_IA_MODELO','teste')
    monkeypatch.setenv('AGENTE_IA_MEMORIA_HABILITADA','false')
    monkeypatch.setattr(modulo,'extrair',extracao_mock)
    app = FastAPI()
    app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user] = lambda: {'id':'teste'}
    with TestClient(app) as cliente:
        yield cliente


def test_endpoint_pdf_sem_solicitacao(cliente_analise):
    p = cliente_analise.post('/analisar', data={'autorizacao':'true'},
                             files={'arquivos':('p.pdf',b'%PDF-test','application/pdf')})
    assert p.status_code == 200, p.text
    assert p.json()['itens'][0]['status'] == 'quantidade_pendente'
    assert p.json()['itens'][0]['quantidade'] is None


def test_endpoint_pdf_com_pedido(cliente_analise):
    p = cliente_analise.post('/analisar', data={'autorizacao':'true','solicitacao':'P-01 10'},
                             files={'arquivos':('p.pdf',b'%PDF-test','application/pdf')})
    assert p.status_code == 200, p.text
    assert p.json()['itens'][0]['quantidade'] == 10


def test_endpoint_pdf_sem_autorizacao(cliente_analise):
    p = cliente_analise.post('/analisar', files={'arquivos':('p.pdf',b'%PDF-test','application/pdf')})
    assert p.status_code == 400


def test_payload_inclui_orientacoes_operador_com_guardrail():
    orientacoes = [{'titulo': 'Inox Escovado', 'categoria': 'processo', 'instrucao': 'Incluir rebarbação e preservar sentido da fibra.'}]
    p = montar_payload('modelo-teste', 'P-01 10', [('A1', 'p.pdf', b'%PDF-')], orientacoes_operador=orientacoes)
    bloco = json.loads(p['input'][0]['content'][0]['text'])
    assert bloco['orientacoes_operador'] == orientacoes
    assert 'nunca autorizam inventar medidas' in p['instructions']


def test_zip_valido_e_rejeicoes_seguranca(monkeypatch):
    import io, zipfile
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from reportlab.pdfgen import canvas
    from app.agente_ia import router as modulo

    def pdf_bytes(texto):
        buf = io.BytesIO()
        c = canvas.Canvas(buf)
        c.drawString(72, 720, texto)
        c.showPage()
        c.save()
        return buf.getvalue()

    monkeypatch.setenv('AGENTE_IA_HABILITADO', 'true')
    app = FastAPI()
    app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user] = lambda: {'id': 'teste'}

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, 'w') as zf:
        zf.writestr('lote/peca1.pdf', pdf_bytes('PECA 01'))
        zf.writestr('lote/peca2.pdf', pdf_bytes('PECA 02'))
        zf.writestr('__MACOSX/._peca1.pdf', b'junk')
        zf.writestr('lote/contorno.dxf', b'0\nEOF\n')

    bad_path_buf = io.BytesIO()
    with zipfile.ZipFile(bad_path_buf, 'w') as zf:
        zf.writestr('../escape.pdf', b'%PDF-1.4')

    empty_pdf_buf = io.BytesIO()
    with zipfile.ZipFile(empty_pdf_buf, 'w') as zf:
        zf.writestr('somente.txt', b'sem pdf')

    with TestClient(app) as client:
        r = client.post('/conferir-pdfs', data={'usar_ocr': 'false'},
                        files={'arquivos': ('desenhos.zip', zip_buf.getvalue(), 'application/zip')})
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body['arquivos']) == 2
        assert body['arquivos_ignorados_zip'] == ['contorno.dxf']

        r_bad = client.post('/conferir-pdfs', files={'arquivos': ('bad.zip', b'nao-e-zip', 'application/zip')})
        assert r_bad.status_code == 400

        r_trav = client.post('/conferir-pdfs', files={'arquivos': ('trav.zip', bad_path_buf.getvalue(), 'application/zip')})
        assert r_trav.status_code == 400

        r_empty = client.post('/conferir-pdfs', files={'arquivos': ('empty.zip', empty_pdf_buf.getvalue(), 'application/zip')})
        assert r_empty.status_code == 400
