import pytest
from app.agente_ia.roteiro import OperacaoConferida, preparar_operacoes


def op(nome='DOBRA', tempo=12., base='unitario'):
    return OperacaoConferida(nome=nome,tempo_min=tempo,base=base)


def cat():
    return [dict(operacao='DOBRA',custo_hora=100),dict(operacao='SOLDA',custo_hora=180),
            dict(operacao='USINAGEM INTERNA',custo_hora=180)]


def test_unitario_e_lote():
    ops, fontes=preparar_operacoes([op(),op('SOLDA',30.,'lote')],10,cat())
    assert ops[0]['tempo_min']==12 and ops[1]['tempo_min']==3
    assert fontes[0]['custo_lote']==200 and fontes[1]['custo_lote']==90


@pytest.mark.parametrize('nome',['CORTE LASER','SET-UP','SETUP','INEXISTENTE'])
def test_nao_duplica_nem_inventa_custo(nome):
    with pytest.raises(ValueError): preparar_operacoes([op(nome)],10,cat())


def test_duplicata_normalizada():
    with pytest.raises(ValueError): preparar_operacoes([op(),op(' dobra ')],10,cat())


def test_alias_usinagem():
    with pytest.raises(ValueError): preparar_operacoes([op('USINAGEM'),op('USINAGEM INTERNA')],10,cat())


def test_custo_ausente():
    with pytest.raises(ValueError): preparar_operacoes([op()],10,[dict(operacao='DOBRA',custo_hora=0)])


def test_sem_operacoes():
    assert preparar_operacoes([],1,cat())==([],[])
