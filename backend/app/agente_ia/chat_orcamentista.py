"""Chat Orçamentista FF Caldeiraria: Vision (PDF + Prints) + Pesquisa Web + Cálculo Determinístico + Orçamento Oficial."""

from __future__ import annotations

import base64
import io
import json
import math
import re
import zipfile
from pathlib import Path, PurePath
from typing import Any, Dict, List, Literal, Optional, Tuple

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .qualidade_orcamentista import (
    BaseCustoMPChat, LeituraTecnicaChat, POLITICA_CUSTOS, POLITICA_LEITURA,
    VERSAO_POLITICA, avaliar_item,
    material_indefinido,
)


PROMPT_MESTRE_FF_CALDEIRARIA = """# ORÇAMENTO INDUSTRIAL – FF CALDEIRARIA

Analise detalhadamente todos os desenhos técnicos, arquivos 3D, imagens/prints e listas de materiais anexados e elabore um orçamento completo de fabricação, seguindo rigorosamente os critérios abaixo.

## 1. ANÁLISE DOS DESENHOS

- Confira todos os desenhos individualmente, incluindo os componentes internos dos conjuntos.
- Identifique códigos, descrições, quantidades, dimensões, espessuras, massas, materiais e acabamentos.
- Respeite rigorosamente os materiais especificados em cada desenho, independentemente de serem aço carbono, inox 304, 316, 430, alumínio ou outros.
- Verifique divergências entre os desenhos e a lista de materiais.
- Não invente informações técnicas nem considere processos desnecessários.

## 2. CUSTO DA MATÉRIA-PRIMA

Pesquise preços comerciais atualizados no mercado brasileiro, priorizando fornecedores industriais.

Considere separadamente os custos de aquisição de:

- Chapas;
- Tubos redondos, quadrados e retangulares;
- Barras redondas, chatas e quadradas;
- Perfis estruturais;
- Cantoneiras;
- Componentes comerciais;
- Fixadores e demais insumos.

Não utilize um único preço por quilograma para todos os formatos comerciais de um mesmo material. Tubos, barras, chapas e perfis possuem custos de aquisição diferentes.

Considere o consumo bruto de matéria-prima, perdas de fabricação, aproveitamento de chapas, sobras de barras e comprimentos comerciais.

Para conjuntos soldados, calcule o custo de cada componente individualmente antes de consolidar o custo do conjunto.

## 3. PROCESSOS DE FABRICAÇÃO

Identifique os processos efetivamente necessários para cada item ou conjunto, incluindo, quando aplicável:

- Corte a laser;
- Corte em serra;
- Dobra;
- Calandragem;
- Torneamento;
- Fresamento;
- Furação e roscamento;
- Montagem;
- Soldagem MIG, MAG ou TIG;
- Esmerilhamento;
- Polimento e escovamento;
- Decapagem e passivação;
- Jateamento;
- Pintura;
- Galvanização;
- Inspeção dimensional;
- Testes de qualidade;
- Embalagem;
- Serviços terceirizados.

Estime os tempos de fabricação de acordo com a geometria, dimensões, complexidade, quantidade de peças e condições reais de produção.

Considere os ganhos de produtividade na fabricação em série, sem comprometer a qualidade.

## 4. COMPOSIÇÃO DOS CUSTOS

Utilize os seguintes valores de referência por hora, salvo quando eu informar valores diferentes:

| PROCESSO | CUSTO/HORA |
|---|---:|
| Corte laser | R$ 350,00 |
| Serra | R$ 120,00 |
| Dobra | R$ 100,00 |
| Usinagem | R$ 180,00 |
| Soldagem TIG | R$ 180,00 |
| Acabamento | R$ 120,00 |
| Preparação e inspeção | R$ 100,00 |

Para os demais processos, pesquise ou estime valores compatíveis com o mercado industrial e informe os critérios utilizados.

Considere também consumíveis, ferramentas, componentes comerciais e serviços terceirizados necessários.

## 5. FORMAÇÃO DO PREÇO DE VENDA

Utilize inicialmente os seguintes parâmetros comerciais, salvo orientação diferente:

- Reserva técnica: 5% sobre o custo direto.
- Lucro: 35% sobre o custo com reserva.
- Impostos: 32% sobre o preço de venda, como parâmetro comercial provisório, sujeito à confirmação tributária.

Fórmula:

Preço de venda = [(Matéria-prima + Processos + Demais custos) × 1,05 × 1,35] ÷ 0,68.

Não confunda margem sobre faturamento com lucro sobre o custo.

## 6. MEMÓRIA DE CÁLCULO

Apresente a memória de cálculo de forma detalhada e transparente, demonstrando:

- Preços comerciais dos materiais;
- Fontes dos preços pesquisados;
- Consumo de matéria-prima;
- Aproveitamento e perdas;
- Processos necessários;
- Tempos estimados por processo;
- Custos individuais;
- Custos consolidados;
- Reserva técnica;
- Lucro;
- Impostos;
- Preço final de venda.

Diferencie claramente informações extraídas dos desenhos, valores pesquisados e estimativas técnicas.

## 7. REGRAS OBRIGATÓRIAS

- Não alterar códigos ou quantidades dos desenhos / lista do cliente.
- Mantenha a ordem original da lista do cliente.
- Na descrição comercial de cada item, coloque SOMENTE a descrição limpa da peça/conjunto (sem textos desnecessários ou explicações extras dentro do campo de descrição).
- Não generalizar os custos de matéria-prima.
- Não cobrar duas vezes um componente pertencente a um conjunto.
- Não considerar apenas a massa líquida para determinar o custo de aquisição.
- Não multiplicar novamente tempos que já contemplam as quantidades; informe preparação fixa por lote, execução unitária e tempo médio por unidade em minutos.
- Informar divergências técnicas encontradas."""


