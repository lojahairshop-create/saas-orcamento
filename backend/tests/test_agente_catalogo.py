import pytest
from app.agente_ia.catalogo import candidatos, preparar, Simulacao


class Engine:
    def get_densidade(self, material):
        return 7.86


def entrada(**kw):
    p=dict(codigo='P1',descricao='Chapa',material_desenho='INOX A 304',material_id='m1',chapa_id='c1',
           espessura=3.,largura=100.,comprimento=200.,quantidade=10,perimetro=600.,entradas=1,setup_lote_min=20.,
           desenho_conferido=True,chapa_plana_somente_laser=True,preco_chapa_conferido=True)
    return Simulacao(itens=[p|kw],estado='SP',margem=.35,ipi=.05,comissao=.03)


def cat():
    return dict(materiais=[dict(id='m1',nome='INOX',tipo='A 304',preco_kg=30,densidade=7.86)],
                chapas=[dict(id='c1',largura=1000,comprimento=2000)],
                laser=[dict(id='l1',material='INOX',espessura=3,avanco=3000,peck=.2)],
                custos=[dict(operacao='CORTE LASER',custo_hora=350),dict(operacao='SET-UP',custo_hora=100)])


def test_cadastro_e_setup():
    items,cfg,src=preparar(entrada(),cat(),Engine())
    assert items[0]['preco_kg']==30 and items[0]['operacoes'][0]['tempo_min']==2
    assert cfg['parametros_laser']['INOX'][3]==(3000,.2)
    assert src[0]['setup_lote_min']==20


def test_material_cliente():
    items,_,_=preparar(entrada(material_cliente=True),cat(),Engine())
    assert items[0]['preco_kg']==0 and items[0]['beneficiamento']


@pytest.mark.parametrize('campo,valor',[('material_desenho','INOX 316'),('espessura',4.),('perimetro',599.),('material_id','inexistente')])
def test_nao_inventa(campo,valor):
    with pytest.raises(ValueError): preparar(entrada(**{campo:valor}),cat(),Engine())


def test_sem_custo_laser():
    c=cat(); c['custos']=[]
    with pytest.raises(ValueError): preparar(entrada(),c,Engine())


def test_densidade_divergente():
    c=cat();c['materiais'][0]['densidade']=8.
    with pytest.raises(ValueError): preparar(entrada(),c,Engine())


def test_tipo_generico_nao_seleciona_liga():
    assert candidatos('INOX',cat()['materiais'])==[]


def test_operacoes_adicionais():
    pedido=entrada(blank_retangular_conferido=True,operacoes=[dict(nome='DOBRA',tempo_min=2.,base='unitario'),
        dict(nome='SOLDA',tempo_min=30.,base='lote')])
    c=cat(); c['custos'] += [dict(operacao='DOBRA',custo_hora=100),dict(operacao='SOLDA',custo_hora=180)]
    items,_,fontes=preparar(pedido,c,Engine())
    assert [o['nome'] for o in items[0]['operacoes']]==['SET-UP','DOBRA','SOLDA']
    assert items[0]['operacoes'][2]['tempo_min']==3.
    assert fontes[0]['operacoes'][1]['custo_lote']==90


def test_operacao_sem_blank_confirmado():
    with pytest.raises(ValueError):
        preparar(entrada(operacoes=[dict(nome='DOBRA',tempo_min=2.,base='unitario')]),cat(),Engine())
