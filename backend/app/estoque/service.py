"""
Serviço para gerenciamento do estoque de chapas.
"""

from typing import List, Dict, Any, Optional
from app.database import get_supabase_service_client
from app.estoque.schemas import EstoqueChapaCreate, EstoqueChapaUpdate


async def list_estoque(user_id: str) -> List[Dict[str, Any]]:
    """Lista todos os itens em estoque criados pelo usuário."""
    supabase = get_supabase_service_client()
    res = supabase.table("estoque_chapas").select("*").eq("created_by", user_id).order("tipo_registro").execute()
    return res.data or []


async def create_estoque(data: EstoqueChapaCreate, user_id: str) -> Dict[str, Any]:
    """Cria um novo registro de chapa/retalho no estoque."""
    supabase = get_supabase_service_client()
    db_data = {
        "material": data.material,
        "tipo_material": data.tipo_material,
        "espessura": data.espessura,
        "largura": data.largura,
        "comprimento": data.comprimento,
        "quantidade": data.quantidade,
        "tipo_registro": data.tipo_registro,
        "created_by": user_id,
    }
    res = supabase.table("estoque_chapas").insert(db_data).execute()
    return res.data[0] if res.data else {}


async def update_estoque(id: str, data: EstoqueChapaUpdate, user_id: str) -> Dict[str, Any]:
    """Atualiza um item do estoque."""
    supabase = get_supabase_service_client()
    
    # Verificar existência e permissão
    existing = supabase.table("estoque_chapas").select("id").eq("id", id).eq("created_by", user_id).single().execute()
    if not existing.data:
        raise ValueError("Item de estoque não encontrado ou acesso negado.")
        
    update_dict = {}
    if data.material is not None: update_dict["material"] = data.material
    if data.tipo_material is not None: update_dict["tipo_material"] = data.tipo_material
    if data.espessura is not None: update_dict["espessura"] = data.espessura
    if data.largura is not None: update_dict["largura"] = data.largura
    if data.comprimento is not None: update_dict["comprimento"] = data.comprimento
    if data.quantidade is not None: update_dict["quantidade"] = data.quantidade
    if data.tipo_registro is not None: update_dict["tipo_registro"] = data.tipo_registro
    
    res = supabase.table("estoque_chapas").update(update_dict).eq("id", id).execute()
    return res.data[0] if res.data else {}


async def delete_estoque(id: str, user_id: str) -> bool:
    """Remove um item do estoque."""
    supabase = get_supabase_service_client()
    existing = supabase.table("estoque_chapas").select("id").eq("id", id).eq("created_by", user_id).single().execute()
    if not existing.data:
        return False
        
    supabase.table("estoque_chapas").delete().eq("id", id).execute()
    return True


