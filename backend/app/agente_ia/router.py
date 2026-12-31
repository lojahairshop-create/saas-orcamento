"""Fase 1: pré-análise protegida e somente leitura; sem criação de orçamento."""
import io
import os
import hashlib
import json
import zipfile
from pathlib import PurePath
from uuid import UUID
from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from app.auth.dependencies import get_current_user
from app.configuracoes.dobras_store import ParametrosDobraStore
from pydantic import BaseModel, Field
from .provedor import extrair
from .qualidade_orcamentista import VERSAO_POLITICA
from .provedor_local_cfg import (
    CATALOGO_MODELOS_OPENAI,
    MODELO_PADRAO,
    ambiente_local_homologacao,
    mascarar_chave,
    obter_credencial_openai,
    remover_credencial_local,
    salvar_credencial_local,
)
from .regras import conferir, positivo
from .memoria import Correcao
from .memoria_store import MemoriaStore

router = APIRouter()
MAX_TOTAL = 24 * 1024 * 1024
MAX_FILES = 20
MAX_TOTAL_LOCAL = 30 * 1024 * 1024
MAX_FILES_LOCAL = 30
MAX_ZIP_ENTRIES = 120


def _extrair_pdfs_de_zip(zip_bytes: bytes, *, max_files: int, max_total: int, total_atual: int, qtd_atual: int):
    documentos_zip, ignorados = [], []
    total = total_atual
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise HTTPException(400, 'Arquivo ZIP inválido ou corrompido.') from None
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise HTTPException(400, f'O arquivo ZIP contém mais de {MAX_ZIP_ENTRIES} entradas. Reduza o pacote.')
        for info in infos:
            if info.is_dir():
                continue
            caminho = info.filename.replace('\\', '/')
            partes = [p for p in caminho.split('/') if p]
            if not partes or any(p in ('..', '.') for p in partes) or caminho.startswith('/'):
                raise HTTPException(400, 'Arquivo ZIP contém caminho inválido.')
            if partes[0] == '__MACOSX' or partes[-1].startswith('._') or partes[-1].startswith('.'):
                continue
            nome = PurePath(partes[-1]).name
            if not nome.lower().endswith('.pdf'):
                ignorados.append(nome)
                continue
            if len(nome) > 180:
                raise HTTPException(400, f'Nome de arquivo muito longo no ZIP: {nome[:40]}...')
            if info.flag_bits & 0x1:
                raise HTTPException(400, f'O arquivo "{nome}" dentro do ZIP está protegido por senha.')
            if qtd_atual + len(documentos_zip) >= max_files:
                raise HTTPException(400, f'Limite de até {max_files} PDFs por lote excedido.')
            restante = max_total - total
            if info.file_size > restante:
                raise HTTPException(413, f'Limite total descompactado de {max_total // (1024 * 1024)} MiB excedido.')
            with zf.open(info, 'r') as membro:
                dados = membro.read(restante + 1)
            total += len(dados)
            if total > max_total:
                raise HTTPException(413, f'Limite total descompactado de {max_total // (1024 * 1024)} MiB excedido.')
            if not dados.startswith(b'%PDF-'):
                raise HTTPException(400, f'Arquivo "{nome}" dentro do ZIP não é um PDF válido.')
            documentos_zip.append((nome, dados))
    if not documentos_zip:
        raise HTTPException(400, 'Nenhum arquivo PDF encontrado dentro da pasta ZIP.')
    return documentos_zip, ignorados, total


