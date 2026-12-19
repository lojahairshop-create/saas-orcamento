import {
  DirecaoDobra,
  GeometriaPlanificacaoInput,
  ParametroDobra,
  PlanificacaoRequestPayload,
  PlanificacaoResultado,
  RecorteFuroBlankInput,
  RevisaoPlanificacaoComercialPayload,
  TipoGeometriaChapa,
  TipoRecorteBlank,
} from "@/types";
import { parseDecimalCalibrado } from "./parametrosDobra";

export type ModoPlanificacaoUI =
  | "dobrada_abas"
  | "dobrada_tangentes"
  | "cota_explicita"
  | "bloqueada";

export type FonteKUI = "tabela_cadastrada" | "explicito";

export interface DobraFormItem {
  angulo_dobra_graus: string;
  raio_interno_mm: string;
  direcao: DirecaoDobra | "";
  evidencia: string;
  ferramenta: string;
  fator_k: string;
  evidencia_fator_k: string;
}

export interface RecorteFormItem {
  tipo: TipoRecorteBlank;
  quantidade: string;
  diametro_mm: string;
  largura_mm: string;
  comprimento_mm: string;
  distancia_linha_dobra_mm: string;
  evidencia: string;
}

export interface PlanificacaoFormState {
  modo: ModoPlanificacaoUI;
  tipoBloqueado: Exclude<TipoGeometriaChapa, "plana" | "dobrada"> | "dobrada_complexa";
  material: string;
  espessura_mm: string;
  largura_constante_mm: string;
  largura_blank_mm: string;
  comprimento_blank_mm: string;
  evidencia_blank: string;
  evidencia_abas_externas: string;
  segmentos_mm: string[];
  dobras: DobraFormItem[];
  fonteK: FonteKUI;
  ferramentaGlobal: string;
  fatorKGlobal: string;
  evidenciaFatorKGlobal: string;
  cotagemDobrasOpostasConfirmada: boolean;
  recortes: RecorteFormItem[];
}

export interface GeometriaExtraida {
  tipo?: TipoGeometriaChapa;
  blank_retangular?: boolean | null;
  largura_blank_mm?: number | null;
  comprimento_blank_mm?: number | null;
  evidencia_blank?: string;
  perfil_simples?: boolean | null;
  largura_constante_mm?: number | null;
  trechos_tangentes_mm?: number[];
  dobras?: Array<{
    angulo_dobra_graus?: number | null;
    raio_interno_mm?: number | null;
    evidencia?: string;
    direcao?: DirecaoDobra | null;
    fator_k?: number | null;
    ferramenta?: string | null;
    evidencia_fator_k?: string;
  }>;
  fator_k?: number | null;
  evidencia_fator_k?: string;
  abas_externas_mm?: number[];
  evidencia_abas_externas?: string;
}

export const PENDENCIA_MATERIAL = "Divergência de material: lista x desenho.";
export const PENDENCIA_ESPESSURA = "Divergência de espessura: lista x desenho.";

export type ConferenciaDivergencias = {
  campos: ("material" | "espessura")[];
  material_lista: string | null;
  espessura_lista_mm: number | null;
  material_confirmado: string;
  espessura_confirmada_mm: number;
  evidencia_pedido: string;
  evidencia_desenho: string;
  justificativa: string;
  confirmado: true;
};

export interface ItemAgentePlanificavel {
  codigo: string;
  quantidade: number | null;
  arquivo: string | null;
  status: string;
  pendencias: string[];
  blank?: PlanificacaoResultado | null;
  desenho: {
    material: string | null;
    espessura_mm: number | null;
    largura_mm: number | null;
    comprimento_mm: number | null;
    evidencia: string;
    revisao: string | null;
    descricao?: string | null;
    roteiro?: any[];
    geometria?: GeometriaExtraida | null;
  } | null;
  referencias_memoria?: any[];
  pedido?: { material: string | null; espessura_mm: number | null; evidencia: string };
  conferencia_divergencias?: ConferenciaDivergencias | null;
  revisao_planificacao?: {
    confirmado_em: string;
    correcoes: string[];
    comercial?: RevisaoPlanificacaoComercialPayload;
  } | null;
}

export interface RevisaoPlanificacaoConfirmada {
  resultado: PlanificacaoResultado;
  material: string;
  espessura_mm: number;
  confirmadoPorHumano: boolean;
  resumoCorrecoes?: string[];
  comercial?: RevisaoPlanificacaoComercialPayload;
}

