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
        for row in rows: row.setdefault('user_id','u1')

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
    monkeypatch.setattr(ag_router, "carregar_catalogo", lambda user_id: cat)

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
            json={"api_key": "sk-chave-sintetica-para-teste-sem-acesso", "modelo": "gpt-4o"},
        )
        assert r_forbid.status_code == 403

    # Em ambiente local de homologação (127.0.0.1), grava mascarado e habilita extração IA
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:55321")
    cat = _catalogo_ff()
    monkeypatch.setattr(ag_router, "carregar_catalogo", lambda user_id: cat)

    async def _fake_extrair(modelo, chave, solicitacao, documentos, orientacoes_operador=None):
        assert modelo == "gpt-4o"
        assert chave == "sk-chave-sintetica-para-teste-sem-acesso"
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
            json={"api_key": "sk-chave-sintetica-para-teste-sem-acesso", "modelo": "gpt-4o"},
        )
        assert r_save.status_code == 200
        assert r_save.json()["openai_configurada"] is True
        assert "123456789012" not in r_save.text
        assert "abcd" not in r_save.text
        assert "sk-proj" not in r_save.text
        assert r_save.json()["chave_mascarada"] == "protegida"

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

        r_swap = client.post(
            "/agente-ia/configurar-provedor-local",
            json={"modelo": "gpt-6.2-sol"},
        )
        assert r_swap.status_code == 200
        assert r_swap.json()["modelo"] == "gpt-6.2-sol"
        assert r_swap.json()["chave_mascarada"] == "protegida"
        assert "abcd" not in r_swap.text

        r_swap61 = client.post(
            "/agente-ia/configurar-provedor-local",
            json={"modelo": "gpt-6.1-sol"},
        )
        assert r_swap61.status_code == 200
        assert r_swap61.json()["modelo"] == "gpt-6.1-sol"

        r_bad_model = client.post(
            "/agente-ia/configurar-provedor-local",
            json={"modelo": "modelo invalido com espaco"},
        )
        assert r_bad_model.status_code == 422

        from app.agente_ia.chat_orcamentista import _montar_payload_responses_chat
        p6 = _montar_payload_responses_chat(
            modelo="gpt-6.2-sol",
            instrucoes_sistema="sys",
            conteudo_usuario=[{"type": "input_text", "text": "oi"}],
            web_tool_type="web_search",
        )
        assert p6["reasoning"] == {"effort": "medium"}
        assert p6["max_output_tokens"] == 16000
        assert p6["tools"][0]["type"] == "web_search"

        p4 = _montar_payload_responses_chat(
            modelo="gpt-4.1",
            instrucoes_sistema="sys",
            conteudo_usuario=[{"type": "input_text", "text": "oi"}],
            web_tool_type="web_search_preview",
        )
        assert "reasoning" not in p4
        assert p4["max_output_tokens"] == 12000

        r_del = client.delete("/agente-ia/configurar-provedor-local")
        assert r_del.status_code == 200
        assert r_del.json()["openai_configurada"] is False


