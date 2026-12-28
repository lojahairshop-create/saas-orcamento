"""Homologação de confiabilidade em PostgreSQL descartável do fluxo industrial integrado.

Valida sequencialmente as migrações 001..016, concorrência real com sessões TCP
simultâneas, atomicidade, rollback, idempotência, isolamento entre usuários,
políticas RLS e privilégios mínimos por papel (anon, authenticated, service_role).
"""
from __future__ import annotations

import concurrent.futures
import glob
import json
import math
import os
import re
import shutil
import tempfile
import threading
import uuid
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.estoque import reservas
from app.estoque.schemas import EstoqueChapaCreate, EstoqueChapaUpdate

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"
SQL_TESTS_DIR = Path(__file__).resolve().parent / "sql"

try:
    import psycopg2  # type: ignore
except ImportError:
    psycopg2 = None

try:
    import pgserver  # type: ignore
except ImportError:
    pgserver = None


# ---------------------------------------------------------------------------
# Regressão de schema de entrada (executa sempre, independente de PostgreSQL)
# ---------------------------------------------------------------------------

def test_estoque_schema_rejeita_quantidade_negativa_dimensao_invalida_e_tipo_invalido():
    with pytest.raises(ValidationError):
        EstoqueChapaUpdate(quantidade=-1)
    with pytest.raises(ValidationError):
        EstoqueChapaUpdate(espessura=0)
    with pytest.raises(ValidationError):
        EstoqueChapaUpdate(largura=-10)
    with pytest.raises(ValidationError):
        EstoqueChapaUpdate(comprimento=0)
    with pytest.raises(ValidationError):
        EstoqueChapaUpdate(tipo_registro="sucata")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        EstoqueChapaCreate(material="INOX", espessura=2, largura=1000, comprimento=2000, quantidade=-1)
    with pytest.raises(ValidationError):
        EstoqueChapaCreate(material="INOX", espessura=2, largura=1000, comprimento=2000, tipo_registro="outro")  # type: ignore[arg-type]

    ok_update = EstoqueChapaUpdate(quantidade=0, espessura=2.0, largura=1000, comprimento=2000, tipo_registro="retalho")
    assert ok_update.quantidade == 0 and ok_update.tipo_registro == "retalho"


# ---------------------------------------------------------------------------
# Infraestrutura PostgreSQL descartável com papéis equivalentes ao Supabase
# ---------------------------------------------------------------------------

def _new_conn(uri: str, role: str | None = "service_role", user_id: str | None = None, autocommit: bool = False):
    assert psycopg2 is not None
    c = psycopg2.connect(uri)
    c.autocommit = autocommit
    with c.cursor() as cur:
        if role:
            cur.execute(f"SET ROLE {role}")
        if user_id:
            cur.execute("SELECT set_config('request.jwt.claim.sub', %s, false)", (str(user_id),))
    if not autocommit:
        c.commit()
    return c


def _insert_orcamento(cur, user_id: str, nesting_json, numero: str | None = None) -> str:
    oid = str(uuid.uuid4())
    num = numero or f"ORC-PG-{oid[:8]}"
    cur.execute(
        """
        INSERT INTO public.orcamentos (id, numero, created_by, cliente_nome, cliente_estado, nesting_json)
        VALUES (%s, %s, %s, 'Cliente Homologacao', 'SP', %s::jsonb)
        """,
        (oid, num, str(user_id), json.dumps(nesting_json)),
    )
    cur.execute(
        """
        INSERT INTO public.orcamento_itens (
            orcamento_id, descricao, material, tipo_material, espessura, largura, comprimento, perimetro,
            preco_kg, margem_lucro, velocidade, peck, tempo_corte_laser, area, peso_unitario, peso_chapa,
            pecas_por_chapa, qtd_chapas, sobra, retalho, peso_total, custo_mp, total_fabricacao,
            custo_basico, valor_venda_sem_imp, preco_unitario_com_imp, preco_total,
            icms_valor, ipi_valor, pis_valor, cofins_valor, total_tributos, total_nf, comissao
        ) VALUES (
            %s, 'Peca Teste', 'INOX', '304', 2, 100, 100, 400,
            20, 0.3, 5300, 1.1, 1, 0.01, 1, 10,
            1, 1, 0, 0, 1, 10, 10,
            20, 30, 40, 40,
            5, 2, 0.2, 1, 8.2, 42, 1
        )
        """,
        (oid,),
    )
    return oid