export const PENDENCIAS_EXTRAIVEIS_RESOLVIVEIS = new Set([
  "Material não confirmado no desenho.",
  "Espessura não confirmada no desenho (ou não aplicável; revisar).",
  "Dimensões não confirmadas no desenho.",
]);

export function normalizarChaveTexto(valor: string | null | undefined): string {
  return (valor || "")
    .normalize("NFC")
    .trim()
    .toUpperCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "");
}

export function dobraVazia(): DobraFormItem {
  return {
    angulo_dobra_graus: "",
    raio_interno_mm: "",
    direcao: "",
    evidencia: "",
    ferramenta: "",
    fator_k: "",
    evidencia_fator_k: "",
  };
}

export function recorteVazio(): RecorteFormItem {
  return {
    tipo: "furo_circular",
    quantidade: "1",
    diametro_mm: "",
    largura_mm: "",
    comprimento_mm: "",
    distancia_linha_dobra_mm: "",
    evidencia: "",
  };
}

function numParaTexto(valor: number | null | undefined): string {
  return valor !== null && valor !== undefined && Number.isFinite(valor) ? String(valor) : "";
}

/**
 * Inicializa o formulário de planificação a partir dos dados extraídos sem jamais
 * confundir dimensões finais da peça dobrada com dimensões do blank, sem presumir K
 * e sem inventar furos/recortes.
 */
export function criarEstadoPlanificacaoInicial(
  desenho?: ItemAgentePlanificavel["desenho"] | null
): PlanificacaoFormState {
  const g = desenho?.geometria || null;
  const dobrasExtraidas: DobraFormItem[] = (g?.dobras || []).map((d) => ({
    angulo_dobra_graus: numParaTexto(d.angulo_dobra_graus),
    raio_interno_mm: numParaTexto(d.raio_interno_mm),
    direcao: d.direcao === "cima" || d.direcao === "baixo" ? d.direcao : "",
    evidencia: d.evidencia || "",
    ferramenta: d.ferramenta || "",
    fator_k: numParaTexto(d.fator_k),
    evidencia_fator_k: d.evidencia_fator_k || "",
  }));

  const temBlankExplicito =
    g?.largura_blank_mm != null &&
    g.largura_blank_mm > 0 &&
    g?.comprimento_blank_mm != null &&
    g.comprimento_blank_mm > 0 &&
    Boolean(g.evidencia_blank?.trim());

  let modo: ModoPlanificacaoUI = "dobrada_abas";
  let tipoBloqueado: PlanificacaoFormState["tipoBloqueado"] = "outra";

  if (g?.tipo === "conjunto" || g?.tipo === "outra" || g?.tipo === "desconhecida") {
    modo = "bloqueada";
    tipoBloqueado = g.tipo;
  } else if (g && g.blank_retangular === false) {
    modo = "bloqueada";
    tipoBloqueado = "outra";
  } else if (g?.tipo === "dobrada" && g.perfil_simples === false && !temBlankExplicito) {
    modo = "bloqueada";
    tipoBloqueado = "dobrada_complexa";
  } else if (g?.tipo === "plana" || temBlankExplicito) {
    modo = "cota_explicita";
  } else if ((g?.trechos_tangentes_mm?.length || 0) > 0 && (g?.abas_externas_mm?.length || 0) === 0) {
    modo = "dobrada_tangentes";
  } else {
    modo = "dobrada_abas";
  }

  const dobrasIniciais = dobrasExtraidas.length > 0 ? dobrasExtraidas : [dobraVazia()];
  const qtdSegmentos = dobrasIniciais.length + 1;
  const origemSegs =
    modo === "dobrada_tangentes"
      ? g?.trechos_tangentes_mm || []
      : g?.abas_externas_mm || [];
  const segmentos: string[] = Array.from({ length: qtdSegmentos }, (_, idx) =>
    numParaTexto(origemSegs[idx])
  );

  const temKExplicito =
    g?.fator_k !== null &&
    g?.fator_k !== undefined &&
    Boolean(g?.evidencia_fator_k?.trim());

  return {
    modo,
    tipoBloqueado,
    material: desenho?.material || "",
    espessura_mm: numParaTexto(desenho?.espessura_mm),
    largura_constante_mm: numParaTexto(g?.largura_constante_mm),
    // Jamais copiar desenho.largura_mm/comprimento_mm (dimensões finais) para o blank!
    largura_blank_mm: numParaTexto(g?.largura_blank_mm),
    comprimento_blank_mm: numParaTexto(g?.comprimento_blank_mm),
    evidencia_blank: g?.evidencia_blank || "",
    evidencia_abas_externas: g?.evidencia_abas_externas || "",
    segmentos_mm: segmentos,
    dobras: dobrasIniciais,
    fonteK: temKExplicito ? "explicito" : "tabela_cadastrada",
    ferramentaGlobal: "",
    fatorKGlobal: numParaTexto(g?.fator_k),
    evidenciaFatorKGlobal: g?.evidencia_fator_k || "",
    cotagemDobrasOpostasConfirmada: false,
    // Jamais inventar posições ou existências de furos/recortes.
    recortes: [],
  };
}

