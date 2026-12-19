from app.calculo.true_shape.strategy_b import otimizar_formatos
from test_true_shape_otimizacao import rect

def test_multiplas_chapas():
    parts=[rect(str(i),90,90) for i in range(3)]
    r=otimizar_formatos(parts,[(100,100)],2,[0],5)
    c=r['cenarios'][0]
    assert c['completo'] and c['quantidade_chapas']==3
    assert {p['part_id'] for b in c['chapas'] for p in b['placements']}=={'0','1','2'}

def test_melhor_formato():
    parts=[rect(str(i),90,90) for i in range(2)]
    r=otimizar_formatos(parts,[(110,110),(100,200)],2,[0],5)
    assert r['completo'] and r['melhor_indice']==1

def test_incompleto_nao_ganha():
    r=otimizar_formatos([rect('a',90,90)],[(80,80),(100,100)],2,[0],5)
    assert r['completo'] and r['melhor_indice']==1