def _insert_estoque(
    cur,
    user_id: str,
    qty: int = 1,
    material: str = "INOX",
    tipo: str = "304",
    esp: float = 2,
    w: float = 1000,
    h: float = 2000,
    tipo_reg: str = "inteira",
) -> str:
    eid = str(uuid.uuid4())
    cur.execute(
        """
        INSERT INTO public.estoque_chapas
            (id, created_by, material, tipo_material, espessura, largura, comprimento, quantidade, tipo_registro)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (eid, str(user_id), material, tipo, esp, w, h, qty, tipo_reg),
    )
    return eid


def _plano_entry(
    indice: int,
    origem: str,
    estoque_id: str | None = None,
    material: str = "INOX",
    tipo: str = "304",
    tipo_reg: str = "inteira",
    esp: float = 2,
    w: float = 1000,
    h: float = 2000,
    candidatos: list | None = None,
) -> dict:
    return {
        "indice": indice,
        "origem": origem,
        "estoque_id": str(estoque_id) if estoque_id else None,
        "material": material,
        "tipo_material": tipo,
        "tipo_registro_estoque": tipo_reg if origem == "estoque" else None,
        "espessura": esp,
        "largura": w,
        "comprimento": h,
        "candidatos": candidatos if candidatos is not None else [{"x": 200, "y": 0, "largura": 800, "comprimento": 2000}],
    }


def _prazo_futuro() -> str:
    return (date.today() + timedelta(days=5)).isoformat()


def _bootstrap_e_migrar(uri: str) -> tuple[str, str, list[str], dict]:
    admin = psycopg2.connect(uri)
    admin.autocommit = True
    cur = admin.cursor()
    cur.execute("SELECT name FROM pg_available_extensions WHERE name IN ('uuid-ossp', 'pg_cron')")
    ext_disp = {r[0] for r in cur.fetchall()}

    cur.execute(
        """
        CREATE ROLE anon NOLOGIN NOINHERIT;
        CREATE ROLE authenticated NOLOGIN NOINHERIT;
        CREATE ROLE service_role NOLOGIN NOINHERIT BYPASSRLS;
        GRANT anon, authenticated, service_role TO CURRENT_USER;
        GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
        -- Padrão Supabase: service_role herda ALL em novas tabelas, exigindo REVOKE explícito
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO service_role;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO service_role;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO service_role;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO authenticated;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO authenticated;

        CREATE SCHEMA auth;
        GRANT USAGE ON SCHEMA auth TO anon, authenticated, service_role;
        CREATE TABLE auth.users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email text,
            raw_user_meta_data jsonb DEFAULT '{}'::jsonb
        );
        CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid;
        $$;
        GRANT EXECUTE ON FUNCTION auth.uid() TO anon, authenticated, service_role;
        """
    )

    if "pg_cron" not in ext_disp:
        cur.execute(
            """
            CREATE SCHEMA cron;
            CREATE FUNCTION cron.schedule(text, text, text) RETURNS bigint LANGUAGE sql AS $$ SELECT 1::bigint; $$;
            """
        )

    aplicadas = []
    legado = {}
    for path in sorted(glob.glob(str(SQL_DIR / "*.sql"))):
        nome = os.path.basename(path)
        sql = Path(path).read_text(encoding="utf-8")
        if "uuid-ossp" not in ext_disp:
            sql = re.sub(r'CREATE\s+EXTENSION\s+IF\s+NOT\s+EXISTS\s+"?uuid-ossp"?\s*;', "-- [local shim uuid-ossp]", sql, flags=re.I)
        if "pg_cron" not in ext_disp:
            sql = re.sub(r'CREATE\s+EXTENSION\s+IF\s+NOT\s+EXISTS\s+"?pg_cron"?\s*;', "-- [local shim pg_cron]", sql, flags=re.I)
        cur.execute(sql)
        aplicadas.append(nome)
        if nome.startswith("011_"):
            # Exercitar o upgrade de uma base em uso, não só um schema vazio.
            uid = str(uuid.uuid4())
            cur.execute("INSERT INTO auth.users (id,email) VALUES (%s,'legado@homolog.local')", (uid,))
            aprovado = _insert_orcamento(cur, uid, [{}])
            rascunho = _insert_orcamento(cur, uid, [])
            cur.execute("UPDATE public.orcamentos SET status='aprovado',total_nf=432.10,total_peso=12.345 WHERE id=%s", (aprovado,))
            chapa = _insert_estoque(cur, uid, qty=3)
            retalho = _insert_estoque(cur, uid, qty=1, tipo_reg="retalho", w=200, h=300)
            cur.execute("UPDATE public.estoque_chapas SET status='reservado',orcamento_id=%s WHERE id=%s", (rascunho, retalho))
            snapshots = {}
            for tabela, filtro, args in (
                ("orcamentos", "created_by=%s", (uid,)),
                ("orcamento_itens", "orcamento_id=ANY(%s::uuid[])", ([aprovado, rascunho],)),
                ("estoque_chapas", "created_by=%s", (uid,)),
            ):
                cur.execute(f"SELECT to_jsonb(t) FROM public.{tabela} t WHERE {filtro} ORDER BY id", args)
                snapshots[tabela] = [r[0] for r in cur.fetchall()]
            legado = dict(user=uid, aprovado=aprovado, rascunho=rascunho, chapa=chapa, retalho=retalho, snapshots=snapshots)

    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())
    cur.execute(
        "INSERT INTO auth.users (id, email) VALUES (%s, 'a@homolog.local'), (%s, 'b@homolog.local')",
        (user_a, user_b),
    )
    admin.close()
    return user_a, user_b, aplicadas, legado


def _validar_banco_descartavel(uri):
    """Nunca inicializar esquema/roles em banco remoto ou já utilizado."""
    if os.getenv("METALCUT_PG_DESCARTAVEL") != "1":
        raise RuntimeError("TEST_DATABASE_URL exige METALCUT_PG_DESCARTAVEL=1 e PostgreSQL local vazio.")
    dsn = psycopg2.extensions.parse_dsn(uri)
    # IP literal limita o teste a loopback; evita resolução de host, múltiplos
    # hosts/hostaddr e serviços de libpq que poderiam redirecionar a conexão.
    if (dsn.get("host") not in {"127.0.0.1", "::1"} or
            dsn.get("hostaddr", dsn.get("host")) != dsn.get("host") or
            dsn.get("service") or os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE")):
        raise RuntimeError("Somente servidor PostgreSQL descartável no loopback local.")
    conn = psycopg2.connect(uri)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("""
                SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                               WHERE n.nspname IN ('public', 'auth') AND c.relkind IN ('r','p','v','m','f'))
                    OR EXISTS (SELECT 1 FROM pg_namespace WHERE nspname='auth')
                    OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role'))
            """)
            if cur.fetchone()[0]:
                raise RuntimeError("Banco local não está vazio ou já contém papéis operacionais; use instância nova.")
    finally:
        conn.close()


def test_pg_uri_descartavel_rejeita_host_remoto_e_exige_opt_in(monkeypatch):
    if psycopg2 is None:
        pytest.skip("psycopg2 não instalado")
    monkeypatch.delenv("METALCUT_PG_DESCARTAVEL", raising=False)
    with pytest.raises(RuntimeError, match="METALCUT_PG_DESCARTAVEL"):
        _validar_banco_descartavel("postgresql://postgres@127.0.0.1/postgres")
    monkeypatch.setenv("METALCUT_PG_DESCARTAVEL", "1")
    with pytest.raises(RuntimeError, match="loopback"):
        _validar_banco_descartavel("postgresql://postgres@example.invalid/postgres")
    with pytest.raises(RuntimeError, match="loopback"):
        _validar_banco_descartavel("host=127.0.0.1 hostaddr=192.0.2.1 dbname=postgres")


@pytest.fixture(scope="module")
def pg_env():
    if psycopg2 is None:
        pytest.skip("psycopg2 não instalado; testes de PostgreSQL descartável ignorados.")

    external_uri = os.getenv("TEST_DATABASE_URL")
    if external_uri:
        _validar_banco_descartavel(external_uri)
        user_a, user_b, aplicadas, legado = _bootstrap_e_migrar(external_uri)
        yield {"uri": external_uri, "user_a": user_a, "user_b": user_b, "migracoes": aplicadas, "legado": legado}
        return

    if pgserver is None:
        pytest.skip("Nem TEST_DATABASE_URL nem pgserver disponíveis neste ambiente.")

    tmpdir = tempfile.mkdtemp(prefix="metalcut_pg_homolog_")
    pgdata = os.path.join(tmpdir, "pgdata")
    try:
        with pgserver.get_server(pgdata, cleanup_mode="delete") as pg:
            uri = pg.get_uri()
            user_a, user_b, aplicadas, legado = _bootstrap_e_migrar(uri)
            yield {"uri": uri, "user_a": user_a, "user_b": user_b, "migracoes": aplicadas, "legado": legado}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 1. Migrações 001..016 e scripts SQL existentes
# ---------------------------------------------------------------------------

def test_pg_guard_rejeita_banco_ja_inicializado(pg_env, monkeypatch):
    monkeypatch.setenv("METALCUT_PG_DESCARTAVEL", "1")
    dsn = psycopg2.extensions.parse_dsn(pg_env["uri"])
    if dsn.get("host") not in {"127.0.0.1", "::1"}:
        pytest.skip("Validação da URI explícita aplica-se a TCP loopback")
    with pytest.raises(RuntimeError, match="não está vazio"):
        _validar_banco_descartavel(pg_env["uri"])


def test_pg_todas_16_migracoes_aplicam_limpamente(pg_env):
    assert len(pg_env["migracoes"]) == 17
    assert pg_env["migracoes"][0] == "001_initial_schema.sql"
    assert pg_env["migracoes"][-1] == "017_op_direta_e_numero.sql"
    assert "011_arranjos.sql" in pg_env["migracoes"]
    assert "016_reserva_estoque_producao.sql" in pg_env["migracoes"]


def test_pg_op_direta_sem_arranjo_edita_numero_e_omite_valores(pg_env):
    uri, uid = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()
    with _new_conn(uri, role="service_role") as conn, conn.cursor() as cur:
        oid = _insert_orcamento(cur, uid, [], numero="ORC-DIRETA-ORIG")
        cur.execute(
            """
            UPDATE public.orcamento_itens
               SET source_metadata = '{"codigo":"737640069369","dimensao_exibicao":"Ø 26,67 X 1060"}'::jsonb,
                   observacoes = 'Acabamento escovado'
             WHERE orcamento_id = %s
            """,
            (oid,),
        )
        cur.execute(
            "SELECT public.aprovar_op_direta(%s, %s, %s::date, %s)",
            (oid, uid, prazo, "ORC-DIRETA-EDITADO"),
        )
        op_id = cur.fetchone()[0]
        assert op_id is not None

        cur.execute("SELECT numero, status FROM public.orcamentos WHERE id = %s", (oid,))
        orc_num, orc_status = cur.fetchone()
        assert orc_num == "ORC-DIRETA-EDITADO"
        assert orc_status == "aprovado"

        cur.execute(
            "SELECT numero, orcamento_numero, itens FROM public.ordens_producao WHERE id = %s",
            (op_id,),
        )
        op_num, op_orc_num, itens = cur.fetchone()
        assert op_num == "OP-ORC-DIRETA-EDITADO"
        assert op_orc_num == "ORC-DIRETA-EDITADO"
        assert len(itens) == 1
        item = itens[0]
        assert item["codigo"] == "737640069369"
        assert item["dimensao_exibicao"] == "Ø 26,67 X 1060"
        assert item["observacoes"] == "Acabamento escovado"
        for campo_comercial in ("preco_kg", "margem_lucro", "preco_total", "preco_unitario_com_imp", "custo_mp", "total_tributos"):
            assert campo_comercial not in item

        # Idempotência com mesmo prazo e número
        cur.execute(
            "SELECT public.aprovar_op_direta(%s, %s, %s::date, %s)",
            (oid, uid, prazo, "ORC-DIRETA-EDITADO"),
        )
        assert cur.fetchone()[0] == op_id

        # Número duplicado em outro orçamento falha com 23505
        oid2 = _insert_orcamento(cur, uid, [], numero="ORC-DIRETA-OUTRO")
        conn.commit()
        with pytest.raises(psycopg2.Error) as exc_info:
            cur.execute(
                "SELECT public.aprovar_op_direta(%s, %s, %s::date, %s)",
                (oid2, uid, prazo, "ORC-DIRETA-EDITADO"),
            )
        assert exc_info.value.pgcode == "23505"
        conn.rollback()

    # Verifica que o trigger update_arranjos_modtime funciona em public.arranjos
    c = _new_conn(pg_env["uri"])
    try:
        with c.cursor() as cur:
            cur.execute("SELECT proname FROM pg_proc WHERE proname = 'update_modified_column'")
            assert cur.fetchone() == ("update_modified_column",)
            cur.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'orcamento_itens'
                  AND column_name IN ('chapa_arranjada', 'valor_pintura', 'valor_final', 'source_metadata')
                """
            )
            cols = {r[0] for r in cur.fetchall()}
            assert cols == {"chapa_arranjada", "valor_pintura", "valor_final", "source_metadata"}
    finally:
        c.close()


def test_pg_upgrade_preserva_dados_legados_sem_gerar_op_ou_reservas(pg_env):
    anterior = pg_env["legado"]
    assert anterior
    c = _new_conn(pg_env["uri"])
    try:
        with c.cursor() as cur:
            for tabela, linhas in anterior["snapshots"].items():
                cur.execute(f"SELECT to_jsonb(t) FROM public.{tabela} t WHERE id=ANY(%s::uuid[]) ORDER BY id",
                            ([r["id"] for r in linhas],))
                novas = [r[0] for r in cur.fetchall()]
                assert [{k: r[k] for k in old} for old, r in zip(linhas, novas)] == linhas
                assert len(novas) == len(linhas)
                if tabela == "estoque_chapas":
                    assert all(r["quantidade_reservada"] == 0 for r in novas)
                if tabela == "orcamento_itens":
                    assert all(r["source_metadata"] is None for r in novas)
            for tabela in ("ordens_producao", "op_reserva_chapas"):
                cur.execute(f"SELECT count(*) FROM public.{tabela} WHERE user_id=%s", (anterior["user"],))
                assert cur.fetchone()[0] == 0
    finally:
        c.close()