export function sincronizarSegmentosComDobras(
  segmentosAtuais: string[],
  totalDobras: number
): string[] {
  const desejado = Math.max(2, totalDobras + 1);
  return Array.from({ length: desejado }, (_, idx) => segmentosAtuais[idx] ?? "");
}

export function detectarDobrasOpostas(dobras: readonly DobraFormItem[]): boolean {
  for (let i = 0; i < dobras.length - 1; i++) {
    const d1 = dobras[i]?.direcao;
    const d2 = dobras[i + 1]?.direcao;
    if (d1 && d2 && d1 !== d2) {
      return true;
    }
  }
  return false;
}

export interface DiagnosticoTabelaDobra {
  compativeis: ParametroDobra[];
  ambiguo: boolean;
  ferramentas: string[];
}

/**
 * Filtra correspondências EXATAS no cadastro calibrado de dobras do usuário.
 * Nunca interpola nem aproxima espessura ou raio.
 */
export function diagnosticarCondicoesCadastradas(
  parametros: readonly ParametroDobra[],
  material: string,
  espessuraTexto: string,
  raiosTexto: readonly string[],
  ferramentaSelecionada?: string
): DiagnosticoTabelaDobra {
  const matNorm = normalizarChaveTexto(material);
  const espParsed = parseDecimalCalibrado(espessuraTexto, "Espessura");
  if (!matNorm || "error" in espParsed) {
    return { compativeis: [], ambiguo: false, ferramentas: [] };
  }
  const raiosValidos: number[] = [];
  for (const rTxt of raiosTexto) {
    if (!rTxt.trim()) continue;
    const rParsed = parseDecimalCalibrado(rTxt, "Raio");
    if (!("error" in rParsed)) {
      raiosValidos.push(rParsed.value);
    }
  }
  const ferrNorm = normalizarChaveTexto(ferramentaSelecionada);

  const compativeis = parametros.filter((p) => {
    if (normalizarChaveTexto(p.material) !== matNorm) return false;
    if (Math.round(p.espessura_mm * 10000) !== Math.round(espParsed.value * 10000)) return false;
    if (
      raiosValidos.length > 0 &&
      !raiosValidos.some((r) => Math.round(p.raio_interno_mm * 10000) === Math.round(r * 10000))
    ) {
      return false;
    }
    if (ferrNorm && normalizarChaveTexto(p.ferramenta) !== ferrNorm) return false;
    return true;
  });

  // Verifica ambiguidade: mais de uma condição para o mesmo (material, espessura, raio)
  const porRaio = new Map<number, ParametroDobra[]>();
  for (const p of compativeis) {
    const rk = Math.round(p.raio_interno_mm * 10000);
    const list = porRaio.get(rk) || [];
    list.push(p);
    porRaio.set(rk, list);
  }
  const ambiguo = Array.from(porRaio.values()).some((lista) => lista.length > 1);
  const ferramentas = Array.from(new Set(compativeis.map((p) => p.ferramenta))).sort();
  return { compativeis, ambiguo, ferramentas };
}

function parseNumeroPositivo(raw: string, label: string, permiteZero = false): number | string {
  const limpo = raw.trim().replace(",", ".");
  if (!limpo) return `${label} é obrigatório.`;
  const n = Number(limpo);
  if (!Number.isFinite(n)) return `${label} deve ser um número válido.`;
  if (permiteZero ? n < 0 : n <= 0) {
    return permiteZero ? `${label} deve ser >= 0.` : `${label} deve ser maior que 0.`;
  }
  return Object.is(n, -0) ? 0 : n;
}

