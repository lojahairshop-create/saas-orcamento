"""Testes da Etapa C — Planificação avançada (múltiplas dobras, tabela calibrada e recortes/furos)."""
import math
import pytest

from app.agente_ia.regras import GeometriaChapa, avaliar_blank
from app.agente_ia.router import DobraParametrizada, GeometriaPlanificacao
from app.calculo.planificacao import CondicaoDobra, RecorteFuroBlank, TabelaDobra


def _geom_u(**kw):
    base = dict(
        tipo='dobrada',
        blank_retangular=True,
        largura_blank_mm=None,
        comprimento_blank_mm=None,
        evidencia_blank='Perfil U seção A-A',
        perfil_simples=True,
        largura_constante_mm=200.0,
        trechos_tangentes_mm=[],
        abas_externas_mm=[40.0, 100.0, 40.0],
        evidencia_abas_externas='Abas externas 40 / 100 / 40 até vértices virtuais',
        dobras=[
            DobraParametrizada(angulo_dobra_graus=90.0, raio_interno_mm=3.0, direcao='cima', evidencia='Dobra 1 90° R3'),
            DobraParametrizada(angulo_dobra_graus=90.0, raio_interno_mm=3.0, direcao='cima', evidencia='Dobra 2 90° R3'),
        ],
        fator_k=0.4,
        evidencia_fator_k='Tabela interna dobradeira V16',
    )
    return GeometriaPlanificacao(**(base | kw))


def test_perfil_u_duas_dobras_abas_externas():
    r = avaliar_blank(_geom_u(), 2.0)
    # t=2, R=3, alpha=90 => OSSB = 5.0; BA = pi/2 * (3 + 0.8) = 5.969026...
    # Trechos: [40-5, 100-10, 40-5] = [35, 90, 35]; Total = 160 + 2*BA
    ba = (math.pi / 2.0) * 3.8
    assert r['status'] == 'conferir'
    assert r['origem'] == 'desenvolvimento_multiplas_abas_externas'
    assert r['trechos_retos_mm'] == pytest.approx([35.0, 90.0, 35.0])
    assert r['comprimento_mm'] == pytest.approx(160.0 + 2.0 * ba)
    assert r['linhas_dobra_mm'] == pytest.approx([35.0 + ba / 2.0, 35.0 + ba + 90.0 + ba / 2.0], abs=1e-3)


def test_perfil_cartola_quatro_dobras_abas_externas():
    dobras = [
        DobraParametrizada(angulo_dobra_graus=90.0, raio_interno_mm=2.0, direcao='cima', evidencia=f'Dobra {i+1}')
        for i in range(4)
    ]
    g = _geom_u(abas_externas_mm=[25.0, 40.0, 100.0, 40.0, 25.0], dobras=dobras)
    r = avaliar_blank(g, 2.0)
    # OSSB = 4.0; trechos = [21, 32, 92, 32, 21]; sum = 198
    ba = (math.pi / 2.0) * (2.0 + 0.4 * 2.0)
    assert r['status'] == 'conferir'
    assert r['trechos_retos_mm'] == pytest.approx([21.0, 32.0, 92.0, 32.0, 21.0])
    assert r['comprimento_mm'] == pytest.approx(198.0 + 4.0 * ba)
    assert len(r['linhas_dobra_mm']) == 4


def test_perfil_z_dobras_opostas_exige_confirmacao():
    dobras_z = [
        DobraParametrizada(angulo_dobra_graus=90.0, raio_interno_mm=3.0, direcao='cima', evidencia='Dobra 1 cima'),
        DobraParametrizada(angulo_dobra_graus=90.0, raio_interno_mm=3.0, direcao='baixo', evidencia='Dobra 2 baixo'),
    ]
    g = _geom_u(dobras=dobras_z)
    # Sem confirmação explícita de cotagem entre vértices virtuais, bloqueia
    r_bloq = avaliar_blank(g, 2.0)
    assert r_bloq['status'] == 'pendente'
    assert 'opostos' in r_bloq['motivo'].lower()

    # Com confirmação explícita, calcula corretamente
    r_ok = avaliar_blank(g, 2.0, cotagem_dobras_opostas_confirmada=True)
    assert r_ok['status'] == 'conferir'


def test_alma_intermediaria_impossivel_bloqueia():
    # OSSB = 5mm por dobra => alma precisa de >= 10mm; 8mm é fisicamente impossível
    r = avaliar_blank(_geom_u(abas_externas_mm=[40.0, 8.0, 40.0]), 2.0)
    assert r['status'] == 'pendente'
    assert 'incompatíveis' in r['motivo'].lower()


