"""Demonstrações sintéticas no contexto; não são pesos treinados ou gabaritos de clientes."""
import json

EXEMPLOS_INTERPRETACAO = [{'id': 'chapa_rugosidade',
  'entrada': 'Arquivo sintético: chapa SAE 1020, espessura 4, contorno 80 x 160 mm, acabamento Ra 3,2.',
  'saida_parcial': {'material_principal': 'SAE 1020',
                    'espessura_mm': 4,
                    'largura_blank_mm': 80,
                    'comprimento_blank_mm': 160},
  'tipo_peca': 'chapa_plana',
  'origem_blank': 'cotado',
  'observacao': 'Ra 3,2 é rugosidade, não espessura.'},
 {'id': 'dobrada_desenvolvimento',
  'entrada': 'Arquivo sintético: inox AISI 304, chapa 2 mm, planificação cotada 86 x 143; peça final 70 x '
             '110 mm.',
  'saida_parcial': {'material_principal': 'INOX AISI 304',
                    'espessura_mm': 2,
                    'largura_blank_mm': 86,
                    'comprimento_blank_mm': 143},
  'tipo_peca': 'chapa_dobrada',
  'origem_blank': 'cotado',
  'observacao': 'Consumo usa desenvolvimento cotado; não usar a projeção final nem inventar fator K.'},
 {'id': 'tubo_parede_derivada',
  'entrada': 'Arquivo sintético: tubo AISI 304, diâmetro externo 32, interno 28, comprimento 215 mm.',
  'saida_parcial': {'material_principal': 'INOX AISI 304',
                    'espessura_mm': 2,
                    'largura_blank_mm': 0,
                    'comprimento_blank_mm': 0},
  'tipo_peca': 'tubo',
  'origem_blank': 'nao_aplicavel',
  'observacao': 'Parede derivada (32-28)/2=2 mm; registrar origem cálculo e as duas cotas. Tubo não tem '
                'blank de chapa.'},
 {'id': 'conjunto_misto',
  'entrada': 'Arquivo sintético: conjunto com tubo carbono e flange inox AISI 304; lista de componentes '
             'separada.',
  'saida_parcial': {'material_principal': 'MATERIAIS MISTOS',
                    'espessura_mm': 0,
                    'largura_blank_mm': 0,
                    'comprimento_blank_mm': 0},
  'tipo_peca': 'conjunto',
  'origem_blank': 'nao_aplicavel',
  'observacao': 'Detalhar cada componente com sua liga e formato; não converter todo o conjunto em uma chapa '
                'inox.'},
 {'id': 'eixo_material_vazio',
  'entrada': 'Arquivo sintético: eixo Ø18, comprimento 95 mm, MATERIAL vazio. Operador não complementou.',
  'saida_parcial': {'material_principal': 'NÃO ESPECIFICADO',
                    'espessura_mm': 0,
                    'largura_blank_mm': 0,
                    'comprimento_blank_mm': 0},
  'tipo_peca': 'usinado',
  'origem_blank': 'nao_aplicavel',
  'observacao': 'Material permanece pendente. Diâmetro não é espessura de chapa. Não supor aço carbono.'},
 {'id': 'eixo_material_operador',
  'entrada': 'Arquivo sintético EX-A: eixo Ø18 x 95 mm, MATERIAL vazio. Operador confirma aço carbono '
             'somente para EX-A; arquivo EX-B não foi confirmado.',
  'saida_parcial': {'material_principal': 'AÇO CARBONO',
                    'espessura_mm': 0,
                    'largura_blank_mm': 0,
                    'comprimento_blank_mm': 0},
  'tipo_peca': 'usinado',
  'origem_blank': 'nao_aplicavel',
  'observacao': 'Evidência de material com origem solicitação, não desenho. Grau SAE/ASTM e condição '
                'permanecem não informados. Não aplicar a EX-B nem inventar preço.'},
 {'id': 'barra_nao_tubo',
  'entrada': 'Arquivo sintético: barra maciça AISI 316 Ø8 mm, curvas R16, pontas roscadas M5.',
  'saida_parcial': {'material_principal': 'INOX AISI 316',
                    'espessura_mm': 0,
                    'largura_blank_mm': 0,
                    'comprimento_blank_mm': 0},
  'tipo_peca': 'barra',
  'origem_blank': 'nao_aplicavel',
  'observacao': 'Ø8 é diâmetro maciço, R16 é raio de curva; não criar parede de tubo ou blank retangular. '
                'Roscas pertencem ao roteiro.'},
 {'id': 'quantidade_conjunto_lote',
  'entrada': 'Arquivo sintético: pedido de 3 conjuntos. BOM por conjunto: 2 tubos AISI 304 e 4 porcas inox. '
             'Comprimento de cada tubo 215 mm.',
  'saida_parcial': {'material_principal': 'INOX AISI 304',
                    'quantidade': 3,
                    'espessura_mm': 0,
                    'largura_blank_mm': 0,
                    'comprimento_blank_mm': 0},
  'tipo_peca': 'conjunto',
  'origem_blank': 'nao_aplicavel',
  'observacao': 'Lote exige 6 segmentos de tubo e 12 porcas; comprimento líquido de tubo 1,29 m. Compra '
                'bruta ainda depende de serra/perdas/fornecimento. Não multiplicar a base do lote por 3 '
                'novamente.'}]


def bloco_exemplos():
    return (
        "\n## Demonstrações sintéticas de interpretação\n"
        "São exemplos parciais de comportamento, não respostas completas de orçamento. "
        "Aplique os critérios ao arquivo atual; nunca copie medidas, materiais ou códigos dos exemplos. "
        "O schema vigente continua obrigatório. Sem cotação ou medição real, preço e tempo permanecem pendentes ou estimativas identificadas.\n"
        + json.dumps(EXEMPLOS_INTERPRETACAO, ensure_ascii=False, separators=(',', ':'))
    )
