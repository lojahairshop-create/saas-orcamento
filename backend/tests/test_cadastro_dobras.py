"""Testes do cadastro persistente de parâmetros calibrados de dobra.

Cobre:
- CRUD autenticado (/configuracoes/parametros-dobra) reutilizando CondicaoDobra/TabelaDobra;
- Precisão decimal exata alinhada entre banco, API, store e cálculo (sem arredondamento silencioso);
- Paginação completa sem truncamento silencioso (>500 e >1000 registros, inclusive db-max-rows < page_size)
  garantindo que nenhuma condição ambígua seja ocultada;
- Bloqueio de duplicidade por usuário (normalização, atualização, 23505 e corridas concorrentes reais);
- Isolamento estrito por usuário/tenant em leitura, edição, exclusão, concorrência e planificação;
- Integração com POST /agente-ia/planificar e conferir(), sem presumir ou interpolar;
- Verificação estrutural da migração SQL (RLS, checks de não-arredondamento e índice único).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import threading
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
from app.configuracoes.dobras_store import (
    ParametroDobraDuplicadoError,
    ParametrosDobraStore,
    TABELA_PARAMETROS_DOBRA,
)


def _to_dec(v) -> Decimal:
    return Decimal(str(v))


class FakeQuery:
    """Fake thread-safe em memória compatível com PostgREST (inclui range, in_, count e max_rows)."""

    def __init__(
        self,
        rows: list[dict],
        lock: threading.RLock,
        *,
        unique_check: bool = True,
        server_max_rows: int = 1000,
    ):
        self._rows = rows
        self._lock = lock
        self._unique_check = unique_check
        self._server_max_rows = server_max_rows
        self._op = 'select'
        self._count_mode: str | None = None
        self._payload = None
        self._filters: list[tuple[str, str, object]] = []
        self._orders: list[tuple[str, bool]] = []
        self._limit: int | None = None
        self._range: tuple[int, int] | None = None

    def select(self, _cols: str, count: str | None = None):
        self._op = 'select'
        self._count_mode = count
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
        self._filters.append(('eq', col, val))
        return self

    def in_(self, col: str, vals):
        self._filters.append(('in', col, set(vals)))
        return self

    def order(self, col: str, desc: bool = False):
        self._orders.append((col, desc))
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
        return self

    def _eq_val(self, rv, val) -> bool:
        if isinstance(val, (int, float, Decimal)) and not isinstance(val, bool) and rv is not None:
            return _to_dec(rv) == _to_dec(val)
        return rv == val

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            rv = row.get(col)
            if op == 'eq':
                if not self._eq_val(rv, val):
                    return False
            elif op == 'in':
                if rv not in val:
                    return False
        return True

    def _check_db_constraints(self, candidate: dict):
        """Simula os CHECKs do PostgreSQL (numeric sem arredondamento silencioso + limites)."""
        q = Decimal('0.0001')
        esp = _to_dec(candidate['espessura_mm'])
        raio = _to_dec(candidate['raio_interno_mm'])
        k = _to_dec(candidate['fator_k'])
        if not (Decimal('0.0001') <= esp <= Decimal('100')) or esp != esp.quantize(q):
            raise RuntimeError('check violation: espessura_mm')
        if not (Decimal('0') <= raio <= Decimal('500')) or raio != raio.quantize(q):
            raise RuntimeError('check violation: raio_interno_mm')
        if not (Decimal('0') <= k <= Decimal('0.5')) or k != k.quantize(q):
            raise RuntimeError('check violation: fator_k')
        if candidate.get('matriz_v_mm') is not None:
            mv = _to_dec(candidate['matriz_v_mm'])
            if not (Decimal('0.0001') <= mv <= Decimal('500')) or mv != mv.quantize(q):
                raise RuntimeError('check violation: matriz_v_mm')
        if candidate.get('deducao_dobra_90_mm') is not None:
            bd = _to_dec(candidate['deducao_dobra_90_mm'])
            if (
                not (Decimal('0') <= bd <= Decimal('500'))
                or bd != bd.quantize(q)
                or bd >= Decimal('2') * (raio + esp)
            ):
                raise RuntimeError('check violation: deducao_dobra_90_mm')

    def _check_unique(self, candidate: dict, ignore_id: str | None = None):
        if not self._unique_check:
            return
        key = (
            candidate['user_id'],
            candidate['material_norm'],
            _to_dec(candidate['espessura_mm']),
            _to_dec(candidate['raio_interno_mm']),
            candidate['ferramenta_norm'],
        )
        for existing in self._rows:
            if ignore_id and existing['id'] == ignore_id:
                continue
            ekey = (
                existing['user_id'],
                existing['material_norm'],
                _to_dec(existing['espessura_mm']),
                _to_dec(existing['raio_interno_mm']),
                existing['ferramenta_norm'],
            )
            if key == ekey:
                raise RuntimeError(
                    'duplicate key value violates unique constraint '
                    '"parametros_dobra_usuario_condicao_uidx" (SQLSTATE 23505)'
                )

    def execute(self):
        with self._lock:
            now = datetime.now(timezone.utc).isoformat()
            if self._op == 'select':
                res = [dict(r) for r in self._rows if self._matches(r)]
                total = len(res)
                for col, desc in reversed(self._orders):
                    res.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
                if self._range is not None:
                    start, end = self._range
                    res = res[start : end + 1]
                if self._limit is not None:
                    res = res[: self._limit]
                if self._server_max_rows is not None and len(res) > self._server_max_rows:
                    res = res[: self._server_max_rows]
                return SimpleNamespace(
                    data=res,
                    count=total if self._count_mode == 'exact' else None,
                )

            if self._op == 'insert':
                row = dict(self._payload)
                row.setdefault('id', str(uuid4()))
                row.setdefault('created_at', now)
                row.setdefault('updated_at', now)
                self._check_db_constraints(row)
                self._check_unique(row)
                self._rows.append(row)
                return SimpleNamespace(data=[dict(row)], count=None)

            if self._op == 'update':
                updated = []
                for row in self._rows:
                    if self._matches(row):
                        candidate = {**row, **self._payload}
                        self._check_db_constraints(candidate)
                        self._check_unique(candidate, ignore_id=row['id'])
                        row.update(self._payload)
                        updated.append(dict(row))
                return SimpleNamespace(data=updated, count=None)

            if self._op == 'delete':
                removed = [dict(r) for r in self._rows if self._matches(r)]
                self._rows[:] = [r for r in self._rows if not self._matches(r)]
                return SimpleNamespace(data=removed, count=None)

            raise AssertionError(f'Operação não suportada: {self._op}')


class FakeSupabaseClient:
    def __init__(self, *, server_max_rows: int = 1000):
        self.tables: dict[str, list[dict]] = {TABELA_PARAMETROS_DOBRA: []}
        self.lock = threading.RLock()
        self.server_max_rows = server_max_rows

    def table(self, name: str):
        assert name == TABELA_PARAMETROS_DOBRA
        return FakeQuery(
            self.tables[name],
            self.lock,
            server_max_rows=self.server_max_rows,
        )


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
        lambda user_id, material=None, espessura_mm=None, materiais=None: ParametrosDobraStore(
            user_id, client=fake_db
        ).carregar_tabela(material=material, espessura_mm=espessura_mm, materiais=materiais),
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
        r_list0 = client.get('/configuracoes/parametros-dobra')
        assert r_list0.status_code == 200
        assert r_list0.json() == []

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

        r_fmat = client.get('/configuracoes/parametros-dobra', params={'material': 'aco carbono sae 1020'})
        assert r_fmat.status_code == 200
        assert len(r_fmat.json()) == 1
        assert r_fmat.json()[0]['id'] == criado['id']

        r_fesp = client.get('/configuracoes/parametros-dobra', params={'espessura_mm': 1.5})
        assert r_fesp.status_code == 200
        assert len(r_fesp.json()) == 1
        assert r_fesp.json()[0]['material'] == 'Inox 304'

        r_upd = client.put(
            f"/configuracoes/parametros-dobra/{criado['id']}",
            json=_payload_dobra(fator_k=0.395, metodo='coining', origem_calibracao='Recalibração maio/2026'),
        )
        assert r_upd.status_code == 200, r_upd.text
        assert r_upd.json()['fator_k'] == 0.395
        assert r_upd.json()['metodo'] == 'coining'
        assert r_upd.json()['origem_calibracao'] == 'Recalibração maio/2026'

        r_del = client.delete(f"/configuracoes/parametros-dobra/{criado['id']}")
        assert r_del.status_code == 204
        assert client.delete(f"/configuracoes/parametros-dobra/{criado['id']}").status_code == 404


@pytest.mark.parametrize(
    'campo,valor',
    [
        ('fator_k', -0.01),
        ('fator_k', 0.51),
        ('fator_k', 0.38126),  # > 4 casas decimais: nunca arredondar silenciosamente
        ('espessura_mm', 0.0),
        ('espessura_mm', 0.00004),  # arredondaria para 0.0000 e violaria > 0 no banco
        ('espessura_mm', 2.00005),  # > 4 casas decimais
        ('espessura_mm', 100.0001),
        ('espessura_mm', 101.0),
        ('raio_interno_mm', -0.1),
        ('raio_interno_mm', 3.00001),  # > 4 casas decimais
        ('raio_interno_mm', 500.0001),
        ('metodo', 'dobramento_magico'),
        ('matriz_v_mm', 0.0),
        ('matriz_v_mm', 0.00004),  # arredondaria para 0.0000
        ('matriz_v_mm', 16.00005),  # > 4 casas decimais
        ('deducao_dobra_90_mm', -1.0),
        ('deducao_dobra_90_mm', 3.60005),  # > 4 casas decimais
        ('deducao_dobra_90_mm', 10.0),  # igual a 2*(R+t) = 10.0 => arco neutro <= 0
        ('deducao_dobra_90_mm', 10.5),  # maior que 2*(R+t) = 10.0 => inválido fisicamente
        ('origem_calibracao', '   '),
        ('material', '   '),
        ('ferramenta', '   '),
    ],
)
def test_validacao_limites_e_precisao_sem_arredondamento(monkeypatch, campo, valor):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-a'})
    with TestClient(app) as client:
        res = client.post('/configuracoes/parametros-dobra', json=_payload_dobra(**{campo: valor}))
        assert res.status_code == 422, f'{campo}={valor} deveria retornar 422, veio {res.status_code}: {res.text}'


def test_limites_extremos_validos_e_separacao_exata_de_precisao(monkeypatch):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-prec'})

    with TestClient(app) as client:
        # Limites mínimos e máximos exatos aceitos e preservados sem arredondar
        r_min = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(
                material='Aço Fino',
                espessura_mm=0.0001,
                raio_interno_mm=0.0,
                ferramenta='V01',
                fator_k=0.0,
                matriz_v_mm=0.0001,
                deducao_dobra_90_mm=0.0,
            ),
        )
        assert r_min.status_code == 201, r_min.text
        assert r_min.json()['espessura_mm'] == 0.0001
        assert r_min.json()['fator_k'] == 0.0
        assert r_min.json()['matriz_v_mm'] == 0.0001
        assert r_min.json()['deducao_dobra_90_mm'] == 0.0

        r_max = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(
                material='Chapa Grossa',
                espessura_mm=100.0,
                raio_interno_mm=500.0,
                ferramenta='V500',
                fator_k=0.5,
                matriz_v_mm=500.0,
                deducao_dobra_90_mm=500.0,  # 500 < 2*(500+100)=1200 -> válido!
            ),
        )
        assert r_max.status_code == 201, r_max.text
        assert r_max.json()['espessura_mm'] == 100.0
        assert r_max.json()['fator_k'] == 0.5
        assert r_max.json()['deducao_dobra_90_mm'] == 500.0

        # Query param espessura_mm com >4 casas decimais deve retornar 422 (sem arredondar silenciosamente)
        assert client.get('/configuracoes/parametros-dobra', params={'espessura_mm': 2.00005}).status_code == 422

        # 2.0000 e 2.0001 são distintos (não colidem por abs_tol=1e-4!)
        r_20000 = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(espessura_mm=2.0, raio_interno_mm=3.0, ferramenta='V16-P3', fator_k=0.3812),
        )
        r_20001 = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(espessura_mm=2.0001, raio_interno_mm=3.0, ferramenta='V16-P3', fator_k=0.4123),
        )
        assert r_20000.status_code == 201
        assert r_20001.status_code == 201

        # Planificação em 2.0 usa K=0.3812 exato; em 2.0001 usa K=0.4123 exato; em 2.00005 bloqueia!
        p_20000 = client.post(
            '/agente-ia/planificar',
            json={'geometria': _geom_perfil_u_sem_k(), 'espessura_mm': 2.0, 'material': 'Aço Carbono SAE 1020'},
        ).json()
        assert p_20000['status'] == 'conferir'
        assert p_20000['fator_k'] == 0.3812

        p_20001 = client.post(
            '/agente-ia/planificar',
            json={'geometria': _geom_perfil_u_sem_k(), 'espessura_mm': 2.0001, 'material': 'Aço Carbono SAE 1020'},
        ).json()
        assert p_20001['status'] == 'conferir'
        assert p_20001['fator_k'] == 0.4123

        p_200005 = client.post(
            '/agente-ia/planificar',
            json={'geometria': _geom_perfil_u_sem_k(), 'espessura_mm': 2.00005, 'material': 'Aço Carbono SAE 1020'},
        ).json()
        assert p_200005['status'] == 'pendente'


def test_sem_truncamento_acima_de_500_e_1000_sem_ocultar_ambiguidade(monkeypatch):
    """Garante que >500 e >1000 calibrações nunca são truncadas e jamais ocultam ambiguidade."""
    # Simula servidor PostgREST padrão (max_rows=1000) com 1150 calibrações para o mesmo usuário
    db = FakeSupabaseClient(server_max_rows=1000)
    user_id = 'user-grande'
    store = ParametrosDobraStore(user_id, client=db, page_size=250)

    # Condição 1 (posição 0): Aço Carbono SAE 1020, t=2.0, R=3.0, ferramenta V16-P3
    store.criar(_payload_dobra_cond(ferramenta='V16-P3', fator_k=0.38))

    # Preenche 1148 outras calibrações (mesmo material e outros) ultrapassando 500 e 1000
    now = datetime.now(timezone.utc).isoformat()
    for i in range(1, 1149):
        esp = round(0.5 + (i % 90) * 0.1, 4)
        raio = round(1.0 + (i // 90) * 0.5, 4)
        if esp == 2.0 and raio == 3.0:
            raio = 3.25
        db.tables[TABELA_PARAMETROS_DOBRA].append({
            'id': f'{i:08d}-0000-0000-0000-000000000000',
            'user_id': user_id,
            'material': 'Aço Carbono SAE 1020',
            'material_norm': 'ACO CARBONO SAE 1020',
            'espessura_mm': esp,
            'raio_interno_mm': raio,
            'ferramenta': f'F-{i:04d}',
            'ferramenta_norm': f'F-{i:04d}',
            'fator_k': 0.37,
            'metodo': 'air_bending',
            'matriz_v_mm': 16.0,
            'deducao_dobra_90_mm': None,
            'origem_calibracao': f'Calibração #{i}',
            'created_at': now,
            'updated_at': now,
        })

    # Condição ambígua na posição 1150 (após 500 e após 1000!): mesma chave com outra ferramenta V12-P3
    db.tables[TABELA_PARAMETROS_DOBRA].append({
        'id': 'ffffffff-ffff-ffff-ffff-ffffffffffff',
        'user_id': user_id,
        'material': 'Aço Carbono SAE 1020',
        'material_norm': 'ACO CARBONO SAE 1020',
        'espessura_mm': 2.0,
        'raio_interno_mm': 3.0,
        'ferramenta': 'V12-P3',
        'ferramenta_norm': 'V12-P3',
        'fator_k': 0.35,
        'metodo': 'air_bending',
        'matriz_v_mm': 12.0,
        'deducao_dobra_90_mm': 3.6,
        'origem_calibracao': 'Calibração #1150',
        'created_at': now,
        'updated_at': now,
    })

    app = _build_app(db, monkeypatch, {'id': user_id})
    with TestClient(app) as client:
        # GET lista todas as 1150 calibrações sem truncar em 500 ou 1000
        todos = client.get('/configuracoes/parametros-dobra').json()
        assert len(todos) == 1150

        # Planificação sem ferramenta DEVE detectar V16-P3 (linha 1) e V12-P3 (linha 1150) e BLOQUEAR!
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

        # Planificação informando a ferramenta da linha 1150 resolve exatamente
        r_ok = client.post(
            '/agente-ia/planificar',
            json={
                'geometria': _geom_perfil_u_sem_k(),
                'espessura_mm': 2.0,
                'material': 'Aço Carbono SAE 1020',
                'ferramenta': 'V12-P3',
            },
        )
        assert r_ok.status_code == 200
        assert r_ok.json()['status'] == 'conferir'
        assert r_ok.json()['fator_k'] == 0.35

        # Duplicata de um registro além da posição 1000 continua bloqueada com 409
        r_dup = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(ferramenta='V12-P3', fator_k=0.39),
        )
        assert r_dup.status_code == 409


def test_paginacao_completa_mesmo_com_server_max_rows_menor_que_page_size():
    """Mesmo se PostgREST limitar db-max-rows=100 (< page_size=500), nenhuma calibração é perdida."""
    db = FakeSupabaseClient(server_max_rows=100)
    user_id = 'user-capped'
    now = datetime.now(timezone.utc).isoformat()

    # 550 ferramentas diferentes para a mesma (material, espessura=2.0), incluindo duas para R=3.0 (pos 0 e pos 549)
    for i in range(550):
        raio = 3.0 if i in (0, 549) else round(10.0 + i * 0.01, 4)
        db.tables[TABELA_PARAMETROS_DOBRA].append({
            'id': f'{i:08d}-1111-1111-1111-111111111111',
            'user_id': user_id,
            'material': 'Aço Carbono SAE 1020',
            'material_norm': 'ACO CARBONO SAE 1020',
            'espessura_mm': 2.0,
            'raio_interno_mm': raio,
            'ferramenta': f'MAT-{i:04d}',
            'ferramenta_norm': f'MAT-{i:04d}',
            'fator_k': 0.38,
            'metodo': 'air_bending',
            'matriz_v_mm': 16.0,
            'deducao_dobra_90_mm': None,
            'origem_calibracao': f'Ensaio {i}',
            'created_at': now,
            'updated_at': now,
        })

    store = ParametrosDobraStore(user_id, client=db, page_size=500)
    tabela = store.carregar_tabela(material='Aço Carbono SAE 1020', espessura_mm=2.0)
    assert len(tabela.condicoes) == 550
    matches = tabela.buscar_correspondencias('Aço Carbono SAE 1020', 2.0, 3.0)
    assert len(matches) == 2
    assert {m.ferramenta for m in matches} == {'MAT-0000', 'MAT-0549'}
    assert tabela.buscar_unica('Aço Carbono SAE 1020', 2.0, 3.0) is None


def _payload_dobra_cond(**overrides) -> CondicaoDobra:
    return CondicaoDobra(**_payload_dobra(**overrides))


def test_duplicidade_bloqueada_inclusive_normalizacao_e_update(monkeypatch):
    db = FakeSupabaseClient()
    app = _build_app(db, monkeypatch, {'id': 'user-a'})

    with TestClient(app) as client:
        r1 = client.post('/configuracoes/parametros-dobra', json=_payload_dobra())
        assert r1.status_code == 201
        id1 = r1.json()['id']

        assert client.post('/configuracoes/parametros-dobra', json=_payload_dobra()).status_code == 409

        r_dup2 = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(
                material='  ACO CARBONO SAE 1020  ',
                ferramenta=' v16-p3 ',
                fator_k=0.40,
            ),
        )
        assert r_dup2.status_code == 409

        r2 = client.post('/configuracoes/parametros-dobra', json=_payload_dobra(ferramenta='V12-P3'))
        assert r2.status_code == 201
        id2 = r2.json()['id']

        r_upd_dup = client.put(
            f'/configuracoes/parametros-dobra/{id2}',
            json=_payload_dobra(ferramenta='v16-p3'),
        )
        assert r_upd_dup.status_code == 409

        itens = client.get('/configuracoes/parametros-dobra').json()
        assert len(itens) == 2
        assert any(i['id'] == id1 and i['ferramenta'] == 'V16-P3' for i in itens)


def test_duplicidade_concorrente_real_multithread_mesmo_usuario_e_multiplos_usuarios(monkeypatch):
    """Corrida concorrente real (8 threads na barreira): exatamente 1 vence por usuário, resto recebe conflito."""
    db = FakeSupabaseClient()

    # Força janela de corrida entre pré-checagem e insert para exercitar a proteção atômica do índice único (23505)
    barreira_mesmo_user = threading.Barrier(8)
    orig_check = ParametrosDobraStore._verificar_duplicidade

    def _check_com_barreira(self, cond, ignorar_id=None):
        orig_check(self, cond, ignorar_id=ignorar_id)
        barreira_mesmo_user.wait(timeout=5)

    monkeypatch.setattr(ParametrosDobraStore, '_verificar_duplicidade', _check_com_barreira)

    def _worker_criar(uid: str, variacao_idx: int):
        store = ParametrosDobraStore(uid, client=db)
        mat = 'Aço Carbono SAE 1020' if variacao_idx % 2 == 0 else 'ACO CARBONO SAE 1020'
        ferr = 'V16-P3' if variacao_idx % 2 == 0 else 'v16-p3'
        try:
            store.criar(_payload_dobra_cond(material=mat, ferramenta=ferr))
            return 'created'
        except ParametroDobraDuplicadoError:
            return 'conflict'

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_worker_criar, 'user-race', i) for i in range(8)]
        outcomes = [f.result() for f in futs]

    assert outcomes.count('created') == 1
    assert outcomes.count('conflict') == 7
    assert len(db.tables[TABELA_PARAMETROS_DOBRA]) == 1

    # Agora corrida simultânea entre 2 usuários distintos (4 threads para A + 4 threads para B = 8)
    db2 = FakeSupabaseClient()
    barreira_multi = threading.Barrier(8)

    def _check_multi(self, cond, ignorar_id=None):
        orig_check(self, cond, ignorar_id=ignorar_id)
        barreira_multi.wait(timeout=5)

    monkeypatch.setattr(ParametrosDobraStore, '_verificar_duplicidade', _check_multi)

    def _worker_multi(uid: str, idx: int):
        store = ParametrosDobraStore(uid, client=db2)
        try:
            store.criar(_payload_dobra_cond(fator_k=0.38 if uid == 'user-a' else 0.42))
            return (uid, 'created')
        except ParametroDobraDuplicadoError:
            return (uid, 'conflict')

    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [('user-a', i) for i in range(4)] + [('user-b', i) for i in range(4)]
        futs = [pool.submit(_worker_multi, uid, idx) for uid, idx in jobs]
        res = [f.result() for f in futs]

    assert res.count(('user-a', 'created')) == 1
    assert res.count(('user-a', 'conflict')) == 3
    assert res.count(('user-b', 'created')) == 1
    assert res.count(('user-b', 'conflict')) == 3
    assert len(db2.tables[TABELA_PARAMETROS_DOBRA]) == 2


def test_duplicidade_concorrente_em_update(monkeypatch):
    db = FakeSupabaseClient()
    store = ParametrosDobraStore('user-upd', client=db)
    r1 = store.criar(_payload_dobra_cond(ferramenta='V16-P3'))
    r2 = store.criar(_payload_dobra_cond(ferramenta='V12-P3'))

    # Simula corrida onde a pré-checagem não viu o conflito mas o índice único do banco rejeita o UPDATE
    monkeypatch.setattr(ParametrosDobraStore, '_verificar_duplicidade', lambda self, cond, ignorar_id=None: None)
    with pytest.raises(ParametroDobraDuplicadoError):
        store.atualizar(r2['id'], _payload_dobra_cond(ferramenta='V16-P3'))

    # Ambos os registros permanecem íntegros
    itens = store.listar()
    assert len(itens) == 2
    assert {i['ferramenta'] for i in itens} == {'V16-P3', 'V12-P3'}
    assert any(i['id'] == r1['id'] for i in itens)


def test_autenticacao_obrigatoria_e_store_sem_usuario():
    with pytest.raises(ValueError):
        ParametrosDobraStore('')
    with pytest.raises(ValueError):
        ParametrosDobraStore('   ')

    app = FastAPI()
    app.include_router(config_router.router, prefix='/configuracoes')
    with TestClient(app) as client:
        assert client.get('/configuracoes/parametros-dobra').status_code in (401, 403)
        assert client.post('/configuracoes/parametros-dobra', json=_payload_dobra()).status_code in (401, 403)
        assert client.put(f'/configuracoes/parametros-dobra/{uuid4()}', json=_payload_dobra()).status_code in (401, 403)
        assert client.delete(f'/configuracoes/parametros-dobra/{uuid4()}').status_code in (401, 403)


def test_isolamento_estrito_entre_usuarios_no_crud_e_na_planificacao(monkeypatch):
    db = FakeSupabaseClient()
    current_user = {'id': 'tenant-user-a', 'email': 'a@fabrica.com'}
    app = _build_app(db, monkeypatch, current_user)

    with TestClient(app) as client:
        r_a = client.post('/configuracoes/parametros-dobra', json=_payload_dobra(fator_k=0.38))
        assert r_a.status_code == 201
        id_a = r_a.json()['id']

        current_user['id'] = 'tenant-user-b'

        assert client.get('/configuracoes/parametros-dobra').json() == []
        assert client.put(
            f'/configuracoes/parametros-dobra/{id_a}',
            json=_payload_dobra(fator_k=0.45),
        ).status_code == 404
        assert client.delete(f'/configuracoes/parametros-dobra/{id_a}').status_code == 404

        plan_payload = {
            'geometria': _geom_perfil_u_sem_k(),
            'espessura_mm': 2.0,
            'material': 'Aço Carbono SAE 1020',
            'ferramenta': 'V16-P3',
        }
        r_plan_b_bloq = client.post('/agente-ia/planificar', json=plan_payload)
        assert r_plan_b_bloq.status_code == 200
        assert r_plan_b_bloq.json()['status'] == 'pendente'

        r_b = client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(fator_k=0.42, origem_calibracao='Dobradeira Filial B'),
        )
        assert r_b.status_code == 201

        r_plan_b_ok = client.post('/agente-ia/planificar', json=plan_payload)
        assert r_plan_b_ok.status_code == 200
        body_b = r_plan_b_ok.json()
        assert body_b['status'] == 'conferir'
        assert body_b['fator_k'] == pytest.approx(0.42)
        assert 'Filial B' in body_b['evidencia_fator_k']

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
        assert client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(espessura_mm=1.5, raio_interno_mm=3.0, ferramenta='V12-P3', fator_k=0.36),
        ).status_code == 201
        assert client.post(
            '/configuracoes/parametros-dobra',
            json=_payload_dobra(espessura_mm=3.0, raio_interno_mm=3.0, ferramenta='V24-P3', fator_k=0.41),
        ).status_code == 201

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


def test_migracao_sql_possui_rls_nao_arredondamento_e_indice_unico():
    sql_path = Path(__file__).resolve().parents[1] / 'sql' / '015_parametros_dobra.sql'
    conteudo = sql_path.read_text(encoding='utf-8').lower()
    assert 'create table if not exists public.parametros_dobra' in conteudo
    assert 'enable row level security' in conteudo
    assert 'revoke all on table public.parametros_dobra from public, anon, authenticated' in conteudo
    assert 'auth.uid() = user_id' in conteudo
    assert 'create unique index if not exists parametros_dobra_usuario_condicao_uidx' in conteudo
    assert '(user_id, material_norm, espessura_mm, raio_interno_mm, ferramenta_norm)' in conteudo
    for col in ('espessura_mm', 'raio_interno_mm', 'fator_k', 'matriz_v_mm', 'deducao_dobra_90_mm'):
        assert f'{col} = trunc({col}, 4)' in conteudo
    assert 'deducao_dobra_90_mm < 2 * (raio_interno_mm + espessura_mm)' in conteudo