async def _ler_pdfs(arquivos, *, max_files: int = MAX_FILES, max_total: int = MAX_TOTAL):
    if not arquivos:
        raise HTTPException(400, f'Anexe de 1 a {max_files} PDFs ou uma pasta ZIP com desenhos PDF.')
    if len(arquivos) > max_files:
        raise HTTPException(400, f'Anexe de 1 a {max_files} PDFs (ou envie uma pasta ZIP com até {max_files} PDFs).')
    documentos, ignorados, total = [], [], 0
    for arq in arquivos:
        nome = PurePath((arq.filename or '').replace('\\', '/')).name
        lower = nome.lower()
        if not (lower.endswith('.pdf') or lower.endswith('.zip')) or len(nome) > 180:
            raise HTTPException(400, 'Nesta fase são aceitos arquivos PDF ou pastas compactadas (.zip) contendo PDFs.')
        if lower.endswith('.zip'):
            zip_bytes = await arq.read(max_total + 1)
            if len(zip_bytes) > max_total:
                raise HTTPException(413, f'Arquivo ZIP excede o limite de {max_total // (1024 * 1024)} MiB.')
            extraidos, ign, total = _extrair_pdfs_de_zip(
                zip_bytes,
                max_files=max_files,
                max_total=max_total,
                total_atual=total,
                qtd_atual=len(documentos),
            )
            ignorados.extend(ign)
            for pdf_nome, pdf_dados in extraidos:
                documentos.append((f'A{len(documentos) + 1}', pdf_nome, pdf_dados))
        else:
            if len(documentos) >= max_files:
                raise HTTPException(400, f'Limite de até {max_files} PDFs por lote excedido.')
            dados = await arq.read(max_total - total + 1)
            total += len(dados)
            if total > max_total:
                raise HTTPException(413, f'Limite total de {max_total // (1024 * 1024)} MiB excedido.')
            if not dados.startswith(b'%PDF-'):
                raise HTTPException(400, 'Arquivo não reconhecido como PDF.')
            documentos.append((f'A{len(documentos) + 1}', nome, dados))
    if not 1 <= len(documentos) <= max_files:
        raise HTTPException(400, f'Anexe de 1 a {max_files} PDFs.')
    return documentos, ignorados


class ConfigurarProvedorLocalPayload(BaseModel):
    api_key: str | None = Field(default=None, max_length=300)
    modelo: str = Field(default=MODELO_PADRAO, max_length=40)


class PromptMestrePayload(BaseModel):
    prompt: str = Field(default="", max_length=30000)


@router.get('/prompt-mestre')
def get_prompt_mestre(user: dict = Depends(get_current_user)):
    """Retorna o prompt mestre FF Caldeiraria atual do operador (e o padrão original)."""
    from .chat_orcamentista import PROMPT_MESTRE_FF_CALDEIRARIA, obter_prompt_mestre_usuario
    atual = obter_prompt_mestre_usuario(user["id"])
    return {**atual, "padrao": PROMPT_MESTRE_FF_CALDEIRARIA}


@router.put('/prompt-mestre')
def put_prompt_mestre(payload: PromptMestrePayload, user: dict = Depends(get_current_user)):
    """Salva ou restaura (se vazio) o prompt mestre FF Caldeiraria do operador."""
    from .chat_orcamentista import PROMPT_MESTRE_FF_CALDEIRARIA, salvar_prompt_mestre_usuario
    try:
        salvo = salvar_prompt_mestre_usuario(user["id"], payload.prompt)
        return {**salvo, "padrao": PROMPT_MESTRE_FF_CALDEIRARIA}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post('/chat-orcamento')
