import { describe, it, expect } from "vitest";
import { ParametroDobra, PlanificacaoResultado, RevisaoPlanificacaoComercialPayload } from "@/types";
import {
  aplicarRevisaoPlanificacaoNoItem,
  resolverDivergencias,
  reabrirDivergencias,
  chaveIntegracaoSimulacao,
  criarEstadoPlanificacaoInicial,
  cortePlanificadoConfirmado,
  detectarDobrasOpostas,
  diagnosticarCondicoesCadastradas,
  dobraVazia,
  ItemAgentePlanificavel,
  montarPayloadPlanificacao,
  podeLiberarSimulacao,
  recorteVazio,
} from "./planificacaoAgente";

const tabelaExemplo: ParametroDobra[] = [
  {
    id: "p1",
    material: "Aço Carbono SAE 1020",
    espessura_mm: 2.0,
    raio_interno_mm: 3.0,
    ferramenta: "V16-P3",
    fator_k: 0.38,
    metodo: "air_bending",
    matriz_v_mm: 16.0,
    deducao_dobra_90_mm: null,
    origem_calibracao: "Ensaio Trumpf 2026-04",
  },
  {
    id: "p2",
    material: "Aço Carbono SAE 1020",
    espessura_mm: 2.0,
    raio_interno_mm: 3.0,
    ferramenta: "V12-P3",
    fator_k: 0.35,
    metodo: "air_bending",
    matriz_v_mm: 12.0,
    deducao_dobra_90_mm: 3.6,
    origem_calibracao: "Ensaio empírico V12",
  },
  {
    id: "p3",
    material: "Aço Carbono SAE 1020",
    espessura_mm: 3.0,
    raio_interno_mm: 3.0,
    ferramenta: "V24-P3",
    fator_k: 0.41,
    metodo: "air_bending",
    matriz_v_mm: 24.0,
    deducao_dobra_90_mm: null,
    origem_calibracao: "Ensaio 3mm",
  },
];

