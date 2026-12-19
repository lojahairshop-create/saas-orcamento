"""Núcleo de conferência e política de chapa, independente de IA e banco."""
from decimal import Decimal
from typing import Literal
import unicodedata
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.calculo.planificacao import RecorteFuroBlank, TabelaDobra
from .roteiro import SugestaoOperacao
from .sugestao_contorno import SugestaoContorno, revisar_sugestao


class Estrito(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class Pedido(Estrito):
    codigo: str
    quantidade: int | None
    material: str | None
    espessura_mm: float | None
    evidencia: str


class DobraCotada(Estrito):
    angulo_dobra_graus: float | None
    raio_interno_mm: float | None
    evidencia: str


class GeometriaChapa(Estrito):
    tipo: Literal['plana','dobrada','conjunto','outra','desconhecida']
    blank_retangular: bool | None
    largura_blank_mm: float | None
    comprimento_blank_mm: float | None
    evidencia_blank: str
    # Desenvolvimento inicial: perfil prismático de largura constante,
    # dobras cilíndricas paralelas, sem recortes, com retas entre tangências.
    perfil_simples: bool | None
    largura_constante_mm: float | None
    trechos_tangentes_mm: list[float]
    dobras: list[DobraCotada]
    fator_k: float | None
    evidencia_fator_k: str
    # Apenas uma dobra: duas abas externas medidas desde as extremidades
    # até a interseção teórica das faces externas (vértice virtual).
    abas_externas_mm: list[float] = Field(default_factory=list)
    evidencia_abas_externas: str = ''


MAX_CONDICOES_TABELA_INLINE = 5000


class DobraParametrizada(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)
    angulo_dobra_graus: float | None = None
    raio_interno_mm: float | None = None
    evidencia: str = ''
    direcao: Literal['cima', 'baixo'] | None = None
    fator_k: float | None = None
    ferramenta: str | None = None
    evidencia_fator_k: str = ''


class GeometriaPlanificacao(GeometriaChapa):
    dobras: list[DobraParametrizada] = Field(default_factory=list)


class PlanificacaoRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)
    geometria: GeometriaPlanificacao
    espessura_mm: float = Field(gt=0, le=100)
    material: str | None = Field(default=None, max_length=120)
    ferramenta: str | None = Field(default=None, max_length=120)
    tabela_dobra: TabelaDobra | None = None
    usar_tabela_cadastrada: bool = True
    cotagem_dobras_opostas_confirmada: bool = False
    recortes_furos: list[RecorteFuroBlank] = Field(default_factory=list, max_length=50)

    @field_validator('tabela_dobra')
    @classmethod
    def _limitar_tabela_inline(cls, v: TabelaDobra | None) -> TabelaDobra | None:
        if v is not None and len(v.condicoes) > MAX_CONDICOES_TABELA_INLINE:
            raise ValueError(
                f'tabela_dobra inline aceita no máximo {MAX_CONDICOES_TABELA_INLINE} condições; '
                'utilize o cadastro persistente para tabelas maiores.'
            )
        return v

class RevisaoPlanificacaoComercial(Estrito):
    """Dados de entrada da revisão humana, não resultados de cálculo do navegador."""
    pedido: PlanificacaoRequest
    recortes_completos: bool
    fingerprint_planificacao: str = Field(pattern=r'^[a-f0-9]{64}$')
    confirmado: Literal[True]

    @model_validator(mode='after')
    def validar_revisao(self):
        if self.pedido.tabela_dobra is not None:
            raise ValueError('Use calibração cadastrada ou K documentado por dobra para orçamento.')
        if self.pedido.recortes_furos and not self.recortes_completos:
            raise ValueError('Confirme todos os recortes antes de integrar ao orçamento.')
        return self