async def chat_orcamentista_ff(
    mensagem: str = Form(""),
    historico_json: str = Form("[]"),
    estado_orcamento_json: str = Form(""),
    orcamento_id: str = Form(""),
    cliente_nome: str = Form(""),
    prompt_mestre: str = Form(""),
    arquivos: list[UploadFile] = File(default=[]),
    user: dict = Depends(get_current_user),
):
    """Chat estilo ChatGPT: recebe texto, PDFs, ZIP e prints/imagens, pesquisa preços na web, calcula e gera o Orçamento Oficial."""
    import httpx
    from .chat_orcamentista import (
        _montar_conteudo_usuario,
        _montar_contexto_sistema,
        consolidar_calculo_ff,
        executar_chat_openai,
        ler_anexos_chat,
        obter_prompt_mestre_usuario,
    )
    from app.orcamentos.schemas import OrcamentoCreate, OrcamentoUpdate
    from app.orcamentos import service as orc_service

    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        chave, modelo, _ = obter_credencial_openai()
        if not chave or not modelo:
            raise HTTPException(503, 'Provedor de IA não configurado. Acesse Configurações → IA & Prompt para configurar a credencial.')
        if len(mensagem) > 30000:
            raise HTTPException(400, 'Mensagem muito longa (máximo 30.000 caracteres).')

        try:
            historico = json.loads(historico_json) if historico_json.strip() else []
            if not isinstance(historico, list):
                historico = []
        except Exception:
            historico = []

        estado_atual = None
        if estado_orcamento_json.strip():
            try:
                parsed_est = json.loads(estado_orcamento_json)
                if isinstance(parsed_est, dict):
                    estado_atual = parsed_est
            except Exception:
                estado_atual = None

        try:
            anexos, ignorados = await ler_anexos_chat(arquivos)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

        if not mensagem.strip() and not anexos:
            raise HTTPException(400, 'Envie uma mensagem, lista de peças, print ou anexe os desenhos PDF/ZIP.')

        prompt_efetivo = (prompt_mestre or "").strip()
        if not prompt_efetivo:
            prompt_efetivo = obter_prompt_mestre_usuario(user["id"])["prompt"]

        cat = await run_in_threadpool(carregar_catalogo, user["id"])
        orientacoes = []
        if memoria_habilitada():
            try:
                orientacoes = await run_in_threadpool(lambda: MemoriaStore(user["id"]).listar_orientacoes_ativas())
            except Exception:
                raise HTTPException(503, 'Não foi possível carregar as orientações da sua empresa. Tente novamente; os arquivos não foram enviados à IA.') from None

        instrucoes_sis = _montar_contexto_sistema(prompt_efetivo, cat, orientacoes, estado_atual)
        conteudo_usr = _montar_conteudo_usuario(mensagem, historico, anexos)

        try:
            extracao, usou_web = await executar_chat_openai(
                modelo=modelo,
                chave=chave,
                instrucoes_sistema=instrucoes_sis,
                conteudo_usuario=conteudo_usr,
            )
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code in (401, 403):
                raise HTTPException(422, 'Credencial do provedor de IA inválida ou sem permissão. Verifique em Configurações → IA & Prompt.') from None
            if code == 429:
                raise HTTPException(429, 'Limite ou créditos da conta OpenAI excedidos (HTTP 429). Confira o saldo na OpenAI.') from None
            raise HTTPException(502, f'Erro na comunicação com a OpenAI (HTTP {code}). Tente novamente.') from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except Exception:
            raise HTTPException(502, 'Falha temporária ao consultar a OpenAI. Tente enviar novamente.') from None

        orc_salvo_resumo = None
        memoria_calculo = None
        novo_estado = estado_atual

        if extracao.gerar_ou_atualizar_orcamento and extracao.itens:
            orc_payload, memoria_calculo = consolidar_calculo_ff(
                extracao,
                cliente_override=cliente_nome.strip() or None,
            )
            novo_estado = {
                "cliente_nome": orc_payload["cliente"]["nome"],
                "parametros": memoria_calculo["parametros"],
                "itens": [it.model_dump() for it in extracao.itens],
            }

            orc_obj = None
            oid = orcamento_id.strip()
            if oid:
                try:
                    atual_db = await orc_service.get_orcamento(oid, user["id"])
                    if atual_db and str(atual_db.status) in ("rascunho", "StatusOrcamento.RASCUNHO"):
                        if atual_db.observacoes and atual_db.observacoes.strip():
                            orc_payload["observacoes"] = atual_db.observacoes
                        orc_obj = await orc_service.update_orcamento(
                            oid,
                            OrcamentoUpdate(**orc_payload),
                            user["id"],
                        )
                except Exception:
                    orc_obj = None

            if orc_obj is None:
                orc_obj = await orc_service.create_orcamento(
                    OrcamentoCreate(**orc_payload),
                    user["id"],
                )

            orc_salvo_resumo = {
                "id": orc_obj.id,
                "numero": orc_obj.numero,
                "updated_at": getattr(orc_obj, "updated_at", None),
                "status": orc_obj.status,
                "cliente_nome": orc_obj.cliente.nome,
                "total_preco": round(float(orc_obj.total_preco), 2),
                "total_nf": round(float(orc_obj.total_nf), 2),
            }

        return {
            "resposta_chat": extracao.resposta_chat,
            "usou_pesquisa_web": usou_web,
            "memoria_calculo": memoria_calculo,
            "estado_orcamento": novo_estado,
            "orcamento": orc_salvo_resumo,
            "anexos_processados": [a["nome"] for a in anexos],
            "arquivos_ignorados": ignorados[:20],
        }
    finally:
        for arq in arquivos:
            await arq.close()


