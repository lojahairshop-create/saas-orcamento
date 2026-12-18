"""Pesos conferidos do agente: físico estimado e equivalente comercial.

Campos legados de peso da planilha não são reinterpretados. Os novos valores
são snapshots explícitos do cadastro e do rateio de área cobrada.
"""
import math


def estimar_peso_fisico(area_mm2, espessura_mm, quantidade, densidade_fisica, coeficiente_comercial, metodo):
    valores = (area_mm2, espessura_mm, quantidade, densidade_fisica, coeficiente_comercial)
    if not all(math.isfinite(v) and v > 0 for v in valores):
        raise ValueError("Dados inválidos para estimar pesos conferidos.")
    unitario = area_mm2 * espessura_mm * densidade_fisica / 1_000_000
    return dict(
        versao=1, metodo_area=metodo, area_fisica_mm2=area_mm2,
        densidade_fisica_kg_dm3=densidade_fisica,
        coeficiente_comercial_kg_dm3=coeficiente_comercial,
        peso_fisico_unitario_kg=unitario, peso_fisico_total_kg=unitario * quantidade,
    )


def totais_pesos(metadados):
    """Só totalizar quando TODOS os itens têm snapshot completo, sem inventar peso legado."""
    valores = list(metadados)
    if not valores or any(not isinstance(v, dict) or v.get("versao") != 1 for v in valores):
        return {}
    result = {}
    for campo in ("peso_fisico_total_kg", "peso_cobrado_kg"):
        nums = [v.get(campo) for v in valores]
        if any(type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in nums):
            return {}
        chave = "total_peso_fisico_kg" if campo == "peso_fisico_total_kg" else "total_peso_cobrado_kg"
        result[chave] = sum(nums)
    return result


def registrar_pesos(resultado, itens, rateio_kg):
    """Anexa o peso de cobrança rateado sem modificar cálculos de preço/peso antigos."""
    if not len(resultado["items_calculados"]) == len(itens) == len(rateio_kg):
        raise ValueError("Rateio de pesos incompleto.")
    for calc, item, cobrado in zip(resultado["items_calculados"], itens, rateio_kg):
        if not math.isfinite(cobrado) or cobrado < 0:
            raise ValueError("Peso comercial inválido.")
        calc["pesos"] = {**item["source_metadata"]["pesos"], "peso_cobrado_kg": cobrado}
    resultado.update(totais_pesos(calc["pesos"] for calc in resultado["items_calculados"]))