def avaliar_blank(
    g,
    espessura,
    *,
    tabela_dobra=None,
    material=None,
    ferramenta=None,
    cotagem_dobras_opostas_confirmada: bool = False,
    recortes_furos=None,
):
    """Não confunde cota final com dimensão de corte. Sem K presumido.

    Suporta:
    - cota explícita do blank;
    - desenvolvimento por trechos entre tangências (1..20 dobras);
    - desenvolvimento por abas externas até vértices virtuais (1 dobra ou múltiplas dobras com N+1 segmentos);
    - tabela de dobra calibrada por material, espessura, raio e ferramenta (sem interpolar nem presumir K);
    - recortes/furos confirmados no blank com verificação de proximidade à linha de dobra.
    """
    import math
    from app.calculo.planificacao import (
        avaliar_recortes_blank,
        calcular_linhas_dobra,
        calcular_trechos_abas_externas,
        resolver_parametros_dobra,
    )

    if g is None:
        return {'status':'pendente','motivo':'Tipo de geometria e blank não confirmados.'}
    if g.tipo not in ('plana','dobrada') or g.blank_retangular is not True:
        return {'status':'pendente','motivo':'Contorno não retangular, conjunto ou geometria desconhecida exige análise própria.'}
    if positivo(g.largura_blank_mm) and positivo(g.comprimento_blank_mm) and g.evidencia_blank.strip():
        res = {'status':'conferir','origem':'cota_explicita','largura_mm':g.largura_blank_mm,
               'comprimento_mm':g.comprimento_blank_mm,'evidencia':g.evidencia_blank}
        if recortes_furos and positivo(espessura):
            rec_info, rec_err = avaliar_recortes_blank(g.largura_blank_mm, g.comprimento_blank_mm, espessura, [], recortes_furos)
            if rec_err:
                return {'status':'pendente','motivo':rec_err}
            res.update(rec_info)
        return res
    if g.tipo!='dobrada' or g.perfil_simples is not True:
        return {'status':'pendente','motivo':'Dimensões planificadas explícitas não disponíveis.'}
    if not positivo(espessura) or not positivo(g.largura_constante_mm) or not g.evidencia_blank.strip():
        return {'status':'pendente','motivo':'Espessura, largura constante ou evidência da seção pendente.'}
    if not g.dobras or len(g.dobras)>20:
        return {'status':'pendente','motivo':'Confirme todas as dobras da seção.'}

    dobras_resolvidas, err_dobra = resolver_parametros_dobra(
        g.dobras,
        espessura,
        g.fator_k,
        g.evidencia_fator_k,
        tabela_dobra=tabela_dobra,
        material=material,
        ferramenta=ferramenta,
    )
    if err_dobra or not dobras_resolvidas:
        return {'status':'pendente','motivo':err_dobra or 'Parâmetros de dobra pendentes.'}

    trechos = g.trechos_tangentes_mm
    if trechos and (len(trechos)!=len(g.dobras)+1 or any(v<0 or not math.isfinite(v) for v in trechos)):
        return {'status':'pendente','motivo':'Confirme todos os trechos retos entre tangências.'}

    arcos = [d['arco_neutro_mm'] for d in dobras_resolvidas]
    origem = 'desenvolvimento_tangente'
    detalhes = {}
    if g.abas_externas_mm:
        if not g.evidencia_abas_externas.strip():
            return {'status':'pendente','motivo':'Cotas externas exigem evidência explícita das abas até os vértices virtuais.'}
        calculados, err_abas = calcular_trechos_abas_externas(
            g.abas_externas_mm,
            dobras_resolvidas,
            cotagem_dobras_opostas_confirmada=cotagem_dobras_opostas_confirmada,
        )
        if err_abas or calculados is None:
            return {'status':'pendente','motivo':err_abas or 'Abas externas inválidas.'}
        if trechos and any(not math.isclose(a,b,rel_tol=0,abs_tol=1e-6) for a,b in zip(trechos,calculados)):
            return {'status':'pendente','motivo':'Cotas externas e trechos tangentes divergentes; confirme a seção.'}
        trechos = calculados
        origem = 'desenvolvimento_abas_externas' if len(dobras_resolvidas) == 1 else 'desenvolvimento_multiplas_abas_externas'
        detalhes = {
            'recuos_externos_mm': [d['recuo_externo_mm'] for d in dobras_resolvidas],
            'deducoes_dobra_mm': [d['deducao_dobra_mm'] for d in dobras_resolvidas],
            'evidencia_abas_externas': g.evidencia_abas_externas,
        }
        if len(dobras_resolvidas) == 1:
            detalhes['recuo_externo_mm'] = dobras_resolvidas[0]['recuo_externo_mm']
            detalhes['deducao_dobra_mm'] = dobras_resolvidas[0]['deducao_dobra_mm']
    if not trechos:
        return {'status':'pendente','motivo':'Confirme todos os trechos retos entre tangências ou as abas externas até os vértices virtuais.'}
    comprimento=sum(trechos)+sum(arcos)
    if not positivo(comprimento) or not math.isfinite(comprimento):
        return {'status':'pendente','motivo':'Comprimento desenvolvido inválido.'}

    linhas_dobra = calcular_linhas_dobra(trechos, dobras_resolvidas)
    k_principal = dobras_resolvidas[0]['fator_k']
    ev_k_principal = dobras_resolvidas[0]['evidencia_fator_k']
    res = {
        'status':'conferir',
        'origem':origem,
        'largura_mm':g.largura_constante_mm,
        'comprimento_mm':comprimento,
        'fator_k':k_principal,
        'arcos_neutros_mm':arcos,
        'trechos_retos_mm':trechos,
        'linhas_dobra_mm':linhas_dobra,
        'dobras_resolvidas':dobras_resolvidas,
        'evidencia':g.evidencia_blank,
        'evidencia_fator_k':ev_k_principal,
        **detalhes,
    }
    if recortes_furos:
        rec_info, rec_err = avaliar_recortes_blank(g.largura_constante_mm, comprimento, espessura, dobras_resolvidas, recortes_furos)
        if rec_err:
            return {'status':'pendente','motivo':rec_err}
        res.update(rec_info)
    return res