@router.get('/status')
def status_agente(user: dict = Depends(get_current_user)):
    """Informa se a IA externa (OpenAI) e o OCR local estão disponíveis no servidor."""
    habilitado = os.getenv('AGENTE_IA_HABILITADO', '').lower() == 'true'
    chave, modelo, origem = obter_credencial_openai()
    from app.engenharia.pdf_leitura import _idiomas_ocr
    binario, idioma = _idiomas_ocr()
    return {
        'habilitado': habilitado,
        'openai_configurada': bool(chave and modelo),
        'modelo': modelo,
        'chave_mascarada': mascarar_chave(chave) if chave else None,
        'origem_credencial': origem,
        'permite_configurar_local': ambiente_local_homologacao(),
        'modelos_disponiveis': CATALOGO_MODELOS_OPENAI,
        'ocr_disponivel': bool(binario and idioma),
        'idioma_ocr': idioma,
        'politica_orcamentista': VERSAO_POLITICA,
    }


@router.post('/configurar-provedor-local')
def configurar_provedor_local_endpoint(
    payload: ConfigurarProvedorLocalPayload,
    user: dict = Depends(get_current_user),
):
    """Grava a chave OpenAI apenas no diretório local do usuário (fora do Git), exclusivo de homologação local."""
    if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
        raise HTTPException(503, 'Agente IA desabilitado.')
    try:
        return salvar_credencial_local(payload.api_key, payload.modelo)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.delete('/configurar-provedor-local')
def remover_provedor_local_endpoint(user: dict = Depends(get_current_user)):
    """Remove a chave OpenAI gravada localmente."""
    try:
        return remover_credencial_local()
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None


@router.get('/modelos-conta')
async def listar_modelos_conta_openai(user: dict = Depends(get_current_user)):
    """Consulta os modelos efetivamente liberados na conta OpenAI configurada no servidor (sem expor a chave)."""
    import httpx
    if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
        raise HTTPException(503, 'Agente IA desabilitado.')
    chave, modelo_atual, _ = obter_credencial_openai()
    if not chave:
        raise HTTPException(400, 'Provedor OpenAI ainda não configurado.')
    excluidos = (
        'audio', 'realtime', 'transcribe', 'tts', 'whisper', 'embedding',
        'moderation', 'dall-e', 'image', 'search', 'sora', 'babbage', 'davinci',
    )
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0)) as client:
            resp = await client.get(
                'https://api.openai.com/v1/models',
                headers={'Authorization': f'Bearer {chave}'},
            )
            if resp.status_code in (401, 403):
                raise HTTPException(422, 'Credencial OpenAI inválida ou sem permissão.')
            resp.raise_for_status()
            dados = resp.json().get('data', [])
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, 'Não foi possível consultar os modelos disponíveis na OpenAI agora.') from None

    ids = sorted(
        {
            str(m.get('id') or '').strip()
            for m in dados
            if isinstance(m, dict)
            and str(m.get('id') or '').strip().lower().startswith(('gpt-6', 'gpt-5', 'gpt-4', 'o3', 'o4'))
            and not any(tok in str(m.get('id') or '').lower() for tok in excluidos)
        },
        reverse=True,
    )
    return {'modelo_atual': modelo_atual, 'modelos': ids}


