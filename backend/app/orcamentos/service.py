"""
Camada de serviço para orçamentos – lógica de negócio + persistência.
"""

import json
import copy
import uuid
import hashlib
from datetime import datetime
from typing import Optional, List, Dict, Any
from fastapi import HTTPException

from app.database import get_supabase_service_client
from app.calculo.engine import CalculoEngine
from app.calculo.pesos import totais_pesos
from app.orcamentos.nesting_review import calculate_review
from app.orcamentos.schemas import (
    OrcamentoCreate,
    OrcamentoUpdate,
    OrcamentoResponse,
    ItemCalculadoResponse,
    ClienteInfo,
    OperacaoItem,
    SimulacaoComparacaoRequest,
    SimulacaoComparacaoResponse,
    CenarioClassicoResponse,
    CenarioNestingResponse,
    ComparacaoResponse,
)

def generate_simulation_fingerprint(resultado: dict, usar_nesting: bool, items_dicts: list, config: dict = None) -> str:
    if config is None: config = {}
    data = {
        'usar_nesting': usar_nesting,
        'total_preco': round(resultado.get('total_preco', 0), 2),
        'total_custo_mp': round(resultado.get('total_custo_mp', 0), 2),
        'total_peso': round(resultado.get('total_peso', 0), 2),
        'ipi_rate': float(config.get('ipi_rate', 0.0)),
        'tipo_venda': str(config.get('tipo_venda', ''))
    }

    items = []
    for it in items_dicts:
        items.append({
            'q': it.get('quantidade', 1),
            'm': it.get('material', ''),
            'e': float(it.get('espessura', 0)),
            'w': float(it.get('largura', 0)),
            'h': float(it.get('comprimento', 0)),
            'p': float(it.get('perimetro', 0)),
            'ne': int(it.get('num_entradas', 1)),
            'ml': float(it.get('margem_lucro', 0.3)),
            'ce': float(it.get('custo_extra', 0)),
            'vp': float(it.get('valor_pintura', 0) or it.get('preco_pintura_kg', 0)),
            'tc': float(it.get('taxa_comissao', 0)),
            'ops': sorted([f"{op.get('nome', op.get('operacao', ''))}_{float(op.get('tempo_min', 0))}" for op in it.get('operacoes', [])]) if isinstance(it.get('operacoes'), list) else []
        })
    items.sort(key=lambda x: (x['q'], x['m'], x['e'], x['w'], x['h'], x['ml'], x['ce'], x['vp'], x['tc']))
    data['items'] = items

    if usar_nesting:
        bins = []
        for b in resultado.get('bins_utilizados', []):
            bins.append({
                'id': str(b.get('id', 'new')),
                'tipo': b.get('tipo', 'chapa_nova'),
                'material': b.get('material', ''),
                'espessura': float(b.get('espessura', 0))
            })
        bins.sort(key=lambda x: (x['id'], x['tipo'], x['material'], x['espessura']))
        data['bins'] = bins

    encoded = json.dumps(data, sort_keys=True).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()

engine = CalculoEngine()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _generate_numero_orcamento() -> str:
    """Gera número sequencial no formato ORC-AAAA-NNNN."""
    supabase = get_supabase_service_client()
    year = datetime.now().year

    result = (
        supabase.table("orcamentos")
        .select("numero")
        .like("numero", f"ORC-{year}-%")
        .order("numero", desc=True)
        .limit(1)
        .execute()
    )

    if result.data:
        last_num = result.data[0]["numero"]
        seq = int(last_num.split("-")[-1]) + 1
    else:
        seq = 1

    return f"ORC-{year}-{seq:04d}"


def _build_item_response(
    item_input: dict,
    calc_result: dict,
    operacoes: list,
) -> ItemCalculadoResponse:
    """Combina dados de entrada e resultado do cálculo em um ItemCalculadoResponse."""
    metadata = item_input.get("source_metadata")
    if calc_result.get("pesos") is not None:
        metadata = {**(metadata or {}), "pesos": calc_result["pesos"]}
    elif isinstance(metadata, dict) and "pesos" in metadata:
        # Não dar status de peso conferido a um valor arbitrário do formulário manual.
        metadata = {k: v for k, v in metadata.items() if k != "pesos"}
    return ItemCalculadoResponse(
        descricao=item_input.get("descricao", ""),
        material=item_input.get("material", ""),
        tipo_material=item_input.get("tipo_material"),
        espessura=item_input.get("espessura", 0),
        largura=item_input.get("largura", 0),
        comprimento=item_input.get("comprimento", 0),
        perimetro=item_input.get("perimetro", 0),
        num_entradas=item_input.get("num_entradas", 1),
        quantidade=item_input.get("quantidade", 1),
        chapa_l=item_input.get("chapa_l", 1200),
        chapa_c=item_input.get("chapa_c", 2400),
        preco_kg=item_input.get("preco_kg", 0),
        margem_lucro=item_input.get("margem_lucro", 0.30),
        beneficiamento=item_input.get("beneficiamento", False),
        chapa_arranjada=item_input.get("chapa_arranjada", False),
        origem_material=item_input.get("origem_material", "chapa_inteira"),
        vetor_svg=item_input.get("vetor_svg"),
        source_metadata=metadata,
        velocidade=calc_result.get("velocidade") or 0,
        peck=calc_result.get("peck") or 0,
        tempo_corte_laser=calc_result.get("tempo_corte_laser") or 0,
        area=calc_result.get("area") or 0,
        peso_unitario=calc_result.get("peso_unitario") or 0,
        peso_chapa=calc_result.get("peso_chapa") or 0,
        pecas_por_chapa=calc_result.get("pecas_por_chapa") or 0,
        qtd_chapas=calc_result.get("qtd_chapas") or 0,
        sobra=calc_result.get("sobra") or 0,
        retalho=calc_result.get("retalho") or 0,
        peso_total=calc_result.get("peso_total", 0),
        custo_mp=calc_result.get("custo_mp", 0),
        total_fabricacao=calc_result.get("total_fabricacao", 0),
        custo_basico=calc_result.get("custo_basico", 0),
        valor_venda_sem_imp=calc_result.get("valor_venda_sem_imp", 0),
        preco_unitario_com_imp=calc_result.get("preco_unitario_com_imp", 0),
        preco_total=calc_result.get("preco_total", 0),
        icms=calc_result.get("icms", 0),
        ipi=calc_result.get("ipi", 0),
        pis=calc_result.get("pis", 0),
        cofins=calc_result.get("cofins", 0),
        total_tributos=calc_result.get("total_tributos", 0),
        total_nf=calc_result.get("total_nf", 0),
        comissao=calc_result.get("comissao", 0),
        operacoes=operacoes,
        observacoes=item_input.get("observacoes"),
        custo_extra=float(item_input.get("custo_extra", 0.0)),
        tempo_corte=float(item_input.get("tempo_corte", 0.0)),
        preco_pintura_kg=float(item_input.get("preco_pintura_kg", 0.0)) or float(item_input.get("valor_pintura", 0.0)),
        valor_pintura=float(item_input.get("valor_pintura", 0.0)) or float(item_input.get("preco_pintura_kg", 0.0)),
        valor_final=float(item_input.get("valor_final", 0.0)),
    )