@pytest.mark.asyncio
async def test_chat_orcamentista_ff_tubos_conjuntos_pdf_limpo_e_formula():
    import io
    import zipfile
    from app.agente_ia.chat_orcamentista import (
        ComponenteMPChat,
        ItemOrcamentoChat,
        ProcessoItemChat,
        RespostaEstruturadaChatFF,
        _schema_openai_estrito,
        consolidar_calculo_ff,
        ler_anexos_chat,
    )
    from app.orcamentos.service import _item_create_to_dict

    # 1. Schema estrito compatível com OpenAI Structured Outputs
    schema = _schema_openai_estrito()
    assert schema["additionalProperties"] is False
    assert "itens" in schema["required"]

    # 2. Conjunto soldado com Tubo + Chapa + Serviços (exatamente como no ChatGPT)
    extracao = RespostaEstruturadaChatFF(
        resposta_chat="Orçamento calculado considerando tubo 50x50x3 e chapa inox 304 com pesquisa de mercado.",
        gerar_ou_atualizar_orcamento=True,
        cliente_nome="Indústria Metal Alfa",
        condicao_pagamento="28 DDL",
        prazo_entrega="12 dias úteis",
        reserva_tecnica_pct=5.0,
        lucro_pct=35.0,
        impostos_pct=32.0,
        divergencias_tecnicas=["Lista indica SAE 1020 no tubo e desenho confirma SAE 1020."],
        itens=[
            ItemOrcamentoChat(
                codigo="732040069363",
                descricao_limpa="732040069363 - CONJUNTO SUPORTE TUBULAR",
                dimensao_exibicao="CONJUNTO",
                quantidade=10,
                material_principal="AÇO CARBONO SAE 1020 / INOX 304",
                espessura_mm=3.0,
                largura_blank_mm=0.0,
                comprimento_blank_mm=0.0,
                aproveitamento_e_perdas="2 barras de 6m (sobra 0,8m) + aproveitamento de chapa 80%",
                componentes_mp=[
                    ComponenteMPChat(
                        especificacao="Tubo quadrado 50x50x3,0mm SAE 1020",
                        formato_comercial="tubo",
                        consumo_bruto="48 kg brutos (2 barras 6m)",
                        preco_unitario_pesquisado="R$ 12,50/kg",
                        fonte_preco="Pesquisa mercado industrial SP",
                        custo_lote_reais=600.0,
                    ),
                    ComponenteMPChat(
                        especificacao="Chapa Inox 304 #3,0mm (flanges)",
                        formato_comercial="chapa",
                        consumo_bruto="15,38 kg brutos (aprov. 78%)",
                        preco_unitario_pesquisado="R$ 26,00/kg",
                        fonte_preco="Fornecedor inox BR",
                        custo_lote_reais=400.0,
                    ),
                ],
                processos=[
                    ProcessoItemChat(
                        processo="CORTE LASER",
                        tempo_unitario_min=2.0,   # 20 min no lote -> 20/60 * 350 = 116,6667
                        custo_hora_reais=350.0,
                        justificativa="Corte das flanges",
                    ),
                    ProcessoItemChat(
                        processo="SERRA",
                        tempo_unitario_min=3.0,   # 30 min no lote -> 30/60 * 120 = 60,00
                        custo_hora_reais=120.0,
                        justificativa="Corte dos tubos em meia-esquadria",
                    ),
                    ProcessoItemChat(
                        processo="SOLDAGEM TIG",
                        tempo_unitario_min=10.0,  # 100 min no lote -> 100/60 * 180 = 300,00
                        custo_hora_reais=180.0,
                        justificativa="Soldagem completa do conjunto",
                    ),
                    ProcessoItemChat(
                        processo="ACABAMENTO",
                        tempo_unitario_min=5.0,   # 50 min no lote -> 50/60 * 120 = 100,00
                        custo_hora_reais=120.0,
                        justificativa="Esmerilhamento e limpeza",
                    ),
                    ProcessoItemChat(
                        processo="PREPARAÇÃO E INSPEÇÃO",
                        tempo_unitario_min=2.0,   # 20 min no lote -> 20/60 * 100 = 33,3333
                        custo_hora_reais=100.0,
                        justificativa="Gabarito e conferência dimensional",
                    ),
                ],
                demais_custos_lote_reais=90.0,
                demais_custos_detalhe="Gás argônio, consumíveis e embalagem",
            )
        ],
    )

    orc_payload, memoria = consolidar_calculo_ff(extracao)
    # MP=1000 + Proc=610 + Demais=90 => Direto=1700
    # Reserva 5%=85 => 1785; Lucro 35%=624,75 => 2409,75; ÷ 0,68 => 3543,75 (Unit = 354,375)
    assert memoria["totais"]["custo_mp"] == pytest.approx(1000.0)
    assert memoria["totais"]["custo_processos"] == pytest.approx(610.0)
    assert memoria["totais"]["custo_direto"] == pytest.approx(1700.0)
    assert memoria["totais"]["reserva_tecnica"] == pytest.approx(85.0)
    assert memoria["totais"]["lucro"] == pytest.approx(624.75)
    assert memoria["totais"]["preco_venda_total"] == pytest.approx(3543.75)

    # Verifica paridade exata no CalculoEngine ao persistir o Orcamento
    items_dicts = [_item_create_to_dict(i, 0.0) for i in orc_payload["itens"]]
    res_engine = CalculoEngine().calcular_orcamento(
        items_dicts,
        {"estado": "SP", "tipo_venda": "pecas", "ipi_rate": 0.0, "reserva_tecnica_pct": 0.05},
    )
    assert res_engine["total_preco"] == pytest.approx(3543.75, abs=1e-2)
    assert res_engine["total_nf"] == pytest.approx(3543.75, abs=1e-2)

    # Verifica que a descrição comercial ficou 100% limpa e sem duplicar o código nem exibir subtexto extra no PDF comercial
    item_payload = orc_payload["itens"][0]
    assert item_payload["descricao"] == "732040069363 - CONJUNTO SUPORTE TUBULAR"

    template_dir = os.path.join(os.path.dirname(__file__), "..", "app", "pdf", "templates")
    env = Environment(loader=FileSystemLoader(template_dir))
    orc_render = {
        "numero": "ORC-2026-1000",
        "validade": 15,
        "ipi_rate": 0.0,
        "observacoes": "",
        "prazo_entrega": "12 dias úteis",
        "condicao_pagamento": "28 DDL",
        "frete": "FOB",
        "total_preco": res_engine["total_preco"],
        "cliente": {"nome": "Indústria Metal Alfa", "estado": "SP"},
        "itens": [
            {
                **item_payload,
                **res_engine["items_calculados"][0],
            }
        ],
    }
    html_comercial = env.get_template("orcamento.html").render(
        orcamento=orc_render,
        exibir_processos=False,
        datetime=datetime,
        configs_globais=None,
        logo_default_b64="",
        fmt=fmt_br,
        fmt_dim=fmt_dim,
    )
    assert "732040069363 - CONJUNTO SUPORTE TUBULAR" in html_comercial
    assert "Processos:" not in html_comercial
    assert "0 X 0" not in html_comercial

    # 3. Verifica leitura de ZIP contendo PDF + Print PNG colado
    class _FakeUpload:
        def __init__(self, filename: str, content: bytes):
            self.filename = filename
            self._buf = io.BytesIO(content)

        async def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

    pdf_bytes = _gerar_pdf_desenho_sintetico(["DESENHO 732040069363"])
    png_bytes = b"\x89PNG\r\n\x1a\nfakeimage"
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("desenhos/732040069363.pdf", pdf_bytes)
        zf.writestr("lista_pecas.png", png_bytes)

    anexos, ignorados = await ler_anexos_chat([
        _FakeUpload("pacote.zip", zbuf.getvalue()),
        _FakeUpload("print-lista-1.png", png_bytes),
    ])
    assert ignorados == []
    assert [a["tipo"] for a in anexos] == ["pdf", "imagem", "imagem"]