@router.post('/extrair-orcamento-ia')
async def extrair_orcamento_ia_endpoint(
    arquivos: list[UploadFile] = File(...),
    solicitacao: str = Form(""),
    instrucoes_extras: str = Form(""),
    autorizacao: bool = Form(False),
    user: dict = Depends(get_current_user),
):
    """Lê PDFs/ZIP com OpenAI Vision + miniaturas locais e devolve itens já preenchidos para gerar orçamento em 1 clique."""
    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        chave, modelo, _ = obter_credencial_openai()
        if not chave or not modelo:
            raise HTTPException(503, 'Chave OpenAI ainda não configurada.')
        if not autorizacao:
            raise HTTPException(400, 'Confirme a autorização para leitura dos desenhos via OpenAI.')
        if len(solicitacao) > 20000:
            raise HTTPException(400, 'A solicitação deve ter até 20.000 caracteres.')
        if len(instrucoes_extras) > 4000:
            raise HTTPException(400, 'As instruções adicionais devem ter até 4.000 caracteres.')
        documentos, ignorados = await _ler_pdfs(arquivos, max_files=MAX_FILES, max_total=MAX_TOTAL)
        from .extracao_local import enriquecer_extracao_com_ia, extrair_orcamento_local

        cat = await run_in_threadpool(carregar_catalogo, user["id"])
        base_local = await run_in_threadpool(
            lambda: extrair_orcamento_local(documentos, cat, solicitacao=solicitacao)
        )
        orientacoes = []
        if memoria_habilitada():
            try:
                orientacoes.extend(await run_in_threadpool(lambda: MemoriaStore(user["id"]).listar_orientacoes_ativas()))
            except Exception:
                raise HTTPException(503, 'Não foi possível carregar as orientações da sua empresa. Tente novamente; os arquivos não foram enviados à IA.') from None
        if instrucoes_extras.strip():
            orientacoes.append({'titulo': 'Instrução desta análise', 'categoria': 'outro', 'instrucao': instrucoes_extras.strip()})

        try:
            extracao_ia = (
                await extrair(modelo, chave, solicitacao, documentos, orientacoes_operador=orientacoes)
                if orientacoes
                else await extrair(modelo, chave, solicitacao, documentos)
            )
        except Exception as exc:
            import httpx
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (401, 403):
                raise HTTPException(422, 'Credencial do provedor de IA inválida ou sem permissão. Verifique em Configurações → IA & Prompt.') from None
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                raise HTTPException(429, 'Limite/créditos da conta OpenAI excedidos (HTTP 429). Confira o saldo na OpenAI.') from None
            raise HTTPException(502, 'Falha na leitura visual da OpenAI. Verifique sua conexão ou chave.') from None

        tabela_dobra = None
        desenhos_dobra = [d for d in extracao_ia.desenhos if _precisa_tabela_dobra(d.geometria)]
        if desenhos_dobra:
            materiais_dobra = sorted({d.material for d in desenhos_dobra if d.material and d.material.strip()})
            if materiais_dobra:
                try:
                    tabela_dobra = await run_in_threadpool(
                        lambda: carregar_tabela_dobra_usuario(user["id"], materiais=materiais_dobra)
                    )
                except Exception:
                    pass

        res = enriquecer_extracao_com_ia(base_local, extracao_ia, cat, tabela_dobra=tabela_dobra)
        if ignorados:
            res['arquivos_ignorados_zip'] = ignorados[:30]
        return res
    finally:
        for arq in arquivos:
            await arq.close()


@router.post('/extrair-orcamento-local')
async def extrair_orcamento_local_endpoint(
    arquivos: list[UploadFile] = File(...),
    solicitacao: str = Form(""),
    user: dict = Depends(get_current_user),
):
    """Lê PDFs/ZIP automaticamente no servidor local (texto + OCR + miniatura) e monta rascunho pronto para calcular."""
    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        if len(solicitacao) > 20000:
            raise HTTPException(400, 'A solicitação deve ter até 20.000 caracteres.')
        documentos, ignorados = await _ler_pdfs(arquivos, max_files=MAX_FILES_LOCAL, max_total=MAX_TOTAL_LOCAL)
        from .extracao_local import extrair_orcamento_local
        try:
            cat = await run_in_threadpool(carregar_catalogo, user["id"])
            res = await run_in_threadpool(lambda: extrair_orcamento_local(documentos, cat, solicitacao=solicitacao))
            if ignorados:
                res['arquivos_ignorados_zip'] = ignorados[:30]
            return res
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
    finally:
        for arq in arquivos:
            await arq.close()


