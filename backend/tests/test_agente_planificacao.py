import math
import pytest
from app.agente_ia.regras import GeometriaChapa, avaliar_blank

def dados(**kw):
    return GeometriaChapa(**(dict(tipo='dobrada',blank_retangular=True,largura_blank_mm=None,
        comprimento_blank_mm=None,evidencia_blank='Seção A: trechos entre tangências',
        perfil_simples=True,largura_constante_mm=100.,trechos_tangentes_mm=[50.,40.],
        dobras=[dict(angulo_dobra_graus=90.,raio_interno_mm=3.,evidencia='Seção A, R3 e 90 graus')],
        fator_k=.4,evidencia_fator_k='Tabela de dobra confirmada para esta condição')|kw))

def test_desdobrar():
    r=avaliar_blank(dados(),2.)
    assert r['status']=='conferir'
    assert r['largura_mm']==100.
    assert r['comprimento_mm']==pytest.approx(90+math.pi/2*3.8)

@pytest.mark.parametrize('kw',[{'fator_k':None},{'evidencia_fator_k':''},{'perfil_simples':False},
 {'trechos_tangentes_mm':[90.]},{'blank_retangular':False},{'tipo':'conjunto'}])
def test_faltantes(kw):
    assert avaliar_blank(dados(**kw),2.)['status']=='pendente'

def test_cota_explicita():
    r=avaliar_blank(dados(largura_blank_mm=100.,comprimento_blank_mm=96.,fator_k=None),2.)
    assert r['origem']=='cota_explicita' and r['comprimento_mm']==96.

def test_nao_presume_dimensao_final():
    assert avaliar_blank(None,2.)['status']=='pendente'
