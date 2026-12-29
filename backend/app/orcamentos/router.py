"""
Rotas para gerenciamento de orçamentos (CRUD + PDF).
"""

from fastapi import APIRouter, Depends, HTTPException, status, Response
from typing import Optional

from app.auth.dependencies import get_current_user
from app.orcamentos.schemas import (
    OrcamentoCreate,
    OrcamentoUpdate,
    OrcamentoResponse,
    StatusUpdate,
    ItemUpdateNesting,
    BulkUpdateNesting,
    SimulacaoComparacaoRequest,
    SimulacaoComparacaoResponse,
)
from app.configuracoes.isolamento import cadastros_da_conta
from app.orcamentos import service
from app.pdf.generator import PDFGenerator

router = APIRouter()


@router.post('/revisao-nesting')
async def revisao_nesting(payload: OrcamentoCreate, current_user: dict = Depends(get_current_user)):
    from app.database import get_supabase_service_client
    from app.orcamentos.nesting_review import calculate_review
    rows = cadastros_da_conta(get_supabase_service_client(), current_user['id']).table('custos_operacao').select('operacao, custo_hora').execute().data or []
    reserva_pct = float(getattr(payload, 'reserva_tecnica_pct', 0.0) or 0.0)
    config = dict(
        estado=payload.cliente.estado,
        tipo_venda=payload.tipo_venda,
        ipi_rate=payload.ipi_rate,
        custos_operacao={r['operacao']: float(r['custo_hora']) for r in rows},
        usar_nesting_2d=False,
        **({'reserva_tecnica_pct': reserva_pct} if reserva_pct > 0 else {}),
    )
    return calculate_review([service._item_create_to_dict(i, payload.taxa_comissao) for i in payload.itens], config,
                            payload.modo_cobranca_nesting or 'individual', payload.layout_revisao)


@router.post("/", response_model=OrcamentoResponse, status_code=status.HTTP_201_CREATED)
async def criar_orcamento(
    payload: OrcamentoCreate,
    current_user: dict = Depends(get_current_user),
):
    """Cria um novo orçamento com todos os itens calculados."""
    try:
        return await service.create_orcamento(payload, current_user["id"])
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao criar orçamento: {str(exc)}",
        )


@router.get("/", response_model=dict)
async def listar_orçamentos(
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    per_page: int = 20,
    current_user: dict = Depends(get_current_user),
):
    """Lista os orçamentos criados pelo usuário logado."""
    return await service.list_orcamentos(
        user_id=current_user["id"],
        status_filter=status,
        search=search,
        page=page,
        per_page=per_page,
    )


@router.get("/itens-para-nesting")
async def obter_itens_para_nesting(
    status: Optional[str] = None,
    orcamentos: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    """Busca itens de múltiplos orçamentos para nesting, filtrados por status ou IDs separados por vírgula."""
    try:
        orcamento_ids = None
        if orcamentos:
            orcamento_ids = [o.strip() for o in orcamentos.split(",") if o.strip()]
        return await service.get_itens_para_nesting(
            user_id=current_user["id"],
            status_filter=status,
            orcamento_ids=orcamento_ids
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao obter itens para nesting: {str(exc)}",
        )


@router.post("/simular-comparacao", response_model=SimulacaoComparacaoResponse)
async def simular_comparacao(
    payload: SimulacaoComparacaoRequest,
    current_user: dict = Depends(get_current_user),
):
    """Simulação comparativa Clássico × Nesting. Nenhuma escrita no banco."""
    try:
        return await service.simular_comparacao(payload, current_user["id"])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro na simulação comparativa: {str(exc)}",
        )