# Referência aprovada para estimativa, não é cronometragem de fábrica.
# Integra-se ao prompt efetivo, inclusive aos prompts personalizados já salvos.
POLITICA_TEMPOS_FF = """
## Calibração de produtividade FF Caldeiraria
- Separe, por processo, preparação fixa do lote (preparacao_lote_min) e execução efetiva por unidade (execucao_unitaria_min); use 0 quando não aplicável. Para N peças, tempo total = preparação fixa + execução unitária × N; média por peça = total/N. Não dilua duas vezes nem multiplique novamente o setup. Preencha ambas as parcelas para novos orçamentos. Tempo unitário médio de compatibilidade também deve refletir esse cálculo.
- Estime apenas operações comprovadamente necessárias; inclua posicionamento, regulagem, corte, ajuste, rebarbação/chanfro dos pinos, montagem, solda, acabamento das faces, identificação, inspeção e proteção/embalagem quando exigidos. Separe atividades de preparação/programação geral das regulagens específicas da máquina, sem contar a mesma atividade duas vezes. Consolide cada operação de mesmo nome em uma única linha; se houver processos distintos, nomeie-os separadamente, com evidência e critério.
- Para lote unitário ou primeira fabricação, considere tempos conservadores de preparação, fixação, controle e acabamento. Para séries, reduza apenas os tempos de execução quando houver justificativa técnica; a preparação fixa ocorre uma só vez. Não aplique multiplicador genérico a todas as peças. Dê preferência à medição real fornecida pelo operador para máquina, material, geometria e processo comparáveis. Sem medição, classifique como estimativa_tecnica; use medicao_informada apenas com duração e referência fornecidas pelo operador, nunca inventadas.
- Referência comparativa (não medição): caso anonimizado de placa guia pequena em inox 304, 4 mm, bisel e dois pinos roscados, solda TIG, escovada/polida, lote de 1 conjunto. Cenário conservador inicial: preparação/programação 12 min; laser 4; serra 5; fresamento do bisel 18; furação/ajuste 6; acabamento dos pinos 4; montagem 6; TIG 7; acabamento da placa 20; marcação 3; inspeção 8; embalagem 3. Soma = 96 min. O cenário de 72 min é uma alternativa eficiente, não uma medição; só use tempos menores se a preparação, máquina, acabamento e produtividade permitirem, com justificativa. Esta referência não se aplica automaticamente a outros desenhos nem fixa preço de insumos; confirme revisão, características, quantidade e condições de produção.
- Detalhe consumíveis por operação e quantidade (gás, vareta, abrasivos, ferramentas, embalagem) evitando duplicar itens já embutidos no custo/hora. Na falta de cadastro específico, montagem R$ 120/h e marcação/embalagem R$ 100/h são referências provisórias; custos cadastrados e instruções explícitas do operador prevalecem.
- Mostre a origem, o cálculo e as premissas de cada tempo; se houver incerteza relevante, indique na memória e explique como validar, sem apresentar tempo estimado como cronometrado. Quando a quantidade mudar, reavalie consumo bruto, compras mínimas, consumíveis e preparação fixa; não apenas multiplique o orçamento anterior. Os totais calculados pelo backend prevalecem sobre qualquer valor narrado pelo modelo.
"""

MAX_ANEXOS_CHAT = 30
MAX_BYTES_CHAT = 35 * 1024 * 1024
MAX_ZIP_ENTRIES_CHAT = 150

CONDICOES_GERAIS_FORNECIMENTO_PADRAO = """1. Tolerâncias Dimensionais e Processos
• Corte Laser: Tolerância dimensional para peças cortadas a laser de ±0,2 mm em relação ao desenho nominal aprovado.
• Dobra / Conformação: Tolerância dimensional de dobra de até 2,0 mm, devido ao efeito mola (springback) e variações intrínsecas de espessura das usinas siderúrgicas.
• Chanfros e Solda: Preparação de juntas e montagens de caldeiraria seguem as tolerâncias padrão de fabricação industrial (normas ABNT/ISO aplicáveis).

2. Arquivos, Projetos e Aprovação Técnica
• Os orçamentos são elaborados com base nos arquivos (.DXF, .DWG, .STEP) ou desenhos fornecidos pelo cliente. A conferência e a validação das dimensões finais nos arquivos são de responsabilidade do contratante.
• Eventuais alterações de projeto efetuadas após a aprovação da proposta e emissão da Ordem de Serviço sujeitam-se ao recalculo de custos e revisão de prazo de entrega.
• Peças que exijam montagem, furações roscadas ou rebaixos específicos devem estar claramente indicadas no desenho técnico nominal.

3. Matéria-Prima e Acabamento
• As chapas e perfis utilizados seguem os padrões de usina. Marcas superficiais decorrentes de manuseio, laminação ou oxidação superficial leve são inerentes ao estado bruto do material e não configuram defeito de fabricação.
• Proteção Antitravamento / Antiferrugem: Salvo indicação em contrário na proposta, os itens são fornecidos em estado bruto de fabricação (sem pintura, zincagem ou tratamento de superfície).

4. Prazos de Entrega e Faturamento
• O prazo de produção é contado em dias úteis a partir da aprovação comercial da proposta e do recebimento dos arquivos técnicos finais sem pendências.
• Frete e Descarga: Modalidade FOB (coleta e descarga por conta e risco do cliente no nosso galpão), salvo se explicitado como CIF na proposta."""

_EXT_IMAGEM = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_EXT_TEXTO = {".txt", ".csv", ".tsv", ".md"}