def test_tabela_dobra_calibrada_sem_presumir_k():
    tabela = TabelaDobra(condicoes=[
        CondicaoDobra(
            material='ACO CARBONO SAE 1020',
            espessura_mm=2.0,
            raio_interno_mm=3.0,
            ferramenta='V16-P3',
            fator_k=0.38,
            matriz_v_mm=16.0,
            origem_calibracao='Ensaio dobradeira Trumpf 2026-04',
        ),
        CondicaoDobra(
            material='ACO CARBONO SAE 1020',
            espessura_mm=2.0,
            raio_interno_mm=3.0,
            ferramenta='V12-P3',
            fator_k=0.35,
            matriz_v_mm=12.0,
            deducao_dobra_90_mm=3.6,
            origem_calibracao='Ensaio empírico V12 2026-04',
        ),
    ])

    g_sem_k = _geom_u(fator_k=None, evidencia_fator_k='')

    # Sem ferramenta -> 2 condições ambíguas => bloqueia!
    r_amb = avaliar_blank(g_sem_k, 2.0, tabela_dobra=tabela, material='Aço Carbono SAE 1020')
    assert r_amb['status'] == 'pendente'

    # Material não cadastrado -> nunca interpola nem presume K!
    r_inex = avaliar_blank(g_sem_k, 2.0, tabela_dobra=tabela, material='ALUMINIO 5052', ferramenta='V16-P3')
    assert r_inex['status'] == 'pendente'

    # Correspondência única exata (V16-P3) -> usa K=0.38 calibrado
    r_v16 = avaliar_blank(g_sem_k, 2.0, tabela_dobra=tabela, material='Aço Carbono SAE 1020', ferramenta='V16-P3')
    assert r_v16['status'] == 'conferir'
    assert r_v16['fator_k'] == pytest.approx(0.38)
    assert r_v16['dobras_resolvidas'][0]['origem_k'] == 'tabela_calibrada'

    # Correspondência única com dedução empírica 90° (V12-P3, BD=3.6mm por dobra)
    r_v12 = avaliar_blank(g_sem_k, 2.0, tabela_dobra=tabela, material='Aço Carbono SAE 1020', ferramenta='V12-P3')
    assert r_v12['status'] == 'conferir'
    assert r_v12['comprimento_mm'] == pytest.approx(180.0 - 2.0 * 3.6)


def test_recortes_furos_blank_e_alerta_deformacao():
    recortes = [
        RecorteFuroBlank(tipo='furo_circular', quantidade=4, diametro_mm=10.0, distancia_linha_dobra_mm=15.0, evidencia='4x Ø10'),
        RecorteFuroBlank(tipo='recorte_retangular', quantidade=1, largura_mm=30.0, comprimento_mm=20.0, distancia_linha_dobra_mm=4.0, evidencia='Janela 30x20'),
        RecorteFuroBlank(tipo='oblongo', quantidade=2, largura_mm=8.0, comprimento_mm=20.0, distancia_linha_dobra_mm=20.0, evidencia='2x oblongo 8x20'),
    ]
    r = avaliar_blank(_geom_u(), 2.0, recortes_furos=recortes)
    assert r['status'] == 'conferir'
    assert r['entradas_laser'] == 1 + 4 + 1 + 2
    assert r['area_liquida_blank_mm2'] < r['area_bruta_blank_mm2']
    assert r['perimetro_blank_mm'] > 2.0 * (r['largura_mm'] + r['comprimento_mm'])
    # Recorte 2 está a 4.0mm < 2*t + R = 7.0mm -> gera alerta de deformação
    assert len(r['alertas_fabricacao']) == 1
    assert 'deformação' in r['alertas_fabricacao'][0].lower()


def test_endpoint_planificar_e_feature_flag(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as modulo

    app = FastAPI()
    app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user] = lambda: {'id': 'teste'}
    monkeypatch.setenv('AGENTE_IA_HABILITADO', 'true')

    payload = {
        'geometria': _geom_u().model_dump(),
        'espessura_mm': 2.0,
        'material': 'Aço Carbono SAE 1020',
    }
    with TestClient(app) as client:
        res = client.post('/planificar', json=payload)
        assert res.status_code == 200, res.text
        assert res.json()['status'] == 'conferir'
        assert res.json()['origem'] == 'desenvolvimento_multiplas_abas_externas'

        monkeypatch.setenv('AGENTE_IA_HABILITADO', 'false')
        assert client.post('/planificar', json=payload).status_code == 503