@router.get("/{orcamento_id}", response_model=OrcamentoResponse)
async def obter_orcamento(
    orcamento_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Busca os detalhes de um orçamento pelo ID."""
    try:
        return await service.get_orcamento(orcamento_id, current_user["id"])
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orçamento não encontrado ou acesso negado",
        )


@router.put("/{orcamento_id}", response_model=OrcamentoResponse)
async def atualizar_orcamento(
    orcamento_id: str,
    payload: OrcamentoUpdate,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza e recalcula um orçamento existente."""
    try:
        return await service.update_orcamento(orcamento_id, payload, current_user["id"])
    except HTTPException:
        raise
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(val_err),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao atualizar orçamento: {str(exc)}",
        )


@router.get("/{orcamento_id}/plano-reserva")
def plano_reserva(orcamento_id: str, current_user: dict = Depends(get_current_user)):
    from app.estoque.reservas import consultar_plano
    return consultar_plano(orcamento_id, current_user["id"])


@router.patch("/{orcamento_id}/status", response_model=OrcamentoResponse)
async def atualizar_status(
    orcamento_id: str,
    payload: StatusUpdate,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza apenas o status de um orçamento (ex: aprovado, reprovado)."""
    try:
        return await service.update_status(
            orcamento_id,
            payload.status.value,
            current_user["id"],
            prazo_op=payload.prazo_op,
            plano_estoque=payload.plano_estoque,
            numero_orcamento=payload.numero_orcamento,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao atualizar status: {str(exc)}",
        )


@router.delete("/{orcamento_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deletar_orcamento(
    orcamento_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Remove um orçamento e seus itens."""
    success = await service.delete_orcamento(orcamento_id, current_user["id"])
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orçamento não encontrado ou acesso negado",
        )
    return None


