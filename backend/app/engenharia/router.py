"""
Rotas para processamento de engenharia: leitura de DXF e algoritmo de Nesting.
"""

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

from app.auth.dependencies import get_current_user
from app.database import get_supabase_service_client
from app.engenharia.dxf_processor import DXFProcessor
from app.engenharia.nesting import NestingEngine

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class NestingItemInput(BaseModel):
    id: str = Field(..., description="ID ou índice identificador da peça")
    largura: float = Field(..., gt=0, description="Largura da peça em mm")
    comprimento: float = Field(..., gt=0, description="Comprimento da peça em mm")
    quantidade: int = Field(1, ge=1, description="Quantidade de peças")
    vetor_svg: Optional[str] = Field(None, description="SVG path string da peça")


class NestingRequest(BaseModel):
    itens: List[NestingItemInput] = Field(..., description="Lista de peças para o nesting")
    chapa_l: Optional[float] = Field(None, description="Largura da chapa padrão em mm")
    chapa_c: Optional[float] = Field(None, description="Comprimento da chapa padrão em mm")
    gap: float = Field(5.0, ge=0, description="Espaçamento entre as peças na chapa (mm)")
    tipo_chapa: Optional[str] = Field("automatico", description="inteira, retalho, cliente, automatico")
    chapa_cliente_l: Optional[float] = Field(None, description="Largura da chapa do cliente")
    chapa_cliente_c: Optional[float] = Field(None, description="Comprimento da chapa do cliente")
    material: Optional[str] = Field(None, description="Material para buscar estoque")
    espessura: Optional[float] = Field(None, description="Espessura para buscar estoque")


class ChapaConsumidaInput(BaseModel):
    id: str
    quantidade: int
    tipo_registro: str
    largura: float
    comprimento: float
    material: str
    espessura: float
    retalho_gerado: Optional[dict] = None


class BaixaNestingRequest(BaseModel):
    chapas: List[ChapaConsumidaInput]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/processar-dxf")
async def processar_dxf(
    file: UploadFile = File(...),
    split_parts: bool = False,
    contorno: bool = False,
    confirmar_mm: bool = False,
    current_user: dict = Depends(get_current_user),
):
    """
    Recebe um arquivo DXF e extrai informações geométricas essenciais.
    """
    # Validação da extensão
    if not file.filename.lower().endswith(".dxf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Apenas arquivos .dxf são aceitos.",
        )

    try:
        if contorno:
            import os
            from fastapi.concurrency import run_in_threadpool
            if os.getenv('TRUE_SHAPE_PREVIEW_HABILITADO','').lower()!='true':
                raise HTTPException(503,'Prévia geométrica indisponível.')
            content=await file.read(2*1024*1024+1)
            if len(content)>2*1024*1024:
                raise HTTPException(413,'DXF acima de 2 MiB.')
            resultado=await run_in_threadpool(DXFProcessor.processar_contorno,content,confirmar_mm)
            return {**resultado,'filename':file.filename}
        content = await file.read()
        if split_parts:
            resultados = DXFProcessor.process_file_content_split(content)
            base_name = file.filename.replace(".dxf", "").replace(".DXF", "")
            for idx, res in enumerate(resultados):
                res["filename"] = f"{base_name} - Peça {idx + 1}"
            return resultados
        else:
            resultado = DXFProcessor.process_file_content(content)
            resultado["filename"] = file.filename
            return resultado
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao processar o arquivo DXF: {str(exc)}",
        )