def _item_create_to_dict(item, taxa_comissao: float) -> dict:
    """Converte um ItemCreate (ou dict) para o formato esperado pelo engine."""
    if hasattr(item, "model_dump"):
        d = item.model_dump()
    else:
        d = dict(item)
    d["taxa_comissao"] = taxa_comissao
    meta = d.get("source_metadata")
    if isinstance(meta, dict) and meta.get("modo_calculo") == "chat_ff_caldeiraria":
        # Consumo bruto, consumíveis e setup rateado pertencem ao lote original.
        # Alterações de quantidade precisam passar novamente pelo chat, salvo quando o operador fixou valor_final unitário.
        qtd_calibrada = meta.get("quantidade_calibracao_ff")
        valor_final_informado = float(d.get("valor_final") or 0.0)
        if qtd_calibrada is not None and qtd_calibrada != d.get("quantidade", 1) and valor_final_informado <= 0.0:
            raise HTTPException(422, "Quantidade alterada: recalcule matéria-prima, setup e consumíveis no Chat Orçamentista ou informe o valor unitário final.")
        if meta.get("custo_mp_lote_ff") is not None:
            d["custo_mp_override"] = float(meta["custo_mp_lote_ff"])
        if meta.get("reserva_tecnica_pct") is not None:
            d["reserva_tecnica_pct"] = float(meta["reserva_tecnica_pct"])
        if meta.get("impostos_pct_override") is not None:
            d["impostos_pct_override"] = float(meta["impostos_pct_override"])
        if meta.get("custo_hora_laser") is not None:
            d["custo_hora_laser_override"] = float(meta["custo_hora_laser"])
    return d


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