describe("planificacaoAgente", () => {
  it("não confunde dimensões finais da peça dobrada com blank nem presume K ou recortes", () => {
    const estado = criarEstadoPlanificacaoInicial({
      material: "Aço Carbono SAE 1020",
      espessura_mm: 2.0,
      largura_mm: 200,
      comprimento_mm: 100, // dimensão final da peça dobrada (NÃO é blank!)
      evidencia: "Desenho perfil U",
      revisao: "A",
      geometria: {
        tipo: "dobrada",
        blank_retangular: true,
        largura_blank_mm: null,
        comprimento_blank_mm: null,
        evidencia_blank: "Perfil U seção A-A",
        perfil_simples: true,
        largura_constante_mm: 200,
        abas_externas_mm: [40, 100, 40],
        evidencia_abas_externas: "Abas 40 / 100 / 40",
        dobras: [
          { angulo_dobra_graus: 90, raio_interno_mm: 3, evidencia: "D1 90 R3" },
          { angulo_dobra_graus: 90, raio_interno_mm: 3, evidencia: "D2 90 R3" },
        ],
        fator_k: null,
        evidencia_fator_k: "",
      },
    });

    expect(estado.modo).toBe("dobrada_abas");
    expect(estado.largura_blank_mm).toBe("");
    expect(estado.comprimento_blank_mm).toBe("");
    expect(estado.fatorKGlobal).toBe("");
    expect(estado.fonteK).toBe("tabela_cadastrada");
    expect(estado.recortes).toEqual([]);
    expect(estado.segmentos_mm).toEqual(["40", "100", "40"]);
    expect(estado.dobras).toHaveLength(2);
  });

  it("classifica geometria complexa/não retangular como bloqueada sem forçar perfil simples", () => {
    const estado = criarEstadoPlanificacaoInicial({
      material: "Inox 304",
      espessura_mm: 2.0,
      largura_mm: 150,
      comprimento_mm: 150,
      evidencia: "Conjunto soldado",
      revisao: "0",
      geometria: { tipo: "conjunto", blank_retangular: false, perfil_simples: false },
    });
    expect(estado.modo).toBe("bloqueada");
    expect(estado.tipoBloqueado).toBe("conjunto");

    const montado = montarPayloadPlanificacao(estado);
    expect("payload" in montado).toBe(true);
    if ("payload" in montado) {
      expect(montado.payload.geometria.tipo).toBe("conjunto");
      expect(montado.payload.geometria.blank_retangular).toBe(false);
      expect(montado.payload.geometria.perfil_simples).toBe(false);
    }
  });

  it("detecta dobras opostas (perfil Z) e propaga confirmação explícita somente em abas externas", () => {
    const d1 = { ...dobraVazia(), angulo_dobra_graus: "90", raio_interno_mm: "3", direcao: "cima" as const, evidencia: "D1" };
    const d2 = { ...dobraVazia(), angulo_dobra_graus: "90", raio_interno_mm: "3", direcao: "baixo" as const, evidencia: "D2" };
    expect(detectarDobrasOpostas([d1, d2])).toBe(true);
    expect(detectarDobrasOpostas([d1, { ...d2, direcao: "cima" }])).toBe(false);

    const estado = criarEstadoPlanificacaoInicial();
    estado.modo = "dobrada_abas";
    estado.material = "Aço Carbono SAE 1020";
    estado.espessura_mm = "2";
    estado.largura_constante_mm = "150";
    estado.evidencia_blank = "Perfil Z";
    estado.evidencia_abas_externas = "Cotas externas entre vértices virtuais";
    estado.dobras = [d1, d2];
    estado.segmentos_mm = ["30", "80", "30"];
    estado.cotagemDobrasOpostasConfirmada = true;
    estado.ferramentaGlobal = "V16-P3";

    const montado = montarPayloadPlanificacao(estado);
    expect("payload" in montado).toBe(true);
    if ("payload" in montado) {
      expect(montado.payload.cotagem_dobras_opostas_confirmada).toBe(true);
      expect(montado.payload.geometria.abas_externas_mm).toEqual([30, 80, 30]);
      expect(montado.payload.geometria.trechos_tangentes_mm).toEqual([]);
      expect(montado.payload.usar_tabela_cadastrada).toBe(true);
      expect(montado.payload.ferramenta).toBe("V16-P3");
    }
  });

  it("diagnostica tabela calibrada sem interpolar e alerta ambiguidade quando há >1 ferramenta", () => {
    // 2.0mm + R3.0 possui V16-P3 e V12-P3 -> ambíguo sem ferramenta
    const amb = diagnosticarCondicoesCadastradas(
      tabelaExemplo,
      "aco carbono sae 1020",
      "2.0",
      ["3.0"]
    );
    expect(amb.ambiguo).toBe(true);
    expect(amb.ferramentas).toEqual(["V12-P3", "V16-P3"]);

    // Selecionando V16-P3 -> único e sem ambiguidade
    const unico = diagnosticarCondicoesCadastradas(
      tabelaExemplo,
      "aco carbono sae 1020",
      "2.0",
      ["3.0"],
      "V16-P3"
    );
    expect(unico.ambiguo).toBe(false);
    expect(unico.compativeis).toHaveLength(1);

    // 2.5mm intermediário entre 2.0 e 3.0 -> NUNCA interpola
    const semMatch = diagnosticarCondicoesCadastradas(
      tabelaExemplo,
      "Aço Carbono SAE 1020",
      "2.5",
      ["3.0"]
    );
    expect(semMatch.compativeis).toEqual([]);
  });

  it("exige evidência em recortes/furos confirmados e valida oblongo sem inventar posições", () => {
    const estado = criarEstadoPlanificacaoInicial();
    estado.modo = "cota_explicita";
    estado.espessura_mm = "2";
    estado.largura_blank_mm = "200";
    estado.comprimento_blank_mm = "300";
    estado.evidencia_blank = "Blank explícito 200x300";
    estado.recortes = [{ ...recorteVazio(), tipo: "furo_circular", quantidade: "2", diametro_mm: "10", evidencia: "" }];

    const semEv = montarPayloadPlanificacao(estado);
    expect("error" in semEv).toBe(true);

    estado.recortes = [
      { ...recorteVazio(), tipo: "oblongo", quantidade: "1", largura_mm: "20", comprimento_mm: "10", evidencia: "Oblongo" },
    ];
    const oblongoInv = montarPayloadPlanificacao(estado);
    expect("error" in oblongoInv).toBe(true);

    estado.recortes = [
      {
        ...recorteVazio(),
        tipo: "furo_circular",
        quantidade: "4",
        diametro_mm: "10",
        distancia_linha_dobra_mm: "5",
        evidencia: "4x Ø10 vista frontal",
      },
    ];
    const ok = montarPayloadPlanificacao(estado);
    expect("payload" in ok).toBe(true);
    if ("payload" in ok) {
      expect(ok.payload.recortes_furos).toHaveLength(1);
      expect(ok.payload.recortes_furos[0].diametro_mm).toBe(10);
      expect(ok.payload.recortes_furos[0].distancia_linha_dobra_mm).toBe(5);
    }
  });

  it("exige confirmação humana, preserva dimensões finais/divergências e invalida prévias anteriores", () => {
    const itemOriginal: ItemAgentePlanificavel = {
      codigo: "P-100",
      quantidade: 10,
      arquivo: "p100.pdf",
      status: "bloqueado",
      pendencias: [
        "Material não confirmado no desenho.",
        "Divergência de espessura: lista x desenho.",
      ],
      blank: { status: "pendente", motivo: "Fator K necessário." },
      desenho: {
        material: null,
        espessura_mm: 2.0,
        largura_mm: 200,
        comprimento_mm: 100, // dimensão final da peça dobrada
        evidencia: "Desenho P-100",
        revisao: "0",
      },
    };

    const blankConfirmado = {
      status: "conferir",
      origem: "desenvolvimento_multiplas_abas_externas",
      largura_mm: 200,
      comprimento_mm: 171.9381,
      fator_k: 0.38,
      linhas_dobra_mm: [37.98, 133.95],
      evidencia: "Perfil U",
    };

    // Sem confirmação humana -> lança erro
    expect(() =>
      aplicarRevisaoPlanificacaoNoItem(itemOriginal, {
        resultado: blankConfirmado,
        material: "Aço Carbono SAE 1020",
        espessura_mm: 2.0,
        confirmadoPorHumano: false,
      })
    ).toThrow();

    // Com confirmação humana -> aplica blank, corrige material, mas PRESERVA divergência e dimensões finais!
    const atualizado = aplicarRevisaoPlanificacaoNoItem(itemOriginal, {
      resultado: blankConfirmado,
      material: "Aço Carbono SAE 1020",
      espessura_mm: 2.0,
      confirmadoPorHumano: true,
    });

    expect(atualizado.blank?.comprimento_mm).toBeCloseTo(171.9381);
    expect(atualizado.desenho?.largura_mm).toBe(200);
    expect(atualizado.desenho?.comprimento_mm).toBe(100); // jamais sobrescreve dimensão final pelo blank!
    expect(atualizado.desenho?.material).toBe("Aço Carbono SAE 1020");
    expect(atualizado.pendencias).toEqual(["Divergência de espessura: lista x desenho."]);
    expect(atualizado.status).toBe("bloqueado"); // continua bloqueado por causa da divergência!

    // Quando não há divergência, libera simulação apenas quando não há edição pendente
    const itemLimpo: ItemAgentePlanificavel = {
      ...itemOriginal,
      pendencias: ["Material não confirmado no desenho."],
    };
    const liberado = aplicarRevisaoPlanificacaoNoItem(itemLimpo, {
      resultado: blankConfirmado,
      material: "Aço Carbono SAE 1020",
      espessura_mm: 2.0,
      confirmadoPorHumano: true,
    });
    expect(liberado.status).toBe("revisar_extracao");
    expect(liberado.pendencias).toEqual([]);

    const resObj = { somente_desenhos: false, pendencias: [], itens: [liberado] };
    expect(podeLiberarSimulacao(resObj, new Set([0]))).toBe(false); // em edição -> invalida prévia!
    expect(podeLiberarSimulacao(resObj, new Set())).toBe(true);

    const k1 = chaveIntegracaoSimulacao([liberado], 1);
    const k2 = chaveIntegracaoSimulacao([liberado], 2);
    expect(k1).not.toBe(k2);
  });
});