@router.post("/nesting")
async def calcular_nesting(
    payload: NestingRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Executa o algoritmo Bottom-Left Fill para otimizar a disposição de
    peças em chapas, consultando o estoque se necessário.
    """
    try:
        supabase = get_supabase_service_client()
        chapas_disponiveis = None
        
        # Consultar estoque de chapas se solicitado
        if payload.tipo_chapa in ("inteira", "retalho", "automatico") and payload.material and payload.espessura:
            query = (
                supabase.table("estoque_chapas")
                .select("*")
                .eq("material", payload.material)
                .eq("espessura", payload.espessura)
                .eq("created_by", current_user["id"])
                .gt("quantidade", 0)
            )
            
            if payload.tipo_chapa == "inteira":
                query = query.eq("tipo_registro", "inteira")
            elif payload.tipo_chapa == "retalho":
                query = query.eq("tipo_registro", "retalho")
                
            res = query.execute()
            chapas_disponiveis = []
            for item in (res.data or []):
                chapas_disponiveis.append({
                    "id": str(item["id"]),
                    "largura": float(item["largura"]),
                    "comprimento": float(item["comprimento"]),
                    "tipo_registro": item["tipo_registro"],
                    "quantidade": int(item["quantidade"])
                })

        # Determinar dimensões padrão/cliente
        chapa_l = payload.chapa_l or 1200.0
        chapa_c = payload.chapa_c or 2400.0
        if payload.tipo_chapa == "cliente":
            if payload.chapa_cliente_l and payload.chapa_cliente_c:
                chapa_l = payload.chapa_cliente_l
                chapa_c = payload.chapa_cliente_c

        itens_dicts = [item.model_dump() for item in payload.itens]
        
        resultado = NestingEngine.nested_rectangles(
            itens=itens_dicts,
            chapa_l=chapa_l,
            chapa_c=chapa_c,
            gap=payload.gap,
            chapas_disponiveis=chapas_disponiveis
        )

        # Enriquecer com retalhos gerados
        for ch in resultado.get("chapas", []):
            if ch.get("tipo_registro") == "inteira" and ch.get("pecas"):
                max_c_usado = max((p["y"] + p["h"]) for p in ch["pecas"])
                sobra_c = ch["c"] - max_c_usado - payload.gap
                if sobra_c >= 150.0 and ch["l"] >= 150.0:
                    ch["retalho_gerado"] = {
                        "largura": ch["l"],
                        "comprimento": round(sobra_c, 2),
                        "material": payload.material or "AÇO CARBONO",
                        "espessura": payload.espessura or 3.18,
                        "tipo_material": None
                    }
                else:
                    ch["retalho_gerado"] = None
            else:
                ch["retalho_gerado"] = None

        return resultado
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erro ao calcular nesting: {str(exc)}",
        )


@router.post("/dar-baixa-nesting")
async def dar_baixa_nesting(
    payload: BaixaNestingRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Dá baixa no estoque de chapas utilizadas em um arranjo aprovado e
    aloca as sobras (retalhos) geradas.
    """
    try:
        supabase = get_supabase_service_client()
        avisos = []
        
        for chapa in payload.chapas:
            chapa_id = chapa.id
            qtd_consumida = chapa.quantidade
            
            # Se for UUID de estoque cadastrado
            if chapa_id and chapa_id != "default":
                res = (
                    supabase.table("estoque_chapas")
                    .select("*")
                    .eq("id", chapa_id)
                    .eq("created_by", current_user["id"])
                    .single()
                    .execute()
                )
                
                if not res.data:
                    avisos.append(f"Chapa ID {chapa_id} não encontrada no estoque.")
                    continue
                    
                estoque_item = res.data
                qtd_atual = estoque_item["quantidade"]
                
                if qtd_atual < qtd_consumida:
                    avisos.append(
                        f"Estoque insuficiente para a chapa {estoque_item['material']} "
                        f"{estoque_item['espessura']}mm ({estoque_item['largura']}x{estoque_item['comprimento']}). "
                        f"Disponível: {qtd_atual}, Requerido: {qtd_consumida}."
                    )
                    nova_qtd = 0
                else:
                    nova_qtd = qtd_atual - qtd_consumida
                    
                # Atualizar estoque
                supabase.table("estoque_chapas").update({"quantidade": nova_qtd}).eq("id", chapa_id).execute()
                
                # Se era chapa inteira e sobrou retalho, salvar o retalho
                if chapa.tipo_registro == "inteira" and chapa.retalho_gerado:
                    ret = chapa.retalho_gerado
                    ret_data = {
                        "material": ret["material"],
                        "tipo_material": ret.get("tipo_material"),
                        "espessura": ret["espessura"],
                        "largura": ret["largura"],
                        "comprimento": ret["comprimento"],
                        "quantidade": 1,
                        "tipo_registro": "retalho",
                        "created_by": current_user["id"]
                    }
                    supabase.table("estoque_chapas").insert(ret_data).execute()
            else:
                # Se for chapa default (inteira) usada mas estamos em modo estoque, avisa
                if chapa.tipo_registro == "inteira" and chapa_id == "default":
                    avisos.append(
                        f"Chapa utilizada fora do estoque cadastrado ({chapa.largura}x{chapa.comprimento}mm)."
                    )
                    
        return {"status": "success", "avisos": avisos}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erro ao dar baixa no estoque: {str(exc)}",
        )


# Prévia canônica de contornos para homologação. Usa o motor True Shape existente.
from pydantic import ConfigDict
from typing import Tuple
from app.calculo.true_shape.models import CanonicalPartGeometry
from app.calculo.true_shape.orchestrator import TrueShapeOrchestrator


