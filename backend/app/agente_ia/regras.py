"""Núcleo de conferência e política de chapa, independente de IA e banco."""
from decimal import Decimal
from typing import Literal
import unicodedata
from pydantic import BaseModel, ConfigDict, Field
from .roteiro import SugestaoOperacao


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


def avaliar_blank(g, espessura):
    """Não confunde cota final com dimensão de corte. Sem K presumido."""
    import math
    if g is None:
        return {'status':'pendente','motivo':'Tipo de geometria e blank não confirmados.'}
    if g.tipo not in ('plana','dobrada') or g.blank_retangular is not True:
        return {'status':'pendente','motivo':'Contorno não retangular, conjunto ou geometria desconhecida exige análise própria.'}
    if positivo(g.largura_blank_mm) and positivo(g.comprimento_blank_mm) and g.evidencia_blank.strip():
        return {'status':'conferir','origem':'cota_explicita','largura_mm':g.largura_blank_mm,
                'comprimento_mm':g.comprimento_blank_mm,'evidencia':g.evidencia_blank}
    if g.tipo!='dobrada' or g.perfil_simples is not True:
        return {'status':'pendente','motivo':'Dimensões planificadas explícitas não disponíveis.'}
    if not positivo(espessura) or not positivo(g.largura_constante_mm) or not g.evidencia_blank.strip():
        return {'status':'pendente','motivo':'Espessura, largura constante ou evidência da seção pendente.'}
    if g.fator_k is None or not 0<=g.fator_k<=0.5 or not g.evidencia_fator_k.strip():
        return {'status':'pendente','motivo':'Fator K documentado para material, raio e ferramenta necessário; não será presumido.'}
    if not g.dobras or len(g.dobras)>20:
        return {'status':'pendente','motivo':'Confirme todas as dobras da seção.'}
    trechos = g.trechos_tangentes_mm
    if trechos and (len(trechos)!=len(g.dobras)+1 or any(v<0 or not math.isfinite(v) for v in trechos)):
        return {'status':'pendente','motivo':'Confirme todos os trechos retos entre tangências.'}
    arcos=[]
    for d in g.dobras:
        a,ri=d.angulo_dobra_graus,d.raio_interno_mm
        if a is None or not 0<a<180 or ri is None or ri<0 or not d.evidencia.strip():
            return {'status':'pendente','motivo':'Ângulo de dobra, raio interno ou evidência ausente.'}
        arcos.append(math.radians(a)*(ri+g.fator_k*espessura))
    origem = 'desenvolvimento_tangente'
    detalhes = {}
    if g.abas_externas_mm:
        if len(g.dobras)!=1 or len(g.abas_externas_mm)!=2 or not g.evidencia_abas_externas.strip() or any(not positivo(v) or not math.isfinite(v) for v in g.abas_externas_mm):
            return {'status':'pendente','motivo':'Cotas externas somente para uma dobra, com duas abas até o vértice virtual e evidência.'}
        d = g.dobras[0]
        recuo = (d.raio_interno_mm+espessura)*math.tan(math.radians(d.angulo_dobra_graus)/2)
        calculados = [v-recuo for v in g.abas_externas_mm]
        if not math.isfinite(recuo) or any(v<0 for v in calculados):
            return {'status':'pendente','motivo':'Abas externas incompatíveis com raio, espessura e ângulo.'}
        if trechos and any(not math.isclose(a,b,rel_tol=0,abs_tol=1e-6) for a,b in zip(trechos,calculados)):
            return {'status':'pendente','motivo':'Cotas externas e trechos tangentes divergentes; confirme a seção.'}
        trechos = calculados
        origem = 'desenvolvimento_abas_externas'
        detalhes = {'recuo_externo_mm':recuo, 'deducao_dobra_mm':2*recuo-arcos[0],
                    'evidencia_abas_externas':g.evidencia_abas_externas}
    if not trechos:
        return {'status':'pendente','motivo':'Confirme todos os trechos retos entre tangências ou as duas abas externas de uma única dobra.'}
    comprimento=sum(trechos)+sum(arcos)
    if not positivo(comprimento) or not math.isfinite(comprimento):
        return {'status':'pendente','motivo':'Comprimento desenvolvido inválido.'}
    return {'status':'conferir','origem':origem,'largura_mm':g.largura_constante_mm,
            'comprimento_mm':comprimento,'fator_k':g.fator_k,'arcos_neutros_mm':arcos,
            'evidencia':g.evidencia_blank,'evidencia_fator_k':g.evidencia_fator_k,
            **detalhes}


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


def conferir(extracao: Extracao, arquivos: dict[str, str], *, somente_desenhos: bool = False):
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
        itens.append({'codigo': p.codigo, 'quantidade': p.quantidade, 'pedido': p.model_dump(),
                      'desenho': d.model_dump() if d else None,
                      'blank': avaliar_blank(d.geometria,d.espessura_mm) if d else None,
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
            'desenhos': [d.model_dump() for d in desenhos]}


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
