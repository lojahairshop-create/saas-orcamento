"""Testes do Bloco 1 FF Caldeiraria: operações/hora, reserva técnica, consumíveis e tempos de fabricação."""

from datetime import datetime
import os
import pytest
from fastapi import HTTPException
from jinja2 import Environment, FileSystemLoader

from app.agente_ia.catalogo import Simulacao, simular
from app.agente_ia.roteiro import OperacaoConferida
from app.calculo.engine import CalculoEngine
from app.configuracoes import router as cfg_router
from app.configuracoes.schemas import CustoOperacaoBase
from app.pdf.generator import fmt_br, fmt_dim
from app.pdf.tempos import formatar_duracao_hm, montar_resumo_tempos_fabricacao


class _FakeTable:
    def __init__(self, rows):
        self._rows = rows
        self._op = "select"
        self._payload = None
        self._eq = []
        self._limit = None

    def select(self, *_):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = dict(payload)
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._eq.append((col, val))
        return self

    def order(self, col):
        self._order = col
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        class _Res:
            def __init__(self, data):
                self.data = data

        if self._op == "insert":
            row = {"id": f"op-{len(self._rows) + 1}", **self._payload}
            self._rows.append(row)
            return _Res([row])

        matched = [
            r for r in self._rows
            if all(str(r.get(c)) == str(v) for c, v in self._eq)
        ]

        if self._op == "update":
            updated = []
            for r in matched:
                r.update(self._payload)
                updated.append(dict(r))
            return _Res(updated)

        if self._op == "delete":
            ids = {r["id"] for r in matched}
            self._rows[:] = [r for r in self._rows if r["id"] not in ids]
            return _Res(matched)

        out = [dict(r) for r in matched]
        if getattr(self, "_order", None):
            out.sort(key=lambda r: str(r.get(self._order, "")))
        if self._limit is not None:
            out = out[: self._limit]
        return _Res(out)


class _FakeSupabase:
    def __init__(self, rows):
        self._rows = rows

    def table(self, name):
        assert name == "custos_operacao"
        return _FakeTable(self._rows)


@pytest.mark.asyncio
async def test_custos_operacao_crud_e_preset_ff(monkeypatch):
    rows = [
        {"id": "1", "operacao": "CORTE LASER", "custo_hora": 10.0},
        {"id": "2", "operacao": "SET-UP", "custo_hora": 10.0},
        {"id": "3", "operacao": "DOBRA", "custo_hora": 10.0},
    ]
    monkeypatch.setattr(cfg_router, "get_supabase_service_client", lambda: _FakeSupabase(rows))
    user = {"id": "u1"}

    criada = await cfg_router.criar_custo_operacao(
        CustoOperacaoBase(operacao="  solda   tig ", custo_hora=180.0),
        current_user=user,
    )
    assert criada["operacao"] == "SOLDA TIG"
    assert criada["custo_hora"] == 180.0

    # Duplicidade bloqueada com 409
    with pytest.raises(HTTPException) as exc_dup:
        await cfg_router.criar_custo_operacao(
            CustoOperacaoBase(operacao="solda tig", custo_hora=190.0),
            current_user=user,
        )
    assert exc_dup.value.status_code == 409

    # Operação protegida não pode ser excluída
    with pytest.raises(HTTPException) as exc_prot:
        await cfg_router.deletar_custo_operacao("1", current_user=user)
    assert exc_prot.value.status_code == 400

    # Operação personalizada pode ser excluída
    await cfg_router.deletar_custo_operacao(criada["id"], current_user=user)
    assert all(r["operacao"] != "SOLDA TIG" for r in rows)

    # Preset FF Caldeiraria atualiza existentes e cria faltantes
    lista = await cfg_router.aplicar_preset_ff_caldeiraria(current_user=user)
    mapa = {r["operacao"]: r["custo_hora"] for r in lista}
    assert mapa["CORTE LASER"] == 350.0
    assert mapa["SERRA"] == 120.0
    assert mapa["DOBRA"] == 100.0
    assert mapa["USINAGEM INTERNA"] == 180.0
    assert mapa["SOLDA TIG"] == 180.0
    assert mapa["ACABAMENTO"] == 120.0
    assert mapa["PREPARAÇÃO E INSPEÇÃO"] == 100.0
    assert mapa["EMBALAGEM"] == 100.0


