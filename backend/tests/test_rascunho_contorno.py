"""Testes da Etapa D — Persistência de orçamento rascunho com contornos irregulares True Shape."""
from types import SimpleNamespace
from uuid import uuid4
import pytest

from fastapi import HTTPException

from app.agente_ia.contorno_comercial import SimulacaoContorno, simular_contorno
from app.agente_ia.rascunho import CriarRascunhoContorno, criar_contorno, montar_contorno
from app.orcamentos import service
from app.pdf.generator import PDFGenerator
from test_agente_contorno_comercial import catalogo, entrada


class _FakeQuery:
    def __init__(self, store, table):
        self.store = store
        self.table = table
        self.filters = []
        self._single = False

    def select(self, *args, **kwargs):
        return self

    def eq(self, col, val):
        self.filters.append((col, val))
        return self

    def like(self, col, val):
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def single(self):
        self._single = True
        return self

    def execute(self):
        rows = list(self.store.get(self.table, []))
        for col, val in self.filters:
            rows = [r for r in rows if r.get(col) == val]
        if self._single:
            return SimpleNamespace(data=rows[0] if rows else None)
        return SimpleNamespace(data=rows)


class _FakeRpc:
    def __init__(self, store, name, params):
        self.store = store
        self.name = name
        self.params = params

    def execute(self):
        assert self.name == 'salvar_rascunho_agente'
        cab = dict(self.params['p_cabecalho'])
        itens = [dict(r) for r in self.params['p_itens']]
        self.store.setdefault('orcamentos', []).append(cab)
        self.store.setdefault('orcamento_itens', []).extend(itens)
        self.store.setdefault('agente_ia_criacoes', []).append({
            'user_id': self.params['p_user_id'],
            'chave': self.params['p_chave'],
            'payload_hash': self.params['p_hash'],
            'orcamento_id': cab['id'],
        })
        return SimpleNamespace(data=cab['id'])


class _FakeSupabase:
    def __init__(self):
        self.store = {
            'custos_operacao': [{'operacao': 'CORTE LASER', 'custo_hora': 180.0}],
            'orcamentos': [],
            'orcamento_itens': [],
            'agente_ia_criacoes': [],
        }

    def table(self, name):
        return _FakeQuery(self.store, name)

    def rpc(self, name, params):
        return _FakeRpc(self.store, name, params)


def _pedido_rascunho(fp, sim_dict=None, chave=None):
    return CriarRascunhoContorno(
        chave=chave or uuid4(),
        fingerprint=fp,
        simulacao=SimulacaoContorno.model_validate(sim_dict or entrada()),
        cliente_nome='Metalúrgica Cliente Ltda',
        condicao_pagamento='28ddl',
        prazo_entrega='10 dias úteis',
        frete='FOB',
        validade=30,
        confirmado=True,
    )


def test_fingerprint_e_flag_rascunho_contorno(monkeypatch):
    sim_req = SimulacaoContorno.model_validate(entrada())
    monkeypatch.delenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', raising=False)
    r_off = simular_contorno(sim_req, catalogo())
    assert r_off['liberado_para_rascunho'] is False
    assert len(r_off['fingerprint']) == 64

    monkeypatch.setenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', 'true')
    r_on = simular_contorno(sim_req, catalogo())
    assert r_on['liberado_para_rascunho'] is True
    assert r_on['liberado_para_fabricacao'] is False
    assert r_on['fingerprint'] == r_off['fingerprint']