async def create_orcamento(
    data: OrcamentoCreate,
    user_id: str,
    *,
    agente_contexto: Optional[dict] = None,
) -> OrcamentoResponse:
    """Cria um orçamento, calcula todos os itens e persiste no banco."""
    supabase = get_supabase_service_client()

    # Carregar custos de operação cadastrados no banco
    custos_res = supabase.table("custos_operacao").select("operacao, custo_hora").execute()
    custos_op = {c["operacao"]: float(c["custo_hora"]) for c in custos_res.data} if custos_res.data else {}

    # Preparar config para o engine
    import os
    env_nesting_ativo = os.environ.get("NESTING_2D_HABILITADO", "false").lower() == "true"
    payload_nesting = getattr(data, 'usar_nesting_2d', False)
    usar_nesting_2d = env_nesting_ativo and payload_nesting

    reserva_pct = float(getattr(data, "reserva_tecnica_pct", 0.0) or 0.0)
    config = {
        "estado": data.cliente.estado,
        "tipo_venda": data.tipo_venda,
        "ipi_rate": data.ipi_rate,
        "custos_operacao": custos_op,
        "usar_nesting_2d": usar_nesting_2d,
        **({"reserva_tecnica_pct": reserva_pct} if reserva_pct > 0 else {}),
    }

    # Converter itens para dicts
    items_dicts = [_item_create_to_dict(item, data.taxa_comissao) for item in data.itens]
    if reserva_pct > 0 and agente_contexto is None:
        for it in items_dicts:
            it["source_metadata"] = {**(it.get("source_metadata") or {}), "reserva_tecnica_pct": reserva_pct}
    if agente_contexto is not None:
        if data.modo_cobranca_nesting != 'inteligente' or not data.comparison_validation_required:
            raise HTTPException(422, 'Prévia do agente precisa de revisão inteligente.')
        items_dicts = copy.deepcopy(agente_contexto['itens'])
        config = copy.deepcopy(agente_contexto['config'])
        usar_nesting_2d = False


    # =========================================================================
    # VALIDAÇÃO ANTES DA ESCRITA
    # =========================================================================
    validation_required = getattr(data, 'comparison_validation_required', False)
    simulation_fingerprint = getattr(data, 'simulation_fingerprint', None)

    if validation_required and not simulation_fingerprint:
        raise HTTPException(
            status_code=422,
            detail="O fluxo comercial atual exige a simulação. Por favor, compare novamente antes de salvar."
        )

    orc_id_pre = str(uuid.uuid4())
    numero = data.numero.strip() if (data.numero and data.numero.strip()) else _generate_numero_orcamento()

    if agente_contexto is not None and agente_contexto.get('resultado_contorno') is not None:
        resultado = copy.deepcopy(agente_contexto['resultado_contorno'])
        if not resultado.get('completo'):
            raise HTTPException(422, 'Arranjo de contornos incompleto.')
        if not simulation_fingerprint or resultado.get('fingerprint') != simulation_fingerprint:
            raise HTTPException(409, 'O arranjo de contornos ou os custos mudaram. Confirme novamente na revisão.')
        for sheet in resultado.get('bins_utilizados', []):
            sheet['modo_cobranca'] = 'contorno_inteligente'
        usar_nesting_2d = False
    elif data.modo_cobranca_nesting:
        resultado = calculate_review(items_dicts, config, data.modo_cobranca_nesting, data.layout_revisao)
        if not resultado.get('completo'):
            raise HTTPException(422, 'Arranjo incompleto.')
        if not simulation_fingerprint or resultado.get('fingerprint') != simulation_fingerprint:
            raise HTTPException(409, 'O arranjo ou os custos mudaram. Confirme novamente na revisão.')
        if not resultado['completo']:
            raise HTTPException(422, 'Arranjo incompleto.')
        usar_nesting_2d = False
    elif usar_nesting_2d:
        from app.estoque.reservas import habilitada
        if habilitada():
            raise HTTPException(422, "Use a revisão comercial inteligente; o arranjo legado reserva retalhos antes da aprovação.")
        for attempt in range(3):
            retalhos_res = supabase.table("estoque_chapas").select("*").eq("status", "disponivel").eq("tipo_registro", "retalho").execute()
            config["retalhos_disponiveis"] = retalhos_res.data

            resultado = engine.calcular_orcamento(items_dicts, config)

            if attempt == 0:
                first_resultado = resultado
                if validation_required:
                    current_fingerprint = generate_simulation_fingerprint(resultado, True, items_dicts, config)
                    if current_fingerprint != simulation_fingerprint:
                        raise HTTPException(
                            status_code=409,
                            detail="O cenário selecionado mudou desde a última simulação. Recalcule a comparação antes de salvar."
                        )
            else:
                bins_atuais = [b.get('id') for b in resultado.get("bins_utilizados", [])]
                bins_originais = [b.get('id') for b in first_resultado.get("bins_utilizados", [])]
                preco_mudou = abs(resultado["total_preco"] - first_resultado["total_preco"]) > 0.01

                if preco_mudou or bins_atuais != bins_originais:
                    raise HTTPException(
                        status_code=409,
                        detail="O estoque de retalhos mudou enquanto você calculava o orçamento. Por favor, clique em Recalcular e salve novamente."
                    )

            tem_nesting = any(it.get("chapa_arranjada", False) and not it.get("beneficiamento", False) for it in items_dicts)
            if not tem_nesting:
                break

            retalhos_usados_ids = []
            novos_retalhos = []
            for bin_info in resultado.get("bins_utilizados", []):
                if bin_info['tipo'] == 'retalho':
                    retalhos_usados_ids.append(bin_info['id'])
                novos = bin_info.get('novos_retalhos_gerados', [])
                novos_retalhos.extend(novos)

            # Validação passou e temos os arrays finais.
            break

    else:
        # Modo Clássico
        resultado = engine.calcular_orcamento(items_dicts, config)

        if validation_required:
            current_fingerprint = generate_simulation_fingerprint(resultado, False, items_dicts, config)
            if current_fingerprint != simulation_fingerprint:
                raise HTTPException(
                    status_code=409,
                    detail="O cenário selecionado mudou desde a última simulação. Recalcule a comparação antes de salvar."
                )

    # =========================================================================
    # INSERÇÃO NO BANCO (Nenhum INSERT ou UPDATE ocorre se houver 409 acima)
    # =========================================================================

    if usar_nesting_2d and validation_required and resultado.get("pecas_nao_suportadas"):
        raise HTTPException(status_code=422, detail="Arranjo incompleto. Compare novamente ou selecione sem arranjo.")

    # Atualizar orçamento com os dados totais
    orc_data = {
        "numero": numero,
        "status": "rascunho",
        "nesting_json": resultado.get("bins_utilizados", []),
        "cliente_nome": data.cliente.nome,
        "cliente_email": data.cliente.email or "",
        "cliente_telefone": data.cliente.telefone or "",
        "cliente_cnpj": data.cliente.cnpj or "",
        "cliente_endereco": data.cliente.endereco or "",
        "cliente_cidade": data.cliente.cidade or "",
        "cliente_estado": data.cliente.estado,
        "tipo_venda": data.tipo_venda,
        "ipi_rate": data.ipi_rate,
        "taxa_comissao": data.taxa_comissao,
        "condicao_pagamento": data.condicao_pagamento or "",
        "prazo_entrega": data.prazo_entrega or "",
        "frete": data.frete or "FOB",
        "validade": data.validade or 30,
        "observacoes": data.observacoes or "",
        "total_preco": resultado["total_preco"],
        "total_nf": resultado["total_nf"],
        "total_tributos": resultado["total_tributos"],
        "total_comissao": resultado["total_comissao"],
        "total_peso": resultado["total_peso"],
        "total_custo_mp": resultado["total_custo_mp"],
        "total_fabricacao": resultado["total_fabricacao"],
        "created_by": user_id,
    }

    orc_id = orc_id_pre
    orc_data["id"] = orc_id
    item_rows = []
    review_item_ids = [str(uuid.uuid4()) for _ in items_dicts]
    if data.modo_cobranca_nesting:
        for sheet in resultado['bins_utilizados']:
            sheet['source_item_ids'] = review_item_ids
            if agente_contexto is not None:
                # Identidade do fluxo, não origem física da chapa. A escolha do
                # material pode continuar em aberto no rascunho retangular.
                sheet['origem_fluxo'] = 'agente_ia'

    # Inserir itens
    items_responses: List[ItemCalculadoResponse] = []
    for i, item_input in enumerate(items_dicts):
        calc = resultado["items_calculados"][i]

        operacoes_list = item_input.get("operacoes", [])
        operacoes_model = [OperacaoItem(**op) for op in operacoes_list]
        item_response = _build_item_response(item_input, calc, operacoes_model)
        operacoes_json = [op.model_dump() for op in operacoes_model]

        item_db = {
            "id": review_item_ids[i],
            "orcamento_id": orc_id,
            "descricao": item_input.get("descricao", ""),
            "material": item_input.get("material", ""),
            "tipo_material": item_input.get("tipo_material"),
            "espessura": item_input.get("espessura", 0),
            "largura": item_input.get("largura", 0),
            "comprimento": item_input.get("comprimento", 0),
            "perimetro": item_input.get("perimetro", 0),
            "num_entradas": item_input.get("num_entradas", 1),
            "quantidade": item_input.get("quantidade", 1),
            "chapa_l": item_input.get("chapa_l", 1200),
            "chapa_c": item_input.get("chapa_c", 2400),
            "preco_kg": item_input.get("preco_kg", 0),
            "margem_lucro": item_input.get("margem_lucro", 0.30),
            "beneficiamento": item_input.get("beneficiamento", False),
            "chapa_arranjada": item_input.get("chapa_arranjada", False),
            "origem_material": item_input.get("origem_material", "chapa_inteira"),
            "vetor_svg": item_input.get("vetor_svg"),
            "velocidade": calc.get("velocidade", 0),
            "peck": calc.get("peck", 0),
            "tempo_corte_laser": calc.get("tempo_corte_laser", 0),
            "area": calc.get("area", 0),
            "peso_unitario": calc.get("peso_unitario", 0),
            "peso_chapa": calc.get("peso_chapa", 0),
            "pecas_por_chapa": calc.get("pecas_por_chapa") or 0,
            "qtd_chapas": calc.get("qtd_chapas") or 0,
            "sobra": calc.get("sobra") or 0,
            "retalho": calc.get("retalho") or 0,
            "peso_total": calc.get("peso_total", 0),
            "custo_mp": calc.get("custo_mp", 0),
            "total_fabricacao": calc.get("total_fabricacao", 0),
            "custo_basico": calc.get("custo_basico", 0),
            "valor_venda_sem_imp": calc.get("valor_venda_sem_imp", 0),
            "preco_unitario_com_imp": calc.get("preco_unitario_com_imp", 0),
            "preco_total": calc.get("preco_total", 0),
            "icms_valor": calc.get("icms", 0),
            "ipi_valor": calc.get("ipi", 0),
            "pis_valor": calc.get("pis", 0),
            "cofins_valor": calc.get("cofins", 0),
            "total_tributos": calc.get("total_tributos", 0),
            "total_nf": calc.get("total_nf", 0),
            "comissao": calc.get("comissao", 0),
            "operacoes": operacoes_json,
            "custo_extra": item_response.custo_extra,
            "tempo_corte": item_response.tempo_corte,
            "preco_pintura_kg": item_response.preco_pintura_kg,
            "valor_pintura": item_response.valor_pintura,
            "valor_final": item_response.valor_final,
            "observacoes": item_response.observacoes,
        }

        if item_response.source_metadata is not None:
            item_db["source_metadata"] = item_response.source_metadata
        item_rows.append(item_db)
        items_responses.append(item_response)

    response = OrcamentoResponse(
        id=orc_id,
        numero=numero,
        status="rascunho",
        cliente=data.cliente,
        itens=items_responses,
        tipo_venda=data.tipo_venda,
        ipi_rate=data.ipi_rate,
        taxa_comissao=data.taxa_comissao,
        condicao_pagamento=data.condicao_pagamento,
        prazo_entrega=data.prazo_entrega,
        frete=data.frete or "FOB",
        validade=data.validade,
        observacoes=data.observacoes,
        total_preco=resultado["total_preco"],
        total_nf=resultado["total_nf"],
        total_tributos=resultado["total_tributos"],
        total_comissao=resultado["total_comissao"],
        total_peso=resultado["total_peso"],
        **totais_pesos((it.source_metadata or {}).get("pesos") for it in items_responses),
        total_custo_mp=resultado["total_custo_mp"],
        total_fabricacao=resultado["total_fabricacao"],
        nesting_json=resultado.get("bins_utilizados", []),
    )

    if agente_contexto is not None:
        try:
            saved = supabase.rpc("salvar_rascunho_agente", {
                "p_user_id": user_id,
                "p_chave": agente_contexto["chave"],
                "p_hash": agente_contexto["hash"],
                "p_cabecalho": orc_data,
                "p_itens": item_rows,
            }).execute().data
        except Exception:
            # Nunca apagar em caso de timeout: a transação pode ter sido concluída.
            raise HTTPException(503, "Não foi possível confirmar o salvamento. Repita com a mesma solicitação.") from None
        if not isinstance(saved, str):
            raise HTTPException(503, "Resposta de salvamento não confirmada.")
        return await get_orcamento(saved, user_id)

    try:
        supabase.table("orcamentos").insert(orc_data).execute()
        if item_rows:
            supabase.table("orcamento_itens").insert(item_rows).execute()
        if usar_nesting_2d and tem_nesting:
            supabase.rpc("sync_retalhos_orcamento", {
                "p_orcamento_id": orc_id,
                "p_retalhos_usados_ids": retalhos_usados_ids,
                "p_novos_retalhos_json": novos_retalhos,
                "p_user_id": user_id,
            }).execute()
    except Exception as exc:
        try:
            supabase.table("orcamentos").delete().eq("id", orc_id).eq("created_by", user_id).execute()
        except Exception as cleanup_error:
            raise HTTPException(
                status_code=500,
                detail=f"Falha ao salvar e remover o orçamento incompleto {orc_id}. Requer verificação antes de tentar novamente.",
            ) from cleanup_error
        raise HTTPException(status_code=500, detail="Falha ao persistir o orçamento; criação cancelada.") from exc

    return response


