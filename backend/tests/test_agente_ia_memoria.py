import pytest
from pydantic import ValidationError
from app.agente_ia.memoria import Correcao, para_registro, referencias_item, chaves_item


def correcao(**kwargs):
    data = dict(escopo='peca', campo='tempo', codigo='P-01', revisao='A', material='INOX 304',
                espessura_mm=3.0, anterior='15 min', corrigido='25 min', motivo='Tempo medido em lote.')
    return Correcao(**(data | kwargs))


def item(**kwargs):
    return {'codigo': 'P-01', 'desenho': dict(revisao='A', material='INOX 304', espessura_mm=3.0) | kwargs}


def registro(usuario='u1', **kwargs):
    return para_registro(correcao(**kwargs), usuario) | {'ativo': True}


def test_memoria_exata():
    r = registro()
    assert referencias_item(item(), [r], 'u1') == [r]


@pytest.mark.parametrize('dif', [{'revisao':'B'}, {'espessura_mm':4}, {'material':'A36'}])
def test_contexto_distinto(dif):
    assert referencias_item(item(**dif), [registro()], 'u1') == []


def test_escopo_referencia_e_prioridade():
    exato, ref = registro(), registro(escopo='referencia')
    assert referencias_item(item(), [ref, exato], 'u1') == [exato, ref]
    assert referencias_item(item(revisao='B'), [exato, ref], 'u1') == [ref]


def test_pontual_nao_reutiliza():
    assert not referencias_item(item(), [registro(escopo='pontual')], 'u1')


def test_usuario_isolado_e_registro_revogado():
    assert not referencias_item(item(), [registro(usuario='u2'), registro() | {'ativo':False}], 'u1')


@pytest.mark.parametrize('campo', ['material','espessura','quantidade'])
def test_requisito_tecnico_nao_vira_regra(campo):
    with pytest.raises(ValidationError): correcao(campo=campo)
    assert correcao(escopo='pontual', campo=campo)


def test_revisao_obrigatoria():
    with pytest.raises(ValidationError): correcao(revisao=None)


def test_motivo_e_correcao_obrigatorios():
    with pytest.raises(ValidationError): correcao(motivo=' ')
    with pytest.raises(ValidationError): correcao(corrigido='15 min')


def test_contexto_incompleto_nao_busca():
    assert chaves_item(item(material=None)) == []
