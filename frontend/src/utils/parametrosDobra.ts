import { MetodoDobra, ParametroDobraInput } from "@/types";

export const CASAS_DECIMAIS_DOBRA = 4;

export interface ParametroDobraFormState {
  material: string;
  espessura_mm: string;
  raio_interno_mm: string;
  ferramenta: string;
  fator_k: string;
  metodo: MetodoDobra;
  matriz_v_mm: string;
  deducao_dobra_90_mm: string;
  origem_calibracao: string;
}

const REGEX_NUMERO_DECIMAL = /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/;

/**
 * Converte string numérica garantindo no máximo 4 casas decimais sem arredondar silenciosamente.
 */
export function parseDecimalCalibrado(
  raw: string,
  campo: string
): { value: number } | { error: string } {
  const limpo = raw.trim().replace(",", ".");
  if (!limpo || !REGEX_NUMERO_DECIMAL.test(limpo)) {
    return { error: `${campo} deve ser um número válido.` };
  }
  const parteDecimal = limpo.includes(".") ? limpo.split(".")[1] : "";
  const decimaisSignificativos = parteDecimal.replace(/0+$/, "");
  if (decimaisSignificativos.length > CASAS_DECIMAIS_DOBRA) {
    return {
      error: `${campo} aceita no máximo ${CASAS_DECIMAIS_DOBRA} casas decimais (sem arredondamento silencioso).`,
    };
  }
  const num = Number(limpo);
  if (!Number.isFinite(num)) {
    return { error: `${campo} deve ser um número finito válido.` };
  }
  return { value: Object.is(num, -0) ? 0 : num };
}

export function validarParametroDobraForm(
  form: ParametroDobraFormState
): { payload: ParametroDobraInput } | { error: string } {
  const material = form.material.trim();
  const ferramenta = form.ferramenta.trim();
  const origem = form.origem_calibracao.trim();

  if (!material) {
    return { error: "Informe o material (ex.: AÇO CARBONO SAE 1020)." };
  }

  const esp = parseDecimalCalibrado(form.espessura_mm, "Espessura (mm)");
  if ("error" in esp) return esp;
  if (esp.value < 0.0001 || esp.value > 100) {
    return { error: "Espessura deve estar entre 0,0001 e 100 mm." };
  }

  const raio = parseDecimalCalibrado(form.raio_interno_mm, "Raio interno (mm)");
  if ("error" in raio) return raio;
  if (raio.value < 0 || raio.value > 500) {
    return { error: "Raio interno deve estar entre 0 e 500 mm." };
  }

  if (!ferramenta) {
    return { error: "Informe a ferramenta/punção-matriz (ex.: V16-P3)." };
  }

  const fatorK = parseDecimalCalibrado(form.fator_k, "Fator K");
  if ("error" in fatorK) return fatorK;
  if (fatorK.value < 0 || fatorK.value > 0.5) {
    return { error: "Fator K deve estar entre 0 e 0,5." };
  }

  let matrizV: number | null = null;
  if (form.matriz_v_mm.trim() !== "") {
    const parsedMv = parseDecimalCalibrado(form.matriz_v_mm, "Abertura matriz V (mm)");
    if ("error" in parsedMv) return parsedMv;
    if (parsedMv.value < 0.0001 || parsedMv.value > 500) {
      return { error: "Abertura da matriz V deve estar entre 0,0001 e 500 mm." };
    }
    matrizV = parsedMv.value;
  }

  let deducao90: number | null = null;
  if (form.deducao_dobra_90_mm.trim() !== "") {
    const parsedBd = parseDecimalCalibrado(form.deducao_dobra_90_mm, "Dedução dobra 90° (mm)");
    if ("error" in parsedBd) return parsedBd;
    if (parsedBd.value < 0 || parsedBd.value > 500) {
      return { error: "Dedução de dobra 90° deve estar entre 0 e 500 mm." };
    }
    // Comparação em inteiros de 10^-4 mm para evitar imprecisão de ponto flutuante binário
    const bdScaled = Math.round(parsedBd.value * 10000);
    const limiteScaled = 2 * (Math.round(raio.value * 10000) + Math.round(esp.value * 10000));
    if (bdScaled >= limiteScaled) {
      return {
        error: `Dedução de dobra 90° deve ser estritamente menor que 2 × (raio + espessura) (${(
          limiteScaled / 10000
        ).toFixed(4)} mm).`,
      };
    }
    deducao90 = parsedBd.value;
  }

  if (!origem) {
    return { error: "Informe a origem da calibração (ensaio, ficha técnica ou máquina)." };
  }

  return {
    payload: {
      material,
      espessura_mm: esp.value,
      raio_interno_mm: raio.value,
      ferramenta,
      fator_k: fatorK.value,
      metodo: form.metodo,
      matriz_v_mm: matrizV,
      deducao_dobra_90_mm: deducao90,
      origem_calibracao: origem,
    },
  };
}

/**
 * Formata número calibrado preservando todas as casas decimais (até 4) sem arredondar visualmente.
 */
export function formatarNumeroCalibrado(valor: number, minCasas = 2): string {
  const fixo = valor.toFixed(CASAS_DECIMAIS_DOBRA);
  const [inteira, decimal] = fixo.split(".");
  const trim = decimal.replace(/0+$/, "");
  const exibido = trim.length >= minCasas ? trim : decimal.slice(0, minCasas);
  return `${inteira}.${exibido}`;
}