def _catalogo_ff():
    return {
        "materiais": [
            {"id": "m1", "nome": "INOX", "tipo": "A 304", "preco_kg": 25.0, "densidade": 7.93},
        ],
        "chapas": [
            {"id": "c1", "descricao": "1200x3000", "largura": 1200.0, "comprimento": 3000.0},
        ],
        "laser": [
            {"id": "l1", "material": "INOX", "espessura": 2.0, "avanco": 5300.0, "peck": 1.1},
        ],
        "custos": [
            {"operacao": "CORTE LASER", "custo_hora": 350.0},
            {"operacao": "SET-UP", "custo_hora": 100.0},
            {"operacao": "DOBRA", "custo_hora": 100.0},
            {"operacao": "SOLDA TIG", "custo_hora": 180.0},
            {"operacao": "ACABAMENTO", "custo_hora": 120.0},
            {"operacao": "PREPARAÇÃO E INSPEÇÃO", "custo_hora": 100.0},
        ],
    }


def _simulacao_base(**overrides):
    item = {
        "codigo": "FF-001",
        "descricao": "Suporte Inox 304",
        "material_desenho": "INOX A 304",
        "material_id": "m1",
        "chapa_id": "c1",
        "espessura": 2.0,
        "largura": 200.0,
        "comprimento": 300.0,
        "perimetro": 1000.0,
        "entradas": 2,
        "quantidade": 10,
        "setup_lote_min": 15.0,
        "material_cliente": False,
        "desenho_conferido": True,
        "blank_retangular_conferido": True,
        "preco_chapa_conferido": True,
        "operacoes": [
            OperacaoConferida(nome="SOLDA TIG", tempo_min=6.0, base="unitario"),
            OperacaoConferida(nome="ACABAMENTO", tempo_min=30.0, base="lote"),
        ],
    }
    item.update(overrides.pop("item_patch", {}))
    dados = {
        "estado": "SP",
        "margem": 0.35,
        "ipi": 0.05,
        "comissao": 0.03,
        "itens": [item],
    }
    dados.update(overrides)
    return Simulacao(**dados)


def test_reserva_tecnica_e_consumiveis_formula_ff():
    cat = _catalogo_ff()
    sim_base = simular(_simulacao_base(), cat)
    sim_reserva = simular(_simulacao_base(reserva_tecnica_pct=0.05), cat)
    sim_extra = simular(
        _simulacao_base(
            reserva_tecnica_pct=0.05,
            item_patch={"custo_extra_lote": 100.0, "custo_extra_descricao": "Gás argônio e disco flap"},
        ),
        cat,
    )

    assert sim_base["total_reserva_tecnica"] == 0.0
    assert sim_base["total_custo_extra"] == 0.0
    assert sim_reserva["fingerprint"] != sim_base["fingerprint"]
    assert sim_extra["fingerprint"] != sim_reserva["fingerprint"]

    # Reserva técnica de 5% eleva exatamente custo_basico e valor_venda_sem_imp em 5%
    custo_base_0 = sim_base["items_calculados"][0]["custo_basico"]
    custo_base_5 = sim_reserva["items_calculados"][0]["custo_basico"]
    assert custo_base_5 == pytest.approx(custo_base_0 * 1.05, rel=1e-9)
    assert sim_reserva["total_reserva_tecnica"] == pytest.approx(custo_base_0 * 0.05, rel=1e-9)
    assert sim_reserva["total_preco"] == pytest.approx(sim_base["total_preco"] * 1.05, rel=1e-6)

    # Consumíveis (R$ 100 no lote) entram no custo direto ANTES da reserva técnica de 5%
    assert sim_extra["total_custo_extra"] == pytest.approx(100.0, rel=1e-9)
    custo_base_extra = sim_extra["items_calculados"][0]["custo_basico"]
    assert custo_base_extra == pytest.approx((custo_base_0 + 100.0) * 1.05, rel=1e-9)


def test_engine_rejeita_reserva_invalida():
    engine = CalculoEngine()
    item = {
        "material": "AÇO CARBONO",
        "espessura": 2.0,
        "largura": 100.0,
        "comprimento": 100.0,
        "perimetro": 400.0,
        "num_entradas": 1,
        "quantidade": 1,
        "preco_kg": 10.0,
        "margem_lucro": 0.3,
    }
    with pytest.raises(ValueError, match="Reserva técnica"):
        engine.calcular_item(item, {"reserva_tecnica_pct": 0.6})