async def get_orcamento(orcamento_id: str, user_id: str) -> OrcamentoResponse:
    """Busca um orçamento pelo ID com seus itens e recalcula os totais com base nas taxas vigentes."""
    supabase = get_supabase_service_client()

    orc_result = (
        supabase.table("orcamentos")
        .select("*")
        .eq("id", orcamento_id)
        .eq("created_by", user_id)
        .single()
        .execute()
    )
    orc = orc_result.data

    items_result = (
        supabase.table("orcamento_itens")
        .select("*")
        .eq("orcamento_id", orcamento_id)
        .execute()
    )

    # Carregar custos de operação atuais do banco
    custos_res = supabase.table("custos_operacao").select("operacao, custo_hora").execute()
    custos_op = {c["operacao"]: float(c["custo_hora"]) for c in custos_res.data} if custos_res.data else {}

    config = {
        "estado": orc.get("cliente_estado") or "SP",
        "tipo_venda": orc.get("tipo_venda") or "pecas",
        "ipi_rate": float(orc.get("ipi_rate") or 0.0),
        "custos_operacao": custos_op,
    }

    itens_response: List[ItemCalculadoResponse] = []
    tot_peso = 0.0
    tot_custo_mp = 0.0
    tot_fabricacao = 0.0
    tot_preco = 0.0
    tot_tributos = 0.0
    tot_nf = 0.0
    tot_comissao = 0.0

    taxa_comissao = float(orc.get("taxa_comissao") or 0.0)

    saved_order = (orc.get('nesting_json') or [{}])[0].get('source_item_ids', [])
    order = {item_id: i for i, item_id in enumerate(saved_order)}
    for item_db in sorted(items_result.data, key=lambda row: order.get(row.get('id'), len(order))):
        operacoes_raw = item_db.get("operacoes", "[]")
        if isinstance(operacoes_raw, str):
            try:
                operacoes_list = json.loads(operacoes_raw)
            except Exception:
                operacoes_list = []
        else:
            operacoes_list = operacoes_raw or []

        operacoes_model = [OperacaoItem(**op) for op in operacoes_list if isinstance(op, dict)]

        # Recalcular item com os parâmetros armazenados e regras atualizadas
        item_dict = {
            "descricao": item_db.get("descricao", ""),
            "material": item_db.get("material", "AÇO CARBONO"),
            "tipo_material": item_db.get("tipo_material"),
            "espessura": float(item_db.get("espessura") or 0),
            "largura": float(item_db.get("largura") or 0),
            "comprimento": float(item_db.get("comprimento") or 0),
            "perimetro": float(item_db.get("perimetro") or 0),
            "num_entradas": int(item_db.get("num_entradas") or 1),
            "quantidade": int(item_db.get("quantidade") or 1),
            "chapa_l": float(item_db.get("chapa_l") or 1200),
            "chapa_c": float(item_db.get("chapa_c") or 2400),
            "preco_kg": float(item_db.get("preco_kg") or 0),
            "margem_lucro": float(item_db.get("margem_lucro") or 0.30),
            "beneficiamento": bool(item_db.get("beneficiamento", False)),
            "chapa_arranjada": bool(item_db.get("chapa_arranjada", False)),
            "origem_material": item_db.get("origem_material", "chapa_inteira"),
            "custo_extra": float(item_db.get("custo_extra") or 0),
            "tempo_corte": float(item_db.get("tempo_corte") or 0),
            "preco_pintura_kg": float(item_db.get("preco_pintura_kg") or item_db.get("valor_pintura") or 0),
            "valor_pintura": float(item_db.get("valor_pintura") or item_db.get("preco_pintura_kg") or 0),
            "valor_final": float(item_db.get("valor_final") or 0),
            "taxa_comissao": taxa_comissao,
            "operacoes": [op.model_dump() for op in operacoes_model],
        }

        if orc.get("nesting_json"):
            calc = dict(item_db)
            for tax in ("icms", "ipi", "pis", "cofins"):
                calc[tax] = float(item_db.get(f"{tax}_valor") or 0)
        else:
            meta_item = item_db.get("source_metadata") or {}
            eh_chat_salvo = isinstance(meta_item, dict) and meta_item.get("modo_calculo") == "chat_ff_caldeiraria"
            # Compatibilidade com orçamentos gerados pelo Chat antes da persistência de source_metadata
            # (onde preco_kg=0, não é beneficiamento, mas custo_mp e preco_total já foram gravados).
            eh_chat_legado_sem_meta = (
                not meta_item
                and not item_dict["beneficiamento"]
                and item_dict["preco_kg"] == 0.0
                and float(item_db.get("custo_mp") or 0.0) > 0.0
                and float(item_db.get("preco_total") or 0.0) > 0.0
            )
            if eh_chat_salvo or eh_chat_legado_sem_meta:
                calc = dict(item_db)
                for tax in ("icms", "ipi", "pis", "cofins"):
                    calc[tax] = float(item_db.get(f"{tax}_valor") or 0)
            else:
                res_item = float(meta_item.get("reserva_tecnica_pct") or 0.0) if isinstance(meta_item, dict) else 0.0
                imp_over = meta_item.get("impostos_pct_override") if isinstance(meta_item, dict) else None
                cfg_item = {
                    **config,
                    **({"reserva_tecnica_pct": res_item} if res_item > 0 else {}),
                    **({"impostos_pct_override": float(imp_over)} if imp_over is not None else {}),
                }
                calc = engine.calcular_item(item_dict, cfg_item)

        tot_peso += calc.get("peso_total", 0.0)
        tot_custo_mp += calc.get("custo_mp", 0.0)
        tot_fabricacao += calc.get("total_fabricacao", 0.0)
        tot_preco += calc.get("preco_total", 0.0)
        tot_tributos += calc.get("total_tributos", 0.0)
        tot_nf += calc.get("total_nf", 0.0)
        tot_comissao += calc.get("comissao", 0.0)

        itens_response.append(
            ItemCalculadoResponse(
                descricao=item_dict["descricao"],
                material=item_dict["material"],
                tipo_material=item_dict["tipo_material"],
                espessura=item_dict["espessura"],
                largura=item_dict["largura"],
                comprimento=item_dict["comprimento"],
                perimetro=item_dict["perimetro"],
                num_entradas=item_dict["num_entradas"],
                quantidade=item_dict["quantidade"],
                chapa_l=item_dict["chapa_l"],
                chapa_c=item_dict["chapa_c"],
                preco_kg=item_dict["preco_kg"],
                margem_lucro=item_dict["margem_lucro"],
                beneficiamento=item_dict["beneficiamento"],
                chapa_arranjada=item_dict.get("chapa_arranjada", False),
                origem_material=item_dict["origem_material"],
                vetor_svg=item_db.get("vetor_svg"),
                source_metadata=item_db.get("source_metadata"),
                velocidade=calc.get("velocidade") or 0,
                peck=calc.get("peck") or 0,
                tempo_corte_laser=calc.get("tempo_corte_laser") or 0,
                area=calc.get("area") or 0,
                peso_unitario=calc.get("peso_unitario") or 0,
                peso_chapa=calc.get("peso_chapa") or 0,
                pecas_por_chapa=calc.get("pecas_por_chapa") or 0,
                qtd_chapas=calc.get("qtd_chapas") or 0,
                sobra=calc.get("sobra") or 0,
                retalho=calc.get("retalho") or 0,
                peso_total=calc.get("peso_total", 0),
                custo_mp=calc.get("custo_mp", 0),
                total_fabricacao=calc.get("total_fabricacao", 0),
                custo_basico=calc.get("custo_basico", 0),
                valor_venda_sem_imp=calc.get("valor_venda_sem_imp", 0),
                preco_unitario_com_imp=calc.get("preco_unitario_com_imp", 0),
                preco_total=calc.get("preco_total", 0),
                icms=calc.get("icms", 0),
                ipi=calc.get("ipi", 0),
                pis=calc.get("pis", 0),
                cofins=calc.get("cofins", 0),
                total_tributos=calc.get("total_tributos", 0),
                total_nf=calc.get("total_nf", 0),
                comissao=calc.get("comissao", 0),
                operacoes=operacoes_model,
                observacoes=item_db.get("observacoes"),
                custo_extra=item_dict["custo_extra"],
                tempo_corte=item_dict["tempo_corte"],
                preco_pintura_kg=item_dict["preco_pintura_kg"] or item_dict.get("valor_pintura", 0.0),
                valor_pintura=item_dict.get("valor_pintura", 0.0) or item_dict["preco_pintura_kg"],
                valor_final=item_dict.get("valor_final", 0.0),
            )
        )

    cliente_info = ClienteInfo(
        nome=orc.get("cliente_nome", ""),
        email=orc.get("cliente_email", ""),
        telefone=orc.get("cliente_telefone", ""),
        cnpj=orc.get("cliente_cnpj", ""),
        endereco=orc.get("cliente_endereco", ""),
        cidade=orc.get("cliente_cidade", ""),
        estado=orc.get("cliente_estado", "SP"),
    )

    return OrcamentoResponse(
        id=orc.get("id"),
        numero=orc.get("numero"),
        status=orc.get("status", "rascunho"),
        cliente=cliente_info,
        itens=itens_response,
        tipo_venda=orc.get("tipo_venda", "pecas"),
        ipi_rate=float(orc.get("ipi_rate") or 0.0),
        taxa_comissao=float(orc.get("taxa_comissao") or 0.0),
        condicao_pagamento=orc.get("condicao_pagamento", "28ddl"),
        prazo_entrega=orc.get("prazo_entrega", "10 dias úteis"),
        frete=orc.get("frete", "FOB"),
        validade=int(orc.get("validade") or 7),
        observacoes=orc.get("observacoes"),
        nesting_json=orc.get("nesting_json"),
        total_preco=tot_preco,
        total_nf=tot_nf,
        total_tributos=tot_tributos,
        total_comissao=tot_comissao,
        total_peso=tot_peso,
        **totais_pesos((it.source_metadata or {}).get("pesos") for it in itens_response),
        total_custo_mp=tot_custo_mp,
        total_fabricacao=tot_fabricacao,
        created_at=orc.get("created_at"),
        updated_at=orc.get("updated_at"),
        created_by=orc.get("created_by"),
    )