class ComponenteMPChat(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    especificacao: str = Field(description="Ex: Tubo quadrado 50x50x3,0 SAE 1020 ou Chapa Inox 304 #2,0mm")
    formato_comercial: str = Field(description="chapa, tubo, barra, perfil, cantoneira, fixador, componente_comercial")
    consumo_bruto: str = Field(description="Ex: 14,8 kg brutos (líquido 11,6 kg; aproveitamento 78% / barra 6m)")
    preco_unitario_pesquisado: str = Field(description="Ex: R$ 11,80/kg ou R$ 42,00/m")
    fonte_preco: str = Field(description="Fonte pesquisada na web ou tabela interna")
    custo_lote_reais: float = Field(ge=0, description="Custo total em R$ para TODO o lote; recalculado pelo backend quando base_custo está presente.")
    base_custo: Optional[BaseCustoMPChat] = Field(default=None, description="Quantidade faturável, unidade, preço, origem e referência auditáveis. Null somente se o consumo/preço não puder ser estruturado; registrar pendência.")

    @model_validator(mode="after")
    def calcular_custo_estruturado(self):
        if self.base_custo is not None:
            self.custo_lote_reais = self.base_custo.custo_lote()
        return self


def _normalizar_nome_processo(nome: str) -> str:
    limpo = " ".join(nome.strip().upper().split())
    return {
        "CORTE A LASER": "CORTE LASER", "LASER": "CORTE LASER",
        "SETUP": "SET-UP", "USINAGEM": "USINAGEM INTERNA",
        "SOLDAGEM TIG": "SOLDA TIG", "SOLDAGEM MIG/MAG": "SOLDA MIG/MAG",
    }.get(limpo, limpo)


class ProcessoItemChat(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    processo: str = Field(description="Nome único do processo, em maiúsculas, ex: CORTE LASER, FRESAMENTO DO BISEL, SOLDA TIG")
    tempo_unitario_min: float = Field(description="Média por unidade incluindo preparação rateada; compatibilidade com respostas anteriores. Quando as parcelas forem informadas, o servidor recalcula.")
    custo_hora_reais: float = Field(description="Custo/hora em R$ utilizado para este processo")
    justificativa: str = Field(description="Critério técnico resumido da estimativa de tempo")
    preparacao_lote_min: Optional[float] = Field(default=None, description="Preparação fixa deste processo em minutos para todo o lote, sem duplicar preparação geral. Zero se não houver.")
    execucao_unitaria_min: Optional[float] = Field(default=None, description="Execução em minutos por unidade, excluindo preparação fixa. Zero se for apenas preparação de lote.")
    origem_tempo: Literal["estimativa_tecnica", "medicao_informada"] = Field(default="estimativa_tecnica", description="Medição informada somente quando o operador forneceu uma cronometragem; caso contrário, estimativa técnica.")
    referencia_tempo: str = Field(default="", description="Evidência do critério de tempo, ou descrição da medição informada pelo operador.")

    @model_validator(mode="after")
    def conferir_tempos(self):
        if not _normalizar_nome_processo(self.processo):
            raise ValueError("Nome do processo obrigatório.")
        if self.tempo_unitario_min < 0 or self.custo_hora_reais < 0:
            raise ValueError("Tempo e custo/hora não podem ser negativos.")
        parcelas = (self.preparacao_lote_min, self.execucao_unitaria_min)
        if (parcelas[0] is None) != (parcelas[1] is None):
            raise ValueError("Informe ambas as parcelas de tempo ou nenhuma (compatibilidade).")
        if parcelas[0] is not None and (min(parcelas) < 0 or sum(parcelas) <= 0):
            raise ValueError("Parcelas de tempo devem ser não negativas e total positivo.")
        if self.origem_tempo == "medicao_informada" and not self.referencia_tempo.strip():
            raise ValueError("Uma medição informada exige referência do operador.")
        return self

    def tempos_para_lote(self, quantidade: int) -> Tuple[float, float]:
        """Média por unidade e total, sem multiplicar preparação fixa."""
        if quantidade <= 0:
            raise ValueError("Quantidade deve ser positiva.")
        if self.preparacao_lote_min is None:
            return self.tempo_unitario_min, self.tempo_unitario_min * quantidade
        total = self.preparacao_lote_min + self.execucao_unitaria_min * quantidade
        return total / quantidade, total


class ItemOrcamentoChat(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    codigo: str = Field(description="Código original exato do desenho ou lista (vazio '' apenas se inexistente)")
    descricao_limpa: str = Field(description="SOMENTE o nome/descrição limpa da peça ou conjunto (ex: SUPORTE MOTOR INFERIOR), sem código repetido, sem material e sem textos extras")
    dimensao_exibicao: str = Field(description="Dimensão resumida para coluna Dimensão (ex: '200 X 350', 'Ø 50,8 X 1200', 'CONJUNTO') ou '—'")
    quantidade: int = Field(description="Quantidade comercial do item (>= 1)")
    material_principal: str = Field(description="Material principal (ex: AÇO CARBONO, INOX 304, INOX 316, ALUMÍNIO)")
    espessura_mm: float = Field(description="Espessura principal em mm (ou 0 se não aplicável, ex: conjunto misto / usinado)")
    largura_blank_mm: float = Field(description="Largura em mm se for peça de chapa plana/planificada, senão 0")
    comprimento_blank_mm: float = Field(description="Comprimento em mm se for peça de chapa plana/planificada, senão 0")
    aproveitamento_e_perdas: str = Field(description="Explicação objetiva do consumo bruto, aproveitamento de chapa/barra e perdas")
    componentes_mp: List[ComponenteMPChat]
    processos: List[ProcessoItemChat]
    demais_custos_lote_reais: float = Field(description="Consumíveis, gás, discos, ferramentas ou serviços terceirizados cobrados por valor fixo no lote inteiro deste item (R$)")
    demais_custos_detalhe: str = Field(description="Detalhamento dos demais custos do lote, ou '' se zero")
    leitura_tecnica: Optional[LeituraTecnicaChat] = Field(default=None, description="Classificação da construção, origem do blank, evidências localizadas e pendências deste item. Preencher para leituras novas; null somente em estado legado sem evidência recuperável.")

    @model_validator(mode="after")
    def conferir_processos_unicos(self):
        if self.quantidade <= 0:
            raise ValueError("Quantidade comercial deve ser positiva; confirme a lista do cliente.")
        nomes = [_normalizar_nome_processo(p.processo) for p in self.processos]
        if len(nomes) != len(set(nomes)):
            raise ValueError("Consolide processos repetidos em uma única linha, sem dupla cobrança.")
        # O estado enviado à próxima interação também contém a média recalculada.
        for processo in self.processos:
            processo.tempo_unitario_min = processo.tempos_para_lote(self.quantidade)[0]
        return self


class RespostaEstruturadaChatFF(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resposta_chat: str = Field(description="Explicação clara e direta ao usuário no estilo ChatGPT, resumindo o que foi analisado/alterado e apontando observações relevantes")
    gerar_ou_atualizar_orcamento: bool = Field(description="True sempre que houver itens calculados ou atualizados para o orçamento; False apenas se for uma dúvida teórica sem itens")
    cliente_nome: str = Field(description="Nome do cliente identificado no carimbo/pedido/conversa, ou '' se não informado")
    condicao_pagamento: str = Field(description="Condição de pagamento se informada, ou ''")
    prazo_entrega: str = Field(description="Prazo de entrega se informado, ou ''")
    reserva_tecnica_pct: float = Field(description="Percentual de reserva técnica (padrão 5.0 para 5%)")
    lucro_pct: float = Field(description="Percentual de lucro sobre custo com reserva (padrão 35.0 para 35%)")
    impostos_pct: float = Field(description="Percentual de impostos sobre faturamento (padrão 32.0 para 32%, divisor 0,68)")
    divergencias_tecnicas: List[str] = Field(description="Divergências encontradas entre desenhos e lista, ou alertas técnicos importantes")
    itens: List[ItemOrcamentoChat]


def _schema_openai_estrito() -> dict:
    schema = RespostaEstruturadaChatFF.model_json_schema()

    def _ajustar(no: Any) -> None:
        if isinstance(no, dict):
            no.pop("default", None)
            if no.get("type") == "object" and "properties" in no:
                no["required"] = list(no["properties"].keys())
                no["additionalProperties"] = False
            for v in no.values():
                _ajustar(v)
        elif isinstance(no, list):
            for v in no:
                _ajustar(v)

    _ajustar(schema)
    return schema


# ---------------------------------------------------------------------------
# Persistência do Prompt Mestre customizável pelo usuário
# ---------------------------------------------------------------------------

def _caminho_prompt_local(user_id: str) -> Path:
    import os
    uid_safe = "".join(c for c in str(user_id) if c.isalnum() or c in ("-", "_"))[:64] or "default"
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local"))
        return base / "MetalCutPro" / "homologacao-local" / f"prompt_ff_{uid_safe}.json"
    base = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
    return base / "metalcut-pro" / "homologacao-local" / f"prompt_ff_{uid_safe}.json"


def _prompt_no_banco() -> bool:
    import os
    from .provedor_local_cfg import ambiente_local_homologacao
    return bool(os.getenv("SUPABASE_URL", "").strip()) and not ambiente_local_homologacao()


def obter_prompt_mestre_usuario(user_id: str) -> dict:
    if _prompt_no_banco():
        from fastapi import HTTPException
        from .preferencias_store import PreferenciasIAStore
        try:
            texto = PreferenciasIAStore(user_id).obter_prompt()
        except Exception:
            raise HTTPException(503, "Não foi possível carregar as preferências da sua empresa.") from None
        texto = texto if texto is not None else PROMPT_MESTRE_FF_CALDEIRARIA
        return {"prompt": texto, "personalizado": texto.strip() != PROMPT_MESTRE_FF_CALDEIRARIA.strip()}
    arq = _caminho_prompt_local(user_id)
    if arq.is_file():
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
            txt = str(dados.get("prompt") or "").strip()
            if txt:
                return {"prompt": txt, "personalizado": txt != PROMPT_MESTRE_FF_CALDEIRARIA.strip()}
        except Exception:
            pass
    return {"prompt": PROMPT_MESTRE_FF_CALDEIRARIA, "personalizado": False}


def salvar_prompt_mestre_usuario(user_id: str, prompt: str) -> dict:
    limpo = (prompt or "").strip()
    if not limpo:
        limpo = PROMPT_MESTRE_FF_CALDEIRARIA
    if len(limpo) > 30000:
        raise ValueError("O prompt mestre deve ter no máximo 30.000 caracteres.")
    if _prompt_no_banco():
        from fastapi import HTTPException
        from .preferencias_store import PreferenciasIAStore
        try:
            PreferenciasIAStore(user_id).salvar_prompt(limpo)
        except Exception:
            raise HTTPException(503, "Não foi possível confirmar o registro das preferências.") from None
        return {"prompt": limpo, "personalizado": limpo != PROMPT_MESTRE_FF_CALDEIRARIA.strip()}
    arq = _caminho_prompt_local(user_id)
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps({"prompt": limpo}, ensure_ascii=False), encoding="utf-8")
    return {"prompt": limpo, "personalizado": limpo != PROMPT_MESTRE_FF_CALDEIRARIA.strip()}


# ---------------------------------------------------------------------------
# Leitura de múltiplos anexos (PDFs, Imagens/Prints PNG/JPG/WEBP, ZIP, TXT/CSV)
# ---------------------------------------------------------------------------

async def ler_anexos_chat(arquivos) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Retorna (anexos, ignorados). Cada anexo tem tipo: 'pdf' | 'imagem' | 'texto'."""
    if not arquivos:
        return [], []
    if len(arquivos) > MAX_ANEXOS_CHAT:
        raise ValueError(f"Anexe no máximo {MAX_ANEXOS_CHAT} arquivos por mensagem (ou envie um .zip).")

    anexos: List[Dict[str, Any]] = []
    ignorados: List[str] = []
    total = 0

    def _registrar_bytes(nome_arq: str, raw: bytes) -> None:
        nonlocal total
        ext = PurePath(nome_arq).suffix.lower()
        if ext == ".pdf":
            if not raw.startswith(b"%PDF-"):
                raise ValueError(f'O arquivo "{nome_arq}" não é um PDF válido.')
            if len(anexos) >= MAX_ANEXOS_CHAT:
                raise ValueError(f"Limite de {MAX_ANEXOS_CHAT} anexos por mensagem excedido.")
            anexos.append({"tipo": "pdf", "nome": nome_arq, "dados": raw, "mime": "application/pdf"})
        elif ext in _EXT_IMAGEM:
            if len(anexos) >= MAX_ANEXOS_CHAT:
                raise ValueError(f"Limite de {MAX_ANEXOS_CHAT} anexos por mensagem excedido.")
            anexos.append({"tipo": "imagem", "nome": nome_arq, "dados": raw, "mime": _EXT_IMAGEM[ext]})
        elif ext in _EXT_TEXTO:
            texto_lido = raw.decode("utf-8", errors="replace")[:15000]
            anexos.append({"tipo": "texto", "nome": nome_arq, "texto": texto_lido})
        else:
            ignorados.append(nome_arq)

    for arq in arquivos:
        nome = PurePath((arq.filename or "anexo").replace("\\", "/")).name
        ext = PurePath(nome).suffix.lower()
        raw = await arq.read(MAX_BYTES_CHAT - total + 1)
        total += len(raw)
        if total > MAX_BYTES_CHAT:
            raise ValueError(f"Tamanho total dos anexos excede {MAX_BYTES_CHAT // (1024 * 1024)} MiB.")

        if ext == ".zip":
            try:
                zf = zipfile.ZipFile(io.BytesIO(raw))
            except zipfile.BadZipFile:
                raise ValueError(f'Arquivo ZIP "{nome}" inválido ou corrompido.') from None
            with zf:
                infos = zf.infolist()
                if len(infos) > MAX_ZIP_ENTRIES_CHAT:
                    raise ValueError(f"O ZIP contém mais de {MAX_ZIP_ENTRIES_CHAT} entradas.")
                for info in infos:
                    if info.is_dir():
                        continue
                    caminho = info.filename.replace("\\", "/")
                    partes = [p for p in caminho.split("/") if p]
                    if not partes or any(p in ("..", ".") for p in partes) or caminho.startswith("/"):
                        raise ValueError("Arquivo ZIP contém caminho inválido.")
                    if partes[0] == "__MACOSX" or partes[-1].startswith("._") or partes[-1].startswith("."):
                        continue
                    sub_nome = PurePath(partes[-1]).name
                    if info.flag_bits & 0x1:
                        raise ValueError(f'O arquivo "{sub_nome}" no ZIP está protegido por senha.')
                    restante = MAX_BYTES_CHAT - total
                    if info.file_size > restante:
                        raise ValueError(f"Conteúdo descompactado do ZIP excede {MAX_BYTES_CHAT // (1024 * 1024)} MiB.")
                    with zf.open(info, "r") as membro:
                        sub_bytes = membro.read(restante + 1)
                    total += len(sub_bytes)
                    if total > MAX_BYTES_CHAT:
                        raise ValueError(f"Conteúdo descompactado do ZIP excede {MAX_BYTES_CHAT // (1024 * 1024)} MiB.")
                    _registrar_bytes(sub_nome, sub_bytes)
        else:
            _registrar_bytes(nome, raw)

    return anexos, ignorados


# ---------------------------------------------------------------------------
# Chamada OpenAI Responses API com Pesquisa Web + Vision (PDFs e Prints)
# ---------------------------------------------------------------------------

def _montar_contexto_sistema(
    prompt_mestre: str,
    catalogo: Dict[str, List[Dict[str, Any]]],
    orientacoes_memoria: List[Dict[str, Any]],
    estado_atual: Optional[Dict[str, Any]],
) -> str:
    custos_op = catalogo.get("custos") or []
    materiais_cat = catalogo.get("materiais") or []

    linhas_ctx = [
        prompt_mestre.strip(),
        "\n---",
        "## CONTEXTO OPERACIONAL DO SISTEMA METALCUT PRO (FF CALDEIRARIA)",
        "- Você está operando diretamente dentro do chat orçamentista da FF Caldeiraria.",
        "- Utilize a ferramenta de pesquisa na internet (web search) sempre que precisar consultar preços comerciais atualizados no Brasil para tubos (redondos, quadrados, retangulares, schedule, inox, carbono), barras (chatas, redondas, quadradas), perfis estruturais, cantoneiras, chapas especiais, componentes comerciais, fixadores, consumíveis ou tratamentos superficiais (galvanização, pintura, anodização, passivação), informando a fonte pesquisada em `fonte_preco`.",
        "- Leia todas as vistas, cortes, detalhes, tabelas e carimbos antes de pedir informações. Use as cotas existentes; se um dado estiver realmente ausente, ilegível ou contraditório, registre a pendência específica sem criar um valor padrão para completar a conta.",
        "- Em conjuntos soldados, calcule todos os subcomponentes de matéria-prima em `componentes_mp` (sem cobrar duas vezes) e consolide todos os processos (corte, serra, dobra, usinagem, montagem/ponteamento, soldagem TIG/MIG, acabamento, inspeção, embalagem) no item do conjunto conforme a lista do cliente.",
        "- Em `descricao_limpa`, preencha EXCLUSIVAMENTE o nome/descrição limpa do item (ex: 'SUPORTE DO MOTOR' ou 'CONJUNTO BASE ESTRUTURAL'), sem colocar material, espessura, processos ou observações dentro desse campo.",
        POLITICA_TEMPOS_FF.strip(),
        POLITICA_LEITURA.strip(),
        POLITICA_CUSTOS.strip(),
    ]

    # Custos/hora customizados pelo usuário em /configuracoes (se houver valores != 10.0 padrão do seed legado)
    custos_custom = [
        f"{r['operacao']}: R$ {float(r['custo_hora']):.2f}/h"
        for r in custos_op
        if float(r.get("custo_hora", 0) or 0) > 0 and abs(float(r.get("custo_hora", 0)) - 10.0) > 1e-3
    ]
    if custos_custom:
        linhas_ctx.append(
            "- Tabela adicional de custos/hora cadastrada no sistema (use estes valores quando aplicável, mantendo a tabela do prompt para os demais): "
            + "; ".join(custos_custom)
        )

    if materiais_cat:
        resumo_mat = [
            f"{m.get('nome')} {m.get('tipo')}: R$ {float(m.get('preco_kg', 0)):.2f}/kg (dens. {m.get('densidade')})"
            for m in materiais_cat[:25]
            if float(m.get("preco_kg", 0) or 0) > 0
        ]
        if resumo_mat:
            linhas_ctx.append(
                "- Referência interna de chapas cadastradas (apenas para CHAPAS compatíveis; para tubos, barras, perfis, cantoneiras e ligas não listadas, pesquise preços comerciais específicos no mercado brasileiro): "
                + "; ".join(resumo_mat)
            )

    if orientacoes_memoria:
        linhas_ctx.append(
            "- Orientações autorizadas do operador desta empresa. Respeite contexto, material e espessura; não generalize uma referência específica para qualquer peça. "
            "Uma resposta anterior da IA não é uma medição ou correção aprovada. Orientações registradas:\n"
            + json.dumps(orientacoes_memoria[:30], ensure_ascii=False)
        )

    if estado_atual and estado_atual.get("itens"):
        linhas_ctx.append(
            "- ESTADO ATUAL DO ORÇAMENTO NESTA CONVERSA (se o usuário pedir alterações como mudar quantidade, material, processo, margem, cliente ou adicionar/remover itens, parta deste estado atual e devolva a lista completa atualizada):\n"
            + json.dumps(estado_atual, ensure_ascii=False)
        )

    return "\n".join(linhas_ctx)


def _montar_conteudo_usuario(
    mensagem: str,
    historico: List[Dict[str, str]],
    anexos: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    partes: List[Dict[str, Any]] = []

    if historico:
        resumo_hist = "\n".join(
            f"[{h.get('role', 'user').upper()}]: {str(h.get('content', ''))[:3000]}"
            for h in historico[-10:]
        )
        partes.append({
            "type": "input_text",
            "text": "HISTÓRICO RECENTE DA CONVERSA:\n" + resumo_hist,
        })

    texto_msg = (mensagem or "").strip()
    if not texto_msg and anexos:
        texto_msg = (
            "Analise todos os desenhos, imagens/prints e documentos anexados, pesquise os preços comerciais necessários "
            "e elabore o orçamento completo da FF Caldeiraria com memória de cálculo detalhada."
        )
    if texto_msg:
        partes.append({"type": "input_text", "text": f"MENSAGEM ATUAL DO USUÁRIO:\n{texto_msg}"})

    for idx, anx in enumerate(anexos, start=1):
        if anx["tipo"] == "texto":
            partes.append({
                "type": "input_text",
                "text": f"ARQUIVO DE TEXTO/LISTA ANEXADO ({anx['nome']}):\n{anx['texto']}",
            })
        elif anx["tipo"] == "pdf":
            partes.append({
                "type": "input_text",
                "text": f"DESENHO / DOCUMENTO PDF #{idx}: {anx['nome']}",
            })
            b64 = base64.b64encode(anx["dados"]).decode("ascii")
            partes.append({
                "type": "input_file",
                "filename": anx["nome"],
                "file_data": f"data:application/pdf;base64,{b64}",
            })
        elif anx["tipo"] == "imagem":
            partes.append({
                "type": "input_text",
                "text": f"IMAGEM / PRINT ANEXADO #{idx}: {anx['nome']}",
            })
            b64 = base64.b64encode(anx["dados"]).decode("ascii")
            partes.append({
                "type": "input_image",
                "image_url": f"data:{anx['mime']};base64,{b64}",
                "detail": "high",
            })

    return partes


def _extrair_texto_output_responses(data: dict) -> str:
    if data.get("status") != "completed":
        raise ValueError("A análise do provedor ficou incompleta. Nenhum orçamento foi salvo; reduza o lote ou tente novamente.")
    partes = [
        p
        for item in data.get("output", [])
        if item.get("type") == "message"
        for p in item.get("content", [])
    ]
    if any(p.get("type") == "refusal" for p in partes):
        raise ValueError("Solicitação recusada pelo modelo.")
    textos = [p["text"] for p in partes if p.get("type") == "output_text" and p.get("text")]
    if len(textos) != 1:
        raise ValueError("Resposta estruturada ausente ou ambígua do provedor OpenAI.")
    return textos[0]


def _ler_chat_estruturado(data: dict) -> RespostaEstruturadaChatFF:
    resposta = RespostaEstruturadaChatFF.model_validate_json(_extrair_texto_output_responses(data))
    for item in resposta.itens:
        if item.leitura_tecnica is None:
            resposta.divergencias_tecnicas.append(
                f"{item.codigo or 'Item sem código'}: ficha de evidências não foi preenchida pelo provedor; revisar a leitura técnica."
            )
    resposta.divergencias_tecnicas = list(dict.fromkeys(resposta.divergencias_tecnicas))
    return resposta


def _pesquisa_web_executada(data: dict) -> bool:
    return any(item.get("type") == "web_search_call" and item.get("status") == "completed" for item in data.get("output", []))


def _eh_modelo_raciocinio(modelo: str) -> bool:
    m = (modelo or "").strip().lower()
    return m.startswith(("gpt-6", "gpt-5", "o3", "o4"))


def _montar_payload_responses_chat(
    *,
    modelo: str,
    instrucoes_sistema: str,
    conteudo_usuario: List[Dict[str, Any]],
    text_fmt: Optional[Dict[str, Any]] = None,
    web_tool_type: Optional[str] = None,
    incluir_reasoning: bool = True,
) -> Dict[str, Any]:
    raciocinio = _eh_modelo_raciocinio(modelo)
    payload: Dict[str, Any] = {
        "model": modelo,
        "store": False,
        "instructions": instrucoes_sistema,
        "input": [{"role": "user", "content": conteudo_usuario}],
        "max_output_tokens": 16000 if raciocinio else 12000,
    }
    if raciocinio and incluir_reasoning:
        payload["reasoning"] = {"effort": "medium"}
    if web_tool_type:
        payload["tools"] = [
            {"type": web_tool_type, "user_location": {"type": "approximate", "country": "BR"}}
        ]
    if text_fmt:
        payload["text"] = text_fmt
    return payload


async def executar_chat_openai(
    *,
    modelo: str,
    chave: str,
    instrucoes_sistema: str,
    conteudo_usuario: List[Dict[str, Any]],
) -> Tuple[RespostaEstruturadaChatFF, bool]:
    """Executa /v1/responses com Web Search + Vision + Structured Output (compatível com GPT-5, GPT-4.1 e GPT-4o)."""
    schema = _schema_openai_estrito()
    text_fmt = {
        "format": {
            "type": "json_schema",
            "name": "orcamento_industrial_estruturado",
            "strict": True,
            "schema": schema,
        }
    }
    raciocinio = _eh_modelo_raciocinio(modelo)
    web_primary = "web_search" if raciocinio else "web_search_preview"
    web_fallback = "web_search_preview" if web_primary == "web_search" else "web_search"
    headers = {"Authorization": f"Bearer {chave}"}

    async with httpx.AsyncClient(timeout=httpx.Timeout(240.0, connect=15.0)) as client:
        # Tentativa 1: Chamada única combinando Web Search + Vision (PDFs/Imagens) + JSON Schema
        payload_unico = _montar_payload_responses_chat(
            modelo=modelo,
            instrucoes_sistema=instrucoes_sistema,
            conteudo_usuario=conteudo_usuario,
            text_fmt=text_fmt,
            web_tool_type=web_primary,
        )
        resp = await client.post("https://api.openai.com/v1/responses", headers=headers, json=payload_unico)
        if resp.status_code == 200:
            dados = resp.json()
            return _ler_chat_estruturado(dados), _pesquisa_web_executada(dados)

        # Se falhou com HTTP 400 (ex: diferença entre web_search e web_search_preview ou combinação com json_schema)
        if resp.status_code == 400:
            # Tentativa 1B: Troca o tipo da ferramenta de busca web (web_search <-> web_search_preview)
            payload_alt_web = _montar_payload_responses_chat(
                modelo=modelo,
                instrucoes_sistema=instrucoes_sistema,
                conteudo_usuario=conteudo_usuario,
                text_fmt=text_fmt,
                web_tool_type=web_fallback,
            )
            resp_alt = await client.post("https://api.openai.com/v1/responses", headers=headers, json=payload_alt_web)
            if resp_alt.status_code == 200:
                dados = resp_alt.json()
                return _ler_chat_estruturado(dados), _pesquisa_web_executada(dados)

            # Tentativa 2 (2 etapas): Etapa A faz leitura visual + pesquisa web livre; Etapa B estrutura em JSON estrito
            payload_analise = _montar_payload_responses_chat(
                modelo=modelo,
                instrucoes_sistema=instrucoes_sistema
                + "\nElabore toda a análise técnica, pesquisa de preços na web e cálculos detalhados.",
                conteudo_usuario=conteudo_usuario,
                text_fmt=None,
                web_tool_type=web_primary,
            )
            resp_a = await client.post("https://api.openai.com/v1/responses", headers=headers, json=payload_analise)
            if resp_a.status_code == 400:
                payload_analise_alt = _montar_payload_responses_chat(
                    modelo=modelo,
                    instrucoes_sistema=instrucoes_sistema
                    + "\nElabore toda a análise técnica, pesquisa de preços na web e cálculos detalhados.",
                    conteudo_usuario=conteudo_usuario,
                    text_fmt=None,
                    web_tool_type=web_fallback,
                )
                resp_a = await client.post("https://api.openai.com/v1/responses", headers=headers, json=payload_analise_alt)
            usou_web = resp_a.status_code == 200 and _pesquisa_web_executada(resp_a.json())

            if resp_a.status_code == 200:
                analise_livre = _extrair_texto_output_responses(resp_a.json())
                payload_json = _montar_payload_responses_chat(
                    modelo=modelo,
                    instrucoes_sistema=instrucoes_sistema,
                    conteudo_usuario=[
                        {
                            "type": "input_text",
                            "text": "Converta fielmente a análise e memória de cálculo abaixo para o schema JSON solicitado, preservando todos os itens, códigos, descrições limpas, componentes de matéria-prima, fontes pesquisadas, processos e tempos:\n\n"
                            + analise_livre,
                        }
                    ],
                    text_fmt=text_fmt,
                    web_tool_type=None,
                )
                resp_b = await client.post("https://api.openai.com/v1/responses", headers=headers, json=payload_json)
                resp_b.raise_for_status()
                return _ler_chat_estruturado(resp_b.json()), usou_web

            # Tentativa 3: Caso o modelo/conta não aceite busca web ou reasoning junto com PDFs, roda Vision + JSON direto
            payload_sem_web = _montar_payload_responses_chat(
                modelo=modelo,
                instrucoes_sistema=instrucoes_sistema,
                conteudo_usuario=conteudo_usuario,
                text_fmt=text_fmt,
                web_tool_type=None,
                incluir_reasoning=False,
            )
            resp_c = await client.post("https://api.openai.com/v1/responses", headers=headers, json=payload_sem_web)
            resp_c.raise_for_status()
            return _ler_chat_estruturado(resp_c.json()), False

        resp.raise_for_status()
        return _ler_chat_estruturado(resp.json()), _pesquisa_web_executada(resp.json())


# ---------------------------------------------------------------------------
# Cálculo Determinístico Python (Fórmula FF Caldeiraria) + Conversão p/ Orcamento
# ---------------------------------------------------------------------------

def _limpar_descricao_comercial(codigo: str, descricao_limpa: str) -> str:
    cod = " ".join((codigo or "").strip().split())
    desc = " ".join((descricao_limpa or "").strip().split())
    if cod and desc.upper() in {cod.upper(), f"PEÇA {cod.upper()}", f"PECA {cod.upper()}", f"ITEM {cod.upper()}"}:
        return cod
    if cod and desc.upper().startswith(cod.upper()):
        resto = desc[len(cod):].lstrip(" -–—:.")
        if resto:
            desc = resto
    if cod and desc:
        return f"{cod} - {desc}"
    return desc or cod or "ITEM INDUSTRIAL"


def _normalizar_categoria_material(mat_texto: str) -> str:
    if material_indefinido(mat_texto):
        return "NÃO ESPECIFICADO"
    up = (mat_texto or "").upper()
    if "INOX" in up or "304" in up or "316" in up or "430" in up:
        return "INOX"
    if "ALUM" in up or "5052" in up or "6061" in up:
        return "ALUMÍNIO"
    if "CARBONO" in up or re.search(r'\b(?:1010|1020|1045|A[- ]?36)\b', up):
        return "AÇO CARBONO"
    return (mat_texto or "").strip()


def consolidar_calculo_ff(
    extracao: RespostaEstruturadaChatFF,
    *,
    cliente_override: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Recalcula deterministicamente todos os valores pela fórmula FF Caldeiraria e monta OrcamentoCreate."""
    reserva_pct = max(0.0, min(50.0, float(extracao.reserva_tecnica_pct)))
    lucro_pct = max(0.0, min(200.0, float(extracao.lucro_pct)))
    impostos_pct = max(0.0, min(80.0, float(extracao.impostos_pct)))

    f_res = reserva_pct / 100.0
    f_luc = lucro_pct / 100.0
    f_imp = impostos_pct / 100.0
    divisor_imp = 1.0 - f_imp
    if divisor_imp <= 0.05:
        raise ValueError("Alíquota de impostos inválida na fórmula comercial.")

    itens_memoria: List[Dict[str, Any]] = []
    itens_orcamento_payload: List[Dict[str, Any]] = []

    soma_mp = 0.0
    soma_proc = 0.0
    soma_extras = 0.0
    soma_reserva = 0.0
    soma_lucro = 0.0
    soma_impostos = 0.0
    soma_venda = 0.0

    avisos_globais = list(dict.fromkeys(
        aviso.strip() for aviso in extracao.divergencias_tecnicas if aviso.strip()
    ))
    avisos_consolidados = list(avisos_globais)

    for idx, it in enumerate(extracao.itens, start=1):
        qtd = it.quantidade
        codigo = (it.codigo or "").strip()
        titulo_comercial = _limpar_descricao_comercial(codigo, it.descricao_limpa)

        # 1. Matéria-Prima do lote
        comps_out = []
        custo_mp_lote = 0.0
        avisos_item = list(avisos_globais) + avaliar_item(it)
        for cmp in it.componentes_mp:
            val_cmp = cmp.base_custo.custo_lote() if cmp.base_custo is not None else max(0.0, float(cmp.custo_lote_reais or 0.0))
            if not math.isfinite(val_cmp):
                val_cmp = 0.0
            custo_mp_lote += val_cmp
            if val_cmp == 0 and not (cmp.base_custo and cmp.base_custo.origem == 'fornecido_cliente'):
                avisos_item.append(
                    f"{codigo or f'ITEM-{idx}'}: componente com custo zerado — {cmp.especificacao.strip()}. "
                    "Confirme a cotação ou registre a justificativa do fornecimento sem custo."
                )
            comps_out.append({
                "especificacao": cmp.especificacao.strip(),
                "formato_comercial": cmp.formato_comercial.strip(),
                "consumo_bruto": cmp.consumo_bruto.strip(),
                "preco_unitario_pesquisado": cmp.preco_unitario_pesquisado.strip(),
                "fonte_preco": cmp.fonte_preco.strip(),
                "custo_lote": round(val_cmp, 2),
                **({"base_custo": cmp.base_custo.model_dump()} if cmp.base_custo is not None else {}),
            })
        avisos_item = list(dict.fromkeys(avisos_item))
        avisos_consolidados.extend(avisos_item)

        # 2. Processos: setup fixo do lote + execução unitária × quantidade.
        # O engine/PDF existentes recebem uma média unitária (rateio feito uma única vez).
        procs_out = []
        operacoes_item_engine = []
        tempo_corte_unit_laser = 0.0
        custo_hora_laser: Optional[float] = None
        custo_proc_lote = 0.0
        tempo_total_lote = 0.0

        for p in it.processos:
            nome_p = _normalizar_nome_processo(p.processo)
            t_unit, t_lote = p.tempos_para_lote(qtd)
            ch = float(p.custo_hora_reais)
            if not nome_p or t_unit <= 0 or not math.isfinite(t_lote) or not math.isfinite(ch):
                continue
            custo_p_lote = (t_lote / 60.0) * ch
            custo_proc_lote += custo_p_lote
            tempo_total_lote += t_lote
            procs_out.append({
                "processo": nome_p,
                "tempo_unitario_min": round(t_unit, 2),
                "tempo_total_min": round(t_lote, 2),
                "custo_hora": round(ch, 2),
                "custo_lote": round(custo_p_lote, 2),
                "justificativa": (p.justificativa or "").strip(),
                "preparacao_lote_min": p.preparacao_lote_min,
                "execucao_unitaria_min": p.execucao_unitaria_min,
                "origem_tempo": p.origem_tempo,
                "referencia_tempo": p.referencia_tempo.strip(),
            })
            if nome_p in {"CORTE LASER", "CORTE A LASER", "LASER"} and tempo_corte_unit_laser == 0.0:
                tempo_corte_unit_laser = t_unit
                custo_hora_laser = ch
            else:
                nome_op_db = "CORTE LASER (ADIC.)" if nome_p in {"CORTE LASER", "CORTE A LASER", "LASER"} else nome_p
                operacoes_item_engine.append({
                    "nome": nome_op_db,
                    "tempo_min": t_unit,
                    "custo_hora": ch,
                })

        # 3. Demais custos do lote (consumíveis, ferramentas, terceirizados)
        demais_lote = max(0.0, float(it.demais_custos_lote_reais or 0.0))
        if not math.isfinite(demais_lote):
            demais_lote = 0.0

        # 4. Fórmula FF Caldeiraria exata: [(MP + Processos + Demais) * (1+reserva) * (1+lucro)] / (1-impostos)
        custo_direto = custo_mp_lote + custo_proc_lote + demais_lote
        valor_reserva = custo_direto * f_res
        custo_com_reserva = custo_direto + valor_reserva
        valor_lucro = custo_com_reserva * f_luc
        valor_sem_impostos = custo_com_reserva + valor_lucro
        preco_unitario = (valor_sem_impostos / qtd) / divisor_imp
        preco_total = preco_unitario * qtd
        valor_impostos = preco_total - valor_sem_impostos

        soma_mp += custo_mp_lote
        soma_proc += custo_proc_lote
        soma_extras += demais_lote
        soma_reserva += valor_reserva
        soma_lucro += valor_lucro
        soma_impostos += valor_impostos
        soma_venda += preco_total

        itens_memoria.append({
            "item": idx,
            "codigo": codigo or f"ITEM-{idx}",
            "descricao": (it.descricao_limpa or "").strip() or titulo_comercial,
            "titulo_comercial": titulo_comercial,
            "dimensao_exibicao": (it.dimensao_exibicao or "—").strip() or "—",
            "quantidade": qtd,
            "material_principal": it.material_principal,
            "espessura_mm": float(it.espessura_mm or 0.0),
            "aproveitamento_e_perdas": it.aproveitamento_e_perdas,
            "componentes_mp": comps_out,
            "processos": procs_out,
            "custo_mp_lote": round(custo_mp_lote, 2),
            "custo_processos_lote": round(custo_proc_lote, 2),
            "tempo_total_fabricacao_min": round(tempo_total_lote, 2),
            "demais_custos_lote": round(demais_lote, 2),
            "demais_custos_detalhe": (it.demais_custos_detalhe or "").strip(),
            "custo_direto_lote": round(custo_direto, 2),
            "reserva_tecnica_lote": round(valor_reserva, 2),
            "lucro_lote": round(valor_lucro, 2),
            "impostos_lote": round(valor_impostos, 2),
            "valor_unitario": round(preco_unitario, 2),
            "valor_total": round(preco_total, 2),
        })

        larg_b = max(0.0, float(it.largura_blank_mm or 0.0))
        comp_b = max(0.0, float(it.comprimento_blank_mm or 0.0))
        dim_exib = (it.dimensao_exibicao or "").strip()
        if not dim_exib or dim_exib in {"0 X 0", "0x0", "0"}:
            dim_exib = f"{larg_b:g} X {comp_b:g}" if (larg_b > 0 and comp_b > 0) else "—"

        resumo_mp_str = f"{it.material_principal}".strip()
        if it.aproveitamento_e_perdas:
            resumo_mp_str = f"{resumo_mp_str} · {it.aproveitamento_e_perdas.strip()}"

        itens_orcamento_payload.append({
            "descricao": titulo_comercial,
            "material": _normalizar_categoria_material(it.material_principal),
            "tipo_material": it.material_principal[:60] if it.material_principal else None,
            "espessura": float(it.espessura_mm) if (it.espessura_mm and it.espessura_mm > 0) else 1.0,
            "largura": larg_b,
            "comprimento": comp_b,
            "perimetro": 0.0,
            "num_entradas": 1 if tempo_corte_unit_laser > 0.0 else 0,
            "quantidade": qtd,
            "chapa_l": 1200.0,
            "chapa_c": 3000.0,
            "preco_kg": 0.0,
            "margem_lucro": f_luc,
            "beneficiamento": False,
            "chapa_arranjada": False,
            "custo_extra": (demais_lote / qtd) if demais_lote > 0 else 0.0,
            "tempo_corte": tempo_corte_unit_laser,
            "operacoes": operacoes_item_engine,
            "origem_material": "chapa_inteira",
            "source_metadata": {
                "modo_calculo": "chat_ff_caldeiraria",
                "ocultar_detalhes_pdf_comercial": True,
                "codigo": codigo or f"ITEM-{idx}",
                "dimensao_exibicao": dim_exib,
                "custo_mp_lote_ff": custo_mp_lote,
                "reserva_tecnica_pct": f_res,
                "impostos_pct_override": f_imp,
                **({"custo_hora_laser": custo_hora_laser} if custo_hora_laser is not None else {}),
                "resumo_materia_prima": resumo_mp_str[:240],
                "componentes_mp": comps_out,
                "quantidade_calibracao_ff": qtd,
                "tempos_fabricacao_ff": procs_out,
                "avisos_revisao_tecnica_ff": list(dict.fromkeys(avisos_item)),
                **({"leitura_tecnica_ff": it.leitura_tecnica.model_dump(),
                    "versao_politica_orcamentista": VERSAO_POLITICA} if it.leitura_tecnica is not None else {}),
                **({"custo_extra_descricao": it.demais_custos_detalhe.strip()[:200]} if demais_lote > 0 and it.demais_custos_detalhe.strip() else {}),
            },
        })

    nome_cliente_final = (
        (cliente_override or "").strip()
        or (extracao.cliente_nome or "").strip()
        or "Cliente Industrial"
    )

    orcamento_payload = {
        "cliente": {"nome": nome_cliente_final, "estado": "SP"},
        "itens": itens_orcamento_payload,
        "tipo_venda": "pecas",
        "ipi_rate": 0.0,  # Na fórmula FF Caldeiraria (÷ 0,68), todos os 32% de impostos já estão dentro do preço de venda
        "taxa_comissao": 0.0,
        "reserva_tecnica_pct": f_res,
        "condicao_pagamento": (extracao.condicao_pagamento or "").strip() or "28 DDL",
        "prazo_entrega": (extracao.prazo_entrega or "").strip() or "10 dias úteis",
        "frete": "FOB",
        "validade": 15,
        "observacoes": CONDICOES_GERAIS_FORNECIMENTO_PADRAO,
        "usar_nesting_2d": False,
    }

    memoria_consolidada = {
        "parametros": {
            "reserva_tecnica_pct": reserva_pct,
            "lucro_pct": lucro_pct,
            "impostos_pct": impostos_pct,
            "divisor_impostos": round(divisor_imp, 4),
            "formula": f"[(MP + Processos + Demais custos) × {1 + f_res:.2f} × {1 + f_luc:.2f}] ÷ {divisor_imp:.2f}",
        },
        "totais": {
            "custo_mp": round(soma_mp, 2),
            "custo_processos": round(soma_proc, 2),
            "demais_custos": round(soma_extras, 2),
            "custo_direto": round(soma_mp + soma_proc + soma_extras, 2),
            "reserva_tecnica": round(soma_reserva, 2),
            "lucro": round(soma_lucro, 2),
            "impostos": round(soma_impostos, 2),
            "preco_venda_total": round(soma_venda, 2),
        },
        "divergencias_tecnicas": list(dict.fromkeys(avisos_consolidados)),
        "itens": itens_memoria,
    }

    return orcamento_payload, memoria_consolidada
