import pytest
from app.calculo.cobranca_inteligente import avaliar_chapa


def p(x,y,w,h,id=0):
    return dict(x=x,y=y,w=w,h=h,id=id)


def test_exemplo_ff():
    r=avaliar_chapa([1000,2000],[p(0,0,1000,1890)])
    assert r['decisao']=='chapa_inteira'
    assert r['area_cobrada_mm2']==2000000
    assert r['percentual_cobrado']==100


def test_retalho_grande():
    r=avaliar_chapa([1000,2000],[p(0,0,1000,1000)])
    assert r['area_credito_mm2']==995000
    assert r['area_cobrada_mm2']==1005000


def test_faixas_nao_duplicadas():
    r=avaliar_chapa([1000,2000],[p(300,400,300,500)])
    ret=r['retalhos_candidatos']
    assert r['area_credito_mm2']<=2000000-310*510
    for i,a in enumerate(ret):
        for b in ret[i+1:]:
            assert not (a['x']<b['x']+b['largura'] and b['x']<a['x']+a['largura'] and
                        a['y']<b['y']+b['comprimento'] and b['y']<a['y']+a['comprimento'])


def test_duas_pecas_mesma_chapa():
    r=avaliar_chapa([1000,2000],[p(0,0,1000,900),p(0,905,1000,990,1)])
    assert r['area_cobrada_mm2']==2000000


@pytest.mark.parametrize('pecas', [[],[p(0,0,1001,1890)],[p(-1,0,10,10)],[p(0,0,float('nan'),10)]])
def test_arranjo_invalido(pecas):
    with pytest.raises(ValueError): avaliar_chapa([1000,2000],pecas)
