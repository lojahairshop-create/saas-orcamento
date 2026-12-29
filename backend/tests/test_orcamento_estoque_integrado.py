"""Testes de integração do motor True Shape + otimização econômica de estoque ao orçamento comercial."""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.agente_ia import router as agente_router
from app.agente_ia.contorno_comercial import (
    ComparacaoFormatosContorno,
    SimulacaoContorno,
    comparar_formatos_economico,
    simular_contorno,
)
from app.agente_ia.rascunho import CriarRascunhoContorno, montar_contorno
from app.calculo.true_shape.strategy_b import otimizar_estoque
from app.engenharia.contornos import construir_partes
from app.estoque.arranjo import ArranjoEstoqueInput, preparar_candidatos
from test_agente_catalogo import cat

USER_A = 'user-comercial-a'
EST_RETALHO = '00000000-0000-0000-0000-000000000101'
EST_INTEIRA = '00000000-0000-0000-0000-000000000102'
EST_PEQUENO = '00000000-0000-0000-0000-000000000103'
EST_GRANDE = '00000000-0000-0000-0000-000000000104'


def catalogo_base(preco_kg: float = 12.0):
    c = cat()
    c['materiais'] = [
        {'id': 'm1', 'nome': 'INOX', 'tipo': 'A 304', 'preco_kg': preco_kg, 'densidade': 7.9},
    ]
    c['chapas'] = [
        {'id': 'ch_compacta', 'descricao': '700x700', 'largura': 700, 'comprimento': 700},
        {'id': 'ch_grande', 'descricao': '1200x1200', 'largura': 1200, 'comprimento': 1200},
        {'id': 'ch_media', 'descricao': '400x300', 'largura': 400, 'comprimento': 300},
    ]
    c['laser'] = [
        {'id': 'l1', 'material': 'INOX', 'espessura': 3.0, 'avanco': 2500.0, 'peck': 0.5},
    ]
    c['custos'] = [
        {'id': 'op1', 'operacao': 'CORTE LASER', 'custo_hora': 240.0},
        {'id': 'op2', 'operacao': 'SET-UP', 'custo_hora': 120.0},
        {'id': 'op3', 'operacao': 'DOBRA', 'custo_hora': 180.0},
        {'id': 'op4', 'operacao': 'SOLDA', 'custo_hora': 160.0},
    ]
    return c


def estoque_row(id_: str, *, w: float, h: float, q: int = 1, tipo: str = 'retalho', **kw):
    return {
        'id': id_,
        'created_by': USER_A,
        'material': 'Inox',  # caixa mista intencional para testar normalização contra 'INOX'
        'tipo_material': 'a 304',
        'espessura': 3.0,
        'largura': w,
        'comprimento': h,
        'quantidade': q,
        'tipo_registro': tipo,
        'status': 'disponivel',
        'orcamento_id': None,
        **kw,
    }


def peca_payload(codigo: str, outer, *, holes=None, quantidade: int = 1, chapa_id=None, material_cliente: bool = False, operacoes=None):
    return {
        'codigo': codigo,
        'descricao': f'Peça {codigo}',
        'material_desenho': 'INOX A 304',
        'material_id': 'm1',
        'chapa_id': chapa_id,
        'espessura': 3.0,
        'quantidade': quantidade,
        'setup_lote_min': 10.0,
        'material_cliente': material_cliente,
        'desenho_conferido': True,
        'preco_chapa_conferido': True,
        'contorno_conferido': True,
        'outer': outer,
        'holes': holes or [],
        'operacoes': operacoes if operacoes is not None else [
            {'nome': 'DOBRA', 'tempo_min': 4.0, 'base': 'unitario'},
        ],
    }


