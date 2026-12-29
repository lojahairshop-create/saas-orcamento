"""Avaliações do contrato de engenharia com casos sintéticos, sem chamadas pagas."""
import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from app.agente_ia.chat_orcamentista import (
    ComponenteMPChat, ItemOrcamentoChat, RespostaEstruturadaChatFF,
    _montar_contexto_sistema, _schema_openai_estrito, consolidar_calculo_ff,
)
from app.agente_ia.qualidade_orcamentista import BaseCustoMPChat,EvidenciaTecnicaChat,avaliar_item,VERSAO_POLITICA


def componente(**base):
    dados=dict(quantidade_lote=2.75,preco_unitario_reais=20,unidade='kg',origem='operador',compatibilidade='exata',referencia='Operador informou preço por kg para o material especificado.')
    dados.update(base)
    return ComponenteMPChat(especificacao='Material sintético de ensaio',formato_comercial='chapa',consumo_bruto='Consumo bruto do lote',
        preco_unitario_pesquisado='Referência sintética',fonte_preco='Informação do operador',custo_lote_reais=99999,base_custo=dados)


def item(**kw):
    dados=dict(codigo='AV-001',descricao_limpa='Item sintético',dimensao_exibicao='120 X 200',quantidade=10,
        material_principal='INOX 304',espessura_mm=5,largura_blank_mm=120,comprimento_blank_mm=200,
        aproveitamento_e_perdas='Rateio de estoque informado para o ensaio',componentes_mp=[componente()],processos=[],
        demais_custos_lote_reais=0,demais_custos_detalhe='')
    dados.update(kw)
    return ItemOrcamentoChat(**dados)


def resposta(it):
    return RespostaEstruturadaChatFF(resposta_chat='Ensaio',gerar_ou_atualizar_orcamento=True,cliente_nome='Cliente sintético',
        condicao_pagamento='',prazo_entrega='',reserva_tecnica_pct=5,lucro_pct=35,impostos_pct=32,divergencias_tecnicas=[],itens=[it])


def evidencia(campo,origem='desenho'):
    return dict(campo=campo,valor='Informação sintética cotada',origem=origem,arquivo='sintetico.pdf',pagina=1,localizacao='Vista frontal / tabela de materiais')