@router.post('/conferir-pdfs')
async def conferir_pdfs(arquivos: list[UploadFile] = File(...), usar_ocr: bool = Form(True),
                        user: dict = Depends(get_current_user)):
    """Conferência local, independente de credencial ou consentimento do provedor."""
    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        documentos, ignorados = await _ler_pdfs(arquivos, max_files=MAX_FILES_LOCAL, max_total=MAX_TOTAL_LOCAL)
        from app.engenharia.pdf_leitura import conferir_pdfs_locais
        try:
            res = await run_in_threadpool(lambda: conferir_pdfs_locais(documentos, usar_ocr=usar_ocr))
            if ignorados:
                res['arquivos_ignorados_zip'] = ignorados[:30]
            return res
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
    finally:
        for arq in arquivos: await arq.close()


@router.post('/conferir-pdf-regiao')
async def conferir_regiao(arquivo: UploadFile = File(...), sha256: str = Form(..., pattern=r"^[a-f0-9]{64}$"),
                           pagina: int = Form(...), regiao: str | None = Form(None),
                           modo: str = Form("texto"), user: dict = Depends(get_current_user)):
    """Prévia visual e OCR ampliado; nenhum envio ao provedor externo."""
    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        documentos, _ = await _ler_pdfs([arquivo], max_files=MAX_FILES_LOCAL, max_total=MAX_TOTAL_LOCAL)
        alvo = next((d[2] for d in documentos if hashlib.sha256(d[2]).hexdigest() == sha256), documentos[0][2])
        from app.engenharia.pdf_leitura import conferir_pdf_regiao
        try:
            if regiao is not None and len(regiao) > 200:
                raise ValueError("Região inválida.")
            coords = json.loads(regiao) if regiao is not None else None
            if regiao is not None and coords is None:
                raise ValueError("Região inválida.")
            return await run_in_threadpool(lambda: conferir_pdf_regiao(
                alvo, sha256, pagina, coords, modo=modo))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    finally:
        await arquivo.close()


@router.post('/analisar')
async def analisar(solicitacao: str = Form(""), autorizacao: bool = Form(False),
                   instrucoes_extras: str = Form(""),
                   arquivos: list[UploadFile] = File(...), user: dict = Depends(get_current_user)):
    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        chave, modelo, _ = obter_credencial_openai()
        if not chave or not modelo: raise HTTPException(503, 'Provedor IA não configurado.')
        if not autorizacao: raise HTTPException(400, 'Confirme a autorização para processar documentos no provedor externo.')
        if len(solicitacao) > 20000: raise HTTPException(400, 'A solicitação deve ter até 20.000 caracteres.')
        if len(instrucoes_extras) > 4000: raise HTTPException(400, 'As instruções adicionais devem ter até 4.000 caracteres.')
        documentos, ignorados = await _ler_pdfs(arquivos, max_files=MAX_FILES, max_total=MAX_TOTAL)
        orientacoes = []
        if memoria_habilitada():
            try:
                orientacoes.extend(await run_in_threadpool(lambda: MemoriaStore(user["id"]).listar_orientacoes_ativas()))
            except Exception:
                raise HTTPException(503, 'Não foi possível carregar as orientações da sua empresa. Tente novamente; os arquivos não foram enviados à IA.') from None
        if instrucoes_extras.strip():
            orientacoes.append({'titulo': 'Instrução desta análise', 'categoria': 'outro', 'instrucao': instrucoes_extras.strip()})
        try:
            resultado = (
                await extrair(modelo, chave, solicitacao, documentos, orientacoes_operador=orientacoes)
                if orientacoes
                else await extrair(modelo, chave, solicitacao, documentos)
            )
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
                                 tabela_dobra=tabela_dobra,
                                 hashes_arquivos={aid: hashlib.sha256(dados).hexdigest() for aid, _, dados in documentos})
            if pendencia_dobras:
                resposta['pendencias'].append(pendencia_dobras)
            if ignorados:
                resposta['arquivos_ignorados_zip'] = ignorados[:30]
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