async def list_orcamentos(
    user_id: str,
    status_filter: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    per_page: int = 20,
) -> dict:
    """Lista orçamentos com filtros e paginação."""
    supabase = get_supabase_service_client()

    query = (
        supabase.table("orcamentos")
        .select("*", count="exact")
        .eq("created_by", user_id)
        .order("created_at", desc=True)
    )

    if status_filter:
        query = query.eq("status", status_filter)

    if search:
        search_clean = search.strip()
        if search_clean:
            safe_search = search_clean.replace('"', r'\"').replace('%', r'\%').replace('_', r'\_')
            postgrest_value = f'"%{safe_search}%"'
            query = query.or_(f"numero.ilike.{postgrest_value},cliente_nome.ilike.{postgrest_value}")

    offset = (page - 1) * per_page
    query = query.range(offset, offset + per_page - 1)

    result = query.execute()

    items = []
    for orc in result.data:
        items.append(
            {
                "id": orc["id"],
                "numero": orc.get("numero"),
                "status": orc.get("status"),
                "cliente_nome": orc.get("cliente_nome"),
                "cliente_estado": orc.get("cliente_estado"),
                "total_preco": orc.get("total_preco", 0),
                "total_nf": orc.get("total_nf", 0),
                "created_at": orc.get("created_at"),
                "updated_at": orc.get("updated_at"),
            }
        )

    return {
        "items": items,
        "total": result.count or len(result.data),
        "page": page,
        "per_page": per_page,
    }