describe("transferência de métricas para a prévia comercial", () => {
  const form = criarEstadoPlanificacaoInicial();
  form.modo = "cota_explicita";
  form.material = "INOX A 304";
  form.espessura_mm = "3";
  form.largura_blank_mm = "100";
  form.comprimento_blank_mm = "200";
  form.evidencia_blank = "Blank cotado";
  const montado = montarPayloadPlanificacao(form);
  if ("error" in montado) throw new Error(montado.error);
  const rev: RevisaoPlanificacaoComercialPayload = {
    pedido: montado.payload, confirmado: true, recortes_completos: true,
    fingerprint_planificacao: "a".repeat(64),
  };
  const blank: PlanificacaoResultado = {
    status: "conferir", largura_mm: 100, comprimento_mm: 200,
    fingerprint_planificacao: rev.fingerprint_planificacao,
  };
  it("não presume ausência de furos nem usa resultado sem identificação da revisão", () => {
    expect(cortePlanificadoConfirmado(blank, undefined)).toBeNull();
    expect(cortePlanificadoConfirmado(blank, {...rev, recortes_completos: false})).toBeNull();
    expect(cortePlanificadoConfirmado({...blank, fingerprint_planificacao: "b".repeat(64)},rev)).toBeNull();
    expect(cortePlanificadoConfirmado({...blank,status: "pendente"},rev)).toBeNull();
  });
  it("preenche perímetro externo e uma entrada somente quando ausência de recortes é confirmada", () => {
    expect(cortePlanificadoConfirmado(blank,rev)).toEqual({perimetro:"600",entradas:"1"});
  });
  it("usa perímetro e entradas analíticos do servidor para recortes confirmados; bloqueia métricas ausentes", () => {
    const comFuros: RevisaoPlanificacaoComercialPayload = {...rev,pedido:{...rev.pedido,
      recortes_furos:[{tipo:"furo_circular",quantidade:2,diametro_mm:10,evidencia:"2x Ø10"}]}};
    expect(cortePlanificadoConfirmado(blank,comFuros)).toBeNull();
    expect(cortePlanificadoConfirmado({...blank,perimetro_blank_mm:662.8319,entradas_laser:3},comFuros))
      .toEqual({perimetro:"662.8319",entradas:"3"});
    expect(cortePlanificadoConfirmado({...blank,perimetro_blank_mm:662.8319,entradas_laser:10001},comFuros)).toBeNull();
  });
});

