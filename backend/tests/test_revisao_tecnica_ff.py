"""Ressalvas técnicas acompanham o item salvo e os documentos sem mudar a conta."""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader
from test_chat_ff_calibracao_tempos import extracao, operacao
from app.agente_ia.chat_orcamentista import consolidar_calculo_ff


def render(avisos, interno=False):
    env=Environment(loader=FileSystemLoader(Path(__file__).parents[1]/'app/pdf/templates'))
    return env.get_template('_revisao_tecnica.html').render(
        orcamento={'itens':[{'source_metadata':{'avisos_revisao_tecnica_ff':avisos}}]*2},
        revisao_interna=interno)


def test_ressalvas_persistidas_sem_alterar_custos_e_tempos():
    base=extracao([operacao('SERRA',5,120)])
    anterior, memoria=consolidar_calculo_ff(base)
    base.divergencias_tecnicas=['Conferir especificação do fornecedor.']*2
    atual, nova_memoria=consolidar_calculo_ff(base)
    assert nova_memoria['totais']==memoria['totais']
    for antes,depois in zip(anterior['itens'],atual['itens']):
        assert depois['source_metadata'].pop('avisos_revisao_tecnica_ff')==['Conferir especificação do fornecedor.']
        antes['source_metadata'].pop('avisos_revisao_tecnica_ff')
        assert antes==depois


def test_componente_zerado_recebe_ressalva_sem_preco_inventado():
    base=extracao([operacao('SERRA',5,120)])
    base.itens[0].componentes_mp[0].custo_lote_reais=0
    payload, memoria=consolidar_calculo_ff(base)
    meta=payload['itens'][0]['source_metadata']
    assert len(meta['avisos_revisao_tecnica_ff'])==1
    assert 'custo zerado' in meta['avisos_revisao_tecnica_ff'][0]
    assert memoria['itens'][0]['componentes_mp'][0]['custo_lote']==0


def test_comercial_nao_publica_avisos_de_revisao_interna():
    html=render(['Cotação interna pendente.'])
    assert 'ESTIMATIVA EM REVISÃO' not in html
    assert 'Cotação interna pendente.' not in html


def test_relatorio_deduplica_e_escapa_evidencia_externa():
    html=render(['<script>evidencia</script>'],True)
    assert html.count('&lt;script&gt;evidencia&lt;/script&gt;')==1
    assert '<script>' not in html


def test_documentos_sem_ressalvas_nao_recebem_aviso():
    for valor in (None,[],{},'entrada inválida'):
        assert 'ESTIMATIVA EM REVISÃO' not in render(valor)


def test_checkbox_ff_oculta_apenas_processos_e_nao_exibe_espessura_artificial():
    from datetime import datetime
    from app.orcamentos.schemas import OrcamentoResponse,ItemCalculadoResponse
    from app.pdf.generator import fmt_br,fmt_dim
    env=Environment(loader=FileSystemLoader(Path(__file__).parents[1]/'app/pdf/templates'))
    item=ItemCalculadoResponse(descricao='CONJUNTO DE ENSAIO',material='INOX',tipo_material='INOX AISI 304',
        espessura=1,tempo_corte=2,preco_total=120,preco_unitario_com_imp=120,
        operacoes=[dict(nome='SOLDA TIG',tempo_min=4,custo_hora=180)],
        source_metadata=dict(ocultar_detalhes_pdf_comercial=True,dimensao_exibicao='Ø 26,67 X 1060'))
    orc=OrcamentoResponse(id='teste',cliente=dict(nome='Cliente',estado='SP'),itens=[item],total_preco=120)
    contexto=dict(orcamento=orc,configs_globais={},logo_default_b64='',fmt=fmt_br,fmt_dim=fmt_dim,datetime=datetime)
    marcado=env.get_template('orcamento.html').render(**contexto,exibir_processos=True)
    desmarcado=env.get_template('orcamento.html').render(**contexto,exibir_processos=False)
    for texto in ('CONJUNTO DE ENSAIO','INOX AISI 304','Ø 26,67 X 1060','120,00'):
        assert texto in marcado and texto in desmarcado
    assert 'Processos:' in marcado and 'Solda Tig' in marcado
    assert 'Processos:' not in desmarcado and 'Solda Tig' not in desmarcado
    assert '1mm' not in marcado and '1mm' not in desmarcado