async def update_orcamento(
    orcamento_id: str,
    data: OrcamentoUpdate,
    user_id: str,
) -> OrcamentoResponse:
    """Atualiza um orçamento e recalcula se itens mudarem."""
    supabase = get_supabase_service_client()

    # Verificar permissão
    existing = (
        supabase.table("orcamentos")
        .select("id")
        .eq("id", orcamento_id)
        .eq("created_by", user_id)
        .single()
        .execute()
    )
    if not existing.data:
        raise ValueError("Orçamento não encontrado")

    update_data: Dict[str, Any] = {}

    # Atualizar dados do cliente
    if data.cliente:
        update_data["cliente_nome"] = data.cliente.nome
        if data.cliente.email is not None:
            update_data["cliente_email"] = data.cliente.email
        if data.cliente.telefone is not None:
            update_data["cliente_telefone"] = data.cliente.telefone
        if data.cliente.cnpj is not None:
            update_data["cliente_cnpj"] = data.cliente.cnpj
        if data.cliente.endereco is not None:
            update_data["cliente_endereco"] = data.cliente.endereco
        if data.cliente.cidade is not None:
            update_data["cliente_cidade"] = data.cliente.cidade
        update_data["cliente_estado"] = data.cliente.estado

    if data.tipo_venda is not None:
        update_data["tipo_venda"] = data.tipo_venda
    if data.ipi_rate is not None:
        update_data["ipi_rate"] = data.ipi_rate
    if data.taxa_comissao is not None:
        update_data["taxa_comissao"] = data.taxa_comissao
    if data.condicao_pagamento is not None:
        update_data["condicao_pagamento"] = data.condicao_pagamento
    if data.prazo_entrega is not None:
        update_data["prazo_entrega"] = data.prazo_entrega
    if data.frete is not None:
        update_data["frete"] = data.frete
    if data.validade is not None:
        update_data["validade"] = data.validade
    if data.numero and data.numero.strip():
        update_data["numero"] = data.numero.strip()
    if data.observacoes is not None:
        update_data["observacoes"] = data.observacoes

    # Recalcular se itens mudaram
    if data.itens is not None:
        # Buscar estado do cliente
        orc_current = (
            supabase.table("orcamentos")
            .select("cliente_estado, tipo_venda, ipi_rate, taxa_comissao")
            .eq("id", orcamento_id)
            .single()
            .execute()
        )
        orc_info = orc_current.data

        estado = (
            data.cliente.estado
            if data.cliente
            else orc_info.get("cliente_estado", "SP")
        )
        tipo_venda = data.tipo_venda or orc_info.get("tipo_venda", "pecas")
        ipi_rate = (
            data.ipi_rate if data.ipi_rate is not None else orc_info.get("ipi_rate", 0.05)
        )
        taxa_comissao = (
            data.taxa_comissao
            if data.taxa_comissao is not None
            else orc_info.get("taxa_comissao", 0.03)
        )

        # Carregar custos de operação cadastrados no banco
        custos_res = supabase.table("custos_operacao").select("operacao, custo_hora").execute()
        custos_op = {c["operacao"]: float(c["custo_hora"]) for c in custos_res.data} if custos_res.data else {}

        import os
        env_nesting_ativo = os.environ.get("NESTING_2D_HABILITADO", "false").lower() == "true"
        payload_nesting = getattr(data, 'usar_nesting_2d', False)
        usar_nesting_2d = env_nesting_ativo and payload_nesting

        reserva_pct = float(getattr(data, "reserva_tecnica_pct", None) or 0.0)
        config = {
            "estado": estado,
            "tipo_venda": tipo_venda,
            "ipi_rate": ipi_rate,
            "custos_operacao": custos_op,
            "usar_nesting_2d": usar_nesting_2d,
            **({"reserva_tecnica_pct": reserva_pct} if reserva_pct > 0 else {}),
        }

        items_dicts = [_item_create_to_dict(item, taxa_comissao) for item in data.itens]

        if data.modo_cobranca_nesting:
            resultado = calculate_review(items_dicts, config, data.modo_cobranca_nesting, data.layout_revisao)
            if not data.simulation_fingerprint or resultado['fingerprint'] != data.simulation_fingerprint:
                raise HTTPException(409, 'O arranjo ou os custos mudaram. Confirme novamente na revisão.')
            if not resultado['completo']:
                raise HTTPException(422, 'Arranjo incompleto.')
        elif usar_nesting_2d:
            from app.estoque.reservas import habilitada
            if habilitada():
                raise HTTPException(422, "Use a revisão comercial inteligente; o arranjo legado reserva retalhos antes da aprovação.")
            for attempt in range(3):
                retalhos_res = supabase.table("estoque_chapas").select("*").eq("status", "disponivel").eq("tipo_registro", "retalho").execute()
                config["retalhos_disponiveis"] = retalhos_res.data

                resultado = engine.calcular_orcamento(items_dicts, config)

                tem_nesting = any(it.get("chapa_arranjada", False) and not it.get("beneficiamento", False) for it in items_dicts)
                if not tem_nesting:
                    break

                retalhos_usados_ids = []
                novos_retalhos = []
                for bin_info in resultado.get("bins_utilizados", []):
                    if bin_info['tipo'] == 'retalho':
                        retalhos_usados_ids.append(bin_info['id'])
                    novos = bin_info.get('novos_retalhos_gerados', [])
                    novos_retalhos.extend(novos)

                try:
                    supabase.rpc("sync_retalhos_orcamento", {
                        "p_orcamento_id": orcamento_id,
                        "p_retalhos_usados_ids": retalhos_usados_ids,
                        "p_novos_retalhos_json": novos_retalhos,
                        "p_user_id": user_id
                    }).execute()
                    break
                except Exception as e:
                    if attempt == 2:
                        raise HTTPException(
                            status_code=409,
                            detail="O estoque de retalhos mudou enquanto você calculava o orçamento. Por favor, clique em Recalcular e salve novamente."
                        )
                    continue
        else:
            # Modo Clássico (Zumbi)
            resultado = engine.calcular_orcamento(items_dicts, config)

        update_data.update(
            {
                "nesting_json": resultado.get("bins_utilizados", []),
                "total_preco": resultado["total_preco"],
                "total_nf": resultado["total_nf"],
                "total_tributos": resultado["total_tributos"],
                "total_comissao": resultado["total_comissao"],
                "total_peso": resultado["total_peso"],
                "total_custo_mp": resultado["total_custo_mp"],
                "total_fabricacao": resultado["total_fabricacao"],
            }
        )

        review_item_ids = [str(uuid.uuid4()) for _ in items_dicts]
        if data.modo_cobranca_nesting:
            for sheet in resultado['bins_utilizados']:
                sheet['source_item_ids'] = review_item_ids

        # Remover itens antigos e inserir novos
        supabase.table("orcamento_itens").delete().eq(
            "orcamento_id", orcamento_id
        ).execute()

        for i, item_input in enumerate(items_dicts):
            calc = resultado["items_calculados"][i]
            operacoes_list = item_input.get("operacoes", [])
            operacoes_json = [
                op.model_dump() if hasattr(op, "model_dump") else op
                for op in operacoes_list
            ]

            item_db = {
                "id": review_item_ids[i],
                "orcamento_id": orcamento_id,
                "descricao": item_input.get("descricao", ""),
                "material": item_input.get("material", ""),
                "tipo_material": item_input.get("tipo_material"),
                "espessura": item_input.get("espessura", 0),
                "largura": item_input.get("largura", 0),
                "comprimento": item_input.get("comprimento", 0),
                "perimetro": item_input.get("perimetro", 0),
                "num_entradas": item_input.get("num_entradas", 1),
                "quantidade": item_input.get("quantidade", 1),
                "chapa_l": item_input.get("chapa_l", 1200),
                "chapa_c": item_input.get("chapa_c", 2400),
                "preco_kg": item_input.get("preco_kg", 0),
                "margem_lucro": item_input.get("margem_lucro", 0.30),
                "beneficiamento": item_input.get("beneficiamento", False),
                "chapa_arranjada": item_input.get("chapa_arranjada", False),
                "origem_material": item_input.get("origem_material", "chapa_inteira"),
                "custo_extra": item_input.get("custo_extra", 0.0),
                "tempo_corte": item_input.get("tempo_corte", 0.0),
                "preco_pintura_kg": float(item_input.get("valor_pintura") or item_input.get("preco_pintura_kg") or 0.0),
                "valor_pintura": float(item_input.get("valor_pintura") or item_input.get("preco_pintura_kg") or 0.0),
                "valor_final": float(item_input.get("valor_final") or 0.0),
                "vetor_svg": item_input.get("vetor_svg"),
                "velocidade": calc.get("velocidade", 0),
                "peck": calc.get("peck", 0),
                "tempo_corte_laser": calc.get("tempo_corte_laser", 0),
                "area": calc.get("area", 0),
                "peso_unitario": calc.get("peso_unitario", 0),
                "peso_chapa": calc.get("peso_chapa", 0),
                "pecas_por_chapa": calc.get("pecas_por_chapa", 0),
                "qtd_chapas": calc.get("qtd_chapas", 0),
                "sobra": calc.get("sobra", 0),
                "retalho": calc.get("retalho", 0),
                "peso_total": calc.get("peso_total", 0),
                "custo_mp": calc.get("custo_mp", 0),
                "total_fabricacao": calc.get("total_fabricacao", 0),
                "custo_basico": calc.get("custo_basico", 0),
                "valor_venda_sem_imp": calc.get("valor_venda_sem_imp", 0),
                "preco_unitario_com_imp": calc.get("preco_unitario_com_imp", 0),
                "preco_total": calc.get("preco_total", 0),
                "icms_valor": calc.get("icms", 0),
                "ipi_valor": calc.get("ipi", 0),
                "pis_valor": calc.get("pis", 0),
                "cofins_valor": calc.get("cofins", 0),
                "total_tributos": calc.get("total_tributos", 0),
                "total_nf": calc.get("total_nf", 0),
                "comissao": calc.get("comissao", 0),
                "observacoes": item_input.get("observacoes", ""),
                "operacoes": json.dumps(operacoes_json),
                **({"source_metadata": item_input.get("source_metadata")} if item_input.get("source_metadata") is not None else {}),
            }
            supabase.table("orcamento_itens").insert(item_db).execute()

    if update_data:
        supabase.table("orcamentos").update(update_data).eq(
            "id", orcamento_id
        ).execute()

    return await get_orcamento(orcamento_id, user_id)


