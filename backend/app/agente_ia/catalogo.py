"""Consulta e simulação explícita. Não grava orçamentos nem altera cadastros."""
import math
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .regras import material_norm
from .roteiro import OperacaoConferida, preparar_operacoes

UFS = {'AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC','SP','SE','TO'}


def numero(v, *, zero=False):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError('Valor de cadastro ausente ou inválido.') from None
    if not math.isfinite(n) or n < 0 or (n == 0 and not zero):
        raise ValueError('Valor de cadastro ausente ou inválido.')
    return n


def candidatos(material, materiais):
    """Correspondência textual estrita, sem trocar liga ou norma."""
    chave = material_norm(material)
    if not chave:
        return []
    return [m for m in materiais if chave in {
        material_norm(m.get('tipo')), material_norm(f"{m.get('nome','')} {m.get('tipo','')}"),
    }]


def unico(rows, mensagem):
    if len(rows) != 1:
        raise ValueError(mensagem)
    return rows[0]


class Estrito(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, strict=True)


class DadosComerciaisPeca(Estrito):
    codigo: str = Field(min_length=1, max_length=120)
    descricao: str = Field(min_length=1, max_length=250)
    material_desenho: str = Field(min_length=1, max_length=120)
    revisao: str | None = Field(default=None, max_length=80)
    arquivo: str | None = Field(default=None, max_length=180)
    material_id: str = Field(min_length=1, max_length=100)
    chapa_id: str = Field(min_length=1, max_length=100)
    espessura: float = Field(gt=0, le=100)
    quantidade: int = Field(gt=0, le=500)
    setup_lote_min: float = Field(ge=0, le=10000)
    material_cliente: bool = False
    desenho_conferido: Literal[True]
    operacoes: list[OperacaoConferida] = Field(default_factory=list, max_length=30)
    preco_chapa_conferido: Literal[True]


class PecaConferida(DadosComerciaisPeca):
    largura: float = Field(gt=0, le=20000)
    comprimento: float = Field(gt=0, le=20000)
    perimetro: float = Field(gt=0, le=1000000)
    entradas: int = Field(gt=0, le=10000)
    # Compatibilidade com a prévia anterior; novo cliente confirma o blank.
    chapa_plana_somente_laser: Literal[True] | None = None
    blank_retangular_conferido: Literal[True] | None = None


class DadosSimulacao(Estrito):
    estado: str
    margem: float = Field(ge=0, le=2)
    ipi: float = Field(ge=0, le=.5)
    comissao: float = Field(ge=0, le=.5)


class Simulacao(DadosSimulacao):
    itens: list[PecaConferida] = Field(min_length=1, max_length=50)


