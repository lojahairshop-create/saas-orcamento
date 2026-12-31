"""
Schemas Pydantic para o módulo de orçamentos.
"""

from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import List, Optional, Dict, Any, Literal
from datetime import datetime
from enum import Enum


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class StatusOrcamento(str, Enum):
    RASCUNHO = "rascunho"
    PENDENTE = "pendente"
    APROVADO = "aprovado"
    REPROVADO = "reprovado"
    CANCELADO = "cancelado"


# ---------------------------------------------------------------------------
# Operações
# ---------------------------------------------------------------------------

class OperacaoItem(BaseModel):
    nome: str
    tempo_min: float = 0.0
    custo_hora: Optional[float] = None


# ---------------------------------------------------------------------------
# Item – Criação / Atualização
# ---------------------------------------------------------------------------

class ItemCreate(BaseModel):
    id: Optional[str] = None
    descricao: str
    material: str = "AÇO CARBONO"
    tipo_material: Optional[str] = None
    espessura: float = 1.0
    largura: float = 0.0
    comprimento: float = 0.0
    perimetro: float = 0.0
    num_entradas: int = 1
    quantidade: int = 1
    chapa_l: float = 1200.0
    chapa_c: float = 2400.0
    preco_kg: float = 0.0
    margem_lucro: float = 0.30
    beneficiamento: bool = False
    chapa_arranjada: bool = False
    custo_extra: float = 0.0
    tempo_corte: float = 0.0
    preco_pintura_kg: float = 0.0
    valor_pintura: float = 0.0
    valor_final: float = 0.0
    operacoes: List[OperacaoItem] = []
    observacoes: Optional[str] = None
    origem_material: Optional[str] = "chapa_inteira"
    vetor_svg: Optional[str] = None
    source_metadata: Optional[Dict[str, Any]] = None


class ItemUpdate(BaseModel):
    descricao: Optional[str] = None
    material: Optional[str] = None
    tipo_material: Optional[str] = None
    espessura: Optional[float] = None
    largura: Optional[float] = None
    comprimento: Optional[float] = None
    perimetro: Optional[float] = None
    num_entradas: Optional[int] = None
    quantidade: Optional[int] = None
    chapa_l: Optional[float] = None
    chapa_c: Optional[float] = None
    preco_kg: Optional[float] = None
    margem_lucro: Optional[float] = None
    beneficiamento: Optional[bool] = None
    chapa_arranjada: Optional[bool] = None
    custo_extra: Optional[float] = None
    tempo_corte: Optional[float] = None
    preco_pintura_kg: Optional[float] = None
    valor_pintura: Optional[float] = None
    valor_final: Optional[float] = None
    operacoes: Optional[List[OperacaoItem]] = None
    observacoes: Optional[str] = None
    origem_material: Optional[str] = None
    vetor_svg: Optional[str] = None


# ---------------------------------------------------------------------------
# Item – Resposta (com valores calculados)
# ---------------------------------------------------------------------------

class ItemCalculadoResponse(BaseModel):
    id: Optional[str] = None
    # Dados de entrada
    descricao: str = ""
    material: str = ""
    tipo_material: Optional[str] = None
    espessura: float = 0.0
    largura: float = 0.0
    comprimento: float = 0.0
    perimetro: float = 0.0
    num_entradas: int = 1
    quantidade: int = 1
    chapa_l: float = 1200.0
    chapa_c: float = 2400.0
    preco_kg: float = 0.0
    margem_lucro: float = 0.30
    beneficiamento: bool = False
    chapa_arranjada: bool = False
    origem_material: str = "chapa_inteira"
    vetor_svg: Optional[str] = None
    source_metadata: Optional[Dict[str, Any]] = None
    custo_extra: float = 0.0
    tempo_corte: float = 0.0
    preco_pintura_kg: float = 0.0
    valor_pintura: float = 0.0
    valor_final: float = 0.0

    # Valores calculados
    velocidade: float = 0.0
    peck: float = 0.0
    tempo_corte_laser: float = 0.0
    area: float = 0.0
    peso_unitario: float = 0.0
    peso_chapa: float = 0.0
    pecas_por_chapa: int = 0
    qtd_chapas: int = 0
    sobra: int = 0
    retalho: float = 0.0
    peso_total: float = 0.0
    custo_mp: float = 0.0
    total_fabricacao: float = 0.0
    custo_basico: float = 0.0
    valor_venda_sem_imp: float = 0.0
    preco_unitario_com_imp: float = 0.0
    preco_total: float = 0.0
    icms: float = 0.0
    ipi: float = 0.0
    pis: float = 0.0
    cofins: float = 0.0
    total_tributos: float = 0.0
    total_nf: float = 0.0
    comissao: float = 0.0

    operacoes: List[OperacaoItem] = []
    observacoes: Optional[str] = None