class Desenho(Estrito):
    arquivo_id: str
    codigo: str | None
    revisao: str | None
    descricao: str | None
    material: str | None
    espessura_mm: float | None
    largura_mm: float | None
    comprimento_mm: float | None
    evidencia: str
    observacoes: list[str]
    roteiro: list[SugestaoOperacao] = Field(default_factory=list)
    geometria: GeometriaChapa | None = None
    sugestao_contorno: SugestaoContorno | None = None


class Extracao(Estrito):
    pedidos: list[Pedido]
    desenhos: list[Desenho]
    pendencias: list[str]


def norm(s):
    return unicodedata.normalize('NFC', s or '').strip().upper()


def material_norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', norm(s)) if not unicodedata.combining(c))


def positivo(v):
    return v is not None and v > 0


def conferir(
    extracao: Extracao,
    arquivos: dict[str, str],
    *,
    somente_desenhos: bool = False,
    tabela_dobra=None,
    hashes_arquivos=None,
):
    """Desenho prevalece como candidato; nenhuma divergência é aprovada."""
    geral = list(extracao.pendencias)
    vistos = {d.arquivo_id for d in extracao.desenhos}
    for a in arquivos.keys() - vistos:
        geral.append(f'Arquivo sem extração: {arquivos[a]}')
    for a in vistos - arquivos.keys():
        geral.append('Referência de arquivo inválida na extração.')
    desenhos = [d for d in extracao.desenhos if d.arquivo_id in arquivos]
    # No modo sem pedido, o desenho identifica candidatos, jamais a quantidade
    # comercial. Descartamos pedidos inferidos pelo provedor neste modo.
    pedidos = extracao.pedidos
    if somente_desenhos:
        pedidos = []
        codigos_vistos = set()
        for d in desenhos:
            codigo = norm(d.codigo)
            if not codigo:
                geral.append(f'Código não identificado no desenho: {arquivos[d.arquivo_id]}.')
                continue
            if codigo in codigos_vistos:
                continue
            codigos_vistos.add(codigo)
            pedidos.append(Pedido(codigo=d.codigo, quantidade=None, material=None,
                                  espessura_mm=None, evidencia=d.evidencia))
    itens = []
    for p in pedidos:
        problemas = []
        codigo = norm(p.codigo)
        if not codigo or not p.evidencia.strip():
            problemas.append('Código ou evidência da solicitação ausente.')
        if not somente_desenhos and not positivo(p.quantidade):
            problemas.append('Quantidade comercial ausente ou inválida.')
        if sum(norm(x.codigo) == codigo for x in pedidos) > 1:
            problemas.append('Código repetido na solicitação; confirmar quantidades.')
        ds = [d for d in desenhos if codigo and norm(d.codigo) == codigo]
        d = ds[0] if len(ds) == 1 else None
        if d is None:
            problemas.append('Desenho correspondente ausente ou múltiplo; confirmar revisão e correspondência.')
        else:
            if not d.evidencia.strip(): problemas.append('Evidência do desenho ausente.')
            if not norm(d.material): problemas.append('Material não confirmado no desenho.')
            if p.material and material_norm(p.material) != material_norm(d.material):
                problemas.append('Divergência de material: lista x desenho.')
            if p.espessura_mm is not None and p.espessura_mm != d.espessura_mm:
                problemas.append('Divergência de espessura: lista x desenho.')
            if not positivo(d.espessura_mm): problemas.append('Espessura não confirmada no desenho (ou não aplicável; revisar).')
            if not positivo(d.largura_mm) or not positivo(d.comprimento_mm):
                problemas.append('Dimensões não confirmadas no desenho.')
            problemas.extend(d.observacoes)
        desenho_dict = d.model_dump() if d else None
        if desenho_dict is not None:
            desenho_dict['sugestao_contorno'] = revisar_sugestao(
                d, arquivo_sha256=(hashes_arquivos or {}).get(d.arquivo_id))
        itens.append({'codigo': p.codigo, 'quantidade': p.quantidade, 'pedido': p.model_dump(),
                      'desenho': desenho_dict,
                      'blank': avaliar_blank(
                          d.geometria,
                          d.espessura_mm,
                          tabela_dobra=tabela_dobra,
                          material=d.material,
                      ) if d else None,
                      'arquivo': arquivos[d.arquivo_id] if d else None,
                      'pendencias': problemas, 'status': 'bloqueado' if problemas else
                      ('quantidade_pendente' if somente_desenhos else 'revisar_extracao')})
    codigos = {norm(p.codigo) for p in pedidos if norm(p.codigo)}
    for d in desenhos:
        if norm(d.codigo) not in codigos and not (somente_desenhos and not norm(d.codigo)):
            geral.append(f'Desenho sem pedido correspondente: {arquivos[d.arquivo_id]} ({d.codigo or "sem código"}).')
    if not itens: geral.append('Nenhum item comercial identificado.')
    return {'itens': itens, 'pendencias': geral, 'liberado_para_orcamento': False,
            'somente_desenhos': somente_desenhos,
            'desenhos': [d.model_dump() | {'sugestao_contorno': revisar_sugestao(
                d, arquivo_sha256=(hashes_arquivos or {}).get(d.arquivo_id))} for d in desenhos]}