@pytest.mark.asyncio
async def test_paridade_total_chat_create_get_pdf_memoria_e_tempos(monkeypatch):
    """Garante que Chat, create_orcamento, get_orcamento, PDF comercial e Relatório de Custos/Tempos batem 100%."""
    from types import SimpleNamespace
    from app.agente_ia.chat_orcamentista import (
        ComponenteMPChat,
        ItemOrcamentoChat,
        ProcessoItemChat,
        RespostaEstruturadaChatFF,
        consolidar_calculo_ff,
    )
    from app.orcamentos import service as orc_service
    from app.orcamentos.schemas import OrcamentoCreate
    from app.pdf.tempos import montar_resumo_tempos_fabricacao

    extracao = RespostaEstruturadaChatFF(
        resposta_chat="Calculado com paridade total.",
        gerar_ou_atualizar_orcamento=True,
        cliente_nome="CAVANNA",
        condicao_pagamento="28 DDL",
        prazo_entrega="10 dias úteis",
        reserva_tecnica_pct=5.0,
        lucro_pct=35.0,
        impostos_pct=32.0,
        divergencias_tecnicas=[],
        itens=[
            # Item 1: COM corte laser
            ItemOrcamentoChat(
                codigo="731540069539",
                descricao_limpa="PLACA GUIA",
                dimensao_exibicao="140 X 53,5",
                quantidade=2,
                material_principal="INOX 304",
                espessura_mm=4.0,
                largura_blank_mm=140.0,
                comprimento_blank_mm=53.5,
                aproveitamento_e_perdas="Aproveitamento 82%",
                componentes_mp=[
                    ComponenteMPChat(
                        especificacao="Chapa Inox 304 #4mm",
                        formato_comercial="chapa",
                        consumo_bruto="0,6 kg",
                        preco_unitario_pesquisado="R$ 40,00/kg",
                        fonte_preco="Fornecedor industrial",
                        custo_lote_reais=24.0,
                    )
                ],
                processos=[
                    ProcessoItemChat(
                        processo="CORTE LASER",
                        tempo_unitario_min=8.0,
                        preparacao_lote_min=6.0,
                        execucao_unitaria_min=5.0,
                        custo_hora_reais=350.0,
                        justificativa="Corte laser chapa 4mm",
                    ),
                    ProcessoItemChat(
                        processo="SOLDA TIG",
                        tempo_unitario_min=10.0,
                        preparacao_lote_min=4.0,
                        execucao_unitaria_min=8.0,
                        custo_hora_reais=180.0,
                        justificativa="Solda TIG dos pinos",
                    ),
                ],
                demais_custos_lote_reais=15.0,
                demais_custos_detalhe="Argônio e vareta inox",
            ),
            # Item 2: SEM corte laser (Tubo cortado na serra — não pode ganhar 1 min fantasma de laser!)
            ItemOrcamentoChat(
                codigo="737640069369",
                descricao_limpa="TUBO DE FIXAÇÃO",
                dimensao_exibicao="Ø 38,1 X 1056",
                quantidade=3,
                material_principal="INOX 304",
                espessura_mm=3.81,
                largura_blank_mm=0.0,
                comprimento_blank_mm=1056.0,
                aproveitamento_e_perdas="Barra comercial 6m",
                componentes_mp=[
                    ComponenteMPChat(
                        especificacao="Tubo Inox 304 Ø38,1x3,81",
                        formato_comercial="tubo",
                        consumo_bruto="3,5 m",
                        preco_unitario_pesquisado="R$ 150,00/m",
                        fonte_preco="Fornecedor tubos",
                        custo_lote_reais=525.0,
                    )
                ],
                processos=[
                    ProcessoItemChat(
                        processo="SERRA",
                        tempo_unitario_min=6.0,
                        preparacao_lote_min=6.0,
                        execucao_unitaria_min=4.0,
                        custo_hora_reais=120.0,
                        justificativa="Corte em serra de fita",
                    ),
                    ProcessoItemChat(
                        processo="POLIMENTO",
                        tempo_unitario_min=10.0,
                        preparacao_lote_min=6.0,
                        execucao_unitaria_min=8.0,
                        custo_hora_reais=120.0,
                        justificativa="Acabamento sanitário",
                    ),
                ],
                demais_custos_lote_reais=30.0,
                demais_custos_detalhe="Lixas e abrasivos",
            ),
        ],
    )

    orc_payload, memoria = consolidar_calculo_ff(extracao)

    # Mock de banco em memória para testar create_orcamento -> get_orcamento completos
    store = {"orcamentos": [], "orcamento_itens": [], "custos_operacao": [{"operacao": "CORTE LASER", "custo_hora": 10.0}]}

    class _FakeTable:
        def __init__(self, name: str):
            self.name = name
            self._filters = []
            self._single = False
            self._insert_data = None

        def select(self, *_a, **_kw):
            return self

        def eq(self, col, val):
            self._filters.append((col, val))
            return self

        def like(self, *_a, **_kw):
            return self

        def order(self, *_a, **_kw):
            return self

        def limit(self, *_a, **_kw):
            return self

        def single(self):
            self._single = True
            return self

        def insert(self, data):
            self._insert_data = data
            return self

        def delete(self):
            return self

        def execute(self):
            if self._insert_data is not None:
                if isinstance(self._insert_data, list):
                    store[self.name].extend(self._insert_data)
                else:
                    store[self.name].append(self._insert_data)
                return SimpleNamespace(data=self._insert_data)
            rows = list(store.get(self.name, []))
            for col, val in self._filters:
                rows = [r for r in rows if r.get(col) == val]
            if self._single:
                return SimpleNamespace(data=rows[0] if rows else None)
            return SimpleNamespace(data=rows)

    class _FakeDB:
        def table(self, name: str):
            return _FakeTable(name)

    monkeypatch.setattr(orc_service, "get_supabase_service_client", lambda: _FakeDB())

    criado = await orc_service.create_orcamento(OrcamentoCreate(**orc_payload), "user-123")
    # Verifica persistência real de source_metadata no banco
    assert len(store["orcamento_itens"]) == 2
    assert all(row.get("source_metadata", {}).get("modo_calculo") == "chat_ff_caldeiraria" for row in store["orcamento_itens"])

    lido = await orc_service.get_orcamento(criado.id, "user-123")

    # 1. Paridade financeira absoluta entre Chat (memoria), create_orcamento e get_orcamento (PDFs/Detalhe)
    assert criado.total_preco == pytest.approx(memoria["totais"]["preco_venda_total"], abs=0.02)
    assert lido.total_preco == pytest.approx(memoria["totais"]["preco_venda_total"], abs=0.02)
    assert lido.total_custo_mp == pytest.approx(memoria["totais"]["custo_mp"], abs=0.02)
    assert lido.total_fabricacao == pytest.approx(memoria["totais"]["custo_processos"], abs=0.02)
    assert lido.total_tributos == pytest.approx(memoria["totais"]["impostos"], abs=0.02)

    for it_mem, it_lido in zip(memoria["itens"], lido.itens):
        assert it_lido.custo_mp == pytest.approx(it_mem["custo_mp_lote"], abs=0.02)
        assert it_lido.total_fabricacao == pytest.approx(it_mem["custo_processos_lote"], abs=0.02)
        assert it_lido.preco_unitario_com_imp == pytest.approx(it_mem["valor_unitario"], abs=0.02)
        assert it_lido.preco_total == pytest.approx(it_mem["valor_total"], abs=0.02)

    # 2. Item de tubo SEM corte laser não pode ter 1 min fantasma de CORTE LASER!
    assert lido.itens[0].tempo_corte_laser == pytest.approx(16.0)  # 6 + 5*2
    assert lido.itens[1].tempo_corte_laser == pytest.approx(0.0)

    # 3. Paridade absoluta de tempos na Página 2 (resumo_tempos vs memoria_calculo)
    resumo_tempos = montar_resumo_tempos_fabricacao(lido)
    tempo_memoria_total = sum(it["tempo_total_fabricacao_min"] for it in memoria["itens"])
    assert resumo_tempos["tempo_geral_min"] == pytest.approx(tempo_memoria_total, abs=0.02)
    assert "CORTE LASER" not in resumo_tempos["linhas"][1]["tempos"]
    assert resumo_tempos["linhas"][0]["codigo"] == "731540069539"
    assert resumo_tempos["linhas"][1]["codigo"] == "737640069369"

    # 4. Relatório de custos HTML exibe Reserva Técnica e fecha a conta exatamente com o preço total
    template_dir = os.path.join(os.path.dirname(__file__), "..", "app", "pdf", "templates")
    env = Environment(loader=FileSystemLoader(template_dir))
    html_rel = env.get_template("relatorio_custos.html").render(
        orcamento=lido,
        datetime=datetime,
        configs_globais=None,
        custos_op={"CORTE LASER": 10.0},
        logo_default_b64="",
        resumo_tempos=resumo_tempos,
        fmt=fmt_br,
        fmt_dim=fmt_dim,
    )
    assert "Reserva Téc." in html_rel
    assert "32,00% s/ venda" in html_rel
    assert fmt_br(lido.total_preco) in html_rel
    assert fmt_br(memoria["totais"]["reserva_tecnica"]) in html_rel

    # 5. Condições Gerais de Fornecimento padrão vêm preenchidas automaticamente nos orçamentos da IA
    assert "1. Tolerâncias Dimensionais e Processos" in orc_payload["observacoes"]
    assert "4. Prazos de Entrega e Faturamento" in orc_payload["observacoes"]

    # 6. Editar orçamento (update_orcamento) preservando itens da IA não perde nenhum centavo;
    #    alterar apenas o valor_final de 1 item mantém os demais itens da IA intactos.
    from app.orcamentos.schemas import OrcamentoUpdate

    class _FakeUpdateTable(_FakeTable):
        def __init__(self, name: str):
            super().__init__(name)
            self._update_data = None
            self._is_delete = False

        def update(self, data):
            self._update_data = data
            return self

        def delete(self):
            self._is_delete = True
            return self

        def execute(self):
            if self._is_delete:
                store[self.name] = [
                    r for r in store.get(self.name, [])
                    if not all(r.get(col) == val for col, val in self._filters)
                ]
                return SimpleNamespace(data=[])
            if self._update_data is not None:
                updated = []
                for r in store.get(self.name, []):
                    if all(r.get(col) == val for col, val in self._filters):
                        r.update(self._update_data)
                        updated.append(r)
                return SimpleNamespace(data=updated)
            return super().execute()

    class _FakeDBUpdate:
        def table(self, name: str):
            return _FakeUpdateTable(name)

        def rpc(self, name, payload):
            assert name == 'salvar_edicao_orcamento'
            def executar():
                cabecalho = next(r for r in store['orcamentos'] if r['id']==payload['p_orcamento'] and r['created_by']==payload['p_user'])
                cabecalho.update(payload['p_alteracoes'])
                if payload['p_itens'] is not None:
                    store['orcamento_itens'] = [r for r in store['orcamento_itens'] if r['orcamento_id']!=payload['p_orcamento']] + payload['p_itens']
                return SimpleNamespace(data=True)
            return SimpleNamespace(execute=executar)

    monkeypatch.setattr(orc_service, "get_supabase_service_client", lambda: _FakeDBUpdate())

    # 6a. Re-salvar orçamento da IA alterando apenas observações/cliente (sem alterar itens)
    edit_sem_mudar_preco = await orc_service.update_orcamento(
        criado.id,
        OrcamentoUpdate(
            cliente={"nome": "CAVANNA EDITADO", "estado": "SP"},
            observacoes="Condição personalizada pelo operador.",
            itens=orc_payload["itens"],
            tipo_venda="pecas",
            ipi_rate=0.0,
            taxa_comissao=0.0,
        ),
        "user-123",
    )
    assert edit_sem_mudar_preco.cliente.nome == "CAVANNA EDITADO"
    assert edit_sem_mudar_preco.observacoes == "Condição personalizada pelo operador."
    assert edit_sem_mudar_preco.total_preco == pytest.approx(criado.total_preco, abs=0.02)
    assert edit_sem_mudar_preco.total_custo_mp == pytest.approx(criado.total_custo_mp, abs=0.02)
    assert edit_sem_mudar_preco.total_fabricacao == pytest.approx(criado.total_fabricacao, abs=0.02)

    # 6b. Alterar manualmente apenas o valor_final unitário do Item 1 -> Item 2 permanece idêntico!
    itens_editados = [dict(it) for it in orc_payload["itens"]]
    itens_editados[0]["valor_final"] = 500.0
    edit_um_item = await orc_service.update_orcamento(
        criado.id,
        OrcamentoUpdate(itens=itens_editados, ipi_rate=0.0, taxa_comissao=0.0),
        "user-123",
    )
    assert edit_um_item.itens[0].preco_unitario_com_imp == pytest.approx(500.0)
    assert edit_um_item.itens[0].preco_total == pytest.approx(1000.0)  # 2 un * 500
    assert edit_um_item.itens[1].preco_total == pytest.approx(criado.itens[1].preco_total, abs=0.02)