def test_pg_scripts_sql_oficiais_ordens_e_reserva(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    # test_ordens_producao.sql
    c = _new_conn(uri)
    with c.cursor() as cur:
        o_apr = _insert_orcamento(cur, user_a, [{}])
        o_rep = _insert_orcamento(cur, user_a, [{}])
    c.commit()
    c.close()

    sql_op = "\n".join(
        line for line in (SQL_TESTS_DIR / "test_ordens_producao.sql").read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("\\")
    ).replace(":'aprovar_id'", f"'{o_apr}'").replace(":'reprovar_id'", f"'{o_rep}'")

    c = _new_conn(uri, role="service_role", autocommit=False)
    try:
        with c.cursor() as cur:
            cur.execute(sql_op)
    finally:
        c.close()

    # test_reserva_estoque_producao.sql
    sql_res = "\n".join(
        line for line in (SQL_TESTS_DIR / "test_reserva_estoque_producao.sql").read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("\\")
    ).replace(":'usuario_id'", f"'{user_a}'")

    c = _new_conn(uri, role=None, autocommit=False)
    try:
        with c.cursor() as cur:
            cur.execute(sql_res)
    finally:
        c.close()


def test_pg_salvar_rascunho_agente_concorrente_idempotente_e_hash_divergente(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    chave = str(uuid.uuid4())
    payload_hash = "a" * 64

    def _payload(orc_id: str, item_id: str):
        cab = {
            "id": orc_id, "numero": f"ORC-AG-{orc_id[:8]}", "status": "rascunho", "nesting_json": [{}],
            "cliente_nome": "Cliente Agente", "cliente_estado": "SP", "tipo_venda": "pecas",
            "ipi_rate": 0.05, "taxa_comissao": 0.03, "validade": 30,
            "total_preco": 100, "total_nf": 105, "total_tributos": 5, "total_comissao": 3,
            "total_peso": 1, "total_custo_mp": 50, "total_fabricacao": 50, "created_by": user_a,
        }
        itens = [{
            "id": item_id, "orcamento_id": orc_id, "descricao": "Peca Agente", "material": "INOX",
            "tipo_material": "304", "espessura": 2, "largura": 100, "comprimento": 100,
            "perimetro": 400, "num_entradas": 1, "quantidade": 1, "chapa_l": 1000, "chapa_c": 2000,
            "preco_kg": 20, "margem_lucro": 0.3, "beneficiamento": False, "chapa_arranjada": True,
            "origem_material": "chapa_inteira", "velocidade": 5300, "peck": 1.1, "tempo_corte_laser": 1,
            "area": 0.01, "peso_unitario": 1, "peso_chapa": 10, "pecas_por_chapa": 1, "qtd_chapas": 1,
            "sobra": 0, "retalho": 0, "peso_total": 1, "custo_mp": 50, "total_fabricacao": 50,
            "custo_basico": 100, "valor_venda_sem_imp": 100, "preco_unitario_com_imp": 100,
            "preco_total": 100, "icms_valor": 0, "ipi_valor": 5, "pis_valor": 0, "cofins_valor": 0,
            "total_tributos": 5, "total_nf": 105, "comissao": 3, "operacoes": [],
            "custo_extra": 0, "tempo_corte": 1, "preco_pintura_kg": 0, "valor_pintura": 0,
            "valor_final": 105, "source_metadata": {"codigo": "P1"},
        }]
        return cab, itens

    barrier = threading.Barrier(5)

    def worker(_):
        orc_id = str(uuid.uuid4())
        item_id = str(uuid.uuid4())
        cab, itens = _payload(orc_id, item_id)
        wc = _new_conn(uri)
        try:
            barrier.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.salvar_rascunho_agente(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (user_a, chave, payload_hash, json.dumps(cab), json.dumps(itens)),
                )
                oid = cur.fetchone()[0]
            wc.commit()
            return oid
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        futs = [ex.submit(worker, i) for i in range(5)]
        oids = [f.result() for f in futs]

    assert len(set(oids)) == 1
    oid_criado = oids[0]

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT count(*) FROM public.orcamento_itens WHERE orcamento_id=%s", (oid_criado,))
            assert cur.fetchone()[0] == 1
            # Mesma chave com hash divergente deve falhar
            cab2, itens2 = _payload(str(uuid.uuid4()), str(uuid.uuid4()))
            with pytest.raises(psycopg2.Error, match="Solicitação já utilizada"):
                cur.execute(
                    "SELECT public.salvar_rascunho_agente(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (user_a, chave, "b" * 64, json.dumps(cab2), json.dumps(itens2)),
                )
        c.rollback()
    finally:
        c.close()


# ---------------------------------------------------------------------------
# 2. Aprovações simultâneas disputando a última chapa, deadlock e atomicidade
# ---------------------------------------------------------------------------

def test_pg_aprovacoes_simultaneas_disputando_ultima_chapa(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()

    c = _new_conn(uri)
    with c.cursor() as cur:
        e_last = _insert_estoque(cur, user_a, qty=1)
        orcs = [_insert_orcamento(cur, user_a, [{}]) for _ in range(6)]
        snaps = []
        for oid in orcs:
            cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (oid, user_a))
            snaps.append(cur.fetchone()[0])
    c.commit()
    c.close()

    plano = [_plano_entry(0, "estoque", e_last)]
    barrier = threading.Barrier(6)

    def worker(idx: int):
        wc = _new_conn(uri)
        try:
            barrier.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (orcs[idx], user_a, prazo, json.dumps(snaps[idx]), json.dumps(plano)),
                )
                op_id = cur.fetchone()[0]
            wc.commit()
            return ("ok", orcs[idx], op_id)
        except Exception as exc:
            wc.rollback()
            return ("err", orcs[idx], str(exc).strip())
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(worker, i) for i in range(6)]
        results = [f.result() for f in futs]

    winners = [r for r in results if r[0] == "ok"]
    losers = [r for r in results if r[0] == "err"]
    assert len(winners) == 1
    assert len(losers) == 5
    assert all("Chapa indisponível" in r[2] for r in losers)

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (e_last,))
            assert cur.fetchone() == (0, 1)
            cur.execute("SELECT count(*) FROM public.ordens_producao WHERE orcamento_id = ANY(%s::uuid[])", (orcs,))
            assert cur.fetchone()[0] == 1
            cur.execute("SELECT count(*) FROM public.orcamentos WHERE id = ANY(%s::uuid[]) AND status='rascunho'", (orcs,))
            assert cur.fetchone()[0] == 5
    finally:
        c.close()


def test_pg_concorrencia_multi_chapas_ordem_inversa_sem_deadlock_e_rollback_atomico(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()

    c = _new_conn(uri)
    with c.cursor() as cur:
        e1 = _insert_estoque(cur, user_a, qty=2)
        e2 = _insert_estoque(cur, user_a, qty=1)
        o_ab = _insert_orcamento(cur, user_a, [{}, {}])
        o_ba = _insert_orcamento(cur, user_a, [{}, {}])
        cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_ab, user_a))
        s_ab = cur.fetchone()[0]
        cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_ba, user_a))
        s_ba = cur.fetchone()[0]
    c.commit()
    c.close()

    p_ab = [_plano_entry(0, "estoque", e1), _plano_entry(1, "estoque", e2)]
    p_ba = [_plano_entry(0, "estoque", e2), _plano_entry(1, "estoque", e1)]
    barrier = threading.Barrier(2)

    def worker(oid, snap, pl):
        wc = _new_conn(uri)
        try:
            barrier.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (oid, user_a, prazo, json.dumps(snap), json.dumps(pl)),
                )
                op_id = cur.fetchone()[0]
            wc.commit()
            return ("ok", oid, op_id)
        except Exception as exc:
            wc.rollback()
            return ("err", oid, type(exc).__name__, str(exc).strip())
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f1 = ex.submit(worker, o_ab, s_ab, p_ab)
        f2 = ex.submit(worker, o_ba, s_ba, p_ba)
        res = [f1.result(), f2.result()]

    oks = [r for r in res if r[0] == "ok"]
    errs = [r for r in res if r[0] == "err"]
    assert len(oks) == 1 and len(errs) == 1
    assert "Deadlock" not in errs[0][2]
    assert "Chapa indisponível" in errs[0][3]

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (e1,))
            assert cur.fetchone() == (1, 1)
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (e2,))
            assert cur.fetchone() == (0, 1)
            cur.execute("SELECT count(*) FROM public.ordens_producao WHERE orcamento_id IN (%s, %s)", (o_ab, o_ba))
            assert cur.fetchone()[0] == 1
    finally:
        c.close()


def test_pg_mesmo_orcamento_duplicando_chapa_alem_do_saldo_faz_rollback_total(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            e1 = _insert_estoque(cur, user_a, qty=1)
            oid = _insert_orcamento(cur, user_a, [{}, {}])
            cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (oid, user_a))
            snap = cur.fetchone()[0]
            plano = [_plano_entry(0, "estoque", e1), _plano_entry(1, "estoque", e1)]
        c.commit()

        with c.cursor() as cur:
            with pytest.raises(psycopg2.Error, match="Chapa indisponível"):
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (oid, user_a, prazo, json.dumps(snap), json.dumps(plano)),
                )
        c.rollback()

        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (e1,))
            assert cur.fetchone() == (1, 0)
            cur.execute("SELECT status FROM public.orcamentos WHERE id=%s", (oid,))
            assert cur.fetchone() == ("rascunho",)
            cur.execute("SELECT count(*) FROM public.ordens_producao WHERE orcamento_id=%s", (oid,))
            assert cur.fetchone()[0] == 0
    finally:
        c.close()


def test_pg_aprovacao_concorrente_idempotente_e_planos_conflitantes(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()

    # 5 chamadas simultâneas idênticas para o mesmo orçamento
    c = _new_conn(uri)
    with c.cursor() as cur:
        e_idem = _insert_estoque(cur, user_a, qty=2)
        o_idem = _insert_orcamento(cur, user_a, [{}])
        cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_idem, user_a))
        s_idem = cur.fetchone()[0]
    c.commit()
    c.close()

    p_idem = [_plano_entry(0, "estoque", e_idem)]
    b5 = threading.Barrier(5)

    def idem_worker(_):
        wc = _new_conn(uri)
        try:
            b5.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (o_idem, user_a, prazo, json.dumps(s_idem), json.dumps(p_idem)),
                )
                op_id = cur.fetchone()[0]
            wc.commit()
            return op_id
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        futs = [ex.submit(idem_worker, i) for i in range(5)]
        op_ids = [f.result() for f in futs]

    assert len(set(op_ids)) == 1
    c = _new_conn(uri)
    with c.cursor() as cur:
        cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (e_idem,))
        assert cur.fetchone() == (1, 1)

    # 2 chamadas simultâneas para o mesmo orçamento com planos distintos -> exatamente 1 vence
    with c.cursor() as cur:
        ea = _insert_estoque(cur, user_a, qty=1)
        eb = _insert_estoque(cur, user_a, qty=1)
        o_conf = _insert_orcamento(cur, user_a, [{}])
        cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_conf, user_a))
        s_conf = cur.fetchone()[0]
    c.commit()
    c.close()

    b2 = threading.Barrier(2)

    def conf_worker(eid):
        wc = _new_conn(uri)
        try:
            b2.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (o_conf, user_a, prazo, json.dumps(s_conf), json.dumps([_plano_entry(0, "estoque", eid)])),
                )
                op_id = cur.fetchone()[0]
            wc.commit()
            return ("ok", eid, op_id)
        except Exception as exc:
            wc.rollback()
            return ("err", eid, str(exc).strip())
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        fa = ex.submit(conf_worker, ea)
        fb = ex.submit(conf_worker, eb)
        rc = [fa.result(), fb.result()]

    oks = [r for r in rc if r[0] == "ok"]
    errs = [r for r in rc if r[0] == "err"]
    assert len(oks) == 1 and len(errs) == 1
    assert "já aprovado com outro plano" in errs[0][2]
    loser_e = errs[0][1]
    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (loser_e,))
            assert cur.fetchone() == (1, 0)
    finally:
        c.close()