class ContornoInput(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    id: str = Field(min_length=1,max_length=100)
    outer: List[Tuple[float,float]] = Field(min_length=3,max_length=3000)
    holes: List[List[Tuple[float,float]]] = Field(default_factory=list,max_length=30)
    quantidade: int = Field(default=1,ge=1,le=60)


class PreviaContornoInput(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    itens: List[ContornoInput] = Field(min_length=1,max_length=60)
    chapa_l: float = Field(gt=0,le=20000)
    chapa_c: float = Field(gt=0,le=20000)
    gap: float = Field(default=5,ge=0,le=100)
    # None = busca automática; informe ângulos permitidos para material direcional.
    rotacoes: Optional[List[float]] = Field(default=None,max_length=96)
    tolerancia_mm: float = Field(default=0.1,gt=0,le=1)
    formatos: Optional[List[Tuple[float,float]]] = Field(default=None,min_length=1,max_length=4)


@router.post('/nesting-contorno')
def previa_contorno(payload: PreviaContornoInput,current_user: dict = Depends(get_current_user)):
    import os
    import math
    from shapely.geometry import Polygon
    if os.getenv('TRUE_SHAPE_PREVIEW_HABILITADO','').lower()!='true':
        raise HTTPException(503,'Prévia geométrica indisponível.')
    if sum(p.quantidade for p in payload.itens)>60 or len({p.id for p in payload.itens})!=len(payload.itens):
        raise HTTPException(422,'Limite de 60 peças e códigos únicos.')
    if payload.rotacoes is not None and (not payload.rotacoes or any(not math.isfinite(a) or not 0<=a<360 for a in payload.rotacoes)):
        raise HTTPException(422,'Informe ângulos permitidos de 0 a menos de 360 graus.')
    if sum(p.quantidade*(len(p.outer)+sum(map(len,p.holes))) for p in payload.itens)>3000:
        raise HTTPException(422,'Contornos excedem o limite desta prévia.')
    parts=[]
    for p in payload.itens:
        if any(len(h)<3 or len(h)>3000 for h in p.holes):
            raise HTTPException(422,'Contorno interno inválido.')
        if any(not math.isfinite(v) or abs(v)>1000000 for ring in [p.outer,*p.holes] for xy in ring for v in xy):
            raise HTTPException(422,'Coordenadas inválidas.')
        geom=Polygon(p.outer,p.holes)
        if geom.is_empty or not geom.is_valid or geom.area<=0:
            raise HTTPException(422,'Geometria inválida: '+p.id)
        for i in range(p.quantidade):
            parts.append(CanonicalPartGeometry(id=f'{p.id}_{i}',outer=p.outer,holes=p.holes,
                bounds=geom.bounds,area=geom.area,geometry_tolerance=payload.tolerancia_mm,
                source_metadata={'codigo':p.id,'instancia':i}))
    formatos=payload.formatos or [(payload.chapa_l,payload.chapa_c)]
    if any(not all(math.isfinite(v) and 2*payload.gap<v<=20000 for v in f) for f in formatos):
        raise HTTPException(422,'Formato de chapa inválido.')
    try:
        resultado=TrueShapeOrchestrator.execute([], (payload.chapa_l,payload.chapa_c),
            payload.gap,rotations=payload.rotacoes,canonical_parts=parts,formatos=formatos)
    except Exception:
        raise HTTPException(503,'Falha na prévia de contornos.') from None
    return {'resultado':resultado,'geometrias':[p.model_dump() for p in parts],
            'simulacao_apenas':True,'liberado_para_fabricacao':False}


async def _ler_pdf(file):
    import os
    from app.engenharia.pdf_contorno import MAX_PDF
    if os.getenv('TRUE_SHAPE_PREVIEW_HABILITADO','').lower()!='true':
        raise HTTPException(503,'Prévia geométrica indisponível.')
    if not (file.filename or '').lower().endswith('.pdf'):
        raise HTTPException(400,'Envie um PDF.')
    dados=await file.read(MAX_PDF+1)
    if len(dados)>MAX_PDF:
        raise HTTPException(413,'PDF acima de 8 MiB.')
    return dados


@router.post('/pdf-previa')
async def pdf_previa(file: UploadFile=File(...), pagina: int=Form(1),
                     current_user: dict=Depends(get_current_user)):
    from fastapi.concurrency import run_in_threadpool
    from app.engenharia.pdf_contorno import previa_pdf
    try:
        dados=await _ler_pdf(file)
        return await run_in_threadpool(previa_pdf,dados,pagina)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        raise HTTPException(422,'Não foi possível ler a página do PDF.') from None
    finally:
        await file.close()


@router.post('/processar-pdf')
async def processar_pdf_contorno(file: UploadFile=File(...), pagina: int=Form(...),
                                selecionados: str=Form(...), largura_mm: float=Form(...),
                                comprimento_mm: float=Form(...), sha256: str=Form(...),
                                confirmar_blank: bool=Form(False),
                                current_user: dict=Depends(get_current_user)):
    import json
    from pathlib import PurePath
    from fastapi.concurrency import run_in_threadpool
    from app.engenharia.pdf_contorno import processar_pdf,MAX_OBJETOS
    try:
        dados=await _ler_pdf(file)
        if len(selecionados)>30000:
            raise ValueError('Seleção extensa demais.')
        ids=json.loads(selecionados)
        if not isinstance(ids,list) or len(ids)>MAX_OBJETOS or any(not isinstance(x,str) or len(x)>10 for x in ids):
            raise ValueError('Seleção inválida.')
        r=await run_in_threadpool(processar_pdf,dados,pagina,ids,largura_mm,comprimento_mm,sha256,confirmar_blank)
        nome=PurePath((file.filename or '').replace(chr(92),'/')).name
        return {**r,'filename':f'{nome} · p. {pagina}'}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        raise HTTPException(422,'Não foi possível converter a seleção do PDF.') from None
    finally:
        await file.close()