describe("resolução explícita de divergências",()=>{
  const original: ItemAgentePlanificavel = {
    codigo:"P-100",quantidade:10,arquivo:"p100.pdf",status:"bloqueado",
    pedido:{material:"INOX A 316",espessura_mm:2,evidencia:"Lista P-100, 10 un"},
    desenho:{material:"INOX A 304",espessura_mm:3,comprimento_mm:200,largura_mm:100,evidencia:"Rev B, carimbo",revisao:"B"},
    pendencias:["Divergência de material: lista x desenho.","Divergência de espessura: lista x desenho."],
    blank:{status:"conferir",largura_mm:100,comprimento_mm:200},
  };
  it("exige aceite humano e conserva pedido, quantidade e desenho; reabertura invalida",()=>{
    expect(()=>resolverDivergencias(original,"",true)).toThrow();
    expect(()=>resolverDivergencias(original,"Rev B",false)).toThrow();
    const novo=resolverDivergencias(original,"Rev B confirmada",true);
    expect(novo.pedido).toEqual(original.pedido);
    expect(novo.quantidade).toBe(10);
    expect(novo.desenho).toEqual(original.desenho);
    expect(novo.conferencia_divergencias?.campos).toEqual(["material","espessura"]);
    expect(podeLiberarSimulacao({itens:[novo],pendencias:[]},new Set())).toBe(true);
    const reaberto=reabrirDivergencias(novo);
    expect(podeLiberarSimulacao({itens:[reaberto],pendencias:[]},new Set())).toBe(false);
    expect(chaveIntegracaoSimulacao([novo],0)).not.toEqual(chaveIntegracaoSimulacao([reaberto],0));
  });
  it("não apaga pendências de revisão, observações ou quantidade",()=>{
    const novo=resolverDivergencias({...original,pendencias:[...original.pendencias,"Revisão ambígua"]},"Rev B",true);
    expect(novo.pendencias).toEqual(["Revisão ambígua"]);
    expect(novo.status).toBe("bloqueado");
  });
  it("reabre a resolução quando a planificação muda ou introduz nova divergência",()=>{
    const novo=resolverDivergencias(original,"Rev B",true);
    const revisao={resultado:original.blank!,material:"INOX A 304",espessura_mm:4,confirmadoPorHumano:true};
    const alterado=aplicarRevisaoPlanificacaoNoItem(novo,revisao);
    expect(alterado.conferencia_divergencias).toBeNull();
    expect(alterado.pendencias).toEqual(original.pendencias);
    const antes={...original,pendencias:[],status:"revisar_extracao",pedido:{...original.pedido!,material:"INOX A 304",espessura_mm:3}};
    expect(aplicarRevisaoPlanificacaoNoItem(antes,revisao).pendencias).toEqual(["Divergência de espessura: lista x desenho."]);
  });
});
