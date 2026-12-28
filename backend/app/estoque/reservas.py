"""Reserva por chapa física na aprovação, sem recalcular preço ou nesting."""
from collections import Counter
from hashlib import sha256
import json
import os
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from postgrest.exceptions import APIError

from app.database import get_supabase_service_client
from app.agente_ia.regras import material_norm


def habilitada():
    return os.getenv("ESTOQUE_RESERVA_HABILITADA", "").lower() == "true"


def exigir_habilitada():
    if not habilitada() or os.getenv("ORDENS_PRODUCAO_HABILITADAS", "").lower() != "true":
        raise HTTPException(503, "Reserva de produção indisponível neste ambiente.")


class Estrito(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class EscolhaChapa(Estrito):
    indice: int = Field(ge=0)
    origem: Literal["estoque", "compra", "cliente"]
    estoque_id: UUID | None = None

    @model_validator(mode="after")
    def origem_consistente(self):
        if (self.origem == "estoque") != (self.estoque_id is not None):
            raise ValueError("Informe o estoque somente para material próprio disponível.")
        return self


class PlanoReserva(Estrito):
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    chapas: list[EscolhaChapa] = Field(min_length=1, max_length=1000)


class RetalhoMedido(Estrito):
    x: float = Field(ge=0, le=20000)
    y: float = Field(ge=0, le=20000)
    largura: float = Field(gt=0, le=20000)
    comprimento: float = Field(gt=0, le=20000)


class ConfirmacaoCorte(Estrito):
    acao: Literal["corte", "liberar"]
    confirmado: Literal[True]
    compra_recebida: bool = False
    retalhos: list[RetalhoMedido] = Field(default_factory=list, max_length=100)


def _rpc(db, nome, args):
    try:
        return db.rpc(nome, args).execute().data
    except APIError as exc:
        if exc.code in {"P0001", "23505", "23514"}:
            raise HTTPException(409, exc.message) from None
        raise HTTPException(503, "Não foi possível concluir a movimentação de estoque.") from None


def _snapshot(db, oid, uid):
    s = _rpc(db, "snapshot_reserva_op", {"p_orcamento": oid, "p_user": uid})
    if not s:
        raise HTTPException(404, "Orçamento não encontrado.")
    return s


def _fingerprint(s):
    # Status muda após aprovação; geometria/itens não podem mudar.
    return sha256(json.dumps({k: s[k] for k in ("nesting", "itens")}, sort_keys=True,
                             ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def montar_chapas(s):
    """Aceita somente arranjos comerciais completos, persistidos pelo servidor."""
    try:
        bins = s["nesting"]
        itens = {i["id"]: i for i in s["itens"]}
        if not bins or not itens or len(bins) > 1000:
            raise ValueError()
        contagem = Counter()
        instancias = set()
        resultado = []
        for n, b in enumerate(bins):
            ids = b["source_item_ids"]
            if len(ids) != len(itens) or set(ids) != set(itens):
                raise ValueError()
            modo = b["modo_cobranca"]
            if modo == "inteligente":
                usados = [ids[p["id"]] for p in b["nesting_result"]["pecas_posicionadas"]
                           if type(p["id"]) is int and 0 <= p["id"] < len(ids)]
                if len(usados) != len(b["nesting_result"]["pecas_posicionadas"]):
                    raise ValueError()
            elif modo == "contorno_inteligente":
                codigos = {itens[i]["source_metadata"]["codigo"]: i for i in ids}
                if len(codigos) != len(ids):
                    raise ValueError()
                usados = []
                for p in b["placements"]:
                    codigo, instancia = p["part_id"].rsplit("_", 1)
                    i = codigos[codigo]
                    if not 0 <= int(instancia) < itens[i]["quantidade"] or (i, int(instancia)) in instancias:
                        raise ValueError()
                    instancias.add((i, int(instancia)))
                    usados.append(i)
            else:
                raise ValueError()
            def chave(i):
                it = itens[i]
                if str(it.get("origem_material", "")).startswith("retalho_"):
                    raise ValueError()  # retalho legado já pode estar comprometido
                return (it["material"], it.get("tipo_material"), it["espessura"],
                        bool(it.get("beneficiamento") or it.get("origem_material") == "cliente"))
            if not usados or len({chave(i) for i in usados}) != 1:
                raise ValueError()
            contagem.update(usados)
            material, liga, esp, cliente = chave(usados[0])
            largura, comprimento = b["dimensao"]
            analise = b["analise_cobranca"]
            if (analise["decisao"] == "material_cliente") != cliente or min(largura, comprimento, esp) <= 0:
                raise ValueError()
            origem = b.get("origem")
            estoque_id = b.get("estoque_id")
            if origem not in (None, "compra", "estoque", "cliente") or (origem == "estoque") != bool(estoque_id):
                raise ValueError()
            if origem is not None and (origem == "cliente") != cliente:
                # Rascunho transitório do PR #11: o formato era rotulado compra, mas
                # os itens e a análise já confirmavam fornecimento pelo cliente.
                if cliente and origem == "compra" and estoque_id is None:
                    origem = "cliente"
                else:
                    raise ValueError()
            tipo_registro_estoque = None
            if origem == "estoque":
                identidade = b["identidade_estoque"]
                if (material_norm(identidade["material"]) != material_norm(material)
                        or material_norm(identidade["tipo_material"]) != material_norm(liga)):
                    raise ValueError()
                # Usa a grafia exata da linha revalidada: a RPC compara sob lock,
                # inclusive a classificação, sem reconsultar/aceitar mudança silenciosa.
                material, liga = identidade["material"], identidade["tipo_material"]
                tipo_registro_estoque = b["tipo_registro"]
                if tipo_registro_estoque not in ("inteira", "retalho"):
                    raise ValueError()
            resultado.append(dict(indice=n, material=material, tipo_material=liga, espessura=esp,
                                  largura=largura, comprimento=comprimento,
                                  tipo_registro_estoque=tipo_registro_estoque,
                                  candidatos=[] if cliente else analise["retalhos_candidatos"],
                                  origem_fixa="cliente" if cliente else origem,
                                  estoque_id_fixo=estoque_id))
        if contagem != Counter({i: it["quantidade"] for i, it in itens.items()}):
            raise ValueError()
        return resultado
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        raise HTTPException(409, "Arranjo comercial incompleto, legado ou incompatível. Confirme um novo arranjo antes de reservar.") from None


def _opcoes(db, chapa, uid):
    if chapa["origem_fixa"] in ("cliente", "compra"):
        return []
    q = db.table("estoque_chapas").select("id,tipo_registro,quantidade").eq(
        "created_by", uid).eq("status", "disponivel").is_("orcamento_id", "null").gt("quantidade", 0).in_("tipo_registro", ["inteira", "retalho"])
    for k in ("material", "tipo_material", "espessura", "largura", "comprimento"):
        q = q.is_(k, "null") if chapa[k] is None else q.eq(k, chapa[k])
    if chapa["estoque_id_fixo"]:
        q = q.eq("id", chapa["estoque_id_fixo"]).eq("tipo_registro", chapa["tipo_registro_estoque"])
    rows, offset = [], 0
    while True:
        page = q.order("id").range(offset, offset + 199).execute().data or []
        if not page:
            return rows
        rows.extend(page)
        offset += len(page)
        if offset > 10000:
            raise HTTPException(409, "Muitas opções de estoque; confira o cadastro.")


def _validar_numero_orcamento(numero: str | None) -> str | None:
    if numero is None:
        return None
    limpo = numero.strip()
    if not limpo:
        raise HTTPException(422, "Informe um número de orçamento válido.")
    if len(limpo) > 80:
        raise HTTPException(422, "Número do orçamento muito longo (máximo 80 caracteres).")
    return limpo


def consultar_plano(oid, uid):
    exigir_habilitada()
    db = get_supabase_service_client()
    snapshot = _snapshot(db, oid, uid)
    if not snapshot.get("nesting"):
        if not snapshot.get("itens"):
            raise HTTPException(409, "Orçamento sem itens válidos para gerar OP.")
        return {
            "fingerprint": _fingerprint(snapshot),
            "chapas": [],
            "sem_arranjo": True,
            "mensagem": "Orçamento sem arranjo de chapas vinculado. A OP será gerada diretamente com a lista de itens do orçamento (sem valores).",
        }
    chapas = montar_chapas(snapshot)
    cache = {}
    for c in chapas:
        k = tuple(c[x] for x in ("material", "tipo_material", "espessura", "largura", "comprimento", "origem_fixa", "estoque_id_fixo", "tipo_registro_estoque"))
        if k not in cache:
            cache[k] = _opcoes(db, c, uid)
        c["opcoes"] = cache[k]
    return {"fingerprint": _fingerprint(snapshot), "chapas": chapas, "sem_arranjo": False}


def aprovar(oid, uid, prazo, plano, numero_orcamento: str | None = None):
    exigir_habilitada()
    numero_limpo = _validar_numero_orcamento(numero_orcamento)
    db = get_supabase_service_client()
    snapshot = _snapshot(db, oid, uid)
    if not snapshot.get("nesting"):
        if not snapshot.get("itens"):
            raise HTTPException(409, "Orçamento sem itens válidos para gerar OP.")
        if plano is not None and plano.fingerprint != _fingerprint(snapshot):
            raise HTTPException(409, "O orçamento foi alterado; confira novamente antes de gerar a OP.")
        return _rpc(db, "aprovar_op_direta", {
            "p_orcamento": oid,
            "p_user": uid,
            "p_prazo": prazo,
            "p_numero": numero_limpo,
        })
    if plano is None:
        raise HTTPException(422, "Confira e informe o plano de reserva de cada chapa.")
    if plano.fingerprint != _fingerprint(snapshot):
        raise HTTPException(409, "O orçamento foi alterado; confira novamente o plano.")
    chapas = montar_chapas(snapshot)
    escolhas = {c.indice: c for c in plano.chapas}
    if len(escolhas) != len(plano.chapas) or set(escolhas) != set(range(len(chapas))):
        raise HTTPException(422, "Informe a origem de cada chapa exatamente uma vez.")
    for c in chapas:
        e = escolhas[c["indice"]].model_dump(mode="json")
        fixa, eid = c.pop("origem_fixa"), c.pop("estoque_id_fixo")
        if (fixa and e["origem"] != fixa) or (not fixa and e["origem"] == "cliente") or (eid and e["estoque_id"] != eid):
            raise HTTPException(409, "A origem confirmada não corresponde ao arranjo comercial.")
        c.update(e)
    if numero_limpo is not None:
        return _rpc(db, "aprovar_reserva_op_numero", {
            "p_orcamento": oid,
            "p_user": uid,
            "p_prazo": prazo,
            "p_snapshot": snapshot,
            "p_chapas": chapas,
            "p_numero": numero_limpo,
        })
    return _rpc(db, "aprovar_reserva_op", {"p_orcamento": oid, "p_user": uid, "p_prazo": prazo,
                                            "p_snapshot": snapshot, "p_chapas": chapas})


def listar_chapas(op, uid):
    exigir_habilitada()
    db = get_supabase_service_client()
    if not (db.table("ordens_producao").select("id").eq("id", op).eq("user_id", uid).limit(1).execute().data):
        raise HTTPException(404, "Ordem não encontrada.")
    rows = []
    while True:
        page = db.table("op_reserva_chapas").select("*").eq("op_id", op).eq(
            "user_id", uid).order("indice").range(len(rows), len(rows)+199).execute().data or []
        if not page:
            return rows
        rows.extend(page)


def finalizar(op, chapa, uid, confirmacao):
    exigir_habilitada()
    return _rpc(get_supabase_service_client(), "finalizar_chapa_op", {"p_op": op, "p_chapa": chapa,
                "p_user": uid, "p_confirmacao": confirmacao.model_dump(mode="json")})