def test_pg_concorrencia_mutacao_item_vs_aprovacao(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()

    c = _new_conn(uri)
    with c.cursor() as cur:
        e_mut = _insert_estoque(cur, user_a, qty=1)
        o_mut = _insert_orcamento(cur, user_a, [{}])
        cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_mut, user_a))
        s_mut = cur.fetchone()[0]
    c.commit()
    c.close()

    barrier = threading.Barrier(2)

    def mut_worker():
        wc = _new_conn(uri)
        try:
            barrier.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute("UPDATE public.orcamento_itens SET quantidade = 5 WHERE orcamento_id = %s", (o_mut,))
            wc.commit()
            return ("ok", "mut")
        except Exception as exc:
            wc.rollback()
            return ("err", "mut", str(exc).strip())
        finally:
            wc.close()

    def apr_worker():
        wc = _new_conn(uri)
        try:
            barrier.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (o_mut, user_a, prazo, json.dumps(s_mut), json.dumps([_plano_entry(0, "estoque", e_mut)])),
                )
                op_id = cur.fetchone()[0]
            wc.commit()
            return ("ok", "apr", op_id)
        except Exception as exc:
            wc.rollback()
            return ("err", "apr", str(exc).strip())
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        fm = ex.submit(mut_worker)
        fa = ex.submit(apr_worker)
        res = [fm.result(), fa.result()]

    oks = [r for r in res if r[0] == "ok"]
    errs = [r for r in res if r[0] == "err"]
    assert len(oks) == 1 and len(errs) == 1

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (e_mut,))
            q, qr = cur.fetchone()
            if oks[0][1] == "mut":
                assert (q, qr) == (1, 0)
                assert "Orçamento alterado" in errs[0][2]
            else:
                assert (q, qr) == (0, 1)
                assert "OP com plano de material" in errs[0][2]
    finally:
        c.close()


def test_pg_nesting_nao_array_retorna_erro_tratavel_p0001(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()
    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            oid = _insert_orcamento(cur, user_a, {"invalido": True})
            cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (oid, user_a))
            snap = cur.fetchone()[0]
            with pytest.raises(psycopg2.Error, match="Plano de chapas incompleto") as exc_info:
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (oid, user_a, prazo, json.dumps(snap), json.dumps([_plano_entry(0, "compra")])),
                )
            assert exc_info.value.pgcode == "P0001"
        c.rollback()
    finally:
        c.close()


# ---------------------------------------------------------------------------
# 3. Confirmações simultâneas de corte, devolução e cadastro de retalhos
# ---------------------------------------------------------------------------

def _aprovar_fixture(uri: str, user_id: str, qty: int = 1, num_chapas: int = 1, candidatos: list | None = None):
    prazo = _prazo_futuro()
    c = _new_conn(uri)
    with c.cursor() as cur:
        eid = _insert_estoque(cur, user_id, qty=qty)
        oid = _insert_orcamento(cur, user_id, [{} for _ in range(num_chapas)])
        cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (oid, user_id))
        snap = cur.fetchone()[0]
        plano = [_plano_entry(i, "estoque", eid, candidatos=candidatos) for i in range(num_chapas)]
        cur.execute(
            "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
            (oid, user_id, prazo, json.dumps(snap), json.dumps(plano)),
        )
        op_id = cur.fetchone()[0]
        cur.execute("SELECT id FROM public.op_reserva_chapas WHERE op_id=%s ORDER BY indice", (op_id,))
        chapa_ids = [r[0] for r in cur.fetchall()]
    c.commit()
    c.close()
    return eid, oid, op_id, chapa_ids


def test_pg_confirmacoes_simultaneas_corte_identico_sem_duplicidade(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    eid, oid, op_id, [chapa_id] = _aprovar_fixture(uri, user_a, qty=2, num_chapas=1)
    conf = {
        "acao": "corte",
        "confirmado": True,
        "compra_recebida": False,
        "retalhos": [{"x": 200, "y": 0, "largura": 300, "comprimento": 400}],
    }
    b5 = threading.Barrier(5)

    def worker(_):
        wc = _new_conn(uri)
        try:
            b5.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)",
                    (op_id, chapa_id, user_a, json.dumps(conf)),
                )
                row = cur.fetchone()[0]
            wc.commit()
            return row["estado"]
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        futs = [ex.submit(worker, i) for i in range(5)]
        estados = [f.result() for f in futs]

    assert estados == ["consumida"] * 5
    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (eid,))
            assert cur.fetchone() == (1, 0)
            cur.execute("SELECT id, largura, comprimento FROM public.estoque_chapas WHERE gerado_por_orcamento_id=%s", (oid,))
            rets = cur.fetchall()
            assert len(rets) == 1
            assert (float(rets[0][1]), float(rets[0][2])) == (300.0, 400.0)
    finally:
        c.close()


def test_pg_concorrencia_corte_vs_liberar_na_mesma_chapa(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    eid, oid, op_id, [chapa_id] = _aprovar_fixture(uri, user_a, qty=1, num_chapas=1)
    conf_corte = {"acao": "corte", "confirmado": True, "compra_recebida": False, "retalhos": [{"x": 200, "y": 0, "largura": 300, "comprimento": 400}]}
    conf_lib = {"acao": "liberar", "confirmado": True, "compra_recebida": False, "retalhos": []}
    b2 = threading.Barrier(2)

    def worker(conf):
        wc = _new_conn(uri)
        try:
            b2.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op_id, chapa_id, user_a, json.dumps(conf)))
                row = cur.fetchone()[0]
            wc.commit()
            return ("ok", conf["acao"], row["estado"])
        except Exception as exc:
            wc.rollback()
            return ("err", conf["acao"], str(exc).strip())
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        fc = ex.submit(worker, conf_corte)
        fl = ex.submit(worker, conf_lib)
        res = [fc.result(), fl.result()]

    oks = [r for r in res if r[0] == "ok"]
    errs = [r for r in res if r[0] == "err"]
    assert len(oks) == 1 and len(errs) == 1
    assert "Movimento já encerrado" in errs[0][2]

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (eid,))
            q, qr = cur.fetchone()
            cur.execute("SELECT count(*) FROM public.estoque_chapas WHERE gerado_por_orcamento_id=%s", (oid,))
            nret = cur.fetchone()[0]
            if oks[0][1] == "corte":
                assert (q, qr, nret) == (0, 0, 1)
            else:
                assert (q, qr, nret) == (1, 0, 0)
    finally:
        c.close()


def test_pg_devolucao_simultanea_5x_nao_infla_estoque(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    eid, _, op_id, [chapa_id] = _aprovar_fixture(uri, user_a, qty=1, num_chapas=1)
    conf_lib = {"acao": "liberar", "confirmado": True, "compra_recebida": False, "retalhos": []}
    b5 = threading.Barrier(5)

    def worker(_):
        wc = _new_conn(uri)
        try:
            b5.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op_id, chapa_id, user_a, json.dumps(conf_lib)))
                row = cur.fetchone()[0]
            wc.commit()
            return row["estado"]
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        futs = [ex.submit(worker, i) for i in range(5)]
        assert [f.result() for f in futs] == ["liberada"] * 5

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (eid,))
            assert cur.fetchone() == (1, 0)
    finally:
        c.close()


def test_pg_duas_chapas_mesmo_estoque_corte_e_devolucao_simultaneos(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    eid, oid, op_id, [ch0, ch1] = _aprovar_fixture(uri, user_a, qty=2, num_chapas=2)
    conf_corte = {"acao": "corte", "confirmado": True, "compra_recebida": False, "retalhos": [{"x": 200, "y": 0, "largura": 300, "comprimento": 400}]}
    conf_lib = {"acao": "liberar", "confirmado": True, "compra_recebida": False, "retalhos": []}
    b2 = threading.Barrier(2)

    def worker(ch_id, conf):
        wc = _new_conn(uri)
        try:
            b2.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op_id, ch_id, user_a, json.dumps(conf)))
                row = cur.fetchone()[0]
            wc.commit()
            return row["estado"]
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f0 = ex.submit(worker, ch0, conf_corte)
        f1 = ex.submit(worker, ch1, conf_lib)
        assert [f0.result(), f1.result()] == ["consumida", "liberada"]

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (eid,))
            assert cur.fetchone() == (1, 0)
            cur.execute("SELECT count(*) FROM public.estoque_chapas WHERE gerado_por_orcamento_id=%s", (oid,))
            assert cur.fetchone()[0] == 1
    finally:
        c.close()


def test_pg_concorrencia_liberar_op1_vs_aprovar_op2_mesmo_estoque(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()
    eid, _, op1, [ch1] = _aprovar_fixture(uri, user_a, qty=1, num_chapas=1)

    c = _new_conn(uri)
    with c.cursor() as cur:
        o2 = _insert_orcamento(cur, user_a, [{}])
        cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o2, user_a))
        s2 = cur.fetchone()[0]
    c.commit()
    c.close()

    conf_lib = {"acao": "liberar", "confirmado": True, "compra_recebida": False, "retalhos": []}
    b2 = threading.Barrier(2)

    def lib_w():
        wc = _new_conn(uri)
        try:
            b2.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op1, ch1, user_a, json.dumps(conf_lib)))
            wc.commit()
            return ("ok", "lib")
        finally:
            wc.close()

    def apr_w():
        wc = _new_conn(uri)
        try:
            b2.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (o2, user_a, prazo, json.dumps(s2), json.dumps([_plano_entry(0, "estoque", eid)])),
                )
            wc.commit()
            return ("ok", "apr2")
        except Exception as exc:
            wc.rollback()
            return ("err", "apr2", type(exc).__name__, str(exc).strip())
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        fl = ex.submit(lib_w)
        fa = ex.submit(apr_w)
        r_lib, r_apr = fl.result(), fa.result()

    assert r_lib == ("ok", "lib")
    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (eid,))
            q, qr = cur.fetchone()
            assert q + qr == 1
            if r_apr[0] == "ok":
                assert (q, qr) == (0, 1)
            else:
                assert "Deadlock" not in r_apr[2]
                assert (q, qr) == (1, 0)
    finally:
        c.close()


