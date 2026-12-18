"""Contrato da prévia True Shape sobre inventário real (sem reserva ou baixa)."""
import math
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.engenharia.contornos import ContornoInput, construir_partes, validar_rotacoes
from app.calculo.true_shape.orchestrator import TrueShapeOrchestrator

MAX_REGISTROS = 12


class ArranjoEstoqueInput(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    material: str = Field(min_length=1, max_length=120)
    tipo_material: str = Field(min_length=1, max_length=120)
    espessura: float = Field(gt=0, le=100)
    itens: list[ContornoInput] = Field(min_length=1, max_length=20)
    confirmar_lote: Literal[True]
    estoque_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=MAX_REGISTROS)
    formatos_compra: list[tuple[float,float]] = Field(default_factory=list, max_length=4)
    gap: float = Field(ge=.1, le=100)
    rotacoes: list[float] | None = Field(default=None, max_length=96)
    tolerancia_mm: float = Field(default=.05, gt=0, le=1)

    @field_validator('material', 'tipo_material')
    @classmethod
    def texto_confirmado(cls, valor):
        if not valor.strip():
            raise ValueError('Informe material e liga confirmados.')
        return valor.strip()


def preparar_candidatos(pedido, rows, user_id):
    """Confere a resposta do banco. Nenhuma quantidade é aceita do cliente."""
    if len(rows)>MAX_REGISTROS:
        raise ValueError(f'Selecione até {MAX_REGISTROS} registros compatíveis do estoque.')
    if not user_id:
        raise ValueError('Usuário obrigatório.')
    ids_esperados = {str(x) for x in pedido.estoque_ids or []}
    if pedido.estoque_ids and len(ids_esperados)!=len(pedido.estoque_ids):
        raise ValueError('Registros de estoque repetidos.')
    encontrados=set()
    candidatos=[]
    pequenos=0
    for row in rows:
        id_=str(row['id'])
        if (id_ in encontrados or str(row.get('created_by'))!=str(user_id)
                or row['material']!=pedido.material or row.get('tipo_material')!=pedido.tipo_material
                or float(row['espessura'])!=pedido.espessura):
            raise ValueError('Registro de estoque indisponível ou incompatível.')
        encontrados.add(id_)
        if pedido.estoque_ids and id_ not in ids_esperados:
            raise ValueError('Registro de estoque indisponível ou incompatível.')
        q=row['quantidade']
        w,h=float(row['largura']),float(row['comprimento'])
        if type(q) is not int or q<=0 or row['tipo_registro'] not in ('inteira','retalho'):
            raise ValueError('Quantidade ou tipo de estoque inválido.')
        if not all(math.isfinite(v) and 0<v<=20000 for v in (w,h)):
            raise ValueError('Dimensões do estoque inválidas.')
        if min(w,h)<=2*pedido.gap:
            pequenos+=1
            continue
        candidatos.append(dict(id=id_,origem='estoque',tipo_registro=row['tipo_registro'],
                              largura=w,comprimento=h,quantidade=min(q,60),disponibilidade_original=q))
    if pedido.estoque_ids and encontrados!=ids_esperados:
        raise ValueError('Registro de estoque indisponível ou incompatível.')
    if len(set(pedido.formatos_compra))!=len(pedido.formatos_compra):
        raise ValueError('Formatos de compra repetidos.')
    for i,(w,h) in enumerate(pedido.formatos_compra):
        if not all(math.isfinite(v) and 2*pedido.gap<v<=20000 for v in (w,h)):
            raise ValueError('Formato de compra inválido.')
        candidatos.append(dict(id=f'compra-{i+1}',origem='compra',tipo_registro='inteira',
                              largura=w,comprimento=h,quantidade=60))
    return candidatos, pequenos


def simular_arranjo_estoque(pedido, rows, user_id):
    validar_rotacoes(pedido.rotacoes)
    parts=construir_partes(pedido.itens,pedido.tolerancia_mm)
    candidatos,pequenos=preparar_candidatos(pedido,rows,user_id)
    # Mesmo worker isolado, limite de tempo e semáforo do True Shape existente.
    dimensao=(candidatos[0]['largura'],candidatos[0]['comprimento']) if candidatos else (1.,1.)
    resultado=TrueShapeOrchestrator.execute([],dimensao,pedido.gap,rotations=pedido.rotacoes,
                                           canonical_parts=parts,candidatos_estoque=candidatos)
    return dict(resultado=resultado,geometrias=[p.model_dump() for p in parts],
                registros_pequenos_ignorados=pequenos,simulacao_apenas=True,
                reserva_realizada=False,liberado_para_fabricacao=False,
                custo_monetario_calculado=False)