@pytest.mark.asyncio
async def test_persistencia_contorno_real_sem_converter_em_retangulo_e_pdf(monkeypatch):
    fake_db = _FakeSupabase()
    monkeypatch.setattr(service, 'get_supabase_service_client', lambda: fake_db)
    monkeypatch.setattr('app.database.get_supabase_service_client', lambda: fake_db)
    monkeypatch.setenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', 'true')

    sim_req = SimulacaoContorno.model_validate(entrada())
    sim_res = simular_contorno(sim_req, catalogo())
    chave = uuid4()
    req = _pedido_rascunho(sim_res['fingerprint'], chave=chave)

    criado = await criar_contorno(req, 'user-1', catalogo)

    # 1. Valores financeiros e peso líquido de contorno preservados (NÃO convertidos em retângulo 100x100!)
    assert criado.status == 'rascunho'
    assert criado.numero.startswith('ORC-')
    assert criado.total_peso == pytest.approx(8900 * 3 * 7.9 / 1e6)
    assert criado.total_peso_fisico_kg == pytest.approx(sim_res['total_peso_fisico_kg'])
    assert criado.total_peso_cobrado_kg == pytest.approx(sim_res['total_peso_cobrado_kg'])
    assert criado.itens[0].source_metadata['pesos'] == sim_res['items_calculados'][0]['pesos']
    assert criado.total_custo_mp == pytest.approx(sim_res['total_custo_mp'])
    assert criado.total_fabricacao == pytest.approx(sim_res['total_fabricacao'])
    assert criado.total_nf == pytest.approx(sim_res['total_nf'])

    # 2. Geometria real preservada em itens e nesting_json
    assert len(criado.itens) == 2
    frame_item = criado.itens[0]
    assert frame_item.area == pytest.approx(0.0064)  # área real com miolo (6400 mm²), nunca 0.0100 m²
    assert frame_item.vetor_svg and frame_item.vetor_svg.startswith('M ')
    assert frame_item.source_metadata['geometria'] == 'contorno_real'
    assert len(frame_item.source_metadata['holes']) == 1
    assert criado.nesting_json[0]['modo_cobranca'] == 'contorno_inteligente'
    assert len(criado.nesting_json[0]['placements']) == 2
    assert len(criado.nesting_json[0]['source_item_ids']) == 2

    # 3. Retry idempotente recupera o mesmo orçamento sem duplicar escrita
    assert len(fake_db.store['orcamentos']) == 1
    repetido = await criar_contorno(req, 'user-1', catalogo)
    assert repetido.id == criado.id
    assert len(fake_db.store['orcamentos']) == 1

    # 4. Mesma chave com payload alterado gera 409
    req_alterado = req.model_copy(update={'cliente_nome': 'Outro Cliente'})
    with pytest.raises(HTTPException) as exc:
        await criar_contorno(req_alterado, 'user-1', catalogo)
    assert exc.value.status_code == 409

    # 5. Template HTML e gerador de PDF comercial existente funcionam com o orçamento de contorno
    from datetime import datetime
    from jinja2 import Environment, FileSystemLoader
    import os
    import app.pdf.generator as pdf_mod

    env = Environment(loader=FileSystemLoader(os.path.join(os.path.dirname(pdf_mod.__file__), 'templates')))
    html = env.get_template('orcamento.html').render(
        orcamento=criado,
        validade_data='31/12/2026',
        datetime=datetime,
        configs_globais=None,
        logo_default_b64='',
        fmt=pdf_mod.fmt_br,
        fmt_dim=pdf_mod.fmt_dim,
    )
    assert criado.numero in html
    assert 'Metalúrgica Cliente Ltda' in html
    pdf_bytes = PDFGenerator.gerar_pdf_orcamento(criado)
    assert isinstance(pdf_bytes, (bytes, bytearray)) and len(pdf_bytes) > 100


def test_montar_contorno_rejeita_fingerprint_divergente_com_409():
    req = _pedido_rascunho('0' * 64)
    with pytest.raises(HTTPException) as exc:
        montar_contorno(req, catalogo())
    assert exc.value.status_code == 409


def test_endpoint_rascunho_contorno_respeita_feature_flags(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as modulo

    fake_db = _FakeSupabase()
    monkeypatch.setattr(service, 'get_supabase_service_client', lambda: fake_db)
    monkeypatch.setattr('app.database.get_supabase_service_client', lambda: fake_db)
    monkeypatch.setattr(modulo, 'carregar_catalogo', lambda user_id: catalogo())

    app = FastAPI()
    app.include_router(modulo.router)
    app.dependency_overrides[modulo.get_current_user] = lambda: {'id': 'user-1'}

    monkeypatch.setenv('AGENTE_IA_HABILITADO', 'true')
    monkeypatch.setenv('AGENTE_IA_SIMULACAO_HABILITADA', 'true')
    monkeypatch.setenv('AGENTE_IA_RASCUNHO_HABILITADO', 'true')
    monkeypatch.setenv('TRUE_SHAPE_PREVIEW_HABILITADO', 'true')
    monkeypatch.setenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', 'false')

    sim_res = simular_contorno(SimulacaoContorno.model_validate(entrada()), catalogo())
    body = _pedido_rascunho(sim_res['fingerprint']).model_dump(mode='json')

    with TestClient(app) as client:
        # Bloqueado com 503 enquanto a flag específica estiver desligada
        assert client.post('/rascunho-contorno', json=body).status_code == 503
        assert len(fake_db.store['orcamentos']) == 0

        # Liberado com 201 quando habilitada
        monkeypatch.setenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', 'true')
        r = client.post('/rascunho-contorno', json=body)
        assert r.status_code == 201, r.text
        assert r.json()['status'] == 'rascunho'
        assert len(fake_db.store['orcamentos']) == 1
