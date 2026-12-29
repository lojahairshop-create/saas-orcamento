"""
Rotas para CRUD de tabelas de configurações administrativas (Impostos, Materiais, Parâmetros Laser, Custos/Hora).
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from typing import List, Optional
from uuid import UUID

from app.auth.dependencies import get_current_user
from app.calculo.planificacao import decimal_exato_dobra
from app.database import get_supabase_service_client
from app.configuracoes.isolamento import cadastros_da_conta
from app.configuracoes.dobras_store import (
    ParametroDobraDuplicadoError,
    ParametrosDobraStore,
)
from app.configuracoes.schemas import (
    ConfigGlobaisResponse,
    ConfigGlobaisBase,
    ImpostoEstadoResponse,
    ImpostoEstadoBase,
    MaterialResponse,
    MaterialBase,
    ParametroLaserResponse,
    ParametroLaserBase,
    ParametroDobraCreate,
    ParametroDobraResponse,
    CustoOperacaoResponse,
    CustoOperacaoBase,
    MedidaChapaResponse,
    MedidaChapaBase,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Global Configurations
# ---------------------------------------------------------------------------

@router.get("/globais", response_model=Optional[ConfigGlobaisResponse])
async def obter_configs_globais(current_user: dict = Depends(get_current_user)):
    """Busca as configurações gerais do sistema (alíquotas base, comissões)."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("configuracoes").select("*").limit(1).execute()
    if not result.data:
        return None
    return result.data[0]


@router.post("/globais", response_model=ConfigGlobaisResponse)
async def salvar_configs_globais(
    payload: ConfigGlobaisBase,
    current_user: dict = Depends(get_current_user),
):
    """Cria ou atualiza as configurações gerais do sistema."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    # Verifica se já existe
    existing = supabase.table("configuracoes").select("id").limit(1).execute()
    if existing.data:
        # Update
        config_id = existing.data[0]["id"]
        result = (
            supabase.table("configuracoes")
            .update(payload.model_dump())
            .eq("id", config_id)
            .execute()
        )
    else:
        # Insert
        result = supabase.table("configuracoes").insert(payload.model_dump()).execute()

    return result.data[0]


# ---------------------------------------------------------------------------
# Impostos por Estado
# ---------------------------------------------------------------------------

@router.get("/impostos-estados", response_model=List[ImpostoEstadoResponse])
async def listar_impostos_estados(current_user: dict = Depends(get_current_user)):
    """Lista as alíquotas de impostos cadastradas por estado."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("impostos_estados").select("*").order("uf").execute()
    return result.data


@router.put("/impostos-estados/{uf}", response_model=ImpostoEstadoResponse)
async def atualizar_imposto_estado(
    uf: str,
    payload: ImpostoEstadoBase,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza as alíquotas de impostos de um estado específico."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = (
        supabase.table("impostos_estados")
        .update(payload.model_dump())
        .eq("uf", uf.upper())
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Estado {uf} não encontrado.",
        )
    return result.data[0]


# ---------------------------------------------------------------------------
# Materiais
# ---------------------------------------------------------------------------

@router.get("/materiais", response_model=List[MaterialResponse])
async def listar_materiais(current_user: dict = Depends(get_current_user)):
    """Lista todos os materiais e seus preços por KG cadastrados."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("materiais").select("*").order("nome").execute()
    return result.data


@router.post("/materiais", response_model=MaterialResponse, status_code=status.HTTP_201_CREATED)
async def criar_material(
    payload: MaterialBase,
    current_user: dict = Depends(get_current_user),
):
    """Cadastra um novo material."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("materiais").insert(payload.model_dump()).execute()
    return result.data[0]


