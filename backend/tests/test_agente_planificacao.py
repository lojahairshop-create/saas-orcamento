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


def externas(**kw):
    return dados(**(dict(trechos_tangentes_mm=[], abas_externas_mm=[50.,40.],
                        evidencia_abas_externas='Seção B: abas até o vértice virtual') | kw))


def test_uma_dobra_cotas_externas():
    r = avaliar_blank(externas(), 2.)
    assert r['origem'] == 'desenvolvimento_abas_externas'
    assert r['status'] == 'conferir'
    assert r['recuo_externo_mm'] == pytest.approx(5.)
    assert r['deducao_dobra_mm'] == pytest.approx(10-math.pi/2*3.8)
    assert r['comprimento_mm'] == pytest.approx(80+math.pi/2*3.8)


def test_cotas_externas_angulo_nao_reto():
    r = avaliar_blank(externas(dobras=[dict(angulo_dobra_graus=60., raio_interno_mm=3., evidencia='Seção 60 graus')]),2.)
    assert r['comprimento_mm'] == pytest.approx(90-10*math.tan(math.pi/6)+math.pi/3*3.8)


@pytest.mark.parametrize('kw',[
    {'abas_externas_mm':[2.,40.]},
    {'abas_externas_mm':[50.]},
    {'evidencia_abas_externas':''},
    {'trechos_tangentes_mm':[30.,30.]},
    {'fator_k':None},
    {'dobras':[dict(angulo_dobra_graus=90.,raio_interno_mm=3.,evidencia='Seção')]*2},
])
def test_abas_externas_ambiguas_ou_incompativeis(kw):
    assert avaliar_blank(externas(**kw),2.)['status']=='pendente'


def test_duas_representacoes_consistentes():
    assert avaliar_blank(externas(trechos_tangentes_mm=[45.,35.]),2.)['status']=='conferir'