def test_pg_retalhos_validacao_limites_sobreposicao_e_reuso_em_nova_op(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()
    candidatos = [
        {"x": 200, "y": 0, "largura": 300, "comprimento": 2000},
        {"x": 500, "y": 0, "largura": 500, "comprimento": 2000},
    ]
    _, oid1, op1, [ch1] = _aprovar_fixture(uri, user_a, qty=1, num_chapas=1, candidatos=candidatos)

    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            # Sobreposição rejeitada
            cur.execute("SAVEPOINT sp1")
            with pytest.raises(psycopg2.Error, match="Retalhos sobrepostos"):
                cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op1, ch1, user_a, json.dumps({
                    "acao": "corte", "confirmado": True, "retalhos": [
                        {"x": 200, "y": 0, "largura": 200, "comprimento": 500},
                        {"x": 350, "y": 100, "largura": 150, "comprimento": 500},
                    ],
                })))
            cur.execute("ROLLBACK TO SAVEPOINT sp1")

            # 3 casas decimais rejeitadas
            cur.execute("SAVEPOINT sp2")
            with pytest.raises(psycopg2.Error, match="Retalho fora"):
                cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op1, ch1, user_a, json.dumps({
                    "acao": "corte", "confirmado": True, "retalhos": [
                        {"x": 200, "y": 0, "largura": 200.123, "comprimento": 500},
                    ],
                })))
            cur.execute("ROLLBACK TO SAVEPOINT sp2")

            # Cruzando duas faixas externas rejeitado
            cur.execute("SAVEPOINT sp3")
            with pytest.raises(psycopg2.Error, match="Retalho fora"):
                cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op1, ch1, user_a, json.dumps({
                    "acao": "corte", "confirmado": True, "retalhos": [
                        {"x": 400, "y": 0, "largura": 200, "comprimento": 500},
                    ],
                })))
            cur.execute("ROLLBACK TO SAVEPOINT sp3")

            # Adjacentes em duas faixas com até 2 casas decimais -> aceito
            cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op1, ch1, user_a, json.dumps({
                "acao": "corte", "confirmado": True, "compra_recebida": False, "retalhos": [
                    {"x": 200, "y": 0, "largura": 300.00, "comprimento": 400.25},
                    {"x": 500, "y": 0, "largura": 250.50, "comprimento": 400.25},
                ],
            })))
            cur.execute(
                "SELECT id, largura, comprimento FROM public.estoque_chapas WHERE gerado_por_orcamento_id=%s ORDER BY largura",
                (oid1,),
            )
            rets = cur.fetchall()
            assert len(rets) == 2
            ret_id, ret_w, ret_h = rets[0]

            # Reúso imediato do retalho cadastrado em uma segunda OP
            oid2 = _insert_orcamento(cur, user_a, [{}])
            cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (oid2, user_a))
            s2 = cur.fetchone()[0]
            pl2 = [_plano_entry(0, "estoque", ret_id, tipo_reg="retalho", w=float(ret_w), h=float(ret_h),
                                candidatos=[{"x": 100, "y": 0, "largura": 150.5, "comprimento": float(ret_h)}])]
            cur.execute(
                "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                (oid2, user_a, prazo, json.dumps(s2), json.dumps(pl2)),
            )
            op2 = cur.fetchone()[0]
            cur.execute("SELECT id FROM public.op_reserva_chapas WHERE op_id=%s", (op2,))
            ch2 = cur.fetchone()[0]
            cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)", (op2, ch2, user_a, json.dumps({
                "acao": "corte", "confirmado": True, "compra_recebida": False, "retalhos": [
                    {"x": 100, "y": 0, "largura": 120.25, "comprimento": 200.50},
                ],
            })))
            cur.execute("SELECT quantidade, quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (ret_id,))
            assert cur.fetchone() == (0, 0)
            cur.execute("SELECT count(*) FROM public.estoque_chapas WHERE gerado_por_orcamento_id=%s", (oid2,))
            assert cur.fetchone()[0] == 1
        c.commit()
    finally:
        c.close()


def test_pg_roundtrip_python_montar_chapas_e_retry_idempotente(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    prazo = _prazo_futuro()
    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            e_rt = _insert_estoque(cur, user_a, qty=1, material="Inox", tipo="a 304", esp=2, w=1000, h=2000, tipo_reg="retalho")
            o_rt = str(uuid.uuid4())
            it_rt = str(uuid.uuid4())
            nesting_rt = [{
                "source_item_ids": [it_rt],
                "modo_cobranca": "contorno_inteligente",
                "dimensao": [1000.0, 2000.0],
                "origem": "estoque",
                "estoque_id": e_rt,
                "tipo_registro": "retalho",
                "identidade_estoque": {"material": "Inox", "tipo_material": "a 304"},
                "placements": [{"part_id": "P1_0", "x": 5, "y": 5, "rotation": 0}],
                "analise_cobranca": {
                    "decisao": "chapa_menos_retalhos",
                    "retalhos_candidatos": [{"x": 200.0, "y": 0.0, "largura": 800.0, "comprimento": 2000.0}],
                },
            }]
            cur.execute(
                "INSERT INTO public.orcamentos (id, numero, created_by, cliente_nome, cliente_estado, nesting_json) VALUES (%s,%s,%s,'Cli RT','SP',%s::jsonb)",
                (o_rt, f"ORC-RT-{o_rt[:8]}", user_a, json.dumps(nesting_rt)),
            )
            cur.execute(
                """
                INSERT INTO public.orcamento_itens (
                    id, orcamento_id, descricao, material, tipo_material, espessura, largura, comprimento, perimetro,
                    preco_kg, margem_lucro, velocidade, peck, tempo_corte_laser, area, peso_unitario, peso_chapa,
                    pecas_por_chapa, qtd_chapas, sobra, retalho, peso_total, custo_mp, total_fabricacao,
                    custo_basico, valor_venda_sem_imp, preco_unitario_com_imp, preco_total,
                    icms_valor, ipi_valor, pis_valor, cofins_valor, total_tributos, total_nf, comissao, source_metadata
                ) VALUES (
                    %s, %s, 'P1', 'INOX', 'A 304', 2.00, 100, 100, 400,
                    20, 0.3, 5300, 1.1, 1, 0.01, 1, 10,
                    1, 1, 0, 0, 1, 10, 10,
                    20, 30, 40, 40,
                    5, 2, 0.2, 1, 8.2, 42, 1, '{"codigo":"P1"}'::jsonb
                )
                """,
                (it_rt, o_rt),
            )
        c.commit()

        with c.cursor() as cur:
            cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_rt, user_a))
            snap1 = json.loads(json.dumps(cur.fetchone()[0]))
            chapas = reservas.montar_chapas(snap1)
            p_chapas = []
            for ch in chapas:
                d = dict(ch)
                fixa, eid_f = d.pop("origem_fixa"), d.pop("estoque_id_fixo")
                d.update({"indice": d["indice"], "origem": fixa, "estoque_id": eid_f})
                p_chapas.append(d)

            cur.execute(
                "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                (o_rt, user_a, prazo, json.dumps(snap1), json.dumps(p_chapas)),
            )
            op1 = cur.fetchone()[0]

            cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_rt, user_a))
            snap2 = json.loads(json.dumps(cur.fetchone()[0]))
            assert reservas._fingerprint(snap1) == reservas._fingerprint(snap2)

            cur.execute(
                "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                (o_rt, user_a, prazo, json.dumps(snap2), json.dumps(p_chapas)),
            )
            op2 = cur.fetchone()[0]
            assert op1 == op2
        c.commit()
    finally:
        c.close()


# ---------------------------------------------------------------------------
# 4. Isolamento entre usuários, políticas RLS, privilégios mínimos e integridade
# ---------------------------------------------------------------------------