@router.get("/{orcamento_id}/pdf")
async def exportar_pdf(
    orcamento_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Gera e exporta o orçamento comercial em formato PDF."""
    try:
        orc = await service.get_orcamento(orcamento_id, current_user["id"])
        pdf_bytes = PDFGenerator.gerar_pdf_orcamento(orc)
        
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename=orcamento_{orc.numero}.pdf"
            }
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao gerar PDF: {str(exc)}"
        )


@router.get("/{orcamento_id}/html")
async def exportar_html(
    orcamento_id: str,
    exibir_processos: bool = True,
    current_user: dict = Depends(get_current_user),
):
    """Gera e retorna o orçamento comercial em HTML com script de impressão automática do navegador."""
    try:
        orc = await service.get_orcamento(orcamento_id, current_user["id"])
        
        # Obter o caminho do template HTML
        import os
        from jinja2 import Environment, FileSystemLoader
        from datetime import datetime, timedelta
        
        template_dir = os.path.join(os.path.dirname(__file__), "..", "pdf", "templates")
        env = Environment(loader=FileSystemLoader(template_dir), auto_reload=True, cache_size=0)
        template = env.get_template("orcamento.html")
        
        validade_dias = orc.validade or 30
        
        # Tratar created_at se for string ou datetime
        created_at_dt = orc.created_at
        if isinstance(created_at_dt, str):
            try:
                # Tenta parsear string ISO
                created_at_dt = datetime.fromisoformat(created_at_dt.replace("Z", "+00:00"))
            except Exception:
                created_at_dt = datetime.now()
        elif not created_at_dt:
            created_at_dt = datetime.now()

        validade_dt = created_at_dt + timedelta(days=validade_dias)
        validade_str = validade_dt.strftime("%d/%m/%Y")

        # Carregar logo padrão aprimorada se não houver no banco
        logo_default_b64 = ""
        logo_b64_path = os.path.join(template_dir, "logo_base64.txt")
        if os.path.exists(logo_b64_path):
            try:
                with open(logo_b64_path, "r", encoding="utf-8") as f:
                    logo_default_b64 = f.read().strip()
            except Exception:
                pass

        # Carregar as configurações gerais do banco (inclui a logo e dados da empresa)
        from app.database import get_supabase_service_client
        try:
            supabase = get_supabase_service_client()
            configs_res = cadastros_da_conta(supabase, current_user["id"]).table("configuracoes").select("*").limit(1).execute()
            configs_globais = configs_res.data[0] if configs_res.data else None
        except Exception as err:
            print(f"Erro ao carregar configuracoes gerais para o HTML: {err}")
            configs_globais = None

        from app.pdf.generator import fmt_br, fmt_dim
        from app.agente_ia.chat_orcamentista import CONDICOES_GERAIS_FORNECIMENTO_PADRAO

        html_rendered = template.render(
            orcamento=orc,
            exibir_processos=exibir_processos,
            validade_data=validade_str,
            datetime=datetime,
            configs_globais=configs_globais,
            logo_default_b64=logo_default_b64,
            condicoes_padrao=CONDICOES_GERAIS_FORNECIMENTO_PADRAO,
            fmt=fmt_br,
            fmt_dim=fmt_dim,
        )
        
        # Adiciona um script JS simples no final do HTML para disparar a janela de impressão automaticamente
        html_with_print = html_rendered.replace(
            "</body>",
            "<script>window.onload = function() { window.print(); }</script></body>"
        )
        
        return Response(
            content=html_with_print,
            media_type="text/html"
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao gerar visualização HTML: {str(exc)}"
        )

@router.get("/{orcamento_id}/relatorio-html")
async def exportar_relatorio_html(
    orcamento_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Gera e retorna o relatório de custos em HTML com script de impressão automática."""
    try:
        orc = await service.get_orcamento(orcamento_id, current_user["id"])
        
        # Obter o caminho do template HTML
        import os
        from jinja2 import Environment, FileSystemLoader
        from datetime import datetime
        
        template_dir = os.path.join(os.path.dirname(__file__), "..", "pdf", "templates")
        env = Environment(loader=FileSystemLoader(template_dir), auto_reload=True, cache_size=0)
        template = env.get_template("relatorio_custos.html")
        
        # Carregar logo padrão aprimorada se não houver no banco
        logo_default_b64 = ""
        logo_b64_path = os.path.join(template_dir, "logo_base64.txt")
        if os.path.exists(logo_b64_path):
            try:
                with open(logo_b64_path, "r", encoding="utf-8") as f:
                    logo_default_b64 = f.read().strip()
            except Exception:
                pass

        # Carregar as configurações gerais e custos do banco
        from app.database import get_supabase_service_client
        try:
            supabase = get_supabase_service_client()
            configs_res = cadastros_da_conta(supabase, current_user["id"]).table("configuracoes").select("*").limit(1).execute()
            configs_globais = configs_res.data[0] if configs_res.data else None
            
            custos_res = cadastros_da_conta(supabase, current_user["id"]).table("custos_operacao").select("operacao, custo_hora").execute()
            custos_op = {c["operacao"]: float(c["custo_hora"]) for c in custos_res.data} if custos_res.data else {}
        except Exception:
            configs_globais = None
            custos_op = {}

        from app.pdf.generator import fmt_br, fmt_dim
        from app.pdf.tempos import montar_resumo_tempos_fabricacao

        resumo_tempos = montar_resumo_tempos_fabricacao(orc)

        html_rendered = template.render(
            orcamento=orc,
            datetime=datetime,
            configs_globais=configs_globais,
            custos_op=custos_op,
            logo_default_b64=logo_default_b64,
            resumo_tempos=resumo_tempos,
            fmt=fmt_br,
            fmt_dim=fmt_dim,
        )
        
        # Script de impressão automática
        html_with_print = html_rendered.replace(
            "</body>",
            "<script>window.onload = function() { window.print(); }</script></body>"
        )
        
        return Response(
            content=html_with_print,
            media_type="text/html"
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao gerar relatório de custos: {str(exc)}"
        )


@router.get("/{orcamento_id}/nesting-html")
async def exportar_nesting_html(
    orcamento_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Gera e retorna o relatório de arranjo de chapas em HTML com script de impressão automática."""
    try:
        orc = await service.get_orcamento(orcamento_id, current_user["id"])
        
        # Agrupar itens por material e espessura
        groups = {}
        for item in orc.itens:
            key = f"{item.material} - {item.espessura}mm"
            if key not in groups:
                groups[key] = []
            groups[key].append(item)
            
        # Calcular Nesting para cada grupo
        from app.engenharia.nesting import NestingEngine
        results = []
        for key, items in groups.items():
            valid_items = [it for it in items if it.largura > 0 and it.comprimento > 0]
            if not valid_items:
                continue
                
            chapa_l = valid_items[0].chapa_l or 1200.0
            chapa_c = valid_items[0].chapa_c or 2400.0
            
            payload_items = []
            for idx, it in enumerate(valid_items):
                payload_items.append({
                    "id": it.descricao or f"P{idx + 1}",
                    "largura": it.largura,
                    "comprimento": it.comprimento,
                    "quantidade": it.quantidade
                })
                
            res = NestingEngine.nested_rectangles(
                itens=payload_items,
                chapa_l=chapa_l,
                chapa_c=chapa_c,
                gap=5.0
            )
            
            results.append({
                "key": key,
                "chapa_l": chapa_l,
                "chapa_c": chapa_c,
                "aproveitamento_medio": res.get("aproveitamento_medio", 0),
                "total_chapas": res.get("total_chapas", 0),
                "chapas": res.get("chapas", [])
            })
            
        # Obter o caminho do template HTML
        import os
        from jinja2 import Environment, FileSystemLoader
        from datetime import datetime
        
        template_dir = os.path.join(os.path.dirname(__file__), "..", "pdf", "templates")
        env = Environment(loader=FileSystemLoader(template_dir), auto_reload=True, cache_size=0)
        template = env.get_template("nesting_print.html")
        
        # Carregar as configurações gerais do banco
        from app.database import get_supabase_service_client
        try:
            supabase = get_supabase_service_client()
            configs_res = cadastros_da_conta(supabase, current_user["id"]).table("configuracoes").select("*").limit(1).execute()
            configs_globais = configs_res.data[0] if configs_res.data else None
        except Exception as err:
            print(f"Erro ao carregar configuracoes gerais para o nesting HTML: {err}")
            configs_globais = None
            
        html_rendered = template.render(
            orcamento=orc,
            results=results,
            datetime=datetime,
            configs_globais=configs_globais
        )
        
        # Script de impressão automática
        html_with_print = html_rendered.replace(
            "</body>",
            "<script>window.onload = function() { window.print(); }</script></body>"
        )
        
        return Response(
            content=html_with_print,
            media_type="text/html"
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao gerar relatório de arranjo: {str(exc)}"
        )


@router.put("/itens/{item_id}")
async def atualizar_item_orcamento(
    item_id: str,
    payload: ItemUpdateNesting,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza as dimensões, descrição ou quantidade de um item de orçamento para nesting."""
    try:
        from app.database import get_supabase_service_client
        supabase = get_supabase_service_client()
        
        # Verifica se o item pertence a um orçamento do usuário logado
        item_res = supabase.table("orcamento_itens").select("orcamento_id").eq("id", item_id).single().execute()
        if not item_res.data:
            raise HTTPException(status_code=404, detail="Item não encontrado")
            
        orc_id = item_res.data["orcamento_id"]
        orc_res = supabase.table("orcamentos").select("created_by").eq("id", orc_id).single().execute()
        if not orc_res.data or orc_res.data["created_by"] != current_user["id"]:
            raise HTTPException(status_code=403, detail="Acesso negado")
            
        # Filtra campos não nulos
        update_fields = {}
        payload_dict = payload.model_dump(exclude_unset=True)
        for k, v in payload_dict.items():
            if v is not None:
                update_fields[k] = v
                
        # Atualiza a área se largura ou comprimento forem fornecidos
        if "largura" in update_fields or "comprimento" in update_fields:
            # Pega valores atuais se um deles faltar
            item_full = supabase.table("orcamento_itens").select("largura, comprimento").eq("id", item_id).single().execute()
            larg = update_fields.get("largura", item_full.data.get("largura", 0.0))
            comp = update_fields.get("comprimento", item_full.data.get("comprimento", 0.0))
            update_fields["area"] = (float(larg) * float(comp)) / 1e6

        res = supabase.table("orcamento_itens").update(update_fields).eq("id", item_id).execute()
        return res.data[0] if res.data else {}
    except HTTPException as http_exc:
        raise http_exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao atualizar item: {str(exc)}"
        )


@router.post("/itens/bulk-update")
async def atualizar_itens_bulk(
    payload: BulkUpdateNesting,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza vários itens de orçamento em lote para o nesting."""
    try:
        from app.database import get_supabase_service_client
        supabase = get_supabase_service_client()
        
        item_ids = payload.item_ids
        fields_dict = payload.fields.model_dump(exclude_unset=True)
        
        if not item_ids or not fields_dict:
            return {"status": "success", "updated_count": 0}
            
        # Verifica posse dos itens
        items_res = supabase.table("orcamento_itens").select("id, orcamento_id").in_("id", item_ids).execute()
        if not items_res.data:
            return {"status": "success", "updated_count": 0}
            
        orc_ids = list(set([it["orcamento_id"] for it in items_res.data]))
        orc_res = supabase.table("orcamentos").select("id").eq("created_by", current_user["id"]).in_("id", orc_ids).execute()
        valid_orc_ids = [o["id"] for o in orc_res.data]
        
        valid_item_ids = [it["id"] for it in items_res.data if it["orcamento_id"] in valid_orc_ids]
        if not valid_item_ids:
            raise HTTPException(status_code=403, detail="Acesso negado para todos os itens")
            
        update_fields = {}
        for k, v in fields_dict.items():
            if v is not None:
                update_fields[k] = v
                
        # Bulk updates in Supabase
        res = supabase.table("orcamento_itens").update(update_fields).in_("id", valid_item_ids).execute()
        
        # Se alterou largura/comprimento, recalcula a área de cada um
        if "largura" in update_fields or "comprimento" in update_fields:
            for item in res.data:
                larg = item.get("largura", 0.0)
                comp = item.get("comprimento", 0.0)
                area = (float(larg) * float(comp)) / 1e6
                supabase.table("orcamento_itens").update({"area": area}).eq("id", item["id"]).execute()
                
        return {"status": "success", "updated_count": len(res.data)}
    except HTTPException as http_exc:
        raise http_exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao atualizar itens em lote: {str(exc)}"
        )



@router.get("/{orcamento_id}/revisoes")
async def listar_revisoes(orcamento_id: str, current_user: dict = Depends(get_current_user)):
    """Metadados do histórico; cada leitura confere a propriedade atual do orçamento."""
    db = service.get_supabase_service_client()
    permitido = db.table('orcamentos').select('id').eq('id', orcamento_id).eq('created_by', current_user['id']).limit(1).execute().data
    if not permitido:
        raise HTTPException(404, 'Orçamento não encontrado ou acesso negado.')
    return db.table('orcamento_revisoes').select('id,created_at').eq('orcamento_id', orcamento_id).eq('user_id', current_user['id']).order('created_at', desc=True).limit(100).execute().data or []


@router.get("/{orcamento_id}/revisoes/{revisao_id}")
async def obter_revisao(orcamento_id: str, revisao_id: str, current_user: dict = Depends(get_current_user)):
    """Snapshot de recuperação; nunca aplica a revisão sem um fluxo explícito."""
    db = service.get_supabase_service_client()
    permitido = db.table('orcamentos').select('id').eq('id', orcamento_id).eq('created_by', current_user['id']).limit(1).execute().data
    if not permitido:
        raise HTTPException(404, 'Orçamento não encontrado ou acesso negado.')
    rows = db.table('orcamento_revisoes').select('*').eq('orcamento_id', orcamento_id).eq('id', revisao_id).eq('user_id', current_user['id']).limit(1).execute().data or []
    if not rows:
        raise HTTPException(404, 'Revisão não encontrada ou acesso negado.')
    return rows[0]