async def update_status(
    orcamento_id: str,
    status: str,
    user_id: str,
    prazo_op: Optional[str] = None,
    plano_estoque=None,
    numero_orcamento: Optional[str] = None,
) -> OrcamentoResponse:
    """Atualiza apenas o status do orçamento, processando estoque se aprovado."""
    import os
    from app.estoque import reservas
    reserva_ativa = reservas.habilitada()
    op_ativa = os.getenv("ORDENS_PRODUCAO_HABILITADAS", "").lower() == "true"
    if status == "aprovado" and reserva_ativa != op_ativa:
        raise HTTPException(503, "Configuração inconsistente: habilite produção e reserva juntas ou mantenha ambas desligadas.")
    if status == "aprovado" and reserva_ativa:
        from .prazo_op import validar_prazo_op
        try:
            prazo = validar_prazo_op(prazo_op).isoformat()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        reservas.aprovar(
            orcamento_id,
            user_id,
            prazo,
            plano_estoque,
            numero_orcamento=numero_orcamento,
        )
        return await get_orcamento(orcamento_id, user_id)
    if plano_estoque is not None:
        raise HTTPException(503, "Reserva de produção indisponível.")

    supabase = get_supabase_service_client()
    # Buscar status atual do orçamento
    orc_res = (
        supabase.table("orcamentos")
        .select("status,nesting_json")
        .eq("id", orcamento_id)
        .eq("created_by", user_id)
        .single()
        .execute()
    )

    if not orc_res.data:
        raise ValueError("Orçamento não encontrado ou acesso negado.")

    old_status = orc_res.data["status"]

    # Atualização condicional evita repetir a baixa de estoque em cliques concorrentes.
    if old_status == status:
        return await get_orcamento(orcamento_id, user_id)
    alteracoes = {"status": status}
    if status == "aprovado":
        # O layout comercial já identifica cada chapa física. Nunca caia na
        # baixa antiga por item quando a reserva por OP não estiver habilitada.
        if any(isinstance(b, dict) and (
                b.get("origem") in ("estoque", "compra", "cliente") or b.get("estoque_id")
                or b.get("origem_fluxo") == "agente_ia" or b.get("modo_cobranca") == "contorno_inteligente")
               for b in (orc_res.data.get("nesting_json") or [])):
            raise HTTPException(503, "Habilite a reserva de produção para aprovar este arranjo comercial; nenhuma baixa realizada.")
    alterado = supabase.table("orcamentos").update(alteracoes).eq(
        "id", orcamento_id
    ).eq("created_by", user_id).eq("status", old_status).execute()
    if not alterado.data:
        atual = await get_orcamento(orcamento_id, user_id)
        if atual.status == status:
            return atual
        raise HTTPException(409, "Status alterado em outra sessão. Confira o orçamento.")

    # Lógica de estoque ao aprovar o orçamento
    if old_status != "aprovado" and status == "aprovado":
        # Buscar itens do orçamento
        items_res = (
            supabase.table("orcamento_itens")
            .select("*")
            .eq("orcamento_id", orcamento_id)
            .execute()
        )
        items = items_res.data or []

        for item in items:
            origem = item.get("origem_material", "chapa_inteira")

            if origem == "cliente":
                # Material do cliente: não altera o estoque
                continue

            elif origem == "chapa_inteira":
                # 1. Subtrair chapas inteiras do estoque
                qtd_chapas_necessarias = int(item.get("qtd_chapas", 0))
                if qtd_chapas_necessarias > 0:
                    full_sheets = (
                        supabase.table("estoque_chapas")
                        .select("*")
                        .eq("material", item["material"])
                        .eq("espessura", item["espessura"])
                        .eq("tipo_registro", "inteira")
                        .eq("created_by", user_id)
                        .gt("quantidade", 0)
                        .execute()
                    )

                    qtd_restante = qtd_chapas_necessarias
                    for sheet in (full_sheets.data or []):
                        if qtd_restante <= 0:
                            break
                        deduct = min(qtd_restante, sheet["quantidade"])
                        new_qty = sheet["quantidade"] - deduct
                        supabase.table("estoque_chapas").update({"quantidade": new_qty}).eq("id", sheet["id"]).execute()
                        qtd_restante -= deduct

                # O fluxo de retalhos existente permanece separado da baixa de chapas inteiras.

            elif origem.startswith("retalho_"):
                # Subtrair/consumir o retalho específico do estoque
                remnant_id = origem.replace("retalho_", "")
                rem_res = (
                    supabase.table("estoque_chapas")
                    .select("*")
                    .eq("id", remnant_id)
                    .eq("created_by", user_id)
                    .execute()
                )

                if rem_res.data:
                    rem = rem_res.data[0]
                    new_qty = max(0, rem["quantidade"] - 1)
                    if new_qty == 0:
                        supabase.table("estoque_chapas").delete().eq("id", remnant_id).execute()
                    else:
                        supabase.table("estoque_chapas").update({"quantidade": new_qty}).eq("id", remnant_id).execute()

    return await get_orcamento(orcamento_id, user_id)


async def delete_orcamento(orcamento_id: str, user_id: str) -> bool:
    """Exclui um orçamento e seus itens (cascade)."""
    supabase = get_supabase_service_client()

    # Itens são excluídos automaticamente via ON DELETE CASCADE
    result = (
        supabase.table("orcamentos")
        .delete()
        .eq("id", orcamento_id)
        .eq("created_by", user_id)
        .execute()
    )

    return bool(result.data)