/**
 * Monta payload estrito para POST /agente-ia/planificar sem presumir K ou dimensões.
 */
export function montarPayloadPlanificacao(
  form: PlanificacaoFormState
): { payload: PlanificacaoRequestPayload } | { error: string } {
  const esp = parseNumeroPositivo(form.espessura_mm, "Espessura (mm)");
  if (typeof esp === "string") return { error: esp };
  if (esp > 100) return { error: "Espessura (mm) deve ser no máximo 100 mm." };

  const materialLimpo = form.material.trim() || null;

  // Valida recortes/furos somente se adicionados explicitamente pelo operador
  const recortesPayload: RecorteFuroBlankInput[] = [];
  for (let i = 0; i < form.recortes.length; i++) {
    const rec = form.recortes[i];
    const qtd = Number(rec.quantidade.trim());
    if (!Number.isInteger(qtd) || qtd < 1 || qtd > 500) {
      return { error: `Recorte/furo ${i + 1}: quantidade deve ser inteiro entre 1 e 500.` };
    }
    if (!rec.evidencia.trim()) {
      return { error: `Recorte/furo ${i + 1}: informe a evidência no desenho (não invente recortes).` };
    }
    let dist: number | null = null;
    if (rec.distancia_linha_dobra_mm.trim() !== "") {
      const dParsed = parseNumeroPositivo(
        rec.distancia_linha_dobra_mm,
        `Distância até linha de dobra do recorte ${i + 1}`,
        true
      );
      if (typeof dParsed === "string") return { error: dParsed };
      dist = dParsed;
    }

    if (rec.tipo === "furo_circular") {
      const diam = parseNumeroPositivo(rec.diametro_mm, `Diâmetro do furo ${i + 1} (mm)`);
      if (typeof diam === "string") return { error: diam };
      recortesPayload.push({
        tipo: "furo_circular",
        quantidade: qtd,
        diametro_mm: diam,
        largura_mm: null,
        comprimento_mm: null,
        distancia_linha_dobra_mm: dist,
        evidencia: rec.evidencia.trim(),
      });
    } else {
      const larg = parseNumeroPositivo(rec.largura_mm, `Largura do recorte ${i + 1} (mm)`);
      if (typeof larg === "string") return { error: larg };
      const comp = parseNumeroPositivo(rec.comprimento_mm, `Comprimento do recorte ${i + 1} (mm)`);
      if (typeof comp === "string") return { error: comp };
      if (rec.tipo === "oblongo" && comp < larg) {
        return { error: `Oblongo ${i + 1}: comprimento deve ser maior ou igual à largura.` };
      }
      recortesPayload.push({
        tipo: rec.tipo,
        quantidade: qtd,
        diametro_mm: null,
        largura_mm: larg,
        comprimento_mm: comp,
        distancia_linha_dobra_mm: dist,
        evidencia: rec.evidencia.trim(),
      });
    }
  }

  // Modo geometria bloqueada (não retangular / conjunto / perfil complexo)
  if (form.modo === "bloqueada") {
    const tipoReal: TipoGeometriaChapa =
      form.tipoBloqueado === "dobrada_complexa" ? "dobrada" : form.tipoBloqueado;
    const isComplexa = form.tipoBloqueado === "dobrada_complexa";
    const geometria: GeometriaPlanificacaoInput = {
      tipo: tipoReal,
      blank_retangular: isComplexa ? true : false,
      largura_blank_mm: null,
      comprimento_blank_mm: null,
      evidencia_blank: form.evidencia_blank.trim(),
      perfil_simples: false,
      largura_constante_mm: null,
      trechos_tangentes_mm: [],
      dobras: [],
      fator_k: null,
      evidencia_fator_k: "",
      abas_externas_mm: [],
      evidencia_abas_externas: "",
    };
    return {
      payload: {
        geometria,
        espessura_mm: esp,
        material: materialLimpo,
        ferramenta: null,
        usar_tabela_cadastrada: false,
        cotagem_dobras_opostas_confirmada: false,
        recortes_furos: recortesPayload,
      },
    };
  }

  // Modo cota explícita do blank
  if (form.modo === "cota_explicita") {
    const lb = parseNumeroPositivo(form.largura_blank_mm, "Largura do blank (mm)");
    if (typeof lb === "string") return { error: lb };
    const cb = parseNumeroPositivo(form.comprimento_blank_mm, "Comprimento do blank (mm)");
    if (typeof cb === "string") return { error: cb };
    if (!form.evidencia_blank.trim()) {
      return { error: "Informe a evidência da cota explícita do blank no desenho." };
    }
    const geometria: GeometriaPlanificacaoInput = {
      tipo: "plana",
      blank_retangular: true,
      largura_blank_mm: lb,
      comprimento_blank_mm: cb,
      evidencia_blank: form.evidencia_blank.trim(),
      perfil_simples: null,
      largura_constante_mm: null,
      trechos_tangentes_mm: [],
      dobras: [],
      fator_k: null,
      evidencia_fator_k: "",
      abas_externas_mm: [],
      evidencia_abas_externas: "",
    };
    return {
      payload: {
        geometria,
        espessura_mm: esp,
        material: materialLimpo,
        ferramenta: null,
        usar_tabela_cadastrada: false,
        cotagem_dobras_opostas_confirmada: false,
        recortes_furos: recortesPayload,
      },
    };
  }

  // Modos dobrados (trechos entre tangências ou abas externas)
  const larguraConst = parseNumeroPositivo(form.largura_constante_mm, "Largura constante (mm)");
  if (typeof larguraConst === "string") return { error: larguraConst };
  if (!form.evidencia_blank.trim()) {
    return { error: "Informe a evidência da seção dobrada no desenho." };
  }
  if (form.dobras.length < 1 || form.dobras.length > 20) {
    return { error: "Informe entre 1 e 20 dobras confirmadas." };
  }

  const dobrasPayload = [];
  for (let i = 0; i < form.dobras.length; i++) {
    const d = form.dobras[i];
    const ang = parseNumeroPositivo(d.angulo_dobra_graus, `Ângulo da dobra ${i + 1} (°)`);
    if (typeof ang === "string") return { error: ang };
    if (ang >= 180) return { error: `Ângulo da dobra ${i + 1} deve estar entre 0° e 180°.` };

    const raio = parseNumeroPositivo(d.raio_interno_mm, `Raio interno da dobra ${i + 1} (mm)`, true);
    if (typeof raio === "string") return { error: raio };
    if (!d.evidencia.trim()) {
      return { error: `Informe a evidência da dobra ${i + 1} no desenho.` };
    }

    let kDobra: number | null = null;
    if (d.fator_k.trim() !== "") {
      const kParsed = parseNumeroPositivo(d.fator_k, `Fator K da dobra ${i + 1}`, true);
      if (typeof kParsed === "string") return { error: kParsed };
      if (kParsed > 0.5) return { error: `Fator K da dobra ${i + 1} deve estar entre 0 e 0,5.` };
      kDobra = kParsed;
    }

    dobrasPayload.push({
      angulo_dobra_graus: ang,
      raio_interno_mm: raio,
      evidencia: d.evidencia.trim(),
      direcao: d.direcao === "cima" || d.direcao === "baixo" ? d.direcao : null,
      fator_k: kDobra,
      ferramenta: d.ferramenta.trim() || null,
      evidencia_fator_k: d.evidencia_fator_k.trim(),
    });
  }

  const segmentosEsperados = form.dobras.length + 1;
  if (form.segmentos_mm.length !== segmentosEsperados) {
    return {
      error: `Informe exatamente ${segmentosEsperados} segmentos para ${form.dobras.length} dobra(s).`,
    };
  }
  const segmentosNum: number[] = [];
  const permiteZeroSeg = form.modo === "dobrada_tangentes";
  for (let i = 0; i < segmentosEsperados; i++) {
    const rotulo =
      form.modo === "dobrada_abas"
        ? `Aba/segmento externo ${i + 1} (mm)`
        : `Trecho reto entre tangências ${i + 1} (mm)`;
    const val = parseNumeroPositivo(form.segmentos_mm[i], rotulo, permiteZeroSeg);
    if (typeof val === "string") return { error: val };
    segmentosNum.push(val);
  }

  if (form.modo === "dobrada_abas" && !form.evidencia_abas_externas.trim()) {
    return { error: "Informe a evidência de que as cotas externas vão até os vértices virtuais." };
  }

  let fatorKGlobal: number | null = null;
  let evidenciaKGlobal = "";
  if (form.fonteK === "explicito") {
    if (form.fatorKGlobal.trim() !== "") {
      const kParsed = parseNumeroPositivo(form.fatorKGlobal, "Fator K documentado", true);
      if (typeof kParsed === "string") return { error: kParsed };
      if (kParsed > 0.5) return { error: "Fator K documentado deve estar entre 0 e 0,5." };
      fatorKGlobal = kParsed;
    }
    evidenciaKGlobal = form.evidenciaFatorKGlobal.trim();
  }

  const geometria: GeometriaPlanificacaoInput = {
    tipo: "dobrada",
    blank_retangular: true,
    largura_blank_mm: null,
    comprimento_blank_mm: null,
    evidencia_blank: form.evidencia_blank.trim(),
    perfil_simples: true,
    largura_constante_mm: larguraConst,
    trechos_tangentes_mm: form.modo === "dobrada_tangentes" ? segmentosNum : [],
    dobras: dobrasPayload,
    fator_k: fatorKGlobal,
    evidencia_fator_k: evidenciaKGlobal,
    abas_externas_mm: form.modo === "dobrada_abas" ? segmentosNum : [],
    evidencia_abas_externas:
      form.modo === "dobrada_abas" ? form.evidencia_abas_externas.trim() : "",
  };

  return {
    payload: {
      geometria,
      espessura_mm: esp,
      material: materialLimpo,
      ferramenta: form.fonteK === "tabela_cadastrada" ? form.ferramentaGlobal.trim() || null : null,
      usar_tabela_cadastrada: form.fonteK === "tabela_cadastrada",
      cotagem_dobras_opostas_confirmada:
        form.modo === "dobrada_abas" ? form.cotagemDobrasOpostasConfirmada : false,
      recortes_furos: recortesPayload,
    },
  };
}