CASOS=json.loads((Path(__file__).parent/'fixtures/casos_orcamentista.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('caso',CASOS,ids=lambda c:c['id'])
def test_casos_de_completude_sem_impor_chapa_a_conjuntos(caso):
    leitura=dict(tipo_peca=caso['tipo_peca'],origem_blank=caso['origem_blank'],pendencias=[],
        evidencias=[evidencia(c) for c in caso['campos_com_evidencia']])
    it=item(**{k:caso[k] for k in ('espessura_mm','largura_blank_mm','comprimento_blank_mm')},leitura_tecnica=leitura)
    avisos=avaliar_item(it)
    assert len(avisos)==len(caso['avisos_esperados'])
    for esperado in caso['avisos_esperados']:assert any(esperado in a for a in avisos)


def test_mp_calculada_pelo_servidor_sem_confiar_na_soma_da_ia_ou_multiplicar_lote_duas_vezes():
    it=item(componentes_mp=[componente(quantidade_lote=3,preco_unitario_reais=12.5)])
    assert it.componentes_mp[0].custo_lote_reais==37.5
    payload,memoria=consolidar_calculo_ff(resposta(it))
    assert memoria['totais']['custo_mp']==37.5
    assert memoria['totais']['preco_venda_total']==round(37.5*1.05*1.35/.68,2)
    assert payload['itens'][0]['source_metadata']['componentes_mp'][0]['base_custo']['quantidade_lote']==3


def test_preco_editado_na_base_e_recalculado_na_consolidacao():
    it=item()
    it.componentes_mp[0].base_custo.preco_unitario_reais=30
    _,memoria=consolidar_calculo_ff(resposta(it))
    assert memoria['totais']['custo_mp']==82.5


@pytest.mark.parametrize('campo,valor',[
    ('quantidade_lote',0),('quantidade_lote',float('inf')),('preco_unitario_reais',-1),('preco_unitario_reais',float('nan')),
])
def test_base_numerica_invalida_e_rejeitada(campo,valor):
    with pytest.raises(ValidationError):componente(**{campo:valor})


def test_overflow_nao_vira_custo_zero():
    with pytest.raises(ValidationError):componente(quantidade_lote=1e308,preco_unitario_reais=1e308)


def test_preco_pendente_nao_pode_ser_positivo():
    with pytest.raises(ValidationError):componente(origem='pendente',preco_unitario_reais=5)


def test_cliente_fornece_material_zero_nao_e_confundido_com_falta_de_cotacao():
    it=item(componentes_mp=[componente(origem='fornecido_cliente',preco_unitario_reais=0)])
    payload,memoria=consolidar_calculo_ff(resposta(it))
    assert payload['itens'][0]['source_metadata']['avisos_revisao_tecnica_ff']==[]
    assert memoria['totais']['custo_mp']==0


def test_preco_aproximado_e_cotacao_pendente_ficam_na_memoria_e_no_item():
    it=item(leitura_tecnica=dict(tipo_peca='conjunto',origem_blank='nao_aplicavel',pendencias=['Confirmar retenção do pino.'],
        evidencias=[evidencia(c) for c in ('material','dimensoes','componentes')]),
        componentes_mp=[componente(origem='estimativa',compatibilidade='aproximada'),componente(origem='pendente',preco_unitario_reais=0)])
    payload,memoria=consolidar_calculo_ff(resposta(it))
    meta=payload['itens'][0]['source_metadata']
    assert meta['versao_politica_orcamentista']==VERSAO_POLITICA
    assert meta['leitura_tecnica_ff']['tipo_peca']=='conjunto'
    for trecho in ('custo estimado','referência de custo aproximada','cotação pendente','Confirmar retenção'):
        assert any(trecho in a for a in meta['avisos_revisao_tecnica_ff'])
        assert any(trecho in a for a in memoria['divergencias_tecnicas'])


def test_estimativa_nao_e_evidencia_confirmada_e_pesquisa_exige_fonte():
    it=item(leitura_tecnica=dict(tipo_peca='conjunto',origem_blank='nao_aplicavel',pendencias=[],
        evidencias=[evidencia(c,'estimativa') for c in ('material','dimensoes','componentes')]),
        componentes_mp=[componente(origem='pesquisa',referencia='Página de categoria sem URL')])
    avisos=avaliar_item(it)
    assert any('material ausente ou apenas estimada' in a for a in avisos)
    assert any('URL direta válida' in a for a in avisos)


def test_url_exata_nao_e_tratada_como_confirmacao_independente_de_preco():
    it=item(leitura_tecnica=dict(tipo_peca='conjunto',origem_blank='nao_aplicavel',pendencias=[],
        evidencias=[evidencia(c) for c in ('material','dimensoes','componentes')]),
        componentes_mp=[componente(origem='pesquisa',compatibilidade='exata',referencia='https://fornecedor.example/produto')])
    payload,memoria=consolidar_calculo_ff(resposta(it))
    assert any('preço web ainda não confirmado' in a for a in payload['itens'][0]['source_metadata']['avisos_revisao_tecnica_ff'])
    assert any('preço web ainda não confirmado' in a for a in memoria['divergencias_tecnicas'])


def test_evidencia_localizada_obrigatoria_para_cota_de_desenho():
    for patch in ({'arquivo':None},{'pagina':None},{'pagina':0},{'localizacao':' '}):
        with pytest.raises(ValidationError):EvidenciaTecnicaChat(**{**evidencia('espessura'),**patch})
    EvidenciaTecnicaChat(campo='quantidade',valor='10 unidades',origem='solicitacao',arquivo=None,pagina=None,localizacao='Mensagem do operador')


def test_estados_legados_continuam_legiveis_sem_reprecificar():
    it=item(componentes_mp=[dict(especificacao='Chapa',formato_comercial='chapa',consumo_bruto='Legado',preco_unitario_pesquisado='Legado',fonte_preco='Legado',custo_lote_reais=71.23)])
    entrada=resposta(it).model_dump()
    entrada['itens'][0].pop('leitura_tecnica')
    entrada['itens'][0]['componentes_mp'][0].pop('base_custo')
    legado=RespostaEstruturadaChatFF.model_validate(entrada)
    _,memoria=consolidar_calculo_ff(legado)
    assert memoria['totais']['custo_mp']==71.23


def test_schema_estrito_e_politica_persistem_com_prompt_customizado():
    schema=_schema_openai_estrito()
    def conferir(no):
        if isinstance(no,dict):
            assert 'default' not in no
            if no.get('type')=='object':
                assert no['additionalProperties'] is False
                assert set(no['required'])==set(no['properties'])
            for v in no.values():conferir(v)
        elif isinstance(no,list):
            for v in no:conferir(v)
    conferir(schema)
    contexto=_montar_contexto_sistema('Condição específica da empresa.',{},[],None)
    assert 'Condição específica da empresa.' in contexto
    assert VERSAO_POLITICA in contexto
    assert 'quantidade_lote×preco_unitario_reais' in contexto


def test_memoria_leva_contexto_e_nao_so_instrucao_para_a_proxima_leitura():
    regra=dict(titulo='Tempo medido',categoria='tempo',instrucao='Execução de 2 minutos por unidade.',
        contexto='Somente máquina X com fixação Y e revisão aprovada.',material='INOX 304',espessura_mm=5)
    contexto=_montar_contexto_sistema('Prompt da empresa',{},[regra],None)
    assert 'máquina X com fixação Y' in contexto
    assert 'INOX 304' in contexto and 'espessura_mm' in contexto
    assert 'não generalize uma referência específica' in contexto