async def get_itens_para_nesting(
    user_id: str,
    status_filter: Optional[str] = None,
    orcamento_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Busca itens de múltiplos orçamentos para otimização de aproveitamento/nesting."""
    supabase = get_supabase_service_client()

    query = supabase.table("orcamentos").select("id, numero, cliente_nome").eq("created_by", user_id)
    if status_filter:
        query = query.eq("status", status_filter)
    if orcamento_ids:
        query = query.in_("id", orcamento_ids)

    orc_res = query.execute()
    orcamentos = {orc["id"]: orc for orc in orc_res.data}

    if not orcamentos:
        return []

    ids = list(orcamentos.keys())

    # Busca itens desses orçamentos
    items_res = (
        supabase.table("orcamento_itens")
        .select("id, orcamento_id, descricao, material, espessura, largura, comprimento, quantidade, chapa_l, chapa_c, vetor_svg")
        .in_("orcamento_id", ids)
        .execute()
    )

    result = []
    for item in items_res.data:
        orc = orcamentos.get(item["orcamento_id"], {})
        result.append({
            "id": item["id"],
            "orcamento_id": item["orcamento_id"],
            "orcamento_numero": orc.get("numero", ""),
            "cliente_nome": orc.get("cliente_nome", ""),
            "descricao": item["descricao"],
            "material": item["material"],
            "espessura": float(item["espessura"]),
            "largura": float(item["largura"]),
            "comprimento": float(item["comprimento"]),
            "quantidade": int(item["quantidade"]),
            "chapa_l": float(item["chapa_l"]),
            "chapa_c": float(item["chapa_c"]),
            "vetor_svg": item.get("vetor_svg"),
        })

    return result


# ---------------------------------------------------------------------------
# Simulação Comparativa (Clássico × Nesting) — ZERO escrita no banco
# ---------------------------------------------------------------------------

async def simular_comparacao(
    data: SimulacaoComparacaoRequest,
    user_id: str,
) -> SimulacaoComparacaoResponse:
    """
    Executa DUAS simulações independentes com o mesmo payload:
      A) Clássico (usar_nesting_2d=False)
      B) Nesting  (usar_nesting_2d=True)

    Retorna totais de ambos os cenários e métricas de comparação.

    GARANTIAS:
      - Nenhuma escrita no banco (nenhum INSERT/UPDATE/DELETE/RPC).
      - Apenas SELECT de custos_operacao e estoque_chapas (retalhos).
      - Payload original nunca é mutado (deep copy antes de cada execução).
    """
    supabase = get_supabase_service_client()

    # ---- Dados compartilhados (somente leitura) ----------------------------
    custos_res = supabase.table("custos_operacao").select("operacao, custo_hora").execute()
    custos_op = {c["operacao"]: float(c["custo_hora"]) for c in custos_res.data} if custos_res.data else {}

    # Retalhos disponíveis (SELECT only)
    retalhos_res = (
        supabase.table("estoque_chapas")
        .select("*")
        .eq("status", "disponivel")
        .eq("tipo_registro", "retalho")
        .execute()
    )
    retalhos_disponiveis = retalhos_res.data or []

    # ---- Config base -------------------------------------------------------
    config_base = {
        "estado": data.cliente.estado,
        "tipo_venda": data.tipo_venda,
        "ipi_rate": data.ipi_rate,
        "custos_operacao": custos_op,
    }

    # ---- Preparar itens (deep copy para cada cenário) ----------------------
    items_source = [_item_create_to_dict(item, data.taxa_comissao) for item in data.itens]

    # ========================================================================
    # CENÁRIO A — CLÁSSICO (sem nesting)
    # ========================================================================
    config_classico = copy.deepcopy(config_base)
    config_classico["usar_nesting_2d"] = False

    items_classico = copy.deepcopy(items_source)
    resultado_classico = engine.calcular_orcamento(items_classico, config_classico)

    fingerprint_classico = generate_simulation_fingerprint(resultado_classico, False, items_source, config_classico)
    cenario_classico = CenarioClassicoResponse(
        total_custo_mp=resultado_classico["total_custo_mp"],
        total_fabricacao=resultado_classico["total_fabricacao"],
        total_preco=resultado_classico["total_preco"],
        total_nf=resultado_classico["total_nf"],
        total_tributos=resultado_classico["total_tributos"],
        total_peso=resultado_classico["total_peso"],
        total_comissao=resultado_classico["total_comissao"],
        fingerprint=fingerprint_classico,
        itens=[_build_item_response(it, calc, it.get("operacoes", [])) for it, calc in zip(items_source, resultado_classico["items_calculados"])],
    )

    # ========================================================================
    # CENÁRIO B — NESTING (com arranjo 2D)
    # ========================================================================
    config_nesting = copy.deepcopy(config_base)
    config_nesting["usar_nesting_2d"] = True
    config_nesting["retalhos_disponiveis"] = copy.deepcopy(retalhos_disponiveis)

    items_nesting = copy.deepcopy(items_source)
    resultado_nesting = engine.calcular_orcamento(items_nesting, config_nesting)

    # ---- Derivar métricas do nesting_json ----------------------------------
    bins = resultado_nesting.get("bins_utilizados", [])
    chapas_novas = sum(1 for b in bins if b.get("tipo") == "chapa_nova")
    retalhos_utilizados = sum(1 for b in bins if b.get("tipo") == "retalho")
    total_bins = len(bins)

    # Aproveitamento médio ponderado
    soma_aproveitamento = 0.0
    count_bins_com_aproveitamento = 0
    novos_retalhos_count = 0

    for b in bins:
        nr = b.get("nesting_result", {})
        aprov = nr.get("aproveitamento_percentual", 0.0)
        if aprov > 0:
            soma_aproveitamento += aprov
            count_bins_com_aproveitamento += 1
        novos_retalhos_count += len(b.get("novos_retalhos_gerados", []))

    aproveitamento_medio = (
        soma_aproveitamento / count_bins_com_aproveitamento
        if count_bins_com_aproveitamento > 0
        else 0.0
    )

    pecas_nao_suportadas = resultado_nesting.get("pecas_nao_suportadas", [])
    total_pecas_nao_suportadas = len(pecas_nao_suportadas)
    completo = (total_pecas_nao_suportadas == 0)

    cenario_nesting = CenarioNestingResponse(
        total_custo_mp=resultado_nesting["total_custo_mp"],
        total_fabricacao=resultado_nesting["total_fabricacao"],
        total_preco=resultado_nesting["total_preco"],
        total_nf=resultado_nesting["total_nf"],
        total_tributos=resultado_nesting["total_tributos"],
        total_peso=resultado_nesting["total_peso"],
        total_comissao=resultado_nesting["total_comissao"],
        fingerprint=generate_simulation_fingerprint(resultado_nesting, True, items_source, config_nesting),
        itens=[_build_item_response(it, calc, it.get("operacoes", [])) for it, calc in zip(items_source, resultado_nesting["items_calculados"])],
        nesting_json=bins,
        chapas_novas=chapas_novas,
        retalhos_utilizados=retalhos_utilizados,
        aproveitamento_medio=round(aproveitamento_medio, 2),
        total_bins=total_bins,
        novos_retalhos_gerados=novos_retalhos_count,
        completo=completo,
        total_pecas_nao_suportadas=total_pecas_nao_suportadas,
        pecas_nao_suportadas=pecas_nao_suportadas,
    )

    # ========================================================================
    # COMPARAÇÃO
    # ========================================================================
    economia_material = cenario_classico.total_custo_mp - cenario_nesting.total_custo_mp
    economia_total = cenario_classico.total_preco - cenario_nesting.total_preco

    pct_economia_material = (
        (economia_material / cenario_classico.total_custo_mp * 100)
        if cenario_classico.total_custo_mp > 0
        else 0.0
    )
    pct_economia_total = (
        (economia_total / cenario_classico.total_preco * 100)
        if cenario_classico.total_preco > 0
        else 0.0
    )

    comparacao = ComparacaoResponse(
        economia_material=round(economia_material, 2),
        economia_total=round(economia_total, 2),
        percentual_economia_material=round(pct_economia_material, 2),
        percentual_economia_total=round(pct_economia_total, 2),
    )

    return SimulacaoComparacaoResponse(
        classico=cenario_classico,
        nesting=cenario_nesting,
        comparacao=comparacao,
    )