class ChapaValidada(Estrito):
    """Uma chapa física já alocada por geometria validada, não uma peça isolada."""
    area_chapa_mm2: float = Field(gt=0)
    area_consumida_mm2: float = Field(gt=0)
    custo_aquisicao: float = Field(ge=0)
    retalho: Literal['reutilizavel', 'sem_aproveitamento', 'indefinido']
    politica_reutilizavel: Literal['proporcional', 'integral'] | None = None


def custo_chapa(chapa: ChapaValidada):
    area, consumo, custo = map(lambda v: Decimal(str(v)), (chapa.area_chapa_mm2, chapa.area_consumida_mm2, chapa.custo_aquisicao))
    if consumo > area:
        raise ValueError('Consumo superior à área física da chapa.')
    fracao = consumo / area
    if fracao == 1 or chapa.retalho == 'sem_aproveitamento':
        return {'modo': 'integral', 'custo': custo, 'aproveitamento': fracao}
    if chapa.retalho == 'reutilizavel' and chapa.politica_reutilizavel:
        integral = chapa.politica_reutilizavel == 'integral'
        return {'modo': chapa.politica_reutilizavel, 'custo': custo if integral else custo * fracao, 'aproveitamento': fracao}
    return {'modo': 'revisar', 'custo': None, 'aproveitamento': fracao}