/**
 * Aplica uma planificação confirmada humanamente ao item do orçamento:
 * - Nunca sobrescreve largura_mm/comprimento_mm finais do desenho (não confunde peça dobrada com blank).
 * - Preserva integralmente pendências de divergência ou observações técnicas.
 * - Exige status === "conferir" e confirmação humana explícita.
 */
/** Confirma apenas divergências técnicas identificadas, sem alterar a lista original. */
export function resolverDivergencias<T extends ItemAgentePlanificavel>(
  item: T, justificativa: string, confirmado: boolean
): T {
  const campos: ConferenciaDivergencias["campos"] = [];
  if (item.pendencias.includes(PENDENCIA_MATERIAL)) campos.push("material");
  if (item.pendencias.includes(PENDENCIA_ESPESSURA)) campos.push("espessura");
  const d = item.desenho, pedido = item.pedido;
  const motivo = justificativa.trim();
  if (!confirmado || !motivo || motivo.length > 500 || !campos.length ||
      !d?.material?.trim() || !d.espessura_mm || d.espessura_mm <= 0 || d.espessura_mm > 100 ||
      !pedido?.evidencia.trim() || !d.evidencia.trim() || pedido.evidencia.length > 1000 || d.evidencia.length > 1000 ||
      d.material.length > 120 || (pedido.material?.length ?? 0) > 120 ||
      (campos.includes("material") && (!pedido.material?.trim() ||
        normalizarChaveTexto(pedido.material) === normalizarChaveTexto(d.material))) ||
      (campos.includes("espessura") && (pedido.espessura_mm == null || pedido.espessura_mm === d.espessura_mm))) {
    throw new Error("Confirme os valores divergentes do desenho vigente e informe a justificativa.");
  }
  const divergenciaMaterial = Boolean(pedido.material?.trim()) && normalizarChaveTexto(pedido.material) !== normalizarChaveTexto(d.material);
  const divergenciaEspessura = pedido.espessura_mm != null && pedido.espessura_mm !== d.espessura_mm;
  if (divergenciaMaterial !== campos.includes("material") || divergenciaEspessura !== campos.includes("espessura")) {
    throw new Error("Os valores técnicos mudaram. Revise o desenho e faça nova análise.");
  }
  const pendencias = item.pendencias.filter(p => p !== PENDENCIA_MATERIAL && p !== PENDENCIA_ESPESSURA);
  return {...item, pendencias, status: pendencias.length ? "bloqueado" : "revisar_extracao",
    conferencia_divergencias: {
      campos, material_lista: pedido.material, espessura_lista_mm: pedido.espessura_mm,
      material_confirmado: d.material, espessura_confirmada_mm: d.espessura_mm,
      evidencia_pedido: pedido.evidencia, evidencia_desenho: d.evidencia,
      justificativa: motivo, confirmado: true,
    }};
}