def carregar_catalogo(user_id):
    from app.database import get_supabase_service_client
    from app.configuracoes.isolamento import cadastros_da_conta
    db=cadastros_da_conta(get_supabase_service_client(), user_id)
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
        return carregar_catalogo(user["id"])
    except Exception:
        raise HTTPException(503,'Cadastros indisponíveis.') from None


from .catalogo import Simulacao, simular


@router.post('/simular')
def simular_orcamento(pedido: Simulacao, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    try:
        return simular(pedido,carregar_catalogo(user["id"]),resolver_planificacao=lambda p: planificar_peca(p,user))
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
    chave, modelo, _ = obter_credencial_openai()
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
        return await criar(pedido,user['id'],lambda: carregar_catalogo(user['id']),resolver_planificacao=lambda p: planificar_peca(p,user))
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
        estoque_ids = extrair_estoque_ids_chapas(pedido.simulacao.chapas)
        exigir_estoque_contorno(estoque_ids)
        return await criar_contorno(
            pedido,
            user['id'],
            lambda: carregar_catalogo(user["id"]),
            carregar_estoque=lambda sim, _cat: carregar_estoque_contorno(user['id'], extrair_estoque_ids_chapas(sim.chapas)),
        )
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
    extrair_estoque_ids_chapas,
    extrair_estoque_ids_comparacao,
)
from .catalogo import ComparacaoFormatosRetangular, comparar_formatos_retangulares


def exigir_estoque_contorno(estoque_ids: list[str]) -> None:
    if estoque_ids and os.getenv('TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO', '').lower() != 'true':
        raise HTTPException(503, 'Integração comercial com estoque indisponível neste ambiente.')


def carregar_estoque_contorno(user_id: str, estoque_ids: list[str]):
    """Carrega registros de estoque do usuário sob demanda (somente leitura, sem reserva/baixa)."""
    if not estoque_ids:
        return None
    exigir_estoque_contorno(estoque_ids)
    from app.estoque.service import consultar_estoque_por_ids
    return consultar_estoque_por_ids(user_id, estoque_ids)


@router.post('/comparar-formatos')
def comparar_formatos_previa(pedido: ComparacaoFormatosRetangular, user: dict = Depends(get_current_user)):
    exigir_simulacao()
    try:
        return comparar_formatos_retangulares(pedido, carregar_catalogo(user["id"]), resolver_planificacao=lambda p: planificar_peca(p,user))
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
        estoque_ids = extrair_estoque_ids_chapas(pedido.chapas)
        exigir_estoque_contorno(estoque_ids)
        estoque_rows = carregar_estoque_contorno(user['id'], estoque_ids)
        return simular_contorno(pedido, carregar_catalogo(user["id"]), estoque_rows=estoque_rows, user_id=user['id'])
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
        estoque_ids = extrair_estoque_ids_comparacao(pedido)
        exigir_estoque_contorno(estoque_ids)
        estoque_rows = carregar_estoque_contorno(user['id'], estoque_ids)
        return comparar_formatos_economico(pedido, carregar_catalogo(user["id"]), estoque_rows=estoque_rows, user_id=user['id'])
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        raise HTTPException(503, 'Não foi possível comparar economicamente os formatos de contorno.') from None


from typing import Iterable
from app.calculo.planificacao import TabelaDobra
from .regras import DobraParametrizada, GeometriaPlanificacao, PlanificacaoRequest, avaliar_blank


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
    resultado = avaliar_blank(
        pedido.geometria,
        pedido.espessura_mm,
        tabela_dobra=tabela,
        material=pedido.material,
        ferramenta=pedido.ferramenta,
        cotagem_dobras_opostas_confirmada=pedido.cotagem_dobras_opostas_confirmada,
        recortes_furos=pedido.recortes_furos or None,
    )
    if resultado.get('status') == 'conferir':
        try:
            dados = json.dumps({'pedido': pedido.model_dump(mode='json'), 'resultado': resultado},
                               sort_keys=True, ensure_ascii=False, allow_nan=False)
        except ValueError:
            return {'status': 'pendente', 'motivo': 'Dimensões calculadas inválidas.'}
        resultado['fingerprint_planificacao'] = hashlib.sha256(dados.encode()).hexdigest()
    return resultado