# ---------------------------------------------------------------------------
# Cliente
# ---------------------------------------------------------------------------

class ClienteInfo(BaseModel):
    nome: str
    email: Optional[str] = None
    telefone: Optional[str] = None
    cnpj: Optional[str] = None
    endereco: Optional[str] = None
    cidade: Optional[str] = None
    estado: str = "SP"


# ---------------------------------------------------------------------------
# Orçamento – Criação / Atualização / Resposta
# ---------------------------------------------------------------------------

class OrcamentoCreate(BaseModel):
    modo_cobranca_nesting: Optional[Literal['individual', 'chapa_inteira', 'retalho_arranjado', 'inteligente']] = None
    layout_revisao: Optional[List[Dict[str, Any]]] = None
    numero: Optional[str] = None
    cliente: ClienteInfo
    itens: List[ItemCreate]
    tipo_venda: str = "pecas"
    ipi_rate: float = 0.05
    taxa_comissao: float = 0.03
    reserva_tecnica_pct: Optional[float] = Field(default=0.0, ge=0.0, le=0.5)
    condicao_pagamento: Optional[str] = None
    prazo_entrega: Optional[str] = None
    frete: Optional[str] = "FOB"
    validade: Optional[int] = 30
    observacoes: Optional[str] = None
    usar_nesting_2d: Optional[bool] = False
    comparison_validation_required: Optional[bool] = False
    simulation_fingerprint: Optional[str] = None


class OrcamentoUpdate(BaseModel):
    versao: Optional[datetime] = None
    modo_cobranca_nesting: Optional[Literal['individual', 'chapa_inteira', 'retalho_arranjado', 'inteligente']] = None
    layout_revisao: Optional[List[Dict[str, Any]]] = None
    simulation_fingerprint: Optional[str] = None
    numero: Optional[str] = Field(default=None, max_length=80)
    cliente: Optional[ClienteInfo] = None
    itens: Optional[List[ItemCreate]] = None
    tipo_venda: Optional[str] = None
    ipi_rate: Optional[float] = None
    taxa_comissao: Optional[float] = None
    reserva_tecnica_pct: Optional[float] = Field(default=None, ge=0.0, le=0.5)
    condicao_pagamento: Optional[str] = None
    prazo_entrega: Optional[str] = None
    frete: Optional[str] = None
    validade: Optional[int] = None
    observacoes: Optional[str] = None
    usar_nesting_2d: Optional[bool] = None


    @field_validator('numero')
    @classmethod
    def numero_valido(cls, valor):
        if valor is None:
            return None
        valor = valor.strip()
        if not valor or any(ord(c)<32 or ord(c)==127 for c in valor):
            raise ValueError('Informe um número de orçamento válido, sem quebras de linha.')
        return valor


from app.estoque.reservas import PlanoReserva


class StatusUpdate(BaseModel):
    status: StatusOrcamento
    prazo_op: Optional[str] = Field(default=None, max_length=10)
    numero_orcamento: Optional[str] = Field(default=None, max_length=80)
    plano_estoque: Optional[PlanoReserva] = None