/** Qualquer nova revisão técnica reabre aceite anterior. Não perde pedido ou desenho. */
export function reabrirDivergencias<T extends ItemAgentePlanificavel>(item: T): T {
  const rev = item.conferencia_divergencias;
  if (!rev) return item;
  return {...item, status: "bloqueado", conferencia_divergencias: null,
    pendencias: [...new Set([...item.pendencias,
      ...rev.campos.map(c => c === "material" ? PENDENCIA_MATERIAL : PENDENCIA_ESPESSURA)])]};
}

export function aplicarRevisaoPlanificacaoNoItem<T extends ItemAgentePlanificavel>(
  item: T,
  revisao: RevisaoPlanificacaoConfirmada,
  somenteDesenhos = false
): T {
  if (!revisao.confirmadoPorHumano) {
    throw new Error("Confirmação humana obrigatória para aplicar a planificação.");
  }
  if (
    revisao.resultado.status !== "conferir" ||
    !(Number(revisao.resultado.largura_mm) > 0) ||
    !(Number(revisao.resultado.comprimento_mm) > 0)
  ) {
    throw new Error("Planificação bloqueada ou sem dimensões desenvolvidas válidas não pode ser aplicada.");
  }

  item = reabrirDivergencias(item);
  const correcoes: string[] = [...(revisao.resumoCorrecoes || [])];
  const desenhoBase = item.desenho
    ? { ...item.desenho }
    : {
        material: null,
        espessura_mm: null,
        largura_mm: null,
        comprimento_mm: null,
        evidencia: revisao.resultado.evidencia || "Revisão humana confirmada",
        revisao: null,
      };

  const materialNovo = revisao.material.trim();
  if (materialNovo && normalizarChaveTexto(desenhoBase.material) !== normalizarChaveTexto(materialNovo)) {
    correcoes.push(`Material: ${desenhoBase.material ?? "ausente"} → ${materialNovo}`);
    desenhoBase.material = materialNovo;
  }
  if (
    Number.isFinite(revisao.espessura_mm) &&
    revisao.espessura_mm > 0 &&
    desenhoBase.espessura_mm !== revisao.espessura_mm
  ) {
    correcoes.push(`Espessura: ${desenhoBase.espessura_mm ?? "ausente"} mm → ${revisao.espessura_mm} mm`);
    desenhoBase.espessura_mm = revisao.espessura_mm;
  }

  // Remove somente pendências de ausência resolvidas explicitamente pela revisão confirmada.
  // Divergências (lista x desenho), código, quantidade ou observações do desenho NUNCA são removidas.
  const pendenciasRestantes = item.pendencias.filter((p) => {
    if (p === "Material não confirmado no desenho." && Boolean(desenhoBase.material?.trim())) {
      return false;
    }
    if (
      p === "Espessura não confirmada no desenho (ou não aplicável; revisar)." &&
      desenhoBase.espessura_mm !== null &&
      desenhoBase.espessura_mm > 0
    ) {
      return false;
    }
    if (p === "Dimensões não confirmadas no desenho.") {
      return false;
    }
    return true;
  });

  if (item.pedido?.material && normalizarChaveTexto(item.pedido.material) !== normalizarChaveTexto(desenhoBase.material)
      && !pendenciasRestantes.includes(PENDENCIA_MATERIAL)) pendenciasRestantes.push(PENDENCIA_MATERIAL);
  if (item.pedido?.espessura_mm != null && item.pedido.espessura_mm !== desenhoBase.espessura_mm
      && !pendenciasRestantes.includes(PENDENCIA_ESPESSURA)) pendenciasRestantes.push(PENDENCIA_ESPESSURA);

  let novoStatus = pendenciasRestantes.length ? "bloqueado" : item.status;
  if (pendenciasRestantes.length === 0 && item.status === "bloqueado") {
    novoStatus = somenteDesenhos && item.quantidade === null ? "quantidade_pendente" : "revisar_extracao";
  }

  return {
    ...item,
    desenho: desenhoBase,
    blank: { ...revisao.resultado },
    pendencias: pendenciasRestantes,
    status: novoStatus,
    revisao_planificacao: {
      confirmado_em: new Date().toISOString(),
      correcoes,
      ...(revisao.comercial ? { comercial: revisao.comercial } : {}),
    },
  };
}

