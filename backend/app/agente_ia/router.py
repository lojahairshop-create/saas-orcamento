"""Fase 1: pré-análise protegida e somente leitura; sem criação de orçamento."""
import os
from pathlib import PurePath
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from app.auth.dependencies import get_current_user
from .provedor import extrair
from .regras import conferir

router = APIRouter()
MAX_TOTAL = 12 * 1024 * 1024
MAX_FILES = 8


@router.post('/analisar')
async def analisar(solicitacao: str = Form(...), autorizacao: bool = Form(False),
                   arquivos: list[UploadFile] = File(...), user: dict = Depends(get_current_user)):
    try:
        if os.getenv('AGENTE_IA_HABILITADO', '').lower() != 'true':
            raise HTTPException(503, 'Agente IA desabilitado.')
        chave, modelo = os.getenv('OPENAI_API_KEY'), os.getenv('AGENTE_IA_MODELO')
        if not chave or not modelo: raise HTTPException(503, 'Provedor IA não configurado.')
        if not autorizacao: raise HTTPException(400, 'Confirme a autorização para processar documentos no provedor externo.')
        if not solicitacao.strip() or len(solicitacao) > 20000: raise HTTPException(400, 'Informe uma solicitação de até 20.000 caracteres.')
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
            return conferir(resultado, {aid: nome for aid, nome, _ in documentos})
        except Exception:
            # Não expor corpo da resposta, documentos ou segredos do provedor.
            raise HTTPException(502, 'Não foi possível concluir a extração. Nenhum orçamento foi criado.') from None
    finally:
        for arq in arquivos: await arq.close()
