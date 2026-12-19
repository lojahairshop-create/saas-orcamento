"""Contrato da prévia True Shape sobre inventário real (sem reserva ou baixa)."""
import math
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.agente_ia.catalogo import numero
from app.agente_ia.regras import material_norm
from app.calculo.formulas import calcular_custo_mp
from app.calculo.engine import CalculoEngine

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
    formatos_compra_ids: list[str] | None = Field(default=None, max_length=4)
    gap: float = Field(ge=.1, le=100)
    rotacoes: list[float] | None = Field(default=None, max_length=96)
    tolerancia_mm: float = Field(default=.05, gt=0, le=1)
    material_id: UUID | None = None
    confirmar_material_proprio: Literal[True] | None = None

    @model_validator(mode='after')
    def conferir_valorizacao(self):
        if bool(self.material_id) != bool(self.confirmar_material_proprio):
            raise ValueError('Confirme estoque próprio e selecione o cadastro de reposição.')
        if self.formatos_compra_ids is not None:
            if len(self.formatos_compra_ids) != len(self.formatos_compra):
                raise ValueError('Identificadores dos formatos de compra divergem da lista de formatos.')
            if any(not str(cid).strip() for cid in self.formatos_compra_ids):
                raise ValueError('Identificador de formato de compra inválido.')
            if len(set(self.formatos_compra_ids)) != len(self.formatos_compra_ids):
                raise ValueError('Identificadores de formatos de compra repetidos.')
        return self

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
                or float(row['espessura'])!=pedido.espessura
                or row.get('status') != 'disponivel' or row.get('orcamento_id') is not None):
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
    compra_ids = pedido.formatos_compra_ids or [None] * len(pedido.formatos_compra)
    for i,((w,h),cid) in enumerate(zip(pedido.formatos_compra, compra_ids)):
        if not all(math.isfinite(v) and 2*pedido.gap<v<=20000 for v in (w,h)):
            raise ValueError('Formato de compra inválido.')
        candidatos.append(dict(id=f'compra-{i+1}',origem='compra',tipo_registro='inteira',
                              chapa_id=str(cid) if cid is not None else None,
                              largura=w,comprimento=h,quantidade=60))
    return candidatos, pequenos


def conferir_reposicao(pedido, cadastro):
    """Exige especificação exata e custo/densidade do cadastro, nunca do payload."""
    if not cadastro or str(cadastro.get('id')) != str(pedido.material_id):
        raise ValueError('Material de reposição não encontrado.')
    if (material_norm(cadastro.get('nome')) != material_norm(pedido.material)
            or material_norm(cadastro.get('tipo')) != material_norm(pedido.tipo_material)):
        raise ValueError('Material ou liga do cadastro diverge do estoque confirmado.')
    return dict(material_id=str(pedido.material_id), material=cadastro['nome'], tipo=cadastro['tipo'],
                preco_kg=numero(cadastro.get('preco_kg')), densidade=numero(cadastro.get('densidade')),
                coeficiente_comercial_kg_dm3=CalculoEngine().get_densidade(cadastro['nome']),
                espessura_mm=pedido.espessura, criterio='reposicao_kg_atual',
                impostos_inclusos=False)


def valorar_cenarios(resultado, reposicao):
    """Avalia apenas soluções completas já validadas pelo worker.
    Área cobrada já desconta somente retalhos externos conservadores.
    Desembolso bruto de compra é outra grandeza; não somá-lo ao custo de MP.
    """
    kg_mm2 = reposicao['espessura_mm'] * reposicao['coeficiente_comercial_kg_dm3'] / 1_000_000
    kg_fisico_mm2 = reposicao['espessura_mm'] * reposicao['densidade'] / 1_000_000
    preco = reposicao['preco_kg']

    def custo(area, kg_por_mm2=kg_mm2):
        valor = calcular_custo_mp(area * kg_por_mm2, preco, 0.)
        if not math.isfinite(valor) or valor < 0:
            raise ValueError('Custo de reposição inválido; confira o cadastro.')
        return round(valor, 2)

    resultado['melhor_indice_compra'] = resultado['melhor_indice'] if resultado['completo'] else None
    completos = []
    for i, c in enumerate(resultado['cenarios']):
        c['valorizacao'] = None
        if not c['completo']:
            continue
        propria = sum(ch['area_cobrada_mm2'] for ch in c['chapas'] if ch['origem']=='estoque')
        nova = sum(ch['area_cobrada_mm2'] for ch in c['chapas'] if ch['origem']=='compra')
        c['valorizacao'] = dict(
            peso_cobrado_kg=(propria+nova)*kg_mm2,
            custo_reposicao_estoque=custo(propria),
            custo_reposicao_compra=custo(nova),
            custo_reposicao_total=custo(propria+nova),
            desembolso_compra_bruto=custo(c['area_compra_mm2'], kg_fisico_mm2),
        )
        completos.append(i)
    if completos:
        # Custo exato é proporcional à área cobrada; não usar centavos
        # arredondados para desempatar. Compra mínima continua identificável.
        planos = resultado['cenarios']
        resultado['melhor_indice'] = min(completos, key=lambda i:(
            planos[i]['area_cobrada_mm2'], planos[i]['area_compra_mm2'],
            planos[i]['area_bruta_total_mm2'], planos[i]['quantidade_chapas']))
    resultado['criterio'] = ('Menor custo estimado de reposição entre soluções completas encontradas; '
        'compra nova bruta comparada separadamente. Sem impostos ou serviços; não garante ótimo global.')
    return resultado


def simular_arranjo_estoque(pedido, rows, user_id, cadastro=None):
    reposicao = conferir_reposicao(pedido, cadastro) if pedido.material_id else None
    validar_rotacoes(pedido.rotacoes)
    parts=construir_partes(pedido.itens,pedido.tolerancia_mm,gap=pedido.gap)
    candidatos,pequenos=preparar_candidatos(pedido,rows,user_id)
    # Mesmo worker isolado, limite de tempo e semáforo do True Shape existente.
    dimensao=(candidatos[0]['largura'],candidatos[0]['comprimento']) if candidatos else (1.,1.)
    resultado=TrueShapeOrchestrator.execute([],dimensao,pedido.gap,rotations=pedido.rotacoes,
                                           canonical_parts=parts,candidatos_estoque=candidatos)
    if reposicao:
        valorar_cenarios(resultado, reposicao)
    return dict(resultado=resultado,geometrias=[p.model_dump() for p in parts],
                registros_pequenos_ignorados=pequenos,simulacao_apenas=True,
                reserva_realizada=False,liberado_para_fabricacao=False,
                custo_monetario_calculado=bool(reposicao and resultado['completo']),
                fonte_reposicao=reposicao)
