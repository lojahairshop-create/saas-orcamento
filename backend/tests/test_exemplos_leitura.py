"""Regressão dos exemplos no contrato real; não mede acurácia de visão do modelo."""
import pytest
from app.agente_ia.exemplos_leitura import EXEMPLOS_INTERPRETACAO, bloco_exemplos
from app.agente_ia.chat_orcamentista import _montar_contexto_sistema, consolidar_calculo_ff
from app.agente_ia.qualidade_orcamentista import POLITICA_LEITURA, avaliar_item
from test_politica_orcamentista import item, componente, resposta


@pytest.mark.parametrize('caso', EXEMPLOS_INTERPRETACAO, ids=lambda c: c['id'])
def test_exemplos_sao_compativeis_com_contrato_sem_inventar_custo(caso):
    evidencia = dict(campo='dimensoes', valor='Cotas fictícias do caso de ensaio', origem='desenho',
                     arquivo='exemplo_sintetico.pdf', pagina=1, localizacao='Exemplo sintético')
    operador = caso['id'] == 'eixo_material_operador'
    material = dict(campo='material', valor=caso['saida_parcial']['material_principal'],
                    origem='solicitacao' if operador else 'desenho',
                    arquivo=None if operador else 'exemplo_sintetico.pdf',
                    pagina=None if operador else 1,
                    localizacao='Confirmação do operador para EX-A' if operador else 'Carimbo fictício')
    it = item(**caso['saida_parcial'],
        leitura_tecnica=dict(tipo_peca=caso['tipo_peca'], origem_blank=caso['origem_blank'],
                             evidencias=[evidencia, material], pendencias=['Cotação de fabricação não informada neste exemplo.']),
        componentes_mp=[componente(origem='pendente', preco_unitario_reais=0, compatibilidade='nao_verificada')])
    payload, memoria = consolidar_calculo_ff(resposta(it))
    assert memoria['totais']['custo_mp'] == 0
    salvo = payload['itens'][0]['source_metadata']['leitura_tecnica_ff']
    assert salvo['tipo_peca'] == caso['tipo_peca']
    assert salvo['origem_blank'] == caso['origem_blank']
    assert any('cotação pendente' in aviso for aviso in avaliar_item(it))
    if caso['id'] == 'eixo_material_vazio':
        assert payload['itens'][0]['material'] == 'NÃO ESPECIFICADO'
    if caso['id'] == 'eixo_material_operador':
        assert payload['itens'][0]['material'] == 'AÇO CARBONO'
        assert 'SAE' not in it.material_principal
        assert salvo['evidencias'][1]['origem'] == 'solicitacao'
        assert salvo['evidencias'][1]['arquivo'] is None


def test_prompt_personalizado_preserva_demonstracoes_e_orientacao_da_empresa():
    orientacao = dict(titulo='EX-A', categoria='material', instrucao='Aço carbono somente para EX-A.',
                     contexto='Confirmação do operador, não aplicável a EX-B.', material='AÇO CARBONO', espessura_mm=None)
    contexto = _montar_contexto_sistema('Condição comercial da empresa.', {}, [orientacao], None)
    assert bloco_exemplos() in contexto
    assert bloco_exemplos() in POLITICA_LEITURA
    assert 'Condição comercial da empresa.' in contexto
    assert 'não aplicável a EX-B' in contexto
    assert 'nunca copie medidas' in contexto