async def obter_sugestao_estoque(
    material: str,
    espessura: float,
    largura: float,
    comprimento: float,
    quantidade: int,
    user_id: str
) -> Dict[str, Any]:
    """
    Busca no estoque e sugere a melhor opção de chapa para a peça:
    - Retalhos que caibam a peça (com ou sem rotação)
    - Chapa inteira disponível no estoque
    - Senão, sugere usar material do cliente
    """
    supabase = get_supabase_service_client()
    
    # Buscar todos os itens de estoque para este material/espessura
    res = (
        supabase.table("estoque_chapas")
        .select("*")
        .eq("material", material)
        .eq("espessura", espessura)
        .eq("created_by", user_id)
        .gt("quantidade", 0)
        .eq("status", "disponivel").is_("orcamento_id", "null")
        .execute()
    )
    
    estoque = res.data or []
    
    retalhos = [item for item in estoque if item["tipo_registro"] == "retalho"]
    inteiras = [item for item in estoque if item["tipo_registro"] == "inteira"]
    
    # Filtrar retalhos onde a peça cabe (permitindo rotação de 90 graus)
    retalhos_validos = []
    for ret in retalhos:
        rw, rh = float(ret["largura"]), float(ret["comprimento"])
        # A peça de tamanho (largura, comprimento) cabe neste retalho?
        if (largura <= rw and comprimento <= rh) or (comprimento <= rw and largura <= rh):
            retalhos_validos.append(ret)
            
    # Ordenar retalhos válidos pelo tamanho (área), preferindo o menor retalho que caiba a peça
    retalhos_validos.sort(key=lambda r: float(r["largura"]) * float(r["comprimento"]))
    
    if retalhos_validos:
        melhor_retalho = retalhos_validos[0]
        sugestao = f"Sugerido: Usar retalho de {melhor_retalho['largura']}x{melhor_retalho['comprimento']} mm"
        opcao_sugerida = f"retalho_{melhor_retalho['id']}"
    elif inteiras:
        chapa = inteiras[0]
        sugestao = f"Sugerido: Usar chapa inteira (estoque disponível: {chapa['quantidade']} un)"
        opcao_sugerida = "chapa_inteira"
    else:
        sugestao = "Sugerido: Material do cliente ou comprar chapa (sem estoque)"
        opcao_sugerida = "cliente"
        
    return {
        "sugestao": sugestao,
        "opcao_sugerida": opcao_sugerida,
        "retalhos_disponiveis": [
            {
                "id": r["id"],
                "largura": float(r["largura"]),
                "comprimento": float(r["comprimento"]),
                "quantidade": r["quantidade"]
            }
            for r in retalhos_validos
        ]
    }


def consultar_estoque_arranjo(user_id: str, material: str, tipo_material: str, espessura: float, ids=None):
    """Somente leitura, correspondência exata de material/liga/espessura e dono.
    
    Busca um registro além do limite para detectar excesso, nunca truncar
    silenciosamente as opções de estoque.
    """
    from app.estoque.arranjo import MAX_REGISTROS
    if not user_id or not str(user_id).strip():
        raise ValueError('Usuário obrigatório.')
    client=get_supabase_service_client()
    query=(client.table('estoque_chapas')
           .select('id,created_by,material,tipo_material,espessura,largura,comprimento,quantidade,tipo_registro,status,orcamento_id')
           .eq('created_by',user_id).eq('material',material)
           .eq('tipo_material',tipo_material).eq('espessura',espessura).gt('quantidade',0)
           .eq('status','disponivel').is_('orcamento_id','null'))
    if ids is not None:
        query=query.in_('id',[str(id_) for id_ in ids])
    return query.order('id').limit(MAX_REGISTROS+1).execute().data or []


def consultar_material_reposicao(material_id, user_id):
    """Consulta pontual no catálogo de materiais existente; não altera preços."""
    db = get_supabase_service_client()
    from app.configuracoes.isolamento import cadastros_da_conta
    rows = cadastros_da_conta(db, user_id).table('materiais').select('id,nome,tipo,preco_kg,densidade').eq(
        'id', str(material_id)).limit(2).execute().data or []
    if len(rows) != 1:
        raise ValueError('Material de reposição não encontrado.')
    return rows[0]


def consultar_estoque_por_ids(user_id: str, ids: list[str]):
    """Consulta somente leitura de registros específicos do estoque do usuário (sem reserva/baixa)."""
    if not user_id or not str(user_id).strip():
        raise ValueError('Usuário obrigatório.')
    unicos = sorted({str(x) for x in ids if str(x).strip()})
    if not unicos:
        return []
    client = get_supabase_service_client()
    rows = []
    # Lotes seguros para evitar truncamento em listas maiores.
    for inicio in range(0, len(unicos), 50):
        lote = unicos[inicio:inicio + 50]
        res = (
            client.table('estoque_chapas')
            .select('id,created_by,material,tipo_material,espessura,largura,comprimento,quantidade,tipo_registro,status,orcamento_id')
            .eq('created_by', str(user_id))
            .in_('id', lote)
            .gt('quantidade', 0)
            .eq('status', 'disponivel').is_('orcamento_id', 'null')
            .execute()
            .data
            or []
        )
        rows.extend(res)
    return rows