def test_pg_rls_isolamento_usuarios_e_antibypass_authenticated_e_anon(pg_env):
    uri, user_a, user_b = pg_env["uri"], pg_env["user_a"], pg_env["user_b"]
    prazo = _prazo_futuro()

    # Setup fixtures
    e_res, o_res, op_res, [ch_res] = _aprovar_fixture(uri, user_a, qty=1, num_chapas=1)
    c = _new_conn(uri)
    with c.cursor() as cur:
        e_a = _insert_estoque(cur, user_a, qty=3)
        e_b = _insert_estoque(cur, user_b, qty=3)
        o_a = _insert_orcamento(cur, user_a, [{}])
        o_b = _insert_orcamento(cur, user_b, [{}])
    c.commit()
    c.close()

    # authenticated USER_A
    ca = _new_conn(uri, role="authenticated", user_id=user_a)
    try:
        with ca.cursor() as cur:
            # Isolamento em estoque_chapas
            cur.execute("SELECT id FROM public.estoque_chapas WHERE id=%s", (e_b,))
            assert cur.fetchall() == []
            cur.execute("UPDATE public.estoque_chapas SET quantidade=99 WHERE id=%s", (e_b,))
            assert cur.rowcount == 0
            cur.execute("SELECT id FROM public.estoque_chapas WHERE id=%s", (e_a,))
            assert len(cur.fetchall()) == 1

            # Não pode inserir estoque em nome de USER_B
            cur.execute("SAVEPOINT sp_ins_b")
            with pytest.raises(psycopg2.Error, match="row-level security"):
                cur.execute(
                    "INSERT INTO public.estoque_chapas(created_by,material,espessura,largura,comprimento,quantidade) VALUES (%s,'INOX',2,1000,2000,1)",
                    (user_b,),
                )
            cur.execute("ROLLBACK TO SAVEPOINT sp_ins_b")

            # Não pode burlar trigger via metalcut.movimento_op como authenticated
            cur.execute("SAVEPOINT sp_bypass")
            cur.execute("SELECT set_config('metalcut.movimento_op', 'on', true)")
            with pytest.raises(psycopg2.Error, match="Estoque com reserva ativa"):
                cur.execute("UPDATE public.estoque_chapas SET quantidade=10 WHERE id=%s", (e_res,))
            cur.execute("ROLLBACK TO SAVEPOINT sp_bypass")

            # Não pode aprovar orçamento diretamente via UPDATE como authenticated
            cur.execute("SAVEPOINT sp_dir_apr")
            with pytest.raises(psycopg2.Error):
                cur.execute("UPDATE public.orcamentos SET status='aprovado', prazo_op=%s WHERE id=%s", (prazo, o_a))
            cur.execute("ROLLBACK TO SAVEPOINT sp_dir_apr")

            # Não pode transferir ownership de orçamento para USER_B
            cur.execute("SAVEPOINT sp_chown")
            with pytest.raises(psycopg2.Error, match="row-level security"):
                cur.execute("UPDATE public.orcamentos SET created_by=%s WHERE id=%s", (user_b, o_a))
            cur.execute("ROLLBACK TO SAVEPOINT sp_chown")

            # Não pode editar orçamento nem deletar item de OP já reservada
            cur.execute("SAVEPOINT sp_ed_op")
            with pytest.raises(psycopg2.Error, match="OP com plano de material"):
                cur.execute("UPDATE public.orcamentos SET cliente_nome='Alterado' WHERE id=%s", (o_res,))
            cur.execute("ROLLBACK TO SAVEPOINT sp_ed_op")

            cur.execute("SAVEPOINT sp_del_it")
            with pytest.raises(psycopg2.Error, match="OP com plano de material"):
                cur.execute("DELETE FROM public.orcamento_itens WHERE orcamento_id=%s", (o_res,))
            cur.execute("ROLLBACK TO SAVEPOINT sp_del_it")

            # Tabelas internas revogadas de authenticated
            for tbl in ("ordens_producao", "op_reserva_chapas", "agente_ia_memoria", "agente_ia_criacoes", "parametros_dobra"):
                cur.execute(f"SAVEPOINT sp_t_{tbl}")
                with pytest.raises(psycopg2.Error, match="permission denied"):
                    cur.execute(f"SELECT count(*) FROM public.{tbl}")
                cur.execute(f"ROLLBACK TO SAVEPOINT sp_t_{tbl}")

            # RPCs revogadas de authenticated
            for sql_call in (
                f"SELECT public.snapshot_reserva_op('{o_a}'::uuid,'{user_a}'::uuid)",
                f"SELECT public.aprovar_reserva_op('{o_a}'::uuid,'{user_a}'::uuid,'{prazo}'::date,'{{}}'::jsonb,'[]'::jsonb)",
                f"SELECT public.finalizar_chapa_op('{op_res}'::uuid,'{ch_res}'::uuid,'{user_a}'::uuid,'{{}}'::jsonb)",
                f"SELECT public.reservar_retalhos(ARRAY[]::uuid[],'{o_a}'::uuid)",
                f"SELECT public.sync_retalhos_orcamento('{o_a}'::uuid,ARRAY[]::uuid[],'[]'::jsonb,'{user_a}'::uuid)",
                f"SELECT public.salvar_rascunho_agente('{user_a}'::uuid,gen_random_uuid(),repeat('a',64),'{{}}'::jsonb,'[]'::jsonb)",
            ):
                cur.execute("SAVEPOINT sp_rpc")
                with pytest.raises(psycopg2.Error, match="permission denied"):
                    cur.execute(sql_call)
                cur.execute("ROLLBACK TO SAVEPOINT sp_rpc")
        ca.rollback()
    finally:
        ca.close()

    # anon bloqueado em todas as tabelas operacionais
    can = _new_conn(uri, role="anon")
    try:
        with can.cursor() as cur:
            for tbl in ("estoque_chapas", "orcamentos", "orcamento_itens", "ordens_producao", "op_reserva_chapas", "parametros_dobra"):
                cur.execute(f"SAVEPOINT sp_an_{tbl}")
                with pytest.raises(psycopg2.Error, match="permission denied"):
                    cur.execute(f"SELECT count(*) FROM public.{tbl}")
                cur.execute(f"ROLLBACK TO SAVEPOINT sp_an_{tbl}")
        can.rollback()
    finally:
        can.close()


def test_pg_service_role_isolamento_cruzado_privilegios_minimos_e_saldo_nao_negativo(pg_env):
    uri, user_a, user_b = pg_env["uri"], pg_env["user_a"], pg_env["user_b"]
    prazo = _prazo_futuro()
    _, _, op_res, [ch_res] = _aprovar_fixture(uri, user_a, qty=1, num_chapas=1)

    c = _new_conn(uri, role="service_role")
    try:
        with c.cursor() as cur:
            e_a = _insert_estoque(cur, user_a, qty=2)
            o_a = _insert_orcamento(cur, user_a, [{}])
            o_b = _insert_orcamento(cur, user_b, [{}])
            cur.execute("SELECT public.snapshot_reserva_op(%s, %s)", (o_b, user_b))
            s_b = cur.fetchone()[0]

            # Cross-user: USER_B não reserva chapa de USER_A
            cur.execute("SAVEPOINT sp_xb1")
            with pytest.raises(psycopg2.Error, match="Chapa indisponível"):
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (o_b, user_b, prazo, json.dumps(s_b), json.dumps([_plano_entry(0, "estoque", e_a)])),
                )
            cur.execute("ROLLBACK TO SAVEPOINT sp_xb1")

            # Cross-user: USER_B não aprova orçamento de USER_A
            cur.execute("SAVEPOINT sp_xb2")
            with pytest.raises(psycopg2.Error, match="Orçamento não encontrado"):
                cur.execute(
                    "SELECT public.aprovar_reserva_op(%s,%s,%s,%s::jsonb,%s::jsonb)",
                    (o_a, user_b, prazo, json.dumps(s_b), json.dumps([_plano_entry(0, "compra")])),
                )
            cur.execute("ROLLBACK TO SAVEPOINT sp_xb2")

            # Cross-user: USER_B não finaliza chapa da OP de USER_A
            cur.execute("SAVEPOINT sp_xb3")
            with pytest.raises(psycopg2.Error, match="Chapa da OP não encontrada"):
                cur.execute(
                    "SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)",
                    (op_res, ch_res, user_b, json.dumps({"acao": "corte", "confirmado": True, "retalhos": []})),
                )
            cur.execute("ROLLBACK TO SAVEPOINT sp_xb3")

            # Privilégios mínimos de service_role (regressão para ALTER DEFAULT PRIVILEGES do Supabase)
            cur.execute("SAVEPOINT sp_sr_del_res")
            with pytest.raises(psycopg2.Error, match="permission denied"):
                cur.execute("DELETE FROM public.op_reserva_chapas WHERE id=%s", (ch_res,))
            cur.execute("ROLLBACK TO SAVEPOINT sp_sr_del_res")

            cur.execute("SAVEPOINT sp_sr_del_op")
            with pytest.raises(psycopg2.Error, match="permission denied"):
                cur.execute("DELETE FROM public.ordens_producao WHERE id=%s", (op_res,))
            cur.execute("ROLLBACK TO SAVEPOINT sp_sr_del_op")

            cur.execute("SAVEPOINT sp_sr_upd_op")
            with pytest.raises(psycopg2.Error, match="permission denied"):
                cur.execute("UPDATE public.ordens_producao SET cliente_nome='X' WHERE id=%s", (op_res,))
            cur.execute("ROLLBACK TO SAVEPOINT sp_sr_upd_op")

            cur.execute("SAVEPOINT sp_sr_del_mem")
            with pytest.raises(psycopg2.Error, match="permission denied"):
                cur.execute("DELETE FROM public.agente_ia_memoria")
            cur.execute("ROLLBACK TO SAVEPOINT sp_sr_del_mem")

            cur.execute("SAVEPOINT sp_sr_del_cri")
            with pytest.raises(psycopg2.Error, match="permission denied"):
                cur.execute("DELETE FROM public.agente_ia_criacoes")
            cur.execute("ROLLBACK TO SAVEPOINT sp_sr_del_cri")

            # Constraint impede quantidade negativa em estoque_chapas
            cur.execute("SAVEPOINT sp_neg")
            with pytest.raises(psycopg2.Error) as exc_neg:
                cur.execute("UPDATE public.estoque_chapas SET quantidade = -1 WHERE id = %s", (e_a,))
            assert exc_neg.value.pgcode == "23514"
            cur.execute("ROLLBACK TO SAVEPOINT sp_neg")
        c.rollback()
    finally:
        c.close()