def _client_app(monkeypatch, *, catalogo_fn=catalogo_base, estoque_rows=None, user_id: str = USER_A):
    app = FastAPI()
    app.include_router(agente_router.router, prefix='/agente-ia')
    app.dependency_overrides[agente_router.get_current_user] = lambda: {'id': user_id}
    monkeypatch.setenv('AGENTE_IA_HABILITADO', 'true')
    monkeypatch.setenv('AGENTE_IA_SIMULACAO_HABILITADA', 'true')
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO', 'true')
    monkeypatch.setenv('TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO', 'true')
    monkeypatch.setenv('AGENTE_IA_RASCUNHO_HABILITADO', 'true')
    monkeypatch.setenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', 'true')
    monkeypatch.setattr(agente_router, 'carregar_catalogo', lambda user_id: catalogo_fn())
    if estoque_rows is not None:
        monkeypatch.setattr(
            agente_router,
            'carregar_estoque_contorno',
            lambda uid, ids: [r for r in estoque_rows if r['id'] in set(ids)] if ids else None,
        )
    return TestClient(app)


def cenario_misto_real():
    """Mesmo cenário industrial sintético usado pela regressão comercial e pela produção."""
    moldura = [[0.0, 0.0], [180.0, 0.0], [180.0, 180.0], [0.0, 180.0]]
    furo_miolo = [[[25.0, 25.0], [155.0, 25.0], [155.0, 155.0], [25.0, 155.0]]]
    inserto = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
    barra = [[0.0, 0.0], [220.0, 0.0], [220.0, 80.0], [0.0, 80.0]]

    rows = [
        # Retalho onde cabe a moldura + inserto dentro do miolo!
        estoque_row(EST_RETALHO, w=190.0, h=190.0, q=1, tipo='retalho'),
        # Chapa inteira de estoque onde a barra 220x80 só cabe rotacionada a 90° (largura=100, comp=240)!
        estoque_row(EST_INTEIRA, w=100.0, h=240.0, q=1, tipo='inteira'),
    ]
    arr_in = ArranjoEstoqueInput(
        material='Inox',
        tipo_material='a 304',
        espessura=3.0,
        itens=[
            dict(id='MOLD', outer=moldura, holes=furo_miolo, quantidade=1),
            dict(id='MIOLO', outer=inserto, holes=[], quantidade=1),
            dict(id='BARRA', outer=barra, holes=[], quantidade=2),
        ],
        confirmar_lote=True,
        gap=2.0,
        rotacoes=[0.0, 90.0],
        formatos_compra=[(400.0, 300.0)],
        formatos_compra_ids=['ch_media'],
    )
    candidatos, _ = preparar_candidatos(arr_in, rows, USER_A)
    partes = construir_partes(arr_in.itens, 0.05)
    otim = otimizar_estoque(partes, candidatos, gap=2.0, rotations=[0.0, 90.0], timeout_budget=4.0)
    plano = next(c for c in otim['cenarios'] if c['politica'] == 'reaproveitamento')
    assert plano['completo'] is True
    assert any(ch['origem'] == 'estoque' and ch['tipo_registro'] == 'retalho' for ch in plano['chapas'])
    assert any(ch['origem'] == 'estoque' and ch['tipo_registro'] == 'inteira' for ch in plano['chapas'])
    assert any(ch['origem'] == 'compra' and ch['chapa_id'] == 'ch_media' for ch in plano['chapas'])

    payload = {
        'estado': 'SP',
        'margem': 0.30,
        'ipi': 0.05,
        'comissao': 0.03,
        'gap': 2.0,
        'rotacoes': [0.0, 90.0],
        'itens': [
            peca_payload('MOLD', moldura, holes=furo_miolo, quantidade=1, operacoes=[]),
            peca_payload('MIOLO', inserto, quantidade=1, operacoes=[]),
            peca_payload(
                'BARRA',
                barra,
                quantidade=2,
                operacoes=[
                    {'nome': 'DOBRA', 'tempo_min': 3.5, 'base': 'unitario'},
                    {'nome': 'SOLDA', 'tempo_min': 12.0, 'base': 'lote'},
                ],
            ),
        ],
        'chapas': [
            {
                'placements': [
                    {
                        'part_id': p['part_id'],
                        'x': p['x'],
                        'y': p['y'],
                        'rotation': p['rotation'],
                        'mirror_x': False,
                        'mirror_y': False,
                    }
                    for p in ch['placements']
                ],
                'origem': ch['origem'],
                'estoque_id': ch['estoque_id'],
                'chapa_id': ch.get('chapa_id'),
            }
            for ch in plano['chapas']
        ],
    }

    return payload, rows