def test_resumo_tempos_fabricacao_e_render_pagina2():
    orc = {
        "numero": "ORC-2026-0999",
        "ipi_rate": 0.05,
        "cliente": {"nome": "Cliente Industrial Ltda"},
        "itens": [
            {
                "descricao": "FF-01 - Suporte Dobrado",
                "material": "INOX",
                "espessura": 2.0,
                "quantidade": 10,
                "tempo_corte_laser": 20.0,  # já é total do lote -> 2 min/peça
                "operacoes": [
                    {"nome": "SET-UP", "tempo_min": 1.5, "custo_hora": 100.0},      # 15 min no lote
                    {"nome": "DOBRA", "tempo_min": 3.0, "custo_hora": 100.0},       # 30 min no lote
                    {"nome": "SOLDA TIG", "tempo_min": 5.0, "custo_hora": 180.0},   # 50 min no lote
                ],
                "custo_mp": 200.0,
                "total_fabricacao": 300.0,
                "custo_extra": 5.0,
                "custo_basico": 577.5,
                "valor_venda_sem_imp": 779.625,
                "preco_unitario_com_imp": 100.0,
                "preco_total": 1000.0,
                "valor_pintura": 0.0,
                "preco_pintura_kg": 0.0,
                "peso_total": 12.0,
                "margem_lucro": 0.35,
                "source_metadata": {
                    "codigo": "FF-01",
                    "reserva_tecnica_pct": 0.05,
                    "custo_extra_descricao": "Argônio e escovação",
                },
            },
            {
                "descricao": "FF-02 - Flange Plana",
                "material": "INOX",
                "espessura": 3.0,
                "quantidade": 5,
                "tempo_corte_laser": 10.0,  # 2 min/peça
                "operacoes": [
                    {"nome": "ACABAMENTO", "tempo_min": 4.0, "custo_hora": 120.0},  # 20 min no lote
                ],
                "custo_mp": 100.0,
                "total_fabricacao": 98.33,
                "custo_extra": 0.0,
                "custo_basico": 198.33,
                "valor_venda_sem_imp": 267.75,
                "preco_unitario_com_imp": 70.0,
                "preco_total": 350.0,
                "valor_pintura": 0.0,
                "preco_pintura_kg": 0.0,
                "peso_total": 6.0,
                "margem_lucro": 0.35,
                "source_metadata": {"codigo": "FF-02"},
            },
        ],
    }

    resumo = montar_resumo_tempos_fabricacao(orc)
    assert resumo["colunas"] == ["CORTE LASER", "SET-UP", "DOBRA", "SOLDA TIG", "ACABAMENTO"]
    assert resumo["linhas"][0]["codigo"] == "FF-01"
    assert resumo["linhas"][0]["tempos"]["CORTE LASER"]["unitario_min"] == pytest.approx(2.0)
    assert resumo["linhas"][0]["tempos"]["CORTE LASER"]["total_min"] == pytest.approx(20.0)
    assert resumo["linhas"][0]["tempos"]["SOLDA TIG"]["unitario_min"] == pytest.approx(5.0)
    assert resumo["linhas"][0]["tempos"]["SOLDA TIG"]["total_min"] == pytest.approx(50.0)
    assert resumo["linhas"][0]["total_lote_min"] == pytest.approx(115.0)
    assert resumo["linhas"][1]["total_lote_min"] == pytest.approx(30.0)

    assert resumo["totais_por_processo"]["CORTE LASER"]["total_min"] == pytest.approx(30.0)
    assert resumo["totais_por_processo"]["SOLDA TIG"]["total_min"] == pytest.approx(50.0)
    assert resumo["tempo_geral_min"] == pytest.approx(145.0)
    assert resumo["tempo_geral_fmt"] == "2h 25min"
    assert formatar_duracao_hm(45.0) == "45min"

    template_dir = os.path.join(os.path.dirname(__file__), "..", "app", "pdf", "templates")
    env = Environment(loader=FileSystemLoader(template_dir))
    html = env.get_template("relatorio_custos.html").render(
        orcamento=orc,
        datetime=datetime,
        configs_globais=None,
        custos_op={"CORTE LASER": 350.0, "DOBRA": 100.0, "SOLDA TIG": 180.0, "ACABAMENTO": 120.0},
        logo_default_b64="",
        resumo_tempos=resumo,
        fmt=fmt_br,
        fmt_dim=fmt_dim,
    )
    assert "Página 2 — Tempos Estimados de Fabricação" in html
    assert "TEMPO GERAL DE FABRICAÇÃO DO ORÇAMENTO:" in html
    assert "2h 25min" in html
    assert "Reserva técnica aplicada: 5,00%" in html
    assert "Argônio e escovação" in html


