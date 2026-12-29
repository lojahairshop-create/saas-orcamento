"""Regressão de cabeçalhos OCR: não são código nem descrição de peça."""
import pytest
from app.agente_ia.extracao_local import _extrair_codigo_e_descricao


@pytest.mark.parametrize('texto', [
    'ÁREA DE ESTAMPAGEM CÓDIGO\nGRAVAR A LASER',
    'ÁREA DE ESTAMPAGEM CODIGO\nCORTE LASER',
    'CÓDIGO\nMATERIAL\nAISI 304',
])
def test_codigo_numerico_do_arquivo_nao_vira_palavra_do_carimbo(texto):
    codigo, _, _ = _extrair_codigo_e_descricao('735740069349.pdf', texto)
    assert codigo == '735740069349'


@pytest.mark.parametrize('texto', [
    'DESCRIÇÃO\n\nDATA\n\nDESENHISTA',
    'DESCRIÇÃO\nAPROVADO\n03/12/2026',
    'DESCRIÇÃO DO MATERIAL\nDimnat.\nQta',
])
def test_cabecalho_nao_vira_descricao(texto):
    _, descricao, _ = _extrair_codigo_e_descricao('PECA-42.pdf', texto)
    assert descricao == 'Peça PECA-42'


def test_rotulos_validos_ainda_identificam_item_e_cliente():
    codigo, descricao, cliente = _extrair_codigo_e_descricao(
        'anexo.pdf', 'CÓD.: AB-123\nDESCRIÇÃO: Suporte lateral\nCLIENTE: Indústria Alfa')
    assert (codigo, descricao, cliente) == ('AB-123', 'Suporte lateral', 'Indústria Alfa')


def test_cabecalho_invalido_nao_impede_proximo_rotulo_valido():
    codigo, descricao, _ = _extrair_codigo_e_descricao(
        '735740069349.pdf', 'CODIGO\nGRAVAR\nDESENHO Nº: 735740069349\n'
        'DESCRIÇÃO\nDATA\nDESCRIÇÃO: Suporte com pinos')
    assert (codigo, descricao) == ('735740069349', 'Suporte com pinos')