def test_integracao_true_shape_rotacao_miolo_retalho_estoque_e_chapa_nova_no_orcamento(monkeypatch):
    payload, rows = cenario_misto_real()
    client = _client_app(monkeypatch, estoque_rows=rows)
    res = client.post('/agente-ia/simular-contorno', json=payload)
    assert res.status_code == 200, res.text
    data = res.json()

    assert data['completo'] is True
    assert data['simulacao_apenas'] is True
    assert data['reserva_realizada'] is False
    assert data['estoque_revalidado'] is True
    assert data['otimo_global_garantido'] is False
    assert data['liberado_para_fabricacao'] is False

    # Valorização a custo atual de reposição (retalho + chapa estoque + chapa nova)
    assert data['custo_mp_retalho_reposicao'] > 0
    assert data['custo_mp_chapa_estoque_reposicao'] > 0
    assert data['custo_mp_compra_nova'] > 0
    assert data['custo_mp_estoque_reposicao'] == pytest.approx(
        data['custo_mp_retalho_reposicao'] + data['custo_mp_chapa_estoque_reposicao'],
        abs=0.02,
    )
    assert data['total_custo_mp'] == pytest.approx(
        data['custo_mp_estoque_reposicao'] + data['custo_mp_compra_nova'],
        abs=0.02,
    )
    # Desembolso bruto de compra nova é informado separadamente e jamais somado novamente ao custo de MP
    assert data['desembolso_compra_bruto'] >= data['custo_mp_compra_nova']

    # Serviços (laser + setup + dobra + solda), tributos, comissão e Total NF integrados
    assert data['total_fabricacao'] > 0
    assert data['total_tributos'] > 0
    assert data['total_comissao'] > 0
    assert data['total_nf'] > data['total_preco'] > (data['total_custo_mp'] + data['total_fabricacao'])
    assert len(data['consumo_estoque_previsto']) == 2

    # Alterar preço de reposição no cadastro revalida e dobra o custo de matéria-prima própria
    client_dobro = _client_app(monkeypatch, catalogo_fn=lambda: catalogo_base(preco_kg=24.0), estoque_rows=rows)
    res_dobro = client_dobro.post('/agente-ia/simular-contorno', json=payload)
    assert res_dobro.status_code == 200
    d2 = res_dobro.json()
    assert d2['custo_mp_estoque_reposicao'] == pytest.approx(2.0 * data['custo_mp_estoque_reposicao'], abs=0.03)
    assert d2['total_custo_mp'] == pytest.approx(2.0 * data['total_custo_mp'], abs=0.03)
    assert d2['total_nf'] > data['total_nf']