/**
 * Avalia se a simulação comercial pode permanecer ativa:
 * bloqueia enquanto houver edição de planificação não confirmada (invalidando prévias anteriores).
 */
export function podeLiberarSimulacao(
  resultado: {
    somente_desenhos?: boolean;
    pendencias: string[];
    itens: ItemAgentePlanificavel[];
  } | null,
  itensEmEdicaoNaoConfirmada: ReadonlySet<number> = new Set()
): boolean {
  if (!resultado || resultado.pendencias.length > 0 || resultado.itens.length === 0) {
    return false;
  }
  if (itensEmEdicaoNaoConfirmada.size > 0) {
    return false;
  }
  return resultado.itens.every(
    (i) =>
      (i.status === "revisar_extracao" ||
        (Boolean(resultado.somente_desenhos) &&
          i.status === "quantidade_pendente" &&
          i.quantidade === null)) &&
      Boolean(i.desenho) &&
      i.blank?.status === "conferir" &&
      Number(i.blank.largura_mm) > 0 &&
      Number(i.blank.comprimento_mm) > 0 &&
      i.pendencias.length === 0
  );
}

/**
 * Gera chave determinística para remontar/invalidar SimulacaoAgente sempre que a
 * planificação confirmada ou os dados técnicos de qualquer item forem alterados.
 */
