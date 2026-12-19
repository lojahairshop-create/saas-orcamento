import pytest
from fastapi import HTTPException
from app.orcamentos.nesting_review import calculate_review
from app.calculo.engine import CalculoEngine, calcular_custo_mp


def item(**overrides):
    return dict(descricao='P',material='AÇO CARBONO',tipo_material='S 1020',espessura=3.0,
                largura=1000.0,comprimento=1890.0,quantidade=1,chapa_l=1000.0,chapa_c=2000.0,
                preco_kg=10.0,beneficiamento=False,origem_material='chapa_inteira',perimetro=0.0,
                operacoes=[],margem_lucro=.30,taxa_comissao=.03) | overrides


cfg=dict(estado='SP',tipo_venda='pecas',ipi_rate=.05,custos_operacao={},usar_nesting_2d=False)


def layout(*placements):
    return [dict(dimensao=[1000.0,2000.0],nesting_result=dict(pecas_posicionadas=list(placements)))]


def p(id,y,w,h):
    return dict(id=id,x=0,y=y,w=w,h=h,rotacionado=False)


def test_integracao_e_fingerprint():
    items=[item()]
    r=calculate_review(items,cfg,'inteligente',layout(p(0,0,1000,1890)))
    esperado=calcular_custo_mp(3*1000*2000*CalculoEngine().get_densidade('AÇO CARBONO')/1000000,10,.05)
    assert r['total_custo_mp']==pytest.approx(esperado)
    assert r['bins_utilizados'][0]['analise_cobranca']['decisao']=='chapa_inteira'
    assert calculate_review(items,cfg,'inteligente',r['bins_utilizados'])['fingerprint']==r['fingerprint']


def test_rateio_sem_duplicacao():
    items=[item(comprimento=900),item(comprimento=990)]
    r=calculate_review(items,cfg,'inteligente',layout(p(0,0,1000,900),p(1,905,1000,990)))
    assert sum(i['custo_mp'] for i in r['items_calculados'])==pytest.approx(r['bins_utilizados'][0]['analise_cobranca']['custo_mp_chapa'])
    assert r['bins_utilizados'][0]['analise_cobranca']['percentual_cobrado']==100


def test_material_cliente_sem_mp():
    r=calculate_review([item(origem_material='cliente',preco_kg=0)],cfg,'inteligente',layout(p(0,0,1000,1890)))
    assert r['total_custo_mp']==0
    assert r['bins_utilizados'][0]['analise_cobranca']['decisao']=='material_cliente'


def test_nao_mistura_graus():
    with pytest.raises(HTTPException):
        calculate_review([item(comprimento=900),item(comprimento=990,tipo_material='A36')],cfg,'inteligente',layout(p(0,0,1000,900),p(1,905,1000,990)))


def test_preco_ausente_bloqueado():
    with pytest.raises(HTTPException):
        calculate_review([item(preco_kg=0)],cfg,'inteligente',layout(p(0,0,1000,1890)))
