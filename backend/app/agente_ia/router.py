"""Fase 1: pré-análise protegida e somente leitura; sem criação de orçamento."""
import os
from pathlib import PurePath
from uuid import UUID
from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from app.auth.dependencies import get_current_user
from app.configuracoes.dobras_store import ParametrosDobraStore
from .provedor import extrair
from .regras import conferir, positivo
from .memoria import Correcao
from .memoria_store import MemoriaStore

router = APIRouter()
MAX_TOTAL = 12 * 1024 * 1024
MAX_FILES = 8


@router.post('/analisar')
async def analisar(solicitacao: str = Form(""), autorizacao: bool = Form(False),
                   arquivos: list[UploadFile] = File(...), user: dict = Depends(get_current_user)):
    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        chave, modelo = os.getenv('OPENAI_API_KEY'), os.getenv('AGENTE_IA_MODELO')
        if not chave or not modelo: raise HTTPException(503, 'Provedor IA não configurado.')
        if not autorizacao: raise HTTPException(400, 'Confirme a autorização para processar documentos no provedor externo.')
        if len(solicitacao) > 20000: raise HTTPException(400, 'A solicitação deve ter até 20.000 caracteres.')
        if not 1 <= len(arquivos) <= MAX_FILES: raise HTTPException(400, 'Anexe de 1 a 8 PDFs.')
        documentos, total = [], 0
        for i, arq in enumerate(arquivos, 1):
            nome = PurePath((arq.filename or '').replace('\\', '/')).name
            if not nome.lower().endswith('.pdf') or len(nome) > 180: raise HTTPException(400, 'Nesta fase são aceitos somente arquivos PDF.')
            dados = await arq.read(MAX_TOTAL - total + 1)
            total += len(dados)
            if total > MAX_TOTAL: raise HTTPException(413, 'Limite total de 12 MiB excedido.')
            if not dados.startswith(b'%PDF-'): raise HTTPException(400, 'Arquivo não reconhecido como PDF.')
            documentos.append((f'A{i}', nome, dados))
        try:
            resultado = await extrair(modelo, chave, solicitacao, documentos)
            tabela_dobra = None
            pendencia_dobras = None
            desenhos_dobra = [d for d in resultado.desenhos if _precisa_tabela_dobra(d.geometria)]
            if desenhos_dobra:
                materiais_dobra = sorted({d.material for d in desenhos_dobra if d.material and d.material.strip()})
                if materiais_dobra:
                    try:
                        tabela_dobra = await run_in_threadpool(
                            lambda: carregar_tabela_dobra_usuario(user["id"], materiais=materiais_dobra)
                        )
                    except Exception:
                        pendencia_dobras = 'Tabela cadastrada de dobras temporariamente indisponível; parâmetros de dobra não consultados.'
            resposta = conferir(resultado, {aid: nome for aid, nome, _ in documentos},
                                 somente_desenhos=not solicitacao.strip(),
                                 tabela_dobra=tabela_dobra)
            if pendencia_dobras:
                resposta['pendencias'].append(pendencia_dobras)
            if memoria_habilitada():
                try:
                    await run_in_threadpool(lambda: MemoriaStore(user["id"]).anexar_referencias(resposta))
                except Exception:
                    resposta['pendencias'].append('Memória temporariamente indisponível; referências anteriores não consultadas.')
            return resposta
        except Exception:
            # Não expor corpo da resposta, documentos ou segredos do provedor.
            raise HTTPException(502, 'Não foi possível concluir a extração. Nenhum orçamento foi criado.') from None
    finally:
        for arq in arquivos: await arq.close()


def memoria_habilitada():
    return (os.getenv('AGENTE_IA_HABILITADO', '').lower() == 'true'
            and os.getenv('AGENTE_IA_MEMORIA_HABILITADA', '').lower() == 'true')


def exigir_memoria():
    if not memoria_habilitada():
        raise HTTPException(503, 'Memória desabilitada neste ambiente.')


@router.get('/memoria')
def listar_memoria(offset: int = 0, user: dict = Depends(get_current_user)):
    exigir_memoria()
    if not 0 <= offset <= 100000:
        raise HTTPException(400, 'Página inválida.')
    try:
        return MemoriaStore(user['id']).listar(offset=offset)
    except Exception:
        raise HTTPException(503, 'Memória indisponível.') from None