def _gerar_pdf_desenho_sintetico(linhas_texto: list[str]) -> bytes:
    import io
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.setFont("Helvetica", 11)
    y = 780
    for txt in linhas_texto:
        c.drawString(40, y, txt)
        y -= 20
    c.rect(50, 200, 180, 120, stroke=1, fill=0)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_extracao_local_automatica_pdf_e_endpoints(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as ag_router

    cat = {
        "materiais": [
            {"id": "m-carb", "nome": "AÇO CARBONO", "tipo": "SAE 1020", "preco_kg": 9.5, "densidade": 7.86},
            {"id": "m-inox", "nome": "INOX", "tipo": "A 304", "preco_kg": 26.0, "densidade": 7.93},
        ],
        "chapas": [
            {"id": "ch-3000", "descricao": "1200x3000", "largura": 1200.0, "comprimento": 3000.0},
        ],
        "laser": [
            {"id": "l1", "material": "INOX", "espessura": 12.7, "avanco": 225.0, "peck": 4.0},
            {"id": "l2", "material": "AÇO CARBONO", "espessura": 2.0, "avanco": 4900.0, "peck": 1.0},
        ],
        "custos": [
            {"operacao": "CORTE LASER", "custo_hora": 350.0},
            {"operacao": "SET-UP", "custo_hora": 100.0},
            {"operacao": "DOBRA", "custo_hora": 100.0},
            {"operacao": "SOLDA TIG", "custo_hora": 180.0},
            {"operacao": "ACABAMENTO", "custo_hora": 120.0},
        ],
    }

    pdf1 = _gerar_pdf_desenho_sintetico([
        "CLIENTE: Metalurgica Alfa S.A.",
        "DESENHO Nº: 732040069363",
        "DESCRIÇÃO: Suporte Lateral Dobrado",
        "MATERIAL: AÇO INOX AISI 304",
        "MATÉRIA-PRIMA: CHAPA 12,7 x 180 x 350 mm",
        "NOTAS: DOBRAR 90 GRAUS, SOLDA TIG E ACABAMENTO ESCOVADO",
    ])
    pdf2 = _gerar_pdf_desenho_sintetico([
        "PEÇA: 735740069349",
        "Cotas principais: 140   260   45",
    ])

    monkeypatch.setenv("AGENTE_IA_HABILITADO", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("AGENTE_IA_MODELO", "")
    monkeypatch.setattr(ag_router, "carregar_catalogo", lambda: cat)

    app = FastAPI()
    app.include_router(ag_router.router, prefix="/agente-ia")
    app.dependency_overrides[ag_router.get_current_user] = lambda: {"id": "user-local"}

    with TestClient(app) as client:
        st = client.get("/agente-ia/status")
        assert st.status_code == 200
        assert st.json()["habilitado"] is True
        assert st.json()["openai_configurada"] is False

        resp = client.post(
            "/agente-ia/extrair-orcamento-local",
            data={"solicitacao": "732040069363 - 12 pçs"},
            files=[
                ("arquivos", ("732040069363.pdf", pdf1, "application/pdf")),
                ("arquivos", ("735740069349.pdf", pdf2, "application/pdf")),
            ],
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["cliente_sugerido"] == "Metalurgica Alfa S.A"
        assert len(body["itens"]) == 2

        it1 = body["itens"][0]
        assert it1["codigo"] == "732040069363"
        assert it1["descricao"] == "Suporte Lateral Dobrado"
        assert it1["quantidade"] == 12
        assert it1["material_id"] == "m-inox"
        assert it1["espessura_mm"] == pytest.approx(12.7)
        assert it1["largura_mm"] == pytest.approx(180.0)
        assert it1["comprimento_mm"] == pytest.approx(350.0)
        nomes_ops = [o["nome"] for o in it1["operacoes"]]
        assert "DOBRA" in nomes_ops
        assert "SOLDA TIG" in nomes_ops
        assert "ACABAMENTO" in nomes_ops
        assert it1["miniatura_png"]

        it2 = body["itens"][1]
        assert it2["codigo"] == "735740069349"
        assert it2["largura_mm"] is None
        assert 140.0 in it2["cotas_candidatas_mm"]
        assert 260.0 in it2["cotas_candidatas_mm"]


def test_configurar_provedor_local_seguranca_e_extracao_ia(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import provedor_local_cfg as cfg_local
    from app.agente_ia import router as ag_router
    from app.agente_ia.regras import Desenho, Extracao
    from app.agente_ia.roteiro import SugestaoOperacao

    cfg_file = tmp_path / "openai_provider.json"
    monkeypatch.setattr(cfg_local, "_caminho_config_local", lambda: cfg_file)
    monkeypatch.setenv("AGENTE_IA_HABILITADO", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("AGENTE_IA_MODELO", "")

    app = FastAPI()
    app.include_router(ag_router.router, prefix="/agente-ia")
    app.dependency_overrides[ag_router.get_current_user] = lambda: {"id": "user-local"}

    # Em ambiente remoto (não loopback), gravação local de chave deve ser bloqueada com 403
    monkeypatch.setenv("SUPABASE_URL", "https://projeto-producao.supabase.co")
    with TestClient(app) as client:
        r_forbid = client.post(
            "/agente-ia/configurar-provedor-local",
            json={"api_key": "sk-proj-12345678901234567890abcd", "modelo": "gpt-4o"},
        )
        assert r_forbid.status_code == 403

    # Em ambiente local de homologação (127.0.0.1), grava mascarado e habilita extração IA
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:55321")
    cat = _catalogo_ff()
    monkeypatch.setattr(ag_router, "carregar_catalogo", lambda: cat)

    async def _fake_extrair(modelo, chave, solicitacao, documentos, orientacoes_operador=None):
        assert modelo == "gpt-4o"
        assert chave.startswith("sk-proj-")
        return Extracao(
            pedidos=[],
            pendencias=[],
            desenhos=[
                Desenho(
                    arquivo_id="A1",
                    codigo="732040069363",
                    revisao="A",
                    descricao="Flange Dobrada Inox",
                    material="INOX A 304",
                    espessura_mm=2.0,
                    largura_mm=240.0,
                    comprimento_mm=410.0,
                    evidencia="Carimbo p.1",
                    observacoes=[],
                    roteiro=[
                        SugestaoOperacao(
                            nome="SOLDA TIG",
                            evidencia="Simbolo TIG",
                            tempo_min=8.0,
                            base="unitario",
                            justificativa="Cordao continuo",
                        )
                    ],
                )
            ],
        )

    monkeypatch.setattr(ag_router, "extrair", _fake_extrair)

    pdf_sample = _gerar_pdf_desenho_sintetico(["DESENHO 732040069363"])
    with TestClient(app) as client:
        r_save = client.post(
            "/agente-ia/configurar-provedor-local",
            json={"api_key": "sk-proj-12345678901234567890abcd", "modelo": "gpt-4o"},
        )
        assert r_save.status_code == 200
        assert r_save.json()["openai_configurada"] is True
        assert "123456789012" not in r_save.text
        assert r_save.json()["chave_mascarada"].endswith("abcd")

        r_ia = client.post(
            "/agente-ia/extrair-orcamento-ia",
            data={"autorizacao": "true"},
            files=[("arquivos", ("732040069363.pdf", pdf_sample, "application/pdf"))],
        )
        assert r_ia.status_code == 200, r_ia.text
        dados_ia = r_ia.json()
        assert dados_ia["modo"] == "openai_vision"
        it = dados_ia["itens"][0]
        assert it["largura_mm"] == pytest.approx(240.0)
        assert it["comprimento_mm"] == pytest.approx(410.0)
        assert it["operacoes"][0]["nome"] == "SOLDA TIG"
        assert it["operacoes"][0]["tempo_min"] == pytest.approx(8.0)

        r_del = client.delete("/agente-ia/configurar-provedor-local")
        assert r_del.status_code == 200
        assert r_del.json()["openai_configurada"] is False