def test_maior_aproveitamento_geometrico_nao_e_menor_custo_comercial_com_estoque(monkeypatch):
    """Caso explícito: retalho 700x700 tem aproveitamento geométrico MUITO maior (55,2% vs 18,8%),
    mas sem faixa externa reaproveitável cobra 0,49 m², enquanto chapa 1200x1200 (estoque ou nova)
    gera retalhos externos creditados e cobra apenas 0,2809 m² -> MENOR Total NF!
    """
    peca = [[0.0, 0.0], [520.0, 0.0], [520.0, 520.0], [0.0, 520.0]]
    rows = [
        estoque_row(EST_PEQUENO, w=700.0, h=700.0, q=1, tipo='retalho'),
        estoque_row(EST_GRANDE, w=1200.0, h=1200.0, q=1, tipo='inteira'),
    ]
    placement = [{'part_id': 'P520_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0, 'mirror_x': False, 'mirror_y': False}]

    payload = {
        'estado': 'SP',
        'margem': 0.35,
        'ipi': 0.05,
        'comissao': 0.03,
        'gap': 5.0,
        'rotacoes': [0.0, 90.0],
        'itens': [peca_payload('P520', peca, quantidade=1)],
        'cenarios': [
            {
                'cenario_id': 'retalho-700',
                'nome': 'Retalho 700x700 (alto aproveitamento)',
                'politica': 'reaproveitamento',
                'chapas': [{'placements': placement, 'origem': 'estoque', 'estoque_id': EST_PEQUENO}],
            },
            {
                'cenario_id': 'estoque-1200',
                'nome': 'Chapa estoque 1200x1200 (crédito externo)',
                'politica': 'compacto',
                'chapas': [{'placements': placement, 'origem': 'estoque', 'estoque_id': EST_GRANDE}],
            },
            {
                'cenario_id': 'nova-1200',
                'nome': 'Chapa nova 1200x1200',
                'politica': 'compra',
                'chapas': [{'placements': placement, 'origem': 'compra', 'chapa_id': 'ch_grande'}],
            },
        ],
    }

    client = _client_app(monkeypatch, estoque_rows=rows)
    res = client.post('/agente-ia/comparar-formatos-contorno', json=payload)
    assert res.status_code == 200, res.text
    data = res.json()

    c_retalho = data['cenarios'][0]
    c_est_1200 = data['cenarios'][1]
    c_nova_1200 = data['cenarios'][2]

    # Retalho 700x700 tem MAIOR aproveitamento geométrico (55.18% vs 18.78%), porém MAIOR Total NF!
    assert c_retalho['aproveitamento_liquido_percentual'] > c_est_1200['aproveitamento_liquido_percentual']
    assert data['melhor_indice_aproveitamento'] == 0
    assert c_retalho['melhor_aproveitamento'] is True
    assert data['melhor_indice_economico'] in (1, 2)
    assert data['divergencia_maior_aproveitamento'] is True
    assert data['economia_vs_maior_aproveitamento_nf'] > 0
    assert data['economia_vs_maior_aproveitamento_mp'] > 0
    assert c_est_1200['total_nf'] < c_retalho['total_nf']
    # Mesmo preço de reposição -> chapa estoque 1200 e nova 1200 têm igual custo de MP e Total NF,
    # porém estoque 1200 tem desembolso_compra_bruto == 0 (vence no desempate econômico!)
    assert c_est_1200['total_nf'] == c_nova_1200['total_nf']
    assert c_est_1200['desembolso_compra_bruto'] == 0.0
    assert c_nova_1200['desembolso_compra_bruto'] > 0.0
    assert data['melhor_indice_economico'] == 1
    assert data['reserva_realizada'] is False
    assert data['otimo_global_garantido'] is False


def test_material_cliente_cobra_somente_servicos_e_bloqueia_estoque_proprio(monkeypatch):
    peca = [[0.0, 0.0], [200.0, 0.0], [200.0, 100.0], [0.0, 100.0]]
    placement = [{'part_id': 'CLI_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0, 'mirror_x': False, 'mirror_y': False}]
    rows = [estoque_row(EST_RETALHO, w=400.0, h=300.0, q=2, tipo='retalho')]
    client = _client_app(monkeypatch, estoque_rows=rows)

    # 1) Material do cliente sobre formato comercial -> MP = 0, cobra apenas serviços (laser + dobra + setup + impostos)
    res_ok = client.post(
        '/agente-ia/simular-contorno',
        json={
            'estado': 'SP',
            'margem': 0.30,
            'ipi': 0.05,
            'comissao': 0.03,
            'gap': 5.0,
            'rotacoes': [0.0, 90.0],
            'itens': [peca_payload('CLI', peca, chapa_id='ch_media', material_cliente=True)],
            'chapas': [{'placements': placement, 'origem': 'compra', 'chapa_id': 'ch_media'}],
        },
    )
    assert res_ok.status_code == 200, res_ok.text
    d = res_ok.json()
    assert d['total_custo_mp'] == 0.0
    assert d['custo_mp_compra_nova'] == 0.0
    assert d['desembolso_compra_bruto'] == 0.0
    assert d['total_peso_cobrado_kg'] == 0.0
    assert d['bins_utilizados'][0]['origem'] == 'cliente'
    assert d['area_compra_nova_mm2'] == 0.0
    assert d['area_cliente_mm2'] == 400*300
    assert d['total_fabricacao'] > 0
    assert d['total_nf'] > 0

    # 2) Material do cliente tentando consumir estoque próprio -> bloqueado (422)
    res_bloq = client.post(
        '/agente-ia/simular-contorno',
        json={
            'estado': 'SP',
            'margem': 0.30,
            'ipi': 0.05,
            'comissao': 0.03,
            'gap': 5.0,
            'rotacoes': [0.0, 90.0],
            'itens': [peca_payload('CLI', peca, material_cliente=True)],
            'chapas': [{'placements': placement, 'origem': 'estoque', 'estoque_id': EST_RETALHO}],
        },
    )
    assert res_bloq.status_code == 422
    assert 'cliente' in res_bloq.json()['detail'].lower()


@pytest.mark.parametrize(
    'mutacao_row,esperado',
    [
        ({'created_by': 'outro-usuario'}, 'indisponível'),
        ({'status': 'reservado'}, 'quantidade'),
        ({'status': 'consumido'}, 'quantidade'),
        ({'orcamento_id': str(uuid4())}, 'quantidade'),
        ({'tipo_material': 'A 316L'}, 'diverge'),
        ({'material': 'ALUMINIO'}, 'diverge'),
        ({'espessura': 4.0}, 'diverge'),
        ({'quantidade': 0}, 'inválido'),
        ({'tipo_registro': 'cliente'}, 'inválido'),
    ],
)
def test_revalidacao_backend_rejeita_estoque_incompativel_ou_outro_usuario(monkeypatch, mutacao_row, esperado):
    peca = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
    placement = [{'part_id': 'P1_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0, 'mirror_x': False, 'mirror_y': False}]
    rows = [estoque_row(EST_RETALHO, w=300.0, h=300.0, q=1, tipo='retalho', **mutacao_row)]
    client = _client_app(monkeypatch, estoque_rows=rows)

    res = client.post(
        '/agente-ia/simular-contorno',
        json={
            'estado': 'SP',
            'margem': 0.30,
            'ipi': 0.05,
            'comissao': 0.03,
            'gap': 5.0,
            'rotacoes': [0.0, 90.0],
            'itens': [peca_payload('P1', peca)],
            'chapas': [{'placements': placement, 'origem': 'estoque', 'estoque_id': EST_RETALHO}],
        },
    )
    assert res.status_code == 422
    assert esperado in res.json()['detail'].lower()


def test_revalidacao_saldo_insuficiente_colisao_flag_e_fingerprint_rascunho(monkeypatch):
    peca = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
    rows = [estoque_row(EST_RETALHO, w=150.0, h=150.0, q=1, tipo='retalho')]
    client = _client_app(monkeypatch, estoque_rows=rows)

    # 1) Tenta consumir 2 unidades de um retalho com saldo = 1 -> 422
    res_saldo = client.post(
        '/agente-ia/simular-contorno',
        json={
            'estado': 'SP',
            'margem': 0.30,
            'ipi': 0.05,
            'comissao': 0.03,
            'gap': 5.0,
            'rotacoes': [0.0, 90.0],
            'itens': [peca_payload('P1', peca, quantidade=2)],
            'chapas': [
                {'placements': [{'part_id': 'P1_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0}], 'origem': 'estoque', 'estoque_id': EST_RETALHO},
                {'placements': [{'part_id': 'P1_1', 'x': 5.0, 'y': 5.0, 'rotation': 0.0}], 'origem': 'estoque', 'estoque_id': EST_RETALHO},
            ],
        },
    )
    assert res_saldo.status_code == 422
    assert 'saldo' in res_saldo.json()['detail'].lower()

    # 2) Peça fora das dimensões reais do retalho no banco -> PlacementValidator rejeita (422)
    res_fora = client.post(
        '/agente-ia/simular-contorno',
        json={
            'estado': 'SP',
            'margem': 0.30,
            'ipi': 0.05,
            'comissao': 0.03,
            'gap': 5.0,
            'rotacoes': [0.0, 90.0],
            'itens': [peca_payload('P1', [[0.0, 0.0], [200.0, 0.0], [200.0, 100.0], [0.0, 100.0]])],
            'chapas': [{'placements': [{'part_id': 'P1_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0}], 'origem': 'estoque', 'estoque_id': EST_RETALHO}],
        },
    )
    assert res_fora.status_code == 422

    # 3) Flag TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO=false bloqueia consulta de estoque (503)
    app_flag = FastAPI()
    app_flag.include_router(agente_router.router, prefix='/agente-ia')
    app_flag.dependency_overrides[agente_router.get_current_user] = lambda: {'id': USER_A}
    monkeypatch.setenv('TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO', 'false')
    monkeypatch.setattr(agente_router, 'carregar_catalogo', lambda user_id: catalogo_base())
    with TestClient(app_flag) as c_flag:
        r_flag = c_flag.post(
            '/agente-ia/simular-contorno',
            json={
                'estado': 'SP',
                'margem': 0.30,
                'ipi': 0.05,
                'comissao': 0.03,
                'gap': 5.0,
                'rotacoes': [0.0, 90.0],
                'itens': [peca_payload('P1', peca)],
                'chapas': [{'placements': [{'part_id': 'P1_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0}], 'origem': 'estoque', 'estoque_id': EST_RETALHO}],
            },
        )
        assert r_flag.status_code == 503

    # 4) Fingerprint de rascunho detecta alteração de preço/saldo (HTTP 409) sem gravar
    sim_req = SimulacaoContorno.model_validate({
        'estado': 'SP',
        'margem': 0.30,
        'ipi': 0.05,
        'comissao': 0.03,
        'gap': 5.0,
        'rotacoes': [0.0, 90.0],
        'itens': [peca_payload('P1', peca)],
        'chapas': [{'placements': [{'part_id': 'P1_0', 'x': 5.0, 'y': 5.0, 'rotation': 0.0}], 'origem': 'estoque', 'estoque_id': EST_RETALHO}],
    })
    previa = simular_contorno(sim_req, catalogo_base(preco_kg=12.0), estoque_rows=rows, user_id=USER_A)
    pedido_rasc = CriarRascunhoContorno(
        chave=uuid4(),
        fingerprint=previa['fingerprint'],
        simulacao=sim_req,
        cliente_nome='Metalúrgica Cliente LTDA',
        condicao_pagamento='30 dias',
        prazo_entrega='10 dias úteis',
        frete='FOB',
        validade=15,
        confirmado=True,
    )
    # Com mesmo preço e saldo -> monta rascunho válido (sem baixar estoque)
    _, ctx = montar_contorno(pedido_rasc, catalogo_base(preco_kg=12.0), estoque_rows=rows, user_id=USER_A)
    assert ctx['resultado_contorno']['reserva_realizada'] is False

    # Se preço de reposição mudou -> HTTP 409!
    with pytest.raises(HTTPException) as exc_info:
        montar_contorno(pedido_rasc, catalogo_base(preco_kg=15.0), estoque_rows=rows, user_id=USER_A)
    assert exc_info.value.status_code == 409


def test_consulta_estoque_por_ids_somente_leitura_e_isolada(monkeypatch):
    from app.estoque import service as est_service

    class QuerySomenteLeitura:
        def __init__(self):
            self.ops = []
            self.data = [estoque_row(EST_RETALHO, w=300.0, h=300.0, q=2)]

        def __getattr__(self, nome):
            assert nome in ('table', 'select', 'eq', 'in_', 'gt', 'is_', 'execute'), f'Escrita proibida: {nome}'
            def step(*args):
                self.ops.append((nome, args))
                return self
            return step

    q = QuerySomenteLeitura()
    monkeypatch.setattr(est_service, 'get_supabase_service_client', lambda: q)
    res = est_service.consultar_estoque_por_ids(USER_A, [EST_RETALHO, EST_RETALHO])
    assert len(res) == 1
    assert ('eq', ('created_by', USER_A)) in q.ops
    assert ('gt', ('quantidade', 0)) in q.ops
    assert ('eq', ('status', 'disponivel')) in q.ops
    assert ('is_', ('orcamento_id', 'null')) in q.ops
    assert ('in_', ('id', [EST_RETALHO])) in q.ops
