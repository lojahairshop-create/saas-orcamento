"""
Ponto de entrada da API – FastAPI application factory.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth.router import router as auth_router
from app.orcamentos.router import router as orcamentos_router
from app.configuracoes.router import router as configuracoes_router
from app.dashboard.router import router as dashboard_router
from app.engenharia.router import router as engenharia_router
from app.estoque.router import router as estoque_router
from app.agente_ia.router import router as agente_ia_router
from app.orcamentos.producao import router as producao_router

app = FastAPI(
    title="SaaS Orçamentos Metalúrgicos - API",
    description=(
        "API para gestão de orçamentos metalúrgicos com cálculo automático "
        "de custos, impostos, corte laser e nesting de chapas."
    ),
    version="1.0.0",
)

# ---------------------------------------------------------------------------
# CORS – origens explícitas (local + produção configurável + previews Vercel)
# ---------------------------------------------------------------------------
import os as _os

_cors_env = _os.getenv("CORS_ORIGINS", "")
_allowed_origins = [
    o.strip() for o in _cors_env.split(",") if o.strip()
] or [
    "http://127.0.0.1:3011",
    "http://localhost:3011",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_origin_regex=r"^https://[a-zA-Z0-9-]+\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(auth_router, prefix="/auth", tags=["Autenticação"])
app.include_router(orcamentos_router, prefix="/orcamentos", tags=["Orçamentos"])
app.include_router(configuracoes_router, prefix="/configuracoes", tags=["Configurações"])
app.include_router(dashboard_router, prefix="/dashboard", tags=["Dashboard"])
app.include_router(engenharia_router, prefix="/engenharia", tags=["Engenharia"])
app.include_router(estoque_router, prefix="/estoque", tags=["Estoque"])
app.include_router(agente_ia_router, prefix="/agente-ia", tags=["Agente IA"])
app.include_router(producao_router, prefix="/producao", tags=["Produção"])


# ---------------------------------------------------------------------------
# Health-check
# ---------------------------------------------------------------------------
@app.get("/", tags=["Health"])
async def health_check():
    """Verifica se a API está online."""
    return {"status": "online", "version": "1.0.0"}

@app.get("/config/nesting-status", tags=["Configurações"])
async def nesting_status():
    """Retorna se o backend permite o motor Nesting 2D (Fase 4)."""
    import os
    # Feature flag check with default to false (fail-safe)
    habilitado = os.environ.get("NESTING_2D_HABILITADO", "false").lower() == "true"
    return {"habilitado": habilitado}
