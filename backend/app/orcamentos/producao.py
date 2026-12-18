"""Leitura de ordens técnicas geradas atomicamente na aprovação."""
from uuid import UUID
import os
from fastapi import APIRouter, Depends, HTTPException, Query
from app.auth.dependencies import get_current_user
from app.database import get_supabase_service_client

router = APIRouter()


def habilitado():
    if os.getenv('ORDENS_PRODUCAO_HABILITADAS', '').lower() != 'true':
        raise HTTPException(503, 'Ordens de produção indisponíveis neste ambiente.')


@router.get('/')
def listar(offset: int = Query(0, ge=0, le=100000), user: dict = Depends(get_current_user)):
    habilitado()
    try:
        rows = get_supabase_service_client().table('ordens_producao').select(
            'id,orcamento_id,numero,orcamento_numero,cliente_nome,prazo_entrega,status,created_at'
        ).eq('user_id', user['id']).order('created_at', desc=True).range(offset, offset + 49).execute().data
        return rows or []
    except Exception:
        raise HTTPException(503, 'Não foi possível consultar as ordens.') from None


@router.get('/orcamento/{orcamento_id}')
def por_orcamento(orcamento_id: UUID, user: dict = Depends(get_current_user)):
    habilitado()
    try:
        rows = get_supabase_service_client().table('ordens_producao').select('*').eq(
            'user_id', user['id']).eq('orcamento_id', str(orcamento_id)).limit(1).execute().data or []
        return rows[0] if rows else None
    except Exception:
        raise HTTPException(503, 'Não foi possível consultar a ordem.') from None


@router.get('/{ordem_id}')
def obter(ordem_id: UUID, user: dict = Depends(get_current_user)):
    habilitado()
    try:
        rows = get_supabase_service_client().table('ordens_producao').select('*').eq(
            'user_id', user['id']).eq('id', str(ordem_id)).limit(1).execute().data or []
    except Exception:
        raise HTTPException(503, 'Não foi possível consultar a ordem.') from None
    if not rows:
        raise HTTPException(404, 'Ordem não encontrada.')
    return rows[0]


from app.estoque.reservas import ConfirmacaoCorte, listar_chapas, finalizar


@router.get("/{ordem_id}/chapas")
def materiais(ordem_id: UUID, user: dict = Depends(get_current_user)):
    return listar_chapas(str(ordem_id), user["id"])


@router.post("/{ordem_id}/chapas/{chapa_id}/confirmar")
def confirmar(ordem_id: UUID, chapa_id: UUID, payload: ConfirmacaoCorte, user: dict = Depends(get_current_user)):
    return finalizar(str(ordem_id), str(chapa_id), user["id"], payload)
