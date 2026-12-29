"""Testes da Etapa A — Otimização econômica multi-formato (contornos reais e retangulares)."""
import pytest

from app.agente_ia.catalogo import ComparacaoFormatosRetangular, comparar_formatos_retangulares
from app.agente_ia.contorno_comercial import ComparacaoFormatosContorno, comparar_formatos_economico
from test_agente_catalogo import cat
from test_agente_contorno_comercial import entrada as entrada_contorno


def catalogo_multi_formatos():
    c = cat()
    c['materiais'][0]['densidade'] = 7.9
    c['chapas'] = [
        {'id': 'c_compacta', 'descricao': '700x700', 'largura': 700, 'comprimento': 700},
        {'id': 'c_grande', 'descricao': '1200x1200', 'largura': 1200, 'comprimento': 1200},
        {'id': 'c_pequena', 'descricao': '200x200', 'largura': 200, 'comprimento': 200},
    ]
    return c


def test_menor_area_bruta_nem_sempre_e_menor_custo_efetivo_contorno():
    """Formato maior (1200x1200) gera faixas externas >= 200mm creditadas; formato menor (700x700)
    com peças espalhadas até ~550x550 fica sem faixa >= 200mm e cobra a chapa inteira.
    """
    common = dict(
        material_desenho='INOX A 304',
        material_id='m1',
        chapa_id='c_compacta',
        espessura=3.0,
        setup_lote_min=0.0,
        material_cliente=False,
        desenho_conferido=True,
        preco_chapa_conferido=True,
        contorno_conferido=True,
        quantidade=1,
    )
    p1 = common | dict(codigo='P1', descricao='Peca 1', outer=[[0, 0], [520, 0], [520, 520], [0, 520]])
    # Em 700x700: peça 520x520 em (5,5) vai até (525,525) + 5mm folga = 530 -> sobra 170mm (<200mm) => credito = 0, area_cobrada = 490.000 mm2
    # Em 1200x1200: peça 520x520 em (5,5) vai até 530 -> sobras 670mm (>=200mm) => area_cobrada = 530*530 = 280.900 mm2 (< 490.000!)
    req = ComparacaoFormatosContorno.model_validate({
        'estado': 'SP',
        'margem': 0.35,
        'ipi': 0.05,
        'comissao': 0.03,
        'gap': 5.0,
        'rotacoes': [0.0, 90.0],
        'itens': [p1],
        'cenarios': [
            {'chapa_id': 'c_compacta', 'chapas': [{'placements': [{'part_id': 'P1_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0}]}]},
            {'chapa_id': 'c_grande', 'chapas': [{'placements': [{'part_id': 'P1_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0}]}]},
        ],
    })
    res = comparar_formatos_economico(req, catalogo_multi_formatos())

    assert res['melhor_indice_area_bruta'] == 0  # 700x700 tem menor área bruta (0.49 vs 1.44 m²)
    assert res['melhor_indice_economico'] == 1    # 1200x1200 tem menor custo efetivo após crédito de retalhos
    assert res['divergencia_menor_area_bruta'] is True
    assert res['economia_vs_menor_area_bruta_mp'] > 0
    assert res['economia_vs_menor_area_bruta_nf'] > 0
    assert res['cenarios'][0]['area_credito_retalho_mm2'] == 0.0
    assert res['cenarios'][1]['area_credito_retalho_mm2'] > 0.0
    assert res['cenarios'][1]['area_cobrada_mm2'] < res['cenarios'][0]['area_cobrada_mm2']
    assert res['cenarios'][1]['retalhos_aproveitaveis_count'] >= 2
    assert res['cenarios'][1]['melhor_economico'] is True
    assert res['cenarios'][0]['melhor_area_bruta'] is True


def test_comparacao_economica_material_cliente_desempata_por_chapas_e_area():
    base = entrada_contorno(cliente=True)
    req = ComparacaoFormatosContorno.model_validate({
        'estado': base['estado'],
        'margem': base['margem'],
        'ipi': base['ipi'],
        'comissao': base['comissao'],
        'gap': base['gap'],
        'rotacoes': base['rotacoes'],
        'itens': base['itens'],
        'cenarios': [
            {'chapa_id': 'c_grande', 'chapas': base['chapas']},
            {'chapa_id': 'c_pequena', 'chapas': base['chapas']},
        ],
    })
    res = comparar_formatos_economico(req, catalogo_multi_formatos())
    assert res['cenarios'][0]['custo_aquisicao_mp'] == 0.0
    assert res['cenarios'][1]['custo_aquisicao_mp'] == 0.0
    # Com custo MP zero igual nos dois, desempata pela menor área bruta (200x200)
    assert res['melhor_indice_economico'] == 1


def test_comparacao_economica_rejeita_formato_duplicado_e_colisao():
    base = entrada_contorno()
    req_dup = ComparacaoFormatosContorno.model_validate({
        'estado': base['estado'],
        'margem': base['margem'],
        'ipi': base['ipi'],
        'comissao': base['comissao'],
        'gap': base['gap'],
        'rotacoes': base['rotacoes'],
        'itens': base['itens'],
        'cenarios': [
            {'chapa_id': 'c_pequena', 'chapas': base['chapas']},
            {'chapa_id': 'c_pequena', 'chapas': base['chapas']},
        ],
    })
    with pytest.raises(ValueError, match='repetidos'):
        comparar_formatos_economico(req_dup, catalogo_multi_formatos())

    bad_chapas = [{'placements': [
        {'part_id': 'frame_0', 'x': 2.1, 'y': 2.1, 'rotation': 0.0},
        {'part_id': 'insert_0', 'x': 3.0, 'y': 3.0, 'rotation': 0.0},  # sobreposição!
    ]}]
    req_col = ComparacaoFormatosContorno.model_validate({
        'estado': base['estado'],
        'margem': base['margem'],
        'ipi': base['ipi'],
        'comissao': base['comissao'],
        'gap': base['gap'],
        'rotacoes': base['rotacoes'],
        'itens': base['itens'],
        'cenarios': [{'chapa_id': 'c_pequena', 'chapas': bad_chapas}],
    })
    with pytest.raises(ValueError, match='sobreposição'):
        comparar_formatos_economico(req_col, catalogo_multi_formatos())


def test_comparacao_economica_retangular_detecta_menor_custo_com_retalho():
    c = cat()
    # Densidade compatível com legado (INOX = 8.2)
    c['materiais'][0]['densidade'] = 8.2
    c['chapas'] = [
        {'id': 'c_compacta', 'descricao': '700x700', 'largura': 700, 'comprimento': 700},
        {'id': 'c_grande', 'descricao': '1200x1200', 'largura': 1200, 'comprimento': 1200},
        {'id': 'c_inviavel', 'descricao': '300x300', 'largura': 300, 'comprimento': 300},
    ]
    req = ComparacaoFormatosRetangular.model_validate({
        'estado': 'SP',
        'margem': 0.35,
        'ipi': 0.05,
        'comissao': 0.03,
        'chapa_ids': ['c_inviavel', 'c_compacta', 'c_grande'],
        'itens': [{
            'codigo': 'RET-1',
            'descricao': 'Chapa 520x520',
            'material_desenho': 'INOX A 304',
            'material_id': 'm1',
            'chapa_id': 'c_compacta',
            'espessura': 3.0,
            'quantidade': 1,
            'largura': 520.0,
            'comprimento': 520.0,
            'perimetro': 2080.0,
            'entradas': 1,
            'setup_lote_min': 5.0,
            'material_cliente': False,
            'desenho_conferido': True,
            'preco_chapa_conferido': True,
            'blank_retangular_conferido': True,
        }],
    })
    res = comparar_formatos_retangulares(req, c)
    assert res['completo'] is True
    assert res['cenarios'][0]['completo'] is False  # 300x300 não comporta 520x520
    assert res['melhor_indice_area_bruta'] == 1     # 700x700 menor área bruta completa
    assert res['melhor_indice_economico'] == 2      # 1200x1200 menor custo efetivo após crédito
    assert res['divergencia_menor_area_bruta'] is True
    assert res['economia_vs_menor_area_bruta_nf'] > 0


def test_endpoints_comparacao_economica_e_feature_flags(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as modulo

    app = FastAPI()
    app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user] = lambda: {'id': 'teste'}
    monkeypatch.setenv('AGENTE_IA_HABILITADO', 'true')
    monkeypatch.setenv('AGENTE_IA_SIMULACAO_HABILITADA', 'true')
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO', 'true')
    monkeypatch.setattr(modulo, 'carregar_catalogo', lambda user_id: catalogo_multi_formatos())

    base = entrada_contorno()
    payload = {
        'estado': base['estado'],
        'margem': base['margem'],
        'ipi': base['ipi'],
        'comissao': base['comissao'],
        'gap': base['gap'],
        'rotacoes': base['rotacoes'],
        'itens': base['itens'],
        'cenarios': [
            {'chapa_id': 'c_pequena', 'chapas': base['chapas']},
            {'chapa_id': 'c_grande', 'chapas': base['chapas']},
        ],
    }

    with TestClient(app) as client:
        r = client.post('/comparar-formatos-contorno', json=payload)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data['simulacao_apenas'] is True
        assert len(data['cenarios']) == 2

        monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO', 'false')
        assert client.post('/comparar-formatos-contorno', json=payload).status_code == 503
