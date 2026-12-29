"""Edição FF: mantém o cálculo registrado dos itens que não foram alterados."""
import json
from .schemas import ItemCreate


def entrada(item):
    d = item.model_dump() if hasattr(item, 'model_dump') else dict(item)
    if isinstance(d.get('operacoes'), str): d['operacoes'] = json.loads(d['operacoes'])
    return ItemCreate.model_validate(d).model_dump()


def iguais(antigos, novos):
    return [entrada(i) for i in antigos] == [entrada(i) for i in novos]


def recalcular_ff(engine, antigos, novos, config, *, forcar=False):
    from collections import Counter
    por_id = {i['id']: i for i in antigos if i.get('id')}
    contagem = Counter((i.get('source_metadata') or {}).get('codigo') for i in antigos)
    por_codigo = {(i.get('source_metadata') or {}).get('codigo'): i for i in antigos
                  if (i.get('source_metadata') or {}).get('codigo') and contagem[(i.get('source_metadata') or {}).get('codigo')] == 1}
    resultados=[]
    for item in novos:
        anterior = por_id.get(item.get('id')) or por_codigo.get((item.get('source_metadata') or {}).get('codigo'))
        if anterior and not forcar and mesmos_custos(anterior, item):
            calc=dict(anterior)
            for tributo in ('icms','ipi','pis','cofins'): calc[tributo]=calc.get(tributo+'_valor',0)
        else:
            meta=item.get('source_metadata') or {}
            cfg={**config,'reserva_tecnica_pct':meta.get('reserva_tecnica_pct',config.get('reserva_tecnica_pct',0))}
            calc=engine.calcular_item(item,cfg)
        resultados.append(calc)
    campos={'total_preco':'preco_total','total_nf':'total_nf','total_tributos':'total_tributos','total_comissao':'comissao','total_peso':'peso_total','total_custo_mp':'custo_mp','total_fabricacao':'total_fabricacao'}
    return {'items_calculados':resultados,'bins_utilizados':[],**{nome:sum(float(c.get(campo) or 0) for c in resultados) for nome,campo in campos.items()}}


def mesmos_custos(a,b):
    def limpar(item):
        d=entrada(item)
        for k in ('descricao','observacoes','id'):d.pop(k,None)
        if isinstance(d.get('source_metadata'),dict):
            d['source_metadata']=dict(d['source_metadata'])
            for campo in ('campos_confirmados','avisos_revisao_tecnica_ff'):
                d['source_metadata'].pop(campo,None)
        return d
    return limpar(a)==limpar(b)