def preparar(pedido, catalogo, engine, *, geometrias=None):
    # geometrias só pode vir do serviço de contornos já validado, não do
    # payload da prévia retangular nem do fluxo de salvamento existente.
    contorno = geometrias is not None
    if pedido.estado not in UFS:
        raise ValueError('UF inválida.')
    if sum(p.quantidade for p in pedido.itens)>500:
        raise ValueError('Prévia limitada a 500 peças por solicitação.')
    if len({p.codigo.strip().upper() for p in pedido.itens}) != len(pedido.itens):
        raise ValueError('Códigos duplicados; confira as quantidades.')
    items, params, custos, fontes = [], {}, {}, []
    laser = unico([r for r in catalogo['custos'] if r['operacao']=='CORTE LASER'], 'Cadastre um único custo/hora de corte laser.')
    custos['CORTE LASER'] = numero(laser['custo_hora'])
    for p in pedido.itens:
        if contorno:
            g=geometrias[p.codigo]
            x,y,X,Y=g.bounds
            largura,comprimento=X-x,Y-y
            perimetro,entradas=g.length,1+len(g.interiors)
            if not (0<largura<=20000 and 0<comprimento<=20000 and 0<perimetro<=1000000):
                raise ValueError(f'{p.codigo}: geometria fora dos limites da prévia.')
        else:
            if not (p.blank_retangular_conferido or p.chapa_plana_somente_laser):
                raise ValueError(f'{p.codigo}: confirme a geometria retangular planificada.')
            if p.operacoes and not p.blank_retangular_conferido:
                raise ValueError(f'{p.codigo}: confirme o blank antes de acrescentar processos.')
            largura,comprimento,perimetro,entradas=p.largura,p.comprimento,p.perimetro,p.entradas
        m = unico([r for r in catalogo['materiais'] if str(r['id'])==p.material_id], 'Material não encontrado.')
        if m not in candidatos(p.material_desenho, catalogo['materiais']):
            raise ValueError(f'{p.codigo}: material do cadastro não corresponde à especificação escrita no desenho.')
        chapa = unico([r for r in catalogo['chapas'] if str(r['id'])==p.chapa_id], 'Formato de chapa não encontrado.')
        w,h = numero(chapa['largura']),numero(chapa['comprimento'])
        preco = 0.0 if p.material_cliente else numero(m['preco_kg'])
        densidade = numero(m['densidade'])
        # O motor legado ainda calcula densidade por categoria; não permitir divergência silenciosa.
        if not contorno and not math.isclose(engine.get_densidade(m['nome']), densidade, abs_tol=.00001):
            raise ValueError(f'{p.codigo}: densidade cadastrada diverge do motor legado. Corrigir antes de simular.')
        if not contorno and perimetro < 2*(largura+comprimento):
            raise ValueError(f'{p.codigo}: perímetro incompatível com a peça retangular confirmada.')
        laser_p = unico([r for r in catalogo['laser'] if r['material']==m['nome'] and float(r['espessura'])==p.espessura],
                        f'{p.codigo}: parâmetro laser exato por material e espessura ausente ou duplicado.')
        params.setdefault(m['nome'],{})[p.espessura] = (numero(laser_p['avanco']),numero(laser_p['peck'],zero=True))
        ops=[]
        if p.setup_lote_min>0:
            setup = unico([r for r in catalogo['custos'] if r['operacao']=='SET-UP'], 'Cadastre um único custo/hora de SET-UP.')
            custos['SET-UP']=numero(setup['custo_hora'])
            # O engine multiplica tempo unitário pela quantidade: dividir o setup do lote uma vez.
            ops.append(dict(nome='SET-UP',tempo_min=p.setup_lote_min/p.quantidade,custo_hora=custos['SET-UP']))
        adicionais, fontes_ops = preparar_operacoes(p.operacoes,p.quantidade,catalogo['custos'])
        ops.extend(adicionais)
        items.append(dict(descricao=f'{p.codigo} - {p.descricao}',material=m['nome'],tipo_material=m['tipo'],
            espessura=p.espessura,largura=largura,comprimento=comprimento,perimetro=perimetro,num_entradas=entradas,
            quantidade=p.quantidade,chapa_l=w,chapa_c=h,preco_kg=preco,margem_lucro=pedido.margem,taxa_comissao=pedido.comissao,
            beneficiamento=p.material_cliente,origem_material='cliente' if p.material_cliente else 'chapa_inteira',operacoes=ops,
            source_metadata=dict(codigo=p.codigo,revisao=p.revisao,arquivo=p.arquivo,origem='agente_ia',conferencia='operador')))
        if contorno:
            items[-1].update(area_liquida_mm2=g.area,densidade_contorno=densidade)
        fontes.append(dict(codigo=p.codigo,material_id=p.material_id,chapa_id=p.chapa_id,preco_kg=preco,densidade=densidade,
                           parametro_laser_id=laser_p['id'],custo_hora_laser=custos['CORTE LASER'],setup_lote_min=p.setup_lote_min,operacoes=fontes_ops))
    cfg=dict(estado=pedido.estado,tipo_venda='pecas',ipi_rate=pedido.ipi,usar_nesting_2d=False,parametros_laser=params,custos_operacao=custos)
    return items,cfg,fontes


def simular(pedido, catalogo):
    from app.calculo.engine import CalculoEngine
    from app.orcamentos.nesting_review import calculate_review
    items,cfg,fontes=preparar(pedido,catalogo,CalculoEngine())
    # Preview only. Engine tax and sale formula remain the legacy commercial method.
    r=calculate_review(items,cfg,'inteligente')
    r['fontes_cadastro']=fontes
    r['simulacao_apenas']=True
    return r