@router.put("/materiais/{material_id}", response_model=MaterialResponse)
async def atualizar_material(
    material_id: str,
    payload: MaterialBase,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza dados e preço de um material cadastrado."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = (
        supabase.table("materiais")
        .update(payload.model_dump())
        .eq("id", material_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Material não encontrado.",
        )
    return result.data[0]


@router.delete("/materiais/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deletar_material(
    material_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Remove um material do cadastro."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("materiais").delete().eq("id", material_id).execute()
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Material não encontrado.",
        )
    return None


# ---------------------------------------------------------------------------
# Parâmetros Laser
# ---------------------------------------------------------------------------

@router.get("/parametros-laser", response_model=List[ParametroLaserResponse])
async def listar_parametros_laser(
    material: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    """Lista parâmetros de velocidade de corte por material/espessura."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    query = supabase.table("parametros_laser").select("*")
    if material:
        query = query.eq("material", material.upper())
    result = query.order("material").order("espessura").execute()
    return result.data


@router.post("/parametros-laser", response_model=ParametroLaserResponse, status_code=status.HTTP_201_CREATED)
async def criar_parametro_laser(
    payload: ParametroLaserBase,
    current_user: dict = Depends(get_current_user),
):
    """Cadastra um novo parâmetro de velocidade de corte a laser."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("parametros_laser").insert(payload.model_dump()).execute()
    return result.data[0]


@router.put("/parametros-laser/{param_id}", response_model=ParametroLaserResponse)
async def atualizar_parametro_laser(
    param_id: str,
    payload: ParametroLaserBase,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza dados de avanço/peck para corte a laser."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = (
        supabase.table("parametros_laser")
        .update(payload.model_dump())
        .eq("id", param_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Parâmetro não encontrado.",
        )
    return result.data[0]


@router.delete("/parametros-laser/{param_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deletar_parametro_laser(
    param_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Deleta um parâmetro de corte a laser."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("parametros_laser").delete().eq("id", param_id).execute()
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Parâmetro não encontrado.",
        )
    return None


# ---------------------------------------------------------------------------
# Custos por Hora (Operações)
# ---------------------------------------------------------------------------

OPERACOES_PROTEGIDAS = {"CORTE LASER", "SET-UP"}

PRESET_FF_CALDEIRARIA: List[tuple[str, float]] = [
    ("CORTE LASER", 350.00),
    ("SERRA", 120.00),
    ("DOBRA", 100.00),
    ("USINAGEM INTERNA", 180.00),
    ("SOLDA TIG", 180.00),
    ("SOLDA MIG/MAG", 180.00),
    ("ACABAMENTO", 120.00),
    ("PREPARAÇÃO E INSPEÇÃO", 100.00),
    ("SET-UP", 100.00),
    ("CALANDRAGEM", 140.00),
    ("CALDEIRARIA", 140.00),
    ("MONTAGEM", 120.00),
    ("EMBALAGEM", 100.00),
    ("SERVIÇOS TERCEIRIZADOS", 120.00),
]


def _normalizar_operacao(nome: str) -> str:
    limpo = " ".join(str(nome or "").strip().upper().split())
    if not limpo:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Informe o nome da operação.",
        )
    return limpo


@router.get("/custos-operacao", response_model=List[CustoOperacaoResponse])
async def listar_custos_operacao(current_user: dict = Depends(get_current_user)):
    """Lista o valor/hora cobrado para cada tipo de operação de fabricação."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("custos_operacao").select("*").order("operacao").execute()
    return result.data


@router.post("/custos-operacao", response_model=CustoOperacaoResponse, status_code=status.HTTP_201_CREATED)
async def criar_custo_operacao(
    payload: CustoOperacaoBase,
    current_user: dict = Depends(get_current_user),
):
    """Cadastra uma nova operação de fabricação e seu custo/hora."""
    operacao = _normalizar_operacao(payload.operacao)
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    existentes = supabase.table("custos_operacao").select("id, operacao").execute().data or []
    if any(str(r.get("operacao", "")).strip().upper() == operacao for r in existentes):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A operação '{operacao}' já está cadastrada.",
        )
    result = (
        supabase.table("custos_operacao")
        .insert({"operacao": operacao, "custo_hora": round(float(payload.custo_hora), 2)})
        .execute()
    )
    return result.data[0]


@router.put("/custos-operacao/{custo_id}", response_model=CustoOperacaoResponse)
async def atualizar_custo_operacao(
    custo_id: str,
    payload: CustoOperacaoBase,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza o custo/hora de uma operação específica."""
    operacao = _normalizar_operacao(payload.operacao)
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = (
        supabase.table("custos_operacao")
        .update({"operacao": operacao, "custo_hora": round(float(payload.custo_hora), 2)})
        .eq("id", custo_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operação não encontrada.",
        )
    return result.data[0]


@router.delete("/custos-operacao/{custo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deletar_custo_operacao(
    custo_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Remove uma operação personalizada do cadastro de custos/hora."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    atual = supabase.table("custos_operacao").select("id, operacao").eq("id", custo_id).limit(1).execute().data or []
    if not atual:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operação não encontrada.",
        )
    nome = str(atual[0].get("operacao", "")).strip().upper()
    if nome in OPERACOES_PROTEGIDAS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A operação '{nome}' é obrigatória para o motor de cálculo e não pode ser excluída.",
        )
    supabase.table("custos_operacao").delete().eq("id", custo_id).execute()
    return None


@router.post("/custos-operacao/preset-ff-caldeiraria", response_model=List[CustoOperacaoResponse])
async def aplicar_preset_ff_caldeiraria(current_user: dict = Depends(get_current_user)):
    """Aplica a tabela de referência FF Caldeiraria (cadastra operações faltantes e atualiza custo/hora)."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    existentes = supabase.table("custos_operacao").select("id, operacao").execute().data or []
    por_nome = {str(r.get("operacao", "")).strip().upper(): r["id"] for r in existentes}
    for operacao, custo_hora in PRESET_FF_CALDEIRARIA:
        custo_id = por_nome.get(operacao)
        if custo_id:
            supabase.table("custos_operacao").update({"custo_hora": custo_hora}).eq("id", custo_id).execute()
        else:
            supabase.table("custos_operacao").insert({"operacao": operacao, "custo_hora": custo_hora}).execute()
    result = supabase.table("custos_operacao").select("*").order("operacao").execute()
    return result.data


# ---------------------------------------------------------------------------
# Medidas de Chapa
# ---------------------------------------------------------------------------

@router.get("/medidas-chapas", response_model=List[MedidaChapaResponse])
async def listar_medidas_chapas(current_user: dict = Depends(get_current_user)):
    """Lista as medidas padrão de chapas cadastradas no sistema."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("medidas_chapas").select("*").order("largura").execute()
    return result.data


@router.post("/medidas-chapas", response_model=MedidaChapaResponse, status_code=status.HTTP_201_CREATED)
async def criar_medida_chapa(
    payload: MedidaChapaBase,
    current_user: dict = Depends(get_current_user),
):
    """Cadastra um novo tamanho padrão de chapa comercial."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("medidas_chapas").insert(payload.model_dump()).execute()
    return result.data[0]


@router.delete("/medidas-chapas/{medida_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deletar_medida_chapa(
    medida_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Remove um tamanho de chapa comercial do cadastro."""
    supabase = cadastros_da_conta(get_supabase_service_client(), current_user["id"])
    result = supabase.table("medidas_chapas").delete().eq("id", medida_id).execute()
    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Medida de chapa não encontrada.",
        )
    return None


# ---------------------------------------------------------------------------
# Parâmetros Calibrados de Dobra (isolados por usuário/tenant)
# ---------------------------------------------------------------------------

def obter_dobras_store(user_id: str) -> ParametrosDobraStore:
    return ParametrosDobraStore(user_id)


@router.get("/parametros-dobra", response_model=List[ParametroDobraResponse])
def listar_parametros_dobra(
    material: Optional[str] = Query(default=None, max_length=120),
    espessura_mm: Optional[float] = Query(default=None, ge=0.0001, le=100),
    current_user: dict = Depends(get_current_user),
):
    """Lista todos os parâmetros calibrados de dobra cadastrados pelo usuário autenticado."""
    if espessura_mm is not None:
        try:
            decimal_exato_dobra(espessura_mm, "espessura_mm")
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from None
    try:
        return obter_dobras_store(current_user["id"]).listar(
            material=material,
            espessura_mm=espessura_mm,
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Parâmetros de dobra temporariamente indisponíveis.",
        ) from None


@router.post(
    "/parametros-dobra",
    response_model=ParametroDobraResponse,
    status_code=status.HTTP_201_CREATED,
)
def criar_parametro_dobra(
    payload: ParametroDobraCreate,
    current_user: dict = Depends(get_current_user),
):
    """Cadastra uma nova condição calibrada de dobra para o usuário autenticado."""
    try:
        return obter_dobras_store(current_user["id"]).criar(payload)
    except ParametroDobraDuplicadoError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Não foi possível salvar o parâmetro de dobra.",
        ) from None


@router.put("/parametros-dobra/{param_id}", response_model=ParametroDobraResponse)
def atualizar_parametro_dobra(
    param_id: UUID,
    payload: ParametroDobraCreate,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza uma condição calibrada de dobra pertencente ao usuário autenticado."""
    try:
        atualizado = obter_dobras_store(current_user["id"]).atualizar(str(param_id), payload)
    except ParametroDobraDuplicadoError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Não foi possível atualizar o parâmetro de dobra.",
        ) from None
    if atualizado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Parâmetro de dobra não encontrado.",
        )
    return atualizado


@router.delete("/parametros-dobra/{param_id}", status_code=status.HTTP_204_NO_CONTENT)
def deletar_parametro_dobra(
    param_id: UUID,
    current_user: dict = Depends(get_current_user),
):
    """Remove uma condição calibrada de dobra pertencente ao usuário autenticado."""
    try:
        removido = obter_dobras_store(current_user["id"]).deletar(str(param_id))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Não foi possível remover o parâmetro de dobra.",
        ) from None
    if not removido:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Parâmetro de dobra não encontrado.",
        )
    return None