export function chaveIntegracaoSimulacao(
  itens: readonly ItemAgentePlanificavel[],
  versaoPlanificacao: number
): string {
  const assinatura = itens.map((i) => ({
    c: i.codigo,
    q: i.quantidade,
    m: i.desenho?.material ?? null,
    t: i.desenho?.espessura_mm ?? null,
    bs: i.blank?.status ?? null,
    bl: i.blank?.largura_mm ?? null,
    bc: i.blank?.comprimento_mm ?? null,
    bo: i.blank?.origem ?? null,
    bk: i.blank?.fator_k ?? null,
    rev: i.revisao_planificacao?.confirmado_em ?? null,
    divergencias: i.conferencia_divergencias ?? null,
    plano: i.revisao_planificacao?.comercial ?? null,
    per: i.blank?.perimetro_blank_mm ?? null,
    ent: i.blank?.entradas_laser ?? null,
  }));
  return `v${versaoPlanificacao}:${JSON.stringify(assinatura)}`;
}

export function rotuloOrigemPlanificacao(origem?: string): string {
  switch (origem) {
    case "cota_explicita":
      return "Cota explícita do blank";
    case "desenvolvimento_tangente":
      return "Desenvolvimento por trechos entre tangências";
    case "desenvolvimento_abas_externas":
      return "Desenvolvimento por abas externas (1 dobra)";
    case "desenvolvimento_multiplas_abas_externas":
      return "Desenvolvimento por múltiplas abas externas";
    default:
      return origem || "Desenvolvimento calculado";
  }
}

export function rotuloOrigemK(origemK?: string): string {
  switch (origemK) {
    case "tabela_calibrada":
      return "Tabela calibrada cadastrada";
    case "perfil_explicito":
      return "Fator K explícito do perfil (desenho)";
    case "dobra_explicita":
      return "Fator K explícito por dobra (desenho)";
    default:
      return origemK || "Origem não informada";
  }
}


/** Valores comerciais vindos do cálculo confirmado, não uma estimativa de furos. */
export function cortePlanificadoConfirmado(
  blank: PlanificacaoResultado | null | undefined,
  revisao: RevisaoPlanificacaoComercialPayload | undefined
): { perimetro: string; entradas: string } | null {
  if (!revisao?.recortes_completos || !revisao.confirmado || blank?.status !== "conferir" || revisao.fingerprint_planificacao !== blank.fingerprint_planificacao) return null;
  const w = blank.largura_mm, h = blank.comprimento_mm;
  if (w == null || h == null || !Number.isFinite(w) || !Number.isFinite(h) || w <= 0 || h <= 0) return null;
  const semRecortes = revisao.pedido.recortes_furos.length === 0;
  const p = semRecortes ? Math.round(2 * (w + h) * 10000) / 10000 : blank.perimetro_blank_mm;
  const n = semRecortes ? 1 : blank.entradas_laser;
  if (p == null || !Number.isFinite(p) || p <= 0 || p > 1000000 ||
      n == null || !Number.isInteger(n) || n <= 0 || n > 10000) return null;
  return { perimetro: String(p), entradas: String(n) };
}
