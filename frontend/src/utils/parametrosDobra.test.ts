import { describe, it, expect } from "vitest";
import {
  formatarNumeroCalibrado,
  parseDecimalCalibrado,
  validarParametroDobraForm,
  ParametroDobraFormState,
} from "./parametrosDobra";

const baseForm = (overrides: Partial<ParametroDobraFormState> = {}): ParametroDobraFormState => ({
  material: "AÇO CARBONO SAE 1020",
  espessura_mm: "2.0",
  raio_interno_mm: "3.0",
  ferramenta: "V16-P3",
  fator_k: "0.38",
  metodo: "air_bending",
  matriz_v_mm: "16.0",
  deducao_dobra_90_mm: "",
  origem_calibracao: "Ensaio dobradeira Trumpf 2026-04",
  ...overrides,
});

describe("parametrosDobra", () => {
  it("aceita valores válidos com até 4 casas decimais sem arredondar", () => {
    const res = validarParametroDobraForm(
      baseForm({
        espessura_mm: "0.0001",
        raio_interno_mm: "2.1255",
        fator_k: "0.3812",
        matriz_v_mm: "0.0001",
        deducao_dobra_90_mm: "3.5625",
      })
    );
    expect("payload" in res).toBe(true);
    if ("payload" in res) {
      expect(res.payload.espessura_mm).toBe(0.0001);
      expect(res.payload.raio_interno_mm).toBe(2.1255);
      expect(res.payload.fator_k).toBe(0.3812);
      expect(res.payload.matriz_v_mm).toBe(0.0001);
      expect(res.payload.deducao_dobra_90_mm).toBe(3.5625);
    }
  });

  it("rejeita mais de 4 casas decimais em vez de arredondar silenciosamente", () => {
    expect("error" in parseDecimalCalibrado("0.38126", "Fator K")).toBe(true);
    expect("error" in validarParametroDobraForm(baseForm({ fator_k: "0.38125" }))).toBe(true);
    expect("error" in validarParametroDobraForm(baseForm({ espessura_mm: "0.00004" }))).toBe(true);
    expect("error" in validarParametroDobraForm(baseForm({ raio_interno_mm: "3.00001" }))).toBe(true);
    expect("error" in validarParametroDobraForm(baseForm({ matriz_v_mm: "16.00005" }))).toBe(true);
    expect("error" in validarParametroDobraForm(baseForm({ deducao_dobra_90_mm: "3.60005" }))).toBe(true);
  });

  it("rejeita deducao_dobra_90_mm fisicamente inválida (>= 2*(R+t))", () => {
    const resIgual = validarParametroDobraForm(
      baseForm({ espessura_mm: "2", raio_interno_mm: "3", deducao_dobra_90_mm: "10" })
    );
    expect("error" in resIgual).toBe(true);

    const resMaior = validarParametroDobraForm(
      baseForm({ espessura_mm: "2", raio_interno_mm: "3", deducao_dobra_90_mm: "10.5" })
    );
    expect("error" in resMaior).toBe(true);

    const resValida = validarParametroDobraForm(
      baseForm({ espessura_mm: "2", raio_interno_mm: "3", deducao_dobra_90_mm: "9.9999" })
    );
    expect("payload" in resValida).toBe(true);
  });

  it("formata números calibrados preservando precisão real de até 4 casas", () => {
    expect(formatarNumeroCalibrado(2)).toBe("2.00");
    expect(formatarNumeroCalibrado(2.125)).toBe("2.125");
    expect(formatarNumeroCalibrado(0.0001)).toBe("0.0001");
    expect(formatarNumeroCalibrado(0.3812, 4)).toBe("0.3812");
  });
});
