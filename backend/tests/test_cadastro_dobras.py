"""Testes do cadastro persistente de parâmetros calibrados de dobra.

Cobre:
- CRUD autenticado (/configuracoes/parametros-dobra) reutilizando CondicaoDobra/TabelaDobra;
- Validação de faixas e campos obrigatórios;
- Bloqueio de duplicidade por usuário (inclusive variações de acento/caixa e violação 23505);
- Isolamento estrito por usuário/tenant em leitura, edição, exclusão e planificação;
- Integração com POST /agente-ia/planificar e conferir(), sem presumir ou interpolar
  valores e bloqueando correspondências ambíguas;
- Verificação estrutural da migração SQL (RLS + índice único).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agente_ia import router as agente_router
from app.agente_ia.regras import Desenho, Extracao, Pedido, conferir
from app.agente_ia.router import DobraParametrizada, GeometriaPlanificacao
from app.calculo.planificacao import CondicaoDobra, TabelaDobra
from app.configuracoes import router as config_router
from app.configuracoes.dobras_store import ParametrosDobraStore, TABELA_PARAMETROS_DOBRA


class FakeQuery:
    """Fake em memória compatível com a cadeia PostgREST usada pelo ParametrosDobraStore."""

    def __init__(self, rows: list[dict], *, unique_check: bool = True):
        self._rows = rows
        self._unique_check = unique_check
        self._op = 'select'
        self._payload = None
        self._filters: list[tuple[str, object]] = []
        self._orders: list[str] = []
        self._limit: int | None = None

    def select(self, _cols: str):
        self._op = 'select'
        return self

    def insert(self, payload: dict):
        self._op = 'insert'
        self._payload = dict(payload)
        return self

    def update(self, payload: dict):
        self._op = 'update'
        self._payload = dict(payload)
        return self

    def delete(self):
        self._op = 'delete'
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, col: str, desc: bool = False):
        self._orders.append((col, desc))
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for col, val in self._filters:
            rv = row.get(col)
            if isinstance(val, float) and rv is not None:
                if not math.isclose(float(rv), val, rel_tol=0.0, abs_tol=1e-9):
                    return False
            elif rv != val:
                return False
        return True

    def _check_unique(self, candidate: dict, ignore_id: str | None = None):
        if not self._unique_check:
            return
        key = (
            candidate['user_id'],
            candidate['material_norm'],
            round(float(candidate['espessura_mm']), 4),
            round(float(candidate['raio_interno_mm']), 4),
            candidate['ferramenta_norm'],
        )
        for existing in self._rows:
            if ignore_id and existing['id'] == ignore_id:
                continue
            ekey = (
                existing['user_id'],
                existing['material_norm'],
                round(float(existing['espessura_mm']), 4),
                round(float(existing['raio_interno_mm']), 4),
                existing['ferramenta_norm'],
            )
            if key == ekey:
                raise RuntimeError(
                    'duplicate key value violates unique constraint '
                    '"parametros_dobra_usuario_condicao_uidx" (SQLSTATE 23505)'
                )

    def execute(self):
        now = datetime.now(timezone.utc).isoformat()
        if self._op == 'select':
            res = [dict(r) for r in self._rows if self._matches(r)]
            for col, desc in reversed(self._orders):
                res.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
            if self._limit is not None:
                res = res[: self._limit]
            return SimpleNamespace(data=res)

        if self._op == 'insert':
            row = dict(self._payload)
            row.setdefault('id', str(uuid4()))
            row.setdefault('created_at', now)
            row.setdefault('updated_at', now)
            self._check_unique(row)
            self._rows.append(row)
            return SimpleNamespace(data=[dict(row)])

        if self._op == 'update':
            updated = []
            for row in self._rows:
                if self._matches(row):
                    candidate = {**row, **self._payload}
                    self._check_unique(candidate, ignore_id=row['id'])
                    row.update(self._payload)
                    updated.append(dict(row))
            return SimpleNamespace(data=updated)

        if self._op == 'delete':
            removed = [dict(r) for r in self._rows if self._matches(r)]
            self._rows[:] = [r for r in self._rows if not self._matches(r)]
            return SimpleNamespace(data=removed)

        raise AssertionError(f'Operação não suportada: {self._op}')


class FakeSupabaseClient:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {TABELA_PARAMETROS_DOBRA: []}

    def table(self, name: str):
        assert name == TABELA_PARAMETROS_DOBRA
        return FakeQuery(self.tables[name])


def _payload_dobra(**overrides) -> dict:
    base = {
        'material': 'Aço Carbono SAE 1020',
        'espessura_mm': 2.0,
        'raio_interno_mm': 3.0,
        'ferramenta': 'V16-P3',
        'fator_k': 0.38,
        'metodo': 'air_bending',
        'matriz_v_mm': 16.0,
        'deducao_dobra_90_mm': None,
        'origem_calibracao': 'Ensaio dobradeira Trumpf 2026-04',
    }
    base.update(overrides)
    return base


def _geom_perfil_u_sem_k(**overrides) -> dict:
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
            DobraParametrizada(
                angulo_dobra_graus=90.0,
                raio_interno_mm=3.0,
                direcao='cima',
                evidencia='Dobra 1 90° R3',
            ),
            DobraParametrizada(
                angulo_dobra_graus=90.0,
                raio_interno_mm=3.0,
                direcao='cima',
                evidencia='Dobra 2 90° R3',
            ),
        ],
        fator_k=None,
        evidencia_fator_k='',
    )
    base.update(overrides)
    return GeometriaPlanificacao(**base).model_dump()


def _build_app(fake_db: FakeSupabaseClient, monkeypatch, current_user_ref: dict | None):
    app = FastAPI()
    app.include_router(config_router.router, prefix='/configuracoes')
    app.include_router(agente_router.router, prefix='/agente-ia')

    monkeypatch.setattr(
        config_router,
        'obter_dobras_store',
        lambda user_id: ParametrosDobraStore(user_id, client=fake_db),
    )
    monkeypatch.setattr(
        agente_router,
        'carregar_tabela_dobra_usuario',
        lambda user_id, material=None: ParametrosDobraStore(user_id, client=fake_db).carregar_tabela(
            material=material
        ),
    )
    monkeypatch.setenv('AGENTE_IA_HABILITADO', 'true')

    if current_user_ref is not None:
        app.dependency_overrides[config_router.get_current_user] = lambda: dict(current_user_ref)
        app.dependency_overrides[agente_router.get_current_user] = lambda: dict(current_user_ref)

    return app


def test_crud_completo_e_filtros(monkeypatch):
    db = FakeSupabaseClient()
    user = {'id': 'user-a', 'email': 'a@empresa.com'}
    app = _build_app(db, monkeypatch, user)

    with TestClient(app) as client:
        # Lista inicial vazia
        r_list0 = client.get('/configuracoes/parametros-dobra')
        assert r_list0.status_code == 200
        assert r_list0.json() == []

        # Criação com todos os campos
        r_create = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(deducao_dobra_90_mm=3.55, metodo='bottoming'),
        )
        assert r_create.status_code == 201, r_create.text
        criado = r_create.json()
        assert criado['id']
        assert criado['material'] == 'Aço Carbono SAE 1020'
        assert criado['espessura_mm'] == 2.0
        assert criado['raio_interno_mm'] == 3.0
        assert criado['ferramenta'] == 'V16-P3'
        assert criado['fator_k'] == 0.38
        assert criado['metodo'] == 'bottoming'
        assert criado['matriz_v_mm'] == 16.0
        assert criado['deducao_dobra_90_mm'] == 3.55
        assert criado['origem_calibracao'] == 'Ensaio dobradeira Trumpf 2026-04'

        # Segundo registro de outro material
        r_create2 = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(
                material='Inox 304',
                espessura_mm=1.5,
                raio_interno_mm=2.0,
                ferramenta='V12-P2',
                fator_k=0.41,
                matriz_v_mm=12.0,
                origem_calibracao='Ensaio Inox 304 1.5mm',
            ),
        )
        assert r_create2.status_code == 201

        # Filtros por material (insensível a acento/caixa) e espessura
        r_fmat = client.get('/configuracoes/parametros-dobra', params={'material': 'aco carbono sae 1020'})
        assert r_fmat.status_code == 200
        assert len(r_fmat.json()) == 1
        assert r_fmat.json()[0]['id'] == criado['id']

        r_fesp = client.get('/configuracoes/parametros-dobra', params={'espessura_mm': 1.5})
        assert r_fesp.status_code == 200
        assert len(r_fesp.json()) == 1
        assert r_fesp.json()[0]['material'] == 'Inox 304'

        # Atualização do próprio registro mantendo a mesma chave (altera fator_k e método)
        r_upd = client.put(
            f"/configuracoes/parametros-dobra/{criado['id']}",
            json=_payload_dobra(fator_k=0.395, metodo='coining', origem_calibracao='Recalibração maio/2026'),
        )
        assert r_upd.status_code == 200, r_upd.text
        assert r_upd.json()['fator_k'] == 0.395
        assert r_upd.json()['metodo'] == 'coining'
        assert r_upd.json()['origem_calibracao'] == 'Recalibração maio/2026'

        # Exclusão
        r_del = client.delete(f"/configuracoes/parametros-dobra/{criado['id']}")
        assert r_del.status_code == 204
        assert client.delete(f"/configuracoes/parametros-dobra/{criado['id']}").status_code == 404


@pytest.mark.parametrize(
    'campo,valor',
    [
        ('fator_k', -0.01),
        ('fator_k', 0.51),
        ('espessura_mm', 0.0),
        ('espessura_mm', 101.0),
        ('raio_interno_mm', -0.1),
        ('metodo', 'dobramento_magico'),
        ('matriz_v_mm', 0.0),
        ('deducao_dobra_90_mm', -1.0),
        ('origem_calibracao', '   '),
        ('material', '   '),
        ('ferramenta', '   '),
    ],
)
def test_validacao_limites_reutilizando_condicao_dobra(monkeypatch, campo, valor):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-a'})
    with TestClient(app) as client:
        res = client.post('/configuracoes/parametros-dobra', json=_payload_dobra(**{campo: valor}))
        assert res.status_code == 422, f'{campo}={valor} deveria retornar 422, veio {res.status_code}'


def test_duplicidade_bloqueada_inclusive_normalizacao_e_update(monkeypatch):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-a'})

    with TestClient(app) as client:
        r1 = client.post('/configuracoes/parametros-dobra', json=_payload_dobra())
        assert r1.status_code == 201
        id1 = r1.json()['id']

        # Duplicata exata -> 409
        r_dup1 = client.post('/configuracoes/parametros-dobra', json=_payload_dobra())
        assert r_dup1.status_code == 409

        # Duplicata com variação de acento, caixa e espaços -> 409
        r_dup2 = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(
                material='  ACO CARBONO SAE 1020  ',
                ferramenta=' v16-p3 ',
                fator_k=0.40,
            ),
        )
        assert r_dup2.status_code == 409

        # Outra ferramenta para o mesmo material/espessura/raio -> permitido (201)
        r2 = client.post('/configuracoes/parametros-dobra', json=_payload_dobra(ferramenta='V12-P3'))
        assert r2.status_code == 201
        id2 = r2.json()['id']

        # Atualizar registro 2 tentando assumir a mesma chave do registro 1 -> 409
        r_upd_dup = client.put(
            f'/configuracoes/parametros-dobra/{id2}',
            json=_payload_dobra(ferramenta='v16-p3'),
        )
        assert r_upd_dup.status_code == 409

        # Garantir que o registro 1 permanece intacto
        itens = client.get('/configuracoes/parametros-dobra').json()
        assert len(itens) == 2
        assert any(i['id'] == id1 and i['ferramenta'] == 'V16-P3' for i in itens)


def test_duplicidade_por_constraint_banco_mapeada_para_409(monkeypatch):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-a'})

    # Simula corrida concorrente onde a pré-checagem passa mas o índice único do Postgres rejeita (23505)
    monkeypatch.setattr(ParametrosDobraStore, '_verificar_duplicidade', lambda self, cond, ignorar_id=None: None)

    with TestClient(app) as client:
        assert client.post('/configuracoes/parametros-dobra', json=_payload_dobra()).status_code == 201
        r_race = client.post('/configuracoes/parametros-dobra', json=_payload_dobra())
        assert r_race.status_code == 409


def test_autenticacao_obrigatoria_e_store_sem_usuario():
    with pytest.raises(ValueError):
        ParametrosDobraStore('')
    with pytest.raises(ValueError):
        ParametrosDobraStore('   ')

    app = FastAPI()
    app.include_router(config_router.router, prefix='/configuracoes')
    with TestClient(app) as client:
        # Sem Authorization header -> HTTPBearer retorna 401/403
        assert client.get('/configuracoes/parametros-dobra').status_code in (401, 403)
        assert client.post('/configuracoes/parametros-dobra', json=_payload_dobra()).status_code in (401, 403)
        assert client.put(f'/configuracoes/parametros-dobra/{uuid4()}', json=_payload_dobra()).status_code in (401, 403)
        assert client.delete(f'/configuracoes/parametros-dobra/{uuid4()}').status_code in (401, 403)


def test_isolamento_estrito_entre_usuarios_no_crud_e_na_planificacao(monkeypatch):
    db = FakeSupabaseClient()
    current_user = {'id': 'tenant-user-a', 'email': 'a@fabrica.com'}
    app = _build_app(db, monkeypatch, current_user)

    with TestClient(app) as client:
        # Usuário A cadastra condição com K=0.38
        r_a = client.post('/configuracoes/parametros-dobra', json=_payload_dobra(fator_k=0.38))
        assert r_a.status_code == 201
        id_a = r_a.json()['id']

        # Troca para Usuário B
        current_user['id'] = 'tenant-user-b'

        # Usuário B não enxerga nada do Usuário A
        assert client.get('/configuracoes/parametros-dobra').json() == []

        # Usuário B não pode editar nem excluir registro do Usuário A (404)
        assert client.put(
            f'/configuracoes/parametros-dobra/{id_a}',
            json=_payload_dobra(fator_k=0.45),
        ).status_code == 404
        assert client.delete(f'/configuracoes/parametros-dobra/{id_a}').status_code == 404

        # Planificação do Usuário B NÃO pode usar parâmetro do Usuário A -> bloqueada!
        plan_payload = {
            'geometria': _geom_perfil_u_sem_k(),
            'espessura_mm': 2.0,
            'material': 'Aço Carbono SAE 1020',
            'ferramenta': 'V16-P3',
        }
        r_plan_b_bloq = client.post('/agente-ia/planificar', json=plan_payload)
        assert r_plan_b_bloq.status_code == 200
        assert r_plan_b_bloq.json()['status'] == 'pendente'

        # Usuário B pode cadastrar a MESMA combinação com seu próprio K=0.42 (sem conflito 409 com A!)
        r_b = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(fator_k=0.42, origem_calibracao='Dobradeira Filial B'),
        )
        assert r_b.status_code == 201

        # Agora Usuário B resolve com K=0.42
        r_plan_b_ok = client.post('/agente-ia/planificar', json=plan_payload)
        assert r_plan_b_ok.status_code == 200
        body_b = r_plan_b_ok.json()
        assert body_b['status'] == 'conferir'
        assert body_b['fator_k'] == pytest.approx(0.42)
        assert 'Filial B' in body_b['evidencia_fator_k']

        # Usuário A continua resolvendo com seu próprio K=0.38
        current_user['id'] = 'tenant-user-a'
        r_plan_a_ok = client.post('/agente-ia/planificar', json=plan_payload)
        assert r_plan_a_ok.status_code == 200
        body_a = r_plan_a_ok.json()
        assert body_a['status'] == 'conferir'
        assert body_a['fator_k'] == pytest.approx(0.38)
        assert 'Trumpf' in body_a['evidencia_fator_k']


def test_integracao_planificar_sem_interpolar_e_bloqueando_ambiguidade(monkeypatch):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-eng'})

    with TestClient(app) as client:
        # Cadastra 1.5mm e 3.0mm (NÃO cadastra 2.0mm)
        assert client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(espessura_mm=1.5, raio_interno_mm=3.0, ferramenta='V12-P3', fator_k=0.36),
        ).status_code == 201
        assert client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(espessura_mm=3.0, raio_interno_mm=3.0, ferramenta='V24-P3', fator_k=0.41),
        ).status_code == 201

        # 1) Espessura intermediária (2.0mm) -> NUNCA interpola entre 1.5 e 3.0 -> bloqueia!
        r_interp = client.post(
            '/agente-ia/planificar',
            json={
                'geometria': _geom_perfil_u_sem_k(),
                'espessura_mm': 2.0,
                'material': 'Aço Carbono SAE 1020',
            },
        )
        assert r_interp.status_code == 200
        assert r_interp.json()['status'] == 'pendente'
        assert 'interpolado' in r_interp.json()['motivo'].lower()

        # 2) Cadastra 2.0mm com ferramenta V16-P3 -> agora correspondência única resolve mesmo sem informar ferramenta!
        assert client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(espessura_mm=2.0, raio_interno_mm=3.0, ferramenta='V16-P3', fator_k=0.38),
        ).status_code == 201

        r_unico = client.post(
            '/agente-ia/planificar',
            json={
                'geometria': _geom_perfil_u_sem_k(),
                'espessura_mm': 2.0,
                'material': 'aco carbono sae 1020',
            },
        )
        assert r_unico.status_code == 200
        unico = r_unico.json()
        assert unico['status'] == 'conferir'
        assert unico['fator_k'] == pytest.approx(0.38)
        assert unico['dobras_resolvidas'][0]['origem_k'] == 'tabela_calibrada'
        assert unico['dobras_resolvidas'][0]['ferramenta'] == 'V16-P3'
        assert unico['dobras_resolvidas'][0]['metodo'] == 'air_bending'
        assert unico['dobras_resolvidas'][0]['matriz_v_mm'] == 16.0

        # 3) Cadastra segunda ferramenta (V12-P3) com dedução empírica 90° para o mesmo t=2.0mm, R=3.0mm
        assert client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(
                espessura_mm=2.0,
                raio_interno_mm=3.0,
                ferramenta='V12-P3',
                fator_k=0.35,
                matriz_v_mm=12.0,
                deducao_dobra_90_mm=3.6,
                origem_calibracao='Ensaio empírico V12 2026-04',
            ),
        ).status_code == 201

        # Sem ferramenta -> 2 condições ambíguas -> BLOQUEIA!
        r_amb = client.post(
            '/agente-ia/planificar',
            json={
                'geometria': _geom_perfil_u_sem_k(),
                'espessura_mm': 2.0,
                'material': 'Aço Carbono SAE 1020',
            },
        )
        assert r_amb.status_code == 200
        assert r_amb.json()['status'] == 'pendente'
        assert 'ambígua' in r_amb.json()['motivo'].lower()
        assert 'V12-P3' in r_amb.json()['motivo']
        assert 'V16-P3' in r_amb.json()['motivo']

        # Com ferramenta V12-P3 -> aplica dedução empírica 90° (BD = 3.6mm por dobra)
        r_v12 = client.post(
            '/agente-ia/planificar',
            json={
                'geometria': _geom_perfil_u_sem_k(),
                'espessura_mm': 2.0,
                'material': 'Aço Carbono SAE 1020',
                'ferramenta': 'V12-P3',
            },
        )
        assert r_v12.status_code == 200
        body_v12 = r_v12.json()
        assert body_v12['status'] == 'conferir'
        assert body_v12['comprimento_mm'] == pytest.approx(180.0 - 2.0 * 3.6)

        # Com usar_tabela_cadastrada=False -> não consulta banco e bloqueia por falta de K
        r_off = client.post(
            '/agente-ia/planificar',
            json={
                'geometria': _geom_perfil_u_sem_k(),
                'espessura_mm': 2.0,
                'material': 'Aço Carbono SAE 1020',
                'ferramenta': 'V12-P3',
                'usar_tabela_cadastrada': False,
            },
        )
        assert r_off.status_code == 200
        assert r_off.json()['status'] == 'pendente'


def test_falha_banco_na_planificacao_bloqueia_sem_presumir_k(monkeypatch):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-err'})

    def _falhar(*_args, **_kwargs):
        raise RuntimeError('Supabase offline')

    monkeypatch.setattr(agente_router, 'carregar_tabela_dobra_usuario', _falhar)

    with TestClient(app) as client:
        res = client.post(
            '/agente-ia/planificar',
            json={
                'geometria': _geom_perfil_u_sem_k(),
                'espessura_mm': 2.0,
                'material': 'Aço Carbono SAE 1020',
            },
        )
        assert res.status_code == 200
        assert res.json()['status'] == 'pendente'
        assert 'indisponível' in res.json()['motivo'].lower()


def test_conferir_consulta_tabela_dobra_e_bloqueia_ambiguidade():
    from app.agente_ia.regras import DobraCotada, GeometriaChapa

    geom = GeometriaChapa(
        tipo='dobrada',
        blank_retangular=True,
        largura_blank_mm=None,
        comprimento_blank_mm=None,
        evidencia_blank='Perfil L 50x50',
        perfil_simples=True,
        largura_constante_mm=120.0,
        trechos_tangentes_mm=[],
        abas_externas_mm=[50.0, 50.0],
        evidencia_abas_externas='Abas 50x50 externas',
        dobras=[DobraCotada(angulo_dobra_graus=90.0, raio_interno_mm=3.0, evidencia='90° R3')],
        fator_k=None,
        evidencia_fator_k='',
    )
    extracao = Extracao(
        pedidos=[Pedido(codigo='P-01', quantidade=10, material='Aço Carbono SAE 1020', espessura_mm=2.0, evidencia='Item 1')],
        desenhos=[
            Desenho(
                arquivo_id='A1',
                codigo='P-01',
                revisao='0',
                descricao='Cantoneira',
                material='Aço Carbono SAE 1020',
                espessura_mm=2.0,
                largura_mm=120.0,
                comprimento_mm=100.0,
                evidencia='Desenho A1',
                observacoes=[],
                geometria=geom,
            )
        ],
        pendencias=[],
    )

    tab_unica = TabelaDobra(condicoes=[CondicaoDobra(**_payload_dobra())])
    r_ok = conferir(extracao, {'A1': 'p01.pdf'}, tabela_dobra=tab_unica)
    assert r_ok['itens'][0]['blank']['status'] == 'conferir'
    assert r_ok['itens'][0]['blank']['fator_k'] == pytest.approx(0.38)

    tab_ambigua = TabelaDobra(
        condicoes=[
            CondicaoDobra(**_payload_dobra(ferramenta='V16-P3')),
            CondicaoDobra(**_payload_dobra(ferramenta='V12-P3')),
        ]
    )
    r_amb = conferir(extracao, {'A1': 'p01.pdf'}, tabela_dobra=tab_ambigua)
    assert r_amb['itens'][0]['blank']['status'] == 'pendente'
    assert 'ambígua' in r_amb['itens'][0]['blank']['motivo'].lower()


def test_migracao_sql_possui_rls_e_indice_unico():
    sql_path = Path(__file__).resolve().parents[1] / 'sql' / '015_parametros_dobra.sql'
    conteudo = sql_path.read_text(encoding='utf-8').lower()
    assert 'create table if not exists public.parametros_dobra' in conteudo
    assert 'enable row level security' in conteudo
    assert 'revoke all on table public.parametros_dobra from public, anon, authenticated' in conteudo
    assert 'auth.uid() = user_id' in conteudo
    assert 'create unique index if not exists parametros_dobra_usuario_condicao_uidx' in conteudo
    assert '(user_id, material_norm, espessura_mm, raio_interno_mm, ferramenta_norm)' in conteudo