@router.post('/memoria', status_code=201)
def registrar_memoria(correcao: Correcao, user: dict = Depends(get_current_user)):
    exigir_memoria()
    try:
        return MemoriaStore(user['id']).criar(correcao)
    except Exception:
        raise HTTPException(503, 'Não foi possível confirmar o registro da correção.') from None


@router.post('/memoria/{id}/desativar')
def desativar_memoria(id: UUID, user: dict = Depends(get_current_user)):
    exigir_memoria()
    try:
        ok = MemoriaStore(user['id']).desativar(id)
    except Exception:
        raise HTTPException(503, 'Não foi possível desativar a referência.') from None
    if not ok:
        raise HTTPException(404, 'Referência ativa não encontrada.')
    return {'desativado': True}


def exigir_simulacao():
    if not (os.getenv('AGENTE_IA_HABILITADO','').lower()=='true'
            and os.getenv('AGENTE_IA_SIMULACAO_HABILITADA','').lower()=='true'):
        raise HTTPException(503,'Simulação indisponível neste ambiente.')


def carregar_catalogo():
    from app.database import get_supabase_service_client
    db=get_supabase_service_client()
    return {
        'materiais': db.table('materiais').select('id,nome,tipo,preco_kg,densidade').limit(1000).execute().data or [],
        'chapas': db.table('medidas_chapas').select('id,descricao,largura,comprimento').limit(1000).execute().data or [],
        'laser': db.table('parametros_laser').select('id,material,espessura,avanco,peck').limit(1000).execute().data or [],
        'custos': db.table('custos_operacao').select('id,operacao,custo_hora').limit(1000).execute().data or [],
    }


@router.get('/catalogo')
def catalogo(user: dict = Depends(get_current_user)):
    exigir_simulacao()
    try:
        return carregar_catalogo()
    except Exception:
        raise HTTPException(503,'Cadastros indisponíveis.') from None


from .catalogo import Simulacao, simular


