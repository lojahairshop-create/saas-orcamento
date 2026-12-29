"""
Rotas para o estoque de chapas e sugestões de retalhos/chapas.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from typing import List
from postgrest.exceptions import APIError

from app.auth.dependencies import get_current_user
from app.estoque.schemas import (
    EstoqueChapaCreate,
    EstoqueChapaUpdate,
    EstoqueChapaResponse,
    EstoqueSugestaoRequest,
    EstoqueSugestaoResponse,
)
from app.estoque.service import (
    list_estoque,
    create_estoque,
    update_estoque,
    delete_estoque,
    obter_sugestao_estoque,
)

router = APIRouter()


@router.get("/", response_model=List[EstoqueChapaResponse])
async def obter_estoque(current_user: dict = Depends(get_current_user)):
    """Retorna todo o estoque de chapas do usuário logado."""
    user_id = current_user["id"]
    return await list_estoque(user_id)


@router.post("/", response_model=EstoqueChapaResponse, status_code=status.HTTP_201_CREATED)
async def adicionar_chapa(
    payload: EstoqueChapaCreate,
    current_user: dict = Depends(get_current_user),
):
    """Adiciona uma nova chapa ou retalho ao estoque."""
    user_id = current_user["id"]
    return await create_estoque(payload, user_id)


@router.put("/{id}", response_model=EstoqueChapaResponse)
async def atualizar_chapa(
    id: str,
    payload: EstoqueChapaUpdate,
    current_user: dict = Depends(get_current_user),
):
    """Atualiza dados de uma chapa/retalho existente no estoque."""
    user_id = current_user["id"]
    try:
        return await update_estoque(id, payload, user_id)
    except APIError as e:
        if e.code == "P0001":
            raise HTTPException(409, e.message) from None
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def remover_chapa(
    id: str,
    current_user: dict = Depends(get_current_user),
):
    """Remove um item do estoque de chapas."""
    user_id = current_user["id"]
    try:
        success = await delete_estoque(id, user_id)
    except APIError as e:
        if e.code == "P0001":
            raise HTTPException(409, e.message) from None
        raise
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item de estoque não encontrado ou acesso negado.",
        )
    return None


@router.post("/sugestao", response_model=EstoqueSugestaoResponse)
async def obter_sugestao(
    payload: EstoqueSugestaoRequest,
    current_user: dict = Depends(get_current_user),
):
    """Retorna sugestões de chapas ou retalhos com base nos requisitos da peça."""
    user_id = current_user["id"]
    return await obter_sugestao_estoque(
        material=payload.material,
        espessura=payload.espessura,
        largura=payload.largura,
        comprimento=payload.comprimento,
        quantidade=payload.quantidade,
        user_id=user_id,
    )


from app.estoque.arranjo import ArranjoEstoqueInput, simular_arranjo_estoque
from app.estoque.service import consultar_estoque_arranjo, consultar_material_reposicao


@router.post('/arranjo-contornos')
def previa_arranjo_estoque(payload: ArranjoEstoqueInput, current_user: dict = Depends(get_current_user)):
    """Prévia de estoque próprio e compra opcional, com valorização de reposição; nunca baixa estoque."""
    import os
    if (os.getenv('TRUE_SHAPE_PREVIEW_HABILITADO','').lower()!='true'
            or os.getenv('TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO','').lower()!='true'):
        raise HTTPException(503,'Prévia de estoque indisponível.')
    try:
        user_id=current_user['id']
        rows=consultar_estoque_arranjo(user_id,payload.material,payload.tipo_material,
                                     payload.espessura,payload.estoque_ids)
        cadastro=consultar_material_reposicao(payload.material_id, user_id) if payload.material_id else None
        return simular_arranjo_estoque(payload,rows,user_id,cadastro)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        raise HTTPException(503,'Não foi possível consultar o estoque e calcular a prévia.') from None
