"""Memória de correções autorizadas; referências nunca substituem o desenho."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .regras import norm, material_norm


class Correcao(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)
    escopo: Literal['pontual', 'peca', 'referencia']
    campo: Literal['material', 'espessura', 'quantidade', 'processo', 'tempo', 'retalho', 'outro']
    codigo: str = Field(min_length=1, max_length=120)
    revisao: str | None = Field(default=None, max_length=80)
    material: str | None = Field(default=None, max_length=120)
    espessura_mm: float | None = Field(default=None, gt=0)
    anterior: str = Field(max_length=500)
    corrigido: str = Field(min_length=1, max_length=500)
    motivo: str = Field(min_length=1, max_length=1000)

    @field_validator('codigo', 'revisao', 'material', 'anterior', 'corrigido', 'motivo')
    @classmethod
    def limpar(cls, v):
        return v.strip() if v is not None else None

    @model_validator(mode='after')
    def validar(self):
        if not self.codigo or not self.corrigido or not self.motivo:
            raise ValueError('Código, correção e motivo são obrigatórios.')
        if self.anterior == self.corrigido:
            raise ValueError('A correção deve ser diferente do valor anterior.')
        if self.escopo != 'pontual' and self.campo in ('material', 'espessura', 'quantidade'):
            raise ValueError('Requisitos do desenho e quantidade comercial não são regras reutilizáveis.')
        if self.escopo == 'peca' and not self.revisao:
            raise ValueError('Informe a revisão para uma regra por peça.')
        if self.escopo != 'pontual' and (not self.material or self.espessura_mm is None):
            raise ValueError('Informe material e espessura para reutilizar uma referência.')
        return self


def chave(escopo, codigo, revisao, material, espessura):
    if not material or espessura is None:
        return None
    contexto = [material_norm(material), format(float(espessura), '.12g')]
    if escopo == 'peca' and codigo and revisao:
        contexto = [norm(codigo), norm(revisao)] + contexto
    elif escopo != 'referencia':
        return None
    # JSON evita colisões por delimitadores em códigos e revisões.
    import json
    return json.dumps([escopo, *contexto], ensure_ascii=False, separators=(',', ':'))


def para_registro(correcao: Correcao, user_id: str):
    return {**correcao.model_dump(), 'user_id': user_id,
            'chave_contexto': chave(correcao.escopo, correcao.codigo, correcao.revisao,
                                    correcao.material, correcao.espessura_mm)}


def chaves_item(item):
    d = item.get('desenho') or {}
    return [k for s in ('peca', 'referencia')
            if (k := chave(s, item.get('codigo'), d.get('revisao'), d.get('material'), d.get('espessura_mm')))]


def referencias_item(item, registros, user_id):
    """Busca exata de contexto; referências por material não provam similaridade geométrica."""
    chaves = set(chaves_item(item))
    candidatos = [r for r in registros if r.get('user_id') == user_id and r.get('ativo') is True
                  and r.get('escopo') in ('peca', 'referencia') and r.get('chave_contexto') in chaves]
    # Não escolher uma correção vencedora quando há conflito. Exibir os registros.
    return sorted(candidatos, key=lambda r: r.get('escopo') != 'peca')[:10]
