"""Testes isolados da calibração, sem rede nem banco."""
import unittest

from pydantic import ValidationError

from app.agente_ia.chat_orcamentista import (
    ItemOrcamentoChat,
    ProcessoItemChat,
    RespostaEstruturadaChatFF,
    _montar_contexto_sistema,
    _schema_openai_estrito,
    consolidar_calculo_ff,
)
from app.pdf.tempos import montar_resumo_tempos_fabricacao


def operacao(nome, medio, custo, **kwargs):
    return ProcessoItemChat(
        processo=nome, tempo_unitario_min=medio, custo_hora_reais=custo,
        justificativa="Referência técnica de teste.", **kwargs,
    )


def extracao(ops, quantidade=1):
    return RespostaEstruturadaChatFF(
        resposta_chat="Estimativa preliminar.",
        gerar_ou_atualizar_orcamento=True,
        cliente_nome="", condicao_pagamento="", prazo_entrega="",
        reserva_tecnica_pct=5, lucro_pct=35, impostos_pct=32,
        divergencias_tecnicas=[],
        itens=[ItemOrcamentoChat(
            codigo="FF-REF-001",
            descricao_limpa="PLACA GUIA DE REFERÊNCIA",
            dimensao_exibicao="150 X 60",
            quantidade=quantidade,
            material_principal="INOX 304",
            espessura_mm=4,
            largura_blank_mm=60, comprimento_blank_mm=150,
            aproveitamento_e_perdas="Retalho em estoque (premissa).",
            componentes_mp=[
                dict(especificacao="Chapa inox 304 4 mm",
                     formato_comercial="chapa", consumo_bruto="0,3021 kg",
                     preco_unitario_pesquisado="46/kg", fonte_preco="Referência do teste",
                     custo_lote_reais=13.90),
                dict(especificacao="Barra roscada M6 inox 304 1m",
                     formato_comercial="barra", consumo_bruto="1 barra",
                     preco_unitario_pesquisado="12,40/un", fonte_preco="Referência do teste",
                     custo_lote_reais=12.40),
            ],
            processos=ops, demais_custos_lote_reais=17.55,
            demais_custos_detalhe="Consumíveis estimados.",
        )],
    )