@router.post('/simular')
def simular_orcamento(pedido: Simulacao, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    try:
        return simular(pedido,carregar_catalogo())
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        raise HTTPException(503,'Não foi possível calcular a prévia.') from None


from .chat import ChatRequest, conversar


@router.post('/chat')
async def chat_previa(ctx: ChatRequest, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    if os.getenv('AGENTE_IA_CHAT_HABILITADO','').lower()!='true':
        raise HTTPException(503,'Chat indisponível neste ambiente.')
    chave=os.getenv('OPENAI_API_KEY')
    modelo=os.getenv('AGENTE_IA_MODELO')
    if not chave or not modelo:
        raise HTTPException(503,'Provedor não configurado.')
    if not ctx.mensagem.strip() or sum(l.quantidade for l in ctx.linhas)>500 or len({l.codigo for l in ctx.linhas})!=len(ctx.linhas):
        raise HTTPException(422,'Confira a mensagem, códigos e quantidades.')
    try:
        return await conversar(modelo,chave,ctx)
    except ValueError:
        raise HTTPException(422,'Não foi possível validar a proposta. Nenhum dado foi alterado.') from None
    except Exception:
        raise HTTPException(502,'Chat temporariamente indisponível. Nenhum dado foi alterado.') from None


from .rascunho import CriarRascunho, CriarRascunhoContorno, criar, criar_contorno


@router.post('/rascunho', status_code=201)
async def criar_rascunho(pedido: CriarRascunho, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    if os.getenv('AGENTE_IA_RASCUNHO_HABILITADO','').lower()!='true':
        raise HTTPException(503,'Criação de rascunho indisponível neste ambiente.')
    try:
        return await criar(pedido,user['id'],carregar_catalogo)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        raise HTTPException(503,'Não foi possível confirmar a criação. Repita com a mesma solicitação.') from None


@router.post('/rascunho-contorno', status_code=201)
async def criar_rascunho_contorno(pedido: CriarRascunhoContorno, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    if (
        os.getenv('AGENTE_IA_RASCUNHO_HABILITADO', '').lower() != 'true'
        or os.getenv('TRUE_SHAPE_PREVIEW_HABILITADO', '').lower() != 'true'
        or os.getenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', '').lower() != 'true'
    ):
        raise HTTPException(503, 'Criação de rascunho por contorno indisponível neste ambiente.')
    try:
        return await criar_contorno(pedido, user['id'], carregar_catalogo)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        raise HTTPException(503, 'Não foi possível confirmar a criação do orçamento por contorno. Repita com a mesma solicitação.') from None


from .contorno_comercial import (
    SimulacaoContorno,
    simular_contorno,
    ComparacaoFormatosContorno,
    comparar_formatos_economico,
)
from .catalogo import ComparacaoFormatosRetangular, comparar_formatos_retangulares


@router.post('/comparar-formatos')
def comparar_formatos_previa(pedido: ComparacaoFormatosRetangular, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    try:
        return comparar_formatos_retangulares(pedido, carregar_catalogo())
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        raise HTTPException(503, 'Não foi possível comparar formatos.') from None


@router.post('/simular-contorno')
def simular_previa_contorno(pedido: SimulacaoContorno, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    if os.getenv('TRUE_SHAPE_PREVIEW_HABILITADO','').lower()!='true':
        raise HTTPException(503,'Prévia geométrica indisponível.')
    try:
        return simular_contorno(pedido,carregar_catalogo())
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        raise HTTPException(503,'Não foi possível calcular a prévia de contornos.') from None


@router.post('/comparar-formatos-contorno')
def comparar_formatos_previa_contorno(pedido: ComparacaoFormatosContorno, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    if os.getenv('TRUE_SHAPE_PREVIEW_HABILITADO','').lower()!='true':
        raise HTTPException(503,'Prévia geométrica indisponível.')
    try:
        return comparar_formatos_economico(pedido, carregar_catalogo())
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        raise HTTPException(503, 'Não foi possível comparar economicamente os formatos de contorno.') from None


from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Iterable, Literal
from app.calculo.planificacao import RecorteFuroBlank, TabelaDobra
from .regras import GeometriaChapa, avaliar_blank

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


def _precisa_tabela_dobra(g) -> bool:
    if g is None or g.tipo != 'dobrada' or g.blank_retangular is not True or g.perfil_simples is not True:
        return False
    if positivo(g.largura_blank_mm) and positivo(g.comprimento_blank_mm) and g.evidencia_blank.strip():
        return False
    if not g.dobras:
        return False
    if g.fator_k is not None and g.evidencia_fator_k.strip():
        return False
    return any(getattr(d, 'fator_k', None) is None for d in g.dobras)


def carregar_tabela_dobra_usuario(
    user_id: str,
    material: str | None = None,
    espessura_mm: float | None = None,
    materiais: Iterable[str] | None = None,
) -> TabelaDobra:
    return ParametrosDobraStore(user_id).carregar_tabela(
        material=material,
        espessura_mm=espessura_mm,
        materiais=materiais,
    )


@router.post('/planificar')
def planificar_peca(pedido: PlanificacaoRequest, user: dict = Depends(get_current_user)):
    if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
        raise HTTPException(503, 'Agente IA desabilitado.')
    tabela = pedido.tabela_dobra
    if tabela is None and pedido.usar_tabela_cadastrada and _precisa_tabela_dobra(pedido.geometria):
        if pedido.material and pedido.material.strip():
            try:
                tabela = carregar_tabela_dobra_usuario(
                    user['id'],
                    material=pedido.material,
                    espessura_mm=pedido.espessura_mm,
                )
            except Exception:
                return {
                    'status': 'pendente',
                    'motivo': 'Tabela cadastrada de dobras temporariamente indisponível; fator K não será presumido.',
                }
        else:
            tabela = TabelaDobra(condicoes=[])
    return avaliar_blank(
        pedido.geometria,
        pedido.espessura_mm,
        tabela_dobra=tabela,
        material=pedido.material,
        ferramenta=pedido.ferramenta,
        cotagem_dobras_opostas_confirmada=pedido.cotagem_dobras_opostas_confirmada,
        recortes_furos=pedido.recortes_furos or None,
    )
