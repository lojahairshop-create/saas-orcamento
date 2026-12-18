import pytest
from pydantic import ValidationError
from app.agente_ia.chat import ChatRequest, Resposta, Proposta, validar_propostas, interpretar, payload

def ctx():
    return ChatRequest(mensagem='Aumente P1 para 20',linhas=[dict(codigo='P1',quantidade=10,
        material='INOX 304',espessura=3.,cliente=False,setup=10.,
        operacoes=[dict(nome='DOBRA',tempo=2.,base='unitario')])],margem_pct=35.,autorizacao=True)

def proposta(**kw):
    return Proposta(**(dict(codigo='P1',campo='quantidade',operacao=None,numero=20.,booleano=None,base=None)|kw))

def resposta(*ps):
    return Resposta(resposta='Proposta',propostas=list(ps))

def test_quantidade():
    c=ctx()
    r=validar_propostas(c,resposta(proposta()))
    assert r['propostas'][0]['anterior']==10 and c.linhas[0].quantidade==10

@pytest.mark.parametrize('kwargs',[dict(codigo='P2'),dict(numero=1.5),dict(numero=0.),dict(numero=501.),dict(booleano=True)])
def test_quantidade_invalida(kwargs):
    with pytest.raises(ValueError): validar_propostas(ctx(),resposta(proposta(**kwargs)))

def test_tempo():
    r=validar_propostas(ctx(),resposta(proposta(campo='tempo_operacao',operacao='DOBRA',numero=30.,base='lote')))
    assert r['propostas'][0]['anterior']=={'tempo':2.,'base':'unitario'}

def test_operacao_ausente():
    with pytest.raises(ValueError): validar_propostas(ctx(),resposta(proposta(campo='tempo_operacao',operacao='SOLDA',base='lote')))

def test_material_cliente():
    r=validar_propostas(ctx(),resposta(proposta(campo='material_cliente',numero=None,booleano=True)))
    assert r['propostas'][0]['anterior'] is False

def test_margem():
    assert validar_propostas(ctx(),resposta(proposta(campo='margem_pct',codigo=None)))['propostas'][0]['anterior']==35

def test_duplicado():
    with pytest.raises(ValueError): validar_propostas(ctx(),resposta(proposta(),proposta()))

def test_sem_mudanca_tecnica():
    with pytest.raises(ValidationError): proposta(campo='espessura')

def test_provedor_incompleto():
    with pytest.raises(ValueError): interpretar({'status':'incomplete'},ctx())

def test_payload_sem_ferramentas():
    p=payload('modelo-teste',ctx())
    assert p['store'] is False and 'tools' not in p and p['text']['format']['strict']

def test_resposta_vazia():
    assert validar_propostas(ctx(),resposta())['propostas']==[]