class CalibracaoTemposFFTest(unittest.TestCase):
    def test_setup_fixo_independente_quantidade(self):
        op = operacao("CORTE A LASER", 999, 350, preparacao_lote_min=12,
                      execucao_unitaria_min=3)
        self.assertEqual(op.tempos_para_lote(1), (15, 15))
        self.assertEqual(op.tempos_para_lote(10), (4.2, 42))

    def test_setup_puro_e_execucao_pura(self):
        prep = operacao("PROGRAMACAO", 12, 100, preparacao_lote_min=12,
                        execucao_unitaria_min=0)
        execucao = operacao("SERRA", 4, 120, preparacao_lote_min=0,
                            execucao_unitaria_min=4)
        self.assertEqual(prep.tempos_para_lote(10), (1.2, 12))
        self.assertEqual(execucao.tempos_para_lote(10), (4, 40))

    def test_compatibilidade_sem_parcelas(self):
        op = operacao("SERRA", 5, 120)
        self.assertEqual(op.tempos_para_lote(10), (5, 50))
        self.assertEqual(op.origem_tempo, "estimativa_tecnica")

    def test_parcelas_negativas_ou_incompletas(self):
        for kw in (
            dict(preparacao_lote_min=1),
            dict(execucao_unitaria_min=1),
            dict(preparacao_lote_min=-1, execucao_unitaria_min=2),
            dict(preparacao_lote_min=0, execucao_unitaria_min=0),
        ):
            with self.subTest(kw=kw), self.assertRaises(ValidationError):
                operacao("SERRA", 2, 120, **kw)

    def test_medicao_exige_referencia(self):
        with self.assertRaises(ValidationError):
            operacao("SERRA", 5, 120, origem_tempo="medicao_informada")
        op = operacao("SERRA", 5, 120, origem_tempo="medicao_informada",
                      referencia_tempo="Operador informou 5 min por peça.")
        self.assertEqual(op.origem_tempo, "medicao_informada")

    def test_aliases_nao_podem_cobrar_duas_vezes(self):
        with self.assertRaises(ValidationError):
            extracao([operacao("CORTE LASER", 4, 350),
                      operacao("CORTE A LASER", 4, 350)])

    def test_quantidade_invalida_nao_e_corrigida_silenciosamente(self):
        with self.assertRaises(ValidationError):
            extracao([operacao("SERRA", 5, 120)], quantidade=0)

    def test_consolidacao_persistencia_e_pdf_nao_multiplicam_setup(self):
        ops = [
            operacao("CORTE A LASER", 999, 350, preparacao_lote_min=12,
                     execucao_unitaria_min=3, referencia_tempo="Estimativa de lote"),
            operacao("MONTAGEM", 999, 120, preparacao_lote_min=5,
                     execucao_unitaria_min=2),
        ]
        payload, memoria = consolidar_calculo_ff(extracao(ops, quantidade=10))
        item = payload["itens"][0]
        self.assertEqual(item["tempo_corte"], 4.2)
        self.assertEqual(item["operacoes"][0]["tempo_min"], 2.5)
        self.assertEqual(item["source_metadata"]["quantidade_calibracao_ff"], 10)
        self.assertEqual(item["source_metadata"]["tempos_fabricacao_ff"][0]["preparacao_lote_min"], 12)
        self.assertEqual(memoria["itens"][0]["tempo_total_fabricacao_min"], 67)
        self.assertEqual(memoria["totais"]["custo_processos"], 295)
        resumo = montar_resumo_tempos_fabricacao({"itens": [{
            **item, "tempo_corte_laser": item["tempo_corte"] * item["quantidade"],
        }]})
        self.assertEqual(resumo["tempo_geral_min"], 67)
        self.assertEqual(resumo["totais_por_processo"]["CORTE LASER"]["total_min"], 42)

    def test_caso_referencia_96_min_sem_arredondar_intermediarios(self):
        dados = [
            ("PREPARACAO / PROGRAMACAO", 12, 100), ("CORTE LASER", 4, 350),
            ("SERRA", 5, 120), ("FRESAMENTO", 18, 180),
            ("FURACAO / AJUSTE", 6, 180), ("ACABAMENTO DOS PINOS", 4, 120),
            ("MONTAGEM", 6, 120), ("SOLDA TIG", 7, 180),
            ("ACABAMENTO DA PLACA", 20, 120), ("MARCACAO", 3, 100),
            ("INSPECAO", 8, 100), ("EMBALAGEM", 3, 100),
        ]
        ops = [operacao(n, t, h) for n, t, h in dados]
        _, memoria = consolidar_calculo_ff(extracao(ops))
        self.assertEqual(memoria["itens"][0]["tempo_total_fabricacao_min"], 96)
        self.assertEqual(memoria["totais"]["custo_processos"], 229.67)
        self.assertEqual(memoria["totais"]["preco_venda_total"], 570.16)

    def test_schema_e_contexto_mesmo_com_prompt_personalizado(self):
        props = _schema_openai_estrito()["$defs"]["ProcessoItemChat"]
        self.assertIn("preparacao_lote_min", props["required"])
        self.assertIn("execucao_unitaria_min", props["required"])
        self.assertIn("origem_tempo", props["required"])
        contexto = _montar_contexto_sistema("Prompt personalizado", {}, [], None)
        self.assertIn("Prompt personalizado", contexto)
        self.assertIn("caso anonimizado", contexto)
        self.assertIn("96 min", contexto)
        self.assertIn("não medição", contexto)


if __name__ == "__main__":
    unittest.main()