def test_pg_parametros_dobra_concorrencia_duplicidade_e_precisao(pg_env):
    uri, user_a = pg_env["uri"], pg_env["user_a"]
    b4 = threading.Barrier(4)

    def worker(_):
        wc = _new_conn(uri)
        try:
            b4.wait(timeout=10)
            with wc.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.parametros_dobra
                        (user_id, material, material_norm, espessura_mm, raio_interno_mm, ferramenta, ferramenta_norm, fator_k, origem_calibracao)
                    VALUES (%s, 'INOX 304', 'inox 304', 2.0000, 1.5000, 'V16', 'v16', 0.3300, 'Ensaio fisico')
                    """,
                    (user_a,),
                )
            wc.commit()
            return ("ok",)
        except Exception as exc:
            wc.rollback()
            return ("err", getattr(exc, "pgcode", None))
        finally:
            wc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(worker, i) for i in range(4)]
        res = [f.result() for f in futs]

    assert res.count(("ok",)) == 1
    assert res.count(("err", "23505")) == 3

    # 5 casas decimais rejeitadas por check constraint
    c = _new_conn(uri)
    try:
        with c.cursor() as cur:
            with pytest.raises(psycopg2.Error) as exc_p:
                cur.execute(
                    """
                    INSERT INTO public.parametros_dobra
                        (user_id, material, material_norm, espessura_mm, raio_interno_mm, ferramenta, ferramenta_norm, fator_k, origem_calibracao)
                    VALUES (%s, 'INOX 304', 'inox 304', 2.00001, 1.5000, 'V20', 'v20', 0.3300, 'Ensaio fisico')
                    """,
                    (user_a,),
                )
            assert exc_p.value.pgcode == "23514"
        c.rollback()
    finally:
        c.close()


# Ponte de teste estrita: reusa os serviços Python reais, substituindo somente
# o transporte PostgREST por SELECTs/RPCs no PostgreSQL descartável.
class _PgQuery:
    def __init__(self, uri, table):
        self.uri, self.table = uri, table
        self.cols = "*"
        self.conditions, self.args = [], []
        self.order_by = None
        self.qty, self.offset, self.one = None, 0, False
        self.changes = None

    def update(self, changes):
        self.changes = changes
        return self

    def select(self, columns):
        self.cols = columns
        return self

    def _where(self, column, op, value):
        from psycopg2 import sql
        self.conditions.append(sql.SQL("{} " + op + " %s").format(sql.Identifier(column)))
        self.args.append(value)
        return self

    def eq(self, column, value):
        return self._where(column, "=", value)

    def gt(self, column, value):
        return self._where(column, ">", value)

    def like(self, column, value):
        return self._where(column, "LIKE", value)

    def is_(self, column, value):
        from psycopg2 import sql
        assert value == "null"
        self.conditions.append(sql.SQL("{} IS NULL").format(sql.Identifier(column)))
        return self

    def in_(self, column, values):
        from psycopg2 import sql
        self.conditions.append(sql.SQL("{} = ANY(%s)").format(sql.Identifier(column)))
        self.args.append(list(values))
        return self

    def order(self, column, desc=False):
        from psycopg2 import sql
        self.order_by = sql.SQL(" ORDER BY {} " + ("DESC" if desc else "ASC")).format(sql.Identifier(column))
        return self

    def limit(self, qty):
        self.qty = qty
        return self

    def range(self, start, end):
        self.offset, self.qty = start, end-start+1
        return self

    def single(self):
        self.one = True
        return self

    def execute(self):
        from psycopg2 import sql
        cols = sql.SQL("*") if self.cols == "*" else sql.SQL(",").join(
            sql.Identifier(c.strip()) for c in self.cols.split(","))
        if self.changes is None:
            query = sql.SQL("SELECT {} FROM public.{}").format(cols, sql.Identifier(self.table))
            args = list(self.args)
        else:
            assert self.conditions, "Atualização de teste exige filtro"
            query = sql.SQL("UPDATE public.{} SET {}").format(sql.Identifier(self.table),
                sql.SQL(",").join(sql.SQL("{}=%s").format(sql.Identifier(k)) for k in self.changes))
            args = list(self.changes.values()) + list(self.args)
        if self.conditions:
            query += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(self.conditions)
        if self.order_by:
            query += self.order_by
        if self.qty is not None:
            query += sql.SQL(" LIMIT %s OFFSET %s")
            args += [self.qty, self.offset]
        c = _new_conn(self.uri)
        try:
            with c, c.cursor() as cur:
                # JSON conserva o contrato de tipos recebido via PostgREST.
                if self.changes is None:
                    cur.execute(sql.SQL("SELECT row_to_json(r) FROM ({}) r").format(query), args)
                else:
                    cur.execute(sql.SQL("WITH alteradas AS ({} RETURNING *) SELECT row_to_json(r) FROM alteradas r").format(query), args)
                rows = [r[0] for r in cur.fetchall()]
                if self.one:
                    assert len(rows) == 1
                    return SimpleNamespace(data=rows[0])
                return SimpleNamespace(data=rows)
        finally:
            c.close()


class _PgTransport:
    def __init__(self, uri):
        self.uri = uri

    def table(self, name):
        return _PgQuery(self.uri, name)

    def rpc(self, name, args):
        from psycopg2 import sql
        from psycopg2.extras import Json
        # Somente RPCs invocadas no fluxo de produção testado.
        assert name in {"salvar_rascunho_agente", "snapshot_reserva_op",
                        "aprovar_reserva_op", "finalizar_chapa_op"}
        call = sql.SQL("SELECT to_jsonb(public.{}({}))").format(sql.Identifier(name),
            sql.SQL(",").join(sql.SQL("{} => %s").format(sql.Identifier(k)) for k in args))
        params = [Json(v) if isinstance(v, (list, dict)) else v for v in args.values()]

        def execute():
            c = _new_conn(self.uri)
            try:
                with c, c.cursor() as cur:
                    cur.execute(call, params)
                    return SimpleNamespace(data=cur.fetchone()[0])
            finally:
                c.close()
        return SimpleNamespace(execute=execute)


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["barra_diagonal", "miolo_inclinado"])
async def test_pg_otimizador_adaptativo_ao_rascunho_reserva_e_corte(pg_env, monkeypatch, scenario):
    from shapely.geometry import Polygon
    from shapely.affinity import rotate, translate
    from app.agente_ia.contorno_comercial import SimulacaoContorno, simular_contorno
    from app.agente_ia.rascunho import CriarRascunhoContorno, criar_contorno
    from app.calculo.true_shape.strategy_b import otimizar_estoque
    from app.engenharia.contornos import construir_partes
    from app.estoque.arranjo import ArranjoEstoqueInput, preparar_candidatos
    from app.orcamentos import service
    from benchmark_true_shape import make_oblique_hole_frame
    from test_orcamento_estoque_integrado import catalogo_base, peca_payload

    uri, uid = pg_env["uri"], pg_env["user_a"]
    if scenario == "barra_diagonal":
        w, h = 1000, 500
        itens = [peca_payload("BARRA_ADAPT", [[0, 0], [1080, 0], [1080, 10], [0, 10]], operacoes=[])]
    else:
        w, h = 700, 318
        frame = make_oblique_hole_frame("MOLD_ADAPT", 300, 220, 28, 23)
        itens = [peca_payload("MOLD_ADAPT", [list(v) for v in frame.outer],
                              holes=[[list(v) for v in ring] for ring in frame.holes], operacoes=[]),
                 peca_payload("INSERT_ADAPT", [[0, 0], [210, 0], [210, 20], [0, 20]], operacoes=[])]

    c = _new_conn(uri)
    try:
        with c, c.cursor() as cur:
            eid = _insert_estoque(cur, uid, material="Inox", tipo="a 304", esp=3, w=w, h=h,
                                  qty=1, tipo_reg="retalho")
    finally:
        c.close()

    db = _PgTransport(uri)
    monkeypatch.setattr(service, "get_supabase_service_client", lambda: db)
    monkeypatch.setattr("app.database.get_supabase_service_client", lambda: db)
    monkeypatch.setattr(reservas, "get_supabase_service_client", lambda: db)
    monkeypatch.setenv("AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO", "true")
    monkeypatch.setenv("ESTOQUE_RESERVA_HABILITADA", "true")
    monkeypatch.setenv("ORDENS_PRODUCAO_HABILITADAS", "true")

    def stock():
        return db.table("estoque_chapas").select("*").eq("id", eid).eq("created_by", uid).single().execute().data

    pedido = ArranjoEstoqueInput(material="Inox", tipo_material="a 304", espessura=3,
        itens=[{"id": it["codigo"], "outer": it["outer"], "holes": it["holes"], "quantidade": 1}
               for it in itens], confirmar_lote=True, gap=2, rotacoes=None)
    candidatos, _ = preparar_candidatos(pedido, [stock()], uid)
    partes = construir_partes(pedido.itens, pedido.tolerancia_mm)
    otim = otimizar_estoque(partes, candidatos, gap=2, rotations=None, timeout_budget=5)
    plano = otim["cenarios"][otim["melhor_indice"]]
    assert plano["completo"] and plano["area_compra_mm2"] == 0 and len(plano["chapas"]) == 1
    ch = plano["chapas"][0]
    assert ch["estoque_id"] == eid
    placements = ch["placements"]
    if scenario == "barra_diagonal":
        assert abs(placements[0]["rotation"] / 15 - round(placements[0]["rotation"] / 15)) > 1e-3
    else:
        geoms = {p.id: Polygon(p.outer, p.holes) for p in partes}
        positions = {p["part_id"]: translate(rotate(geoms[p["part_id"]], p["rotation"], origin=(0, 0)),
                                            p["x"], p["y"]) for p in placements}
        mold = positions["MOLD_ADAPT_0"]
        assert Polygon(mold.interiors[0]).covers(positions["INSERT_ADAPT_0"])

    sim = SimulacaoContorno(estado="SP", margem=.3, ipi=.05, comissao=.03, gap=2,
        rotacoes=None, itens=itens, chapas=[dict(origem="estoque", estoque_id=eid, placements=placements)])
    previa = simular_contorno(sim, catalogo_base(), estoque_rows=[stock()], user_id=uid)
    assert previa["completo"] and previa["total_custo_mp"] > 0 and not previa["reserva_realizada"]
    req = CriarRascunhoContorno(chave=uuid.uuid4(), fingerprint=previa["fingerprint"],
        simulacao=sim, cliente_nome="Homologação industrial", condicao_pagamento="30 dias",
        prazo_entrega="10 dias", frete="FOB", validade=15, confirmado=True)
    rascunho = await criar_contorno(req, uid, catalogo_base, carregar_estoque=lambda *_: [stock()])
    assert rascunho.status == "rascunho"
    assert rascunho.total_nf == pytest.approx(previa["total_nf"], abs=.05)
    assert rascunho.total_peso_fisico_kg == pytest.approx(previa["total_peso_fisico_kg"])
    assert rascunho.total_peso_cobrado_kg == pytest.approx(previa["total_peso_cobrado_kg"])
    assert rascunho.nesting_json[0]["placements"] == placements
    assert all(it.source_metadata["geometria"] == "contorno_real" for it in rascunho.itens)
    assert (stock()["quantidade"], stock()["quantidade_reservada"]) == (1, 0)
    repetido = await criar_contorno(req, uid, catalogo_base, carregar_estoque=lambda *_: [stock()])
    assert repetido.id == rascunho.id

    preview = reservas.consultar_plano(rascunho.id, uid)
    assert preview["chapas"][0]["estoque_id_fixo"] == eid
    escolha = reservas.PlanoReserva(fingerprint=preview["fingerprint"],
        chapas=[dict(indice=0, origem="estoque", estoque_id=eid)])
    op = reservas.aprovar(rascunho.id, uid, _prazo_futuro(), escolha)
    assert reservas.aprovar(rascunho.id, uid, _prazo_futuro(), escolha) == op
    itens_op = db.table("ordens_producao").select("*").eq("id", op).single().execute().data["itens"]
    por_codigo = {it.source_metadata["codigo"]: it.source_metadata["pesos"] for it in rascunho.itens}
    for item in itens_op:
        pesos = por_codigo[item["codigo"]]
        assert item["peso_unitario_kg"] == pytest.approx(pesos["peso_fisico_unitario_kg"])
        assert item["peso_total_kg"] == pytest.approx(pesos["peso_fisico_total_kg"])
        assert item["peso_origem"] == "estimativa_fisica_cadastro"
        assert "peso_cobrado_kg" not in item and "coeficiente_comercial_kg_dm3" not in item
    assert (stock()["quantidade"], stock()["quantidade_reservada"]) == (0, 1)
    reserva, = reservas.listar_chapas(op, uid)
    assert reserva["estado"] == "reservada"
    sobras = []
    if scenario == "miolo_inclinado":
        # Medição sintética conservadora contida na faixa externa real.
        candidato = max(reserva["candidatos"], key=lambda r: r["largura"]*r["comprimento"])
        sobras = [dict(x=candidato["x"], y=candidato["y"],
            largura=math.floor(candidato["largura"]*100)/100,
            comprimento=math.floor(candidato["comprimento"]*100)/100)]
    confirmacao = reservas.ConfirmacaoCorte(acao="corte", confirmado=True, retalhos=sobras)
    baixa = reservas.finalizar(op, reserva["id"], uid, confirmacao)
    assert baixa["estado"] == "consumida"
    assert reservas.finalizar(op, reserva["id"], uid, confirmacao) == baixa
    assert (stock()["quantidade"], stock()["quantidade_reservada"]) == (0, 0)
    gerados = db.table("estoque_chapas").select("*").eq("gerado_por_orcamento_id", rascunho.id).execute().data
    assert len(gerados) == len(sobras)
    if sobras:
        assert gerados[0]["tipo_registro"] == "retalho" and gerados[0]["quantidade"] == 1
        assert gerados[0]["largura"] == sobras[0]["largura"]
        assert gerados[0]["comprimento"] == sobras[0]["comprimento"]


@pytest.mark.asyncio
async def test_pg_blank_peso_fisico_snapshot_e_op(pg_env, monkeypatch):
    from app.agente_ia.catalogo import simular
    from app.agente_ia.rascunho import CriarRascunho, criar
    from app.orcamentos import service
    from test_agente_catalogo import entrada, cat

    uri, uid = pg_env["uri"], pg_env["user_a"]
    db = _PgTransport(uri)
    monkeypatch.setattr(service, "get_supabase_service_client", lambda: db)
    monkeypatch.setattr("app.database.get_supabase_service_client", lambda: db)
    monkeypatch.setattr(reservas, "get_supabase_service_client", lambda: db)
    monkeypatch.setenv("ESTOQUE_RESERVA_HABILITADA", "true")
    monkeypatch.setenv("ORDENS_PRODUCAO_HABILITADAS", "true")
    c, pedido = cat(), entrada()
    previa = simular(pedido, c)
    req = CriarRascunho(chave=uuid.uuid4(), fingerprint=previa["fingerprint"],
        simulacao=pedido, cliente_nome="Blank inox peso físico", condicao_pagamento="30 dias",
        prazo_entrega="10 dias", frete="FOB", validade=15, confirmado=True)
    r = await criar(req, uid, lambda: c)
    assert r.total_peso_fisico_kg == pytest.approx(4.716)
    assert r.total_peso_cobrado_kg == pytest.approx(previa["total_peso_cobrado_kg"])
    assert r.total_peso != pytest.approx(r.total_peso_fisico_kg)
    c["materiais"][0]["densidade"] = 8.0
    salvo = await service.get_orcamento(r.id, uid)
    assert salvo.total_peso_fisico_kg == r.total_peso_fisico_kg
    assert salvo.total_peso_cobrado_kg == r.total_peso_cobrado_kg
    assert salvo.itens[0].source_metadata["pesos"] == previa["items_calculados"][0]["pesos"]
    plano = reservas.consultar_plano(r.id, uid)
    escolha = reservas.PlanoReserva(fingerprint=plano["fingerprint"],
        chapas=[dict(indice=ch["indice"], origem="compra") for ch in plano["chapas"]])
    op = reservas.aprovar(r.id, uid, _prazo_futuro(), escolha)
    item, = db.table("ordens_producao").select("*").eq("id", op).single().execute().data["itens"]
    assert item["peso_origem"] == "estimativa_fisica_cadastro"
    assert item["peso_total_kg"] == pytest.approx(4.716)
    assert item["peso_unitario_kg"] == pytest.approx(.4716)
    assert "peso_cobrado_kg" not in item and "coeficiente_comercial_kg_dm3" not in item


@pytest.mark.asyncio
async def test_pg_servico_legado_funciona_com_flags_desligadas_apos_upgrade(pg_env, monkeypatch):
    """Aprovação real pela API de serviço, não apenas pelo SQL isolado."""
    from app.orcamentos import service
    uri, antigo = pg_env["uri"], pg_env["legado"]
    uid = antigo["user"]
    db = _PgTransport(uri)
    monkeypatch.setattr(service, "get_supabase_service_client", lambda: db)
    monkeypatch.delenv("ORDENS_PRODUCAO_HABILITADAS", raising=False)
    monkeypatch.delenv("ESTOQUE_RESERVA_HABILITADA", raising=False)
    # Rascunho novo no modo manual legado, após migração, sem reserva antiga nele.
    c = _new_conn(uri)
    with c, c.cursor() as cur:
        oid = _insert_orcamento(cur, uid, [])
    c.close()
    assert (await service.update_status(oid, "aprovado", uid)).status == "aprovado"
    assert db.table("ordens_producao").select("*").eq("orcamento_id", oid).execute().data == []
    saldo = db.table("estoque_chapas").select("*").eq("id", antigo["chapa"]).single().execute().data
    assert (saldo["quantidade"], saldo["quantidade_reservada"]) == (2, 0)
    # Retry não repete a baixa antiga.
    await service.update_status(oid, "aprovado", uid)
    assert db.table("estoque_chapas").select("quantidade").eq("id", antigo["chapa"]).single().execute().data["quantidade"] == 2


def test_pg_aprovacao_direta_e_rollback_de_flags_nao_burlam_reserva(pg_env):
    uri = pg_env["uri"]
    uid = str(uuid.uuid4())
    admin = _new_conn(uri, role=None)
    with admin, admin.cursor() as cur:
        cur.execute("INSERT INTO auth.users(id,email) VALUES (%s,'rollback@homolog.local')", (uid,))
    admin.close()
    c = _new_conn(uri)
    with c, c.cursor() as cur:
        legado = _insert_orcamento(cur, uid, [])
        agente = _insert_orcamento(cur, uid, [{"modo_cobranca":"inteligente","origem_fluxo":"agente_ia"}])
        anterior = _insert_orcamento(cur, uid, [{"modo_cobranca":"inteligente"}])
        cur.execute("UPDATE public.orcamento_itens SET source_metadata=%s::jsonb WHERE orcamento_id=%s",
                    ('{"origem":"agente_ia"}', anterior))
        contorno = _insert_orcamento(cur, uid, [{"modo_cobranca":"contorno_inteligente","origem":"compra"}])
    c.close()
    auth = _new_conn(uri, role="authenticated", user_id=uid)
    try:
        with auth.cursor() as cur:
            for prazo in (None, _prazo_futuro()):
                cur.execute("SAVEPOINT s")
                cur.execute("SELECT set_config('metalcut.movimento_op','on',true)")
                with pytest.raises(psycopg2.Error, match="Aprovação exige o serviço"):
                    cur.execute("UPDATE public.orcamentos SET status='aprovado',prazo_op=%s WHERE id=%s", (prazo, legado))
                cur.execute("ROLLBACK TO SAVEPOINT s")
            with pytest.raises(psycopg2.Error, match="Crie o orçamento como rascunho"):
                cur.execute("INSERT INTO public.orcamentos(numero,created_by,cliente_nome,cliente_estado,status) VALUES (%s,%s,'Teste','SP','aprovado')",
                            (f"ORC-BYPASS-{uuid.uuid4().hex[:8]}", uid))
    finally:
        auth.close()
    c = _new_conn(uri)
    try:
        with c, c.cursor() as cur:
            for oid in (agente, anterior, contorno):
                for prazo in (None, _prazo_futuro()):
                    cur.execute("SAVEPOINT s")
                    with pytest.raises(psycopg2.Error, match="Arranjo comercial exige aprovação com reserva"):
                        cur.execute("UPDATE public.orcamentos SET status='aprovado',prazo_op=%s WHERE id=%s", (prazo, oid))
                    cur.execute("ROLLBACK TO SAVEPOINT s")
        # Cria reserva pela RPC, depois simula tentativa de aprovação antiga após desligar flags.
        eid, _, op, [chapa] = _aprovar_fixture(uri, uid, qty=2, num_chapas=1)
        with c, c.cursor() as cur:
            cur.execute("SAVEPOINT s")
            with pytest.raises(psycopg2.Error, match="Há reservas ativas"):
                cur.execute("UPDATE public.orcamentos SET status='aprovado' WHERE id=%s", (legado,))
            cur.execute("ROLLBACK TO SAVEPOINT s")
            cur.execute("SELECT status FROM public.orcamentos WHERE id=%s", (legado,))
            assert cur.fetchone()[0] == "rascunho"
            cur.execute("SELECT quantidade,quantidade_reservada FROM public.estoque_chapas WHERE id=%s", (eid,))
            assert cur.fetchone() == (1, 1)
            cur.execute("SELECT public.finalizar_chapa_op(%s,%s,%s,%s::jsonb)",
                        (op, chapa, uid, json.dumps(dict(acao="liberar",confirmado=True,compra_recebida=False,retalhos=[]))))
            assert cur.fetchone()[0]["estado"] == "liberada"
            cur.execute("UPDATE public.orcamentos SET status='aprovado' WHERE id=%s", (legado,))
            cur.execute("SELECT count(*) FROM public.ordens_producao WHERE orcamento_id=%s", (legado,))
            assert cur.fetchone()[0] == 0
    finally:
        c.close()