class OrcamentoResponse(BaseModel):
    id: str
    numero: Optional[str] = None
    status: str = "rascunho"
    cliente: ClienteInfo
    itens: List[ItemCalculadoResponse] = []
    tipo_venda: str = "pecas"
    ipi_rate: float = 0.05
    taxa_comissao: float = 0.03
    reserva_tecnica_pct: Optional[float] = Field(default=0.0, ge=0.0, le=0.5)
    condicao_pagamento: Optional[str] = None
    prazo_entrega: Optional[str] = None
    frete: Optional[str] = "FOB"
    validade: Optional[int] = 30
    observacoes: Optional[str] = None
    nesting_json: Optional[List[Dict[str, Any]]] = None

    # Totais
    total_preco: float = 0.0
    total_nf: float = 0.0
    total_tributos: float = 0.0
    total_comissao: float = 0.0
    total_peso: float = 0.0
    total_peso_fisico_kg: Optional[float] = None
    total_peso_cobrado_kg: Optional[float] = None
    total_custo_mp: float = 0.0
    total_fabricacao: float = 0.0

    # Metadata
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    created_by: Optional[str] = None

    model_config = {"from_attributes": True}


class ItemUpdateNesting(BaseModel):
    descricao: Optional[str] = None
    material: Optional[str] = None
    espessura: Optional[float] = None
    largura: Optional[float] = None
    comprimento: Optional[float] = None
    quantidade: Optional[int] = None


class BulkUpdateNesting(BaseModel):
    item_ids: List[str]
    fields: ItemUpdateNesting


# ---------------------------------------------------------------------------
# Simulação Comparativa (Clássico × Nesting)
# ---------------------------------------------------------------------------

class SimulacaoComparacaoRequest(BaseModel):
    """Payload idêntico ao necessário para calcular um orçamento,
    porém usado exclusivamente para simulação sem persistência."""
    cliente: ClienteInfo
    itens: List[ItemCreate]
    tipo_venda: str = "pecas"
    ipi_rate: float = 0.05
    taxa_comissao: float = 0.03
    reserva_tecnica_pct: Optional[float] = Field(default=0.0, ge=0.0, le=0.5)


class CenarioClassicoResponse(BaseModel):
    total_custo_mp: float = 0.0
    total_fabricacao: float = 0.0
    total_preco: float = 0.0
    total_nf: float = 0.0
    total_tributos: float = 0.0
    total_peso: float = 0.0
    total_comissao: float = 0.0
    fingerprint: Optional[str] = None
    itens: List[ItemCalculadoResponse] = Field(default_factory=list)


class CenarioNestingResponse(BaseModel):
    total_custo_mp: float = 0.0
    total_fabricacao: float = 0.0
    total_preco: float = 0.0
    total_nf: float = 0.0
    total_tributos: float = 0.0
    total_peso: float = 0.0
    total_comissao: float = 0.0
    fingerprint: Optional[str] = None
    itens: List[ItemCalculadoResponse] = Field(default_factory=list)
    nesting_json: Optional[List[Dict[str, Any]]] = None
    chapas_novas: int = 0
    retalhos_utilizados: int = 0
    aproveitamento_medio: float = 0.0
    total_bins: int = 0
    novos_retalhos_gerados: int = 0
    completo: bool = True
    total_pecas_nao_suportadas: int = 0
    pecas_nao_suportadas: List[Dict[str, Any]] = []


class ComparacaoResponse(BaseModel):
    economia_material: float = 0.0
    economia_total: float = 0.0
    percentual_economia_material: float = 0.0
    percentual_economia_total: float = 0.0
    fingerprint: Optional[str] = None


class SimulacaoComparacaoResponse(BaseModel):
    classico: CenarioClassicoResponse
    nesting: CenarioNestingResponse
    comparacao: ComparacaoResponse

