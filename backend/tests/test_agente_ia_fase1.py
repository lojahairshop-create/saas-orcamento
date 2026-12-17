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
