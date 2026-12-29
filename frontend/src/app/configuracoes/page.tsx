"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import AppLayout from "@/components/layout/AppLayout";
import ConfiguracaoIATab from "@/components/configuracoes/ConfiguracaoIATab";
import { Card } from "@/components/ui/Card";
import { Table, TableRow, TableCell } from "@/components/ui/Table";
import { Input } from "@/components/ui/Input";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Select";
import { api } from "@/lib/api";
import {
  formatarNumeroCalibrado,
  validarParametroDobraForm,
} from "@/utils/parametrosDobra";
import {
  ConfigGlobais,
  ImpostoEstado,
  Material,
  ParametroLaser,
  ParametroDobra,
  MetodoDobra,
  CustoOperacao,
} from "@/types";
import {
  FileText,
  DollarSign,
  Zap,
  Clock,
  Plus,
  Trash2,
  Save,
  CheckCircle,
  Edit,
  Copy,
  Building,
  Image,
  Wrench,
  AlertTriangle,
  Sparkles,
} from "lucide-react";

const METODO_DOBRA_LABELS: Record<MetodoDobra, string> = {
  air_bending: "Dobramento ao ar (Air Bending)",
  bottoming: "Encosto / Bottoming",
  coining: "Cunhagem (Coining)",
};

const EMPTY_DOBRA_FORM = {
  material: "AÇO CARBONO SAE 1020",
  espessura_mm: "",
  raio_interno_mm: "",
  ferramenta: "",
  fator_k: "",
  metodo: "air_bending" as MetodoDobra,
  matriz_v_mm: "",
  deducao_dobra_90_mm: "",
  origem_calibracao: "",
};

type ConfigTab = "impostos" | "materiais" | "laser" | "dobras" | "custos" | "empresa" | "ia";

function ConfiguracoesContent() {
  const searchParams = useSearchParams();
  const tabParam = searchParams.get("tab") as ConfigTab | null;
  const [activeTab, setActiveTab] = useState<ConfigTab>(
    tabParam && ["impostos", "materiais", "laser", "dobras", "custos", "empresa", "ia"].includes(tabParam)
      ? tabParam
      : "ia"
  );
  const [loading, setLoading] = useState(true);
  const [saveLoading, setSaveLoading] = useState(false);

  // Tab 1: Impostos
  const [configsGlobais, setConfigsGlobais] = useState<ConfigGlobais>({
    icms_padrao: 0.18,
    ipi_padrao: 0.05,
    pis_padrao: 0.0065,
    cofins_padrao: 0.03,
    csll_padrao: 0.0108,
    irpj_padrao: 0.012,
    comissao_padrao: 0.03,
    base_calculo_padrao: 1.0,
  });
  const [impostosEstados, setImpostosEstados] = useState<ImpostoEstado[]>([]);

  // Tab 2: Materiais
  const [materiais, setMateriais] = useState<Material[]>([]);
  const [editingMaterialId, setEditingMaterialId] = useState<string | null>(null);
  const [materialForm, setMaterialForm] = useState({
    nome: "AÇO CARBONO",
    tipo: "",
    preco_kg: 0,
    densidade: 7.86,
  });

  // Tab 3: Parâmetros Laser
  const [parametrosLaser, setParametrosLaser] = useState<ParametroLaser[]>([]);
  const [laserForm, setLaserForm] = useState({
    material: "AÇO CARBONO",
    espessura: 1.0,
    avanco: 3000,
    peck: 1.0,
  });

  // Tab 4: Custos Operação
  const [custosOperacao, setCustosOperacao] = useState<CustoOperacao[]>([]);
  const [novaOperacaoForm, setNovaOperacaoForm] = useState({ operacao: "", custo_hora: "120" });
  const [custosBusy, setCustosBusy] = useState(false);
  const [custosError, setCustosError] = useState<string | null>(null);
  const [custosSuccess, setCustosSuccess] = useState<string | null>(null);

  // Tab 6: Parâmetros Calibrados de Dobra
  const [parametrosDobra, setParametrosDobra] = useState<ParametroDobra[]>([]);
  const [editingDobraId, setEditingDobraId] = useState<string | null>(null);
  const [dobraForm, setDobraForm] = useState(EMPTY_DOBRA_FORM);
  const [dobraFiltroMaterial, setDobraFiltroMaterial] = useState("");
  const [dobraError, setDobraError] = useState<string | null>(null);
  const [dobraSuccess, setDobraSuccess] = useState<string | null>(null);
  const [dobraSaving, setDobraSaving] = useState(false);

  useEffect(() => {
    if (tabParam && ["impostos", "materiais", "laser", "dobras", "custos", "empresa", "ia"].includes(tabParam)) {
      setActiveTab(tabParam);
    }
  }, [tabParam]);

  async function loadData() {
    if (activeTab === "ia") {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      if (activeTab === "impostos" || activeTab === "empresa") {
        const globais = await api.getConfigGlobais();
        if (globais) setConfigsGlobais(globais);
        if (activeTab === "impostos") {
          const estados = await api.getImpostosEstados();
          setImpostosEstados(estados || []);
        }
      } else if (activeTab === "materiais") {
        const list = await api.getMateriais();
        setMateriais(list || []);
      } else if (activeTab === "laser") {
        const list = await api.getParametrosLaser();
        setParametrosLaser(list || []);
      } else if (activeTab === "dobras") {
        setDobraError(null);
        const list = await api.getParametrosDobra();
        setParametrosDobra(list || []);
      } else if (activeTab === "custos") {
        const list = await api.getCustosOperacao();
        setCustosOperacao(list || []);
      }
    } catch (err: any) {
      console.error("Erro ao carregar configurações:", err);
      if (activeTab === "dobras") {
        setDobraError(err?.message || "Erro ao carregar parâmetros de dobra.");
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
  }, [activeTab]);

  // Salvar impostos globais
  const handleSaveImpostos = async () => {
    setSaveLoading(true);
    try {
      await api.saveConfigGlobais(configsGlobais);
      alert("Configurações fiscais salvas com sucesso!");
    } catch (err) {
      alert("Erro ao salvar configurações fiscais.");
    } finally {
      setSaveLoading(false);
    }
  };

  const handleSaveEmpresa = async () => {
    setSaveLoading(true);
    try {
      await api.saveConfigGlobais(configsGlobais);
      alert("Informações da empresa salvas com sucesso!");
    } catch (err) {
      alert("Erro ao salvar informações da empresa.");
    } finally {
      setSaveLoading(false);
    }
  };

  // Salvar impostos de estado inline
  const handleUpdateEstado = async (uf: string, field: string, value: number) => {
    const estado = impostosEstados.find((est) => est.uf === uf);
    if (!estado) return;

    const payload = {
      uf: estado.uf,
      nome: estado.nome,
      icms_equipamento: estado.icms_equipamento,
      base_calc_equipamento: estado.base_calc_equipamento,
      icms_pecas: estado.icms_pecas,
      base_calc_pecas: estado.base_calc_pecas,
      ipi_padrao: estado.ipi_padrao,
      csll: estado.csll,
      [field]: value,
    };

    try {
      await api.updateImpostoEstado(uf, payload);
    } catch (err) {
      console.error(err);
    }
  };

  // Materiais CRUD
  const handleCreateMaterial = async () => {
    if (!materialForm.tipo) {
      alert("Informe o tipo/especificação do material.");
      return;
    }
    try {
      await api.createMaterial(materialForm);
      setMaterialForm({ nome: "AÇO CARBONO", tipo: "", preco_kg: 0, densidade: 7.86 });
      loadData();
    } catch (err) {
      alert("Erro ao criar material");
    }
  };

  const handleUpdateMaterial = async () => {
    if (!editingMaterialId) return;
    if (!materialForm.tipo) {
      alert("Informe o tipo/especificação do material.");
      return;
    }
    try {
      await api.updateMaterial(editingMaterialId, materialForm);
      setMaterialForm({ nome: "AÇO CARBONO", tipo: "", preco_kg: 0, densidade: 7.86 });
      setEditingMaterialId(null);
      loadData();
    } catch (err) {
      alert("Erro ao atualizar material");
    }
  };

  const handleEditMaterial = (mat: Material) => {
    setMaterialForm({
      nome: mat.nome,
      tipo: mat.tipo,
      preco_kg: mat.preco_kg,
      densidade: mat.densidade,
    });
    setEditingMaterialId(mat.id);
  };

  const handleDuplicateMaterial = (mat: Material) => {
    setMaterialForm({
      nome: mat.nome,
      tipo: `${mat.tipo} (Cópia)`,
      preco_kg: mat.preco_kg,
      densidade: mat.densidade,
    });
    setEditingMaterialId(null);
  };

  const handleCancelEdit = () => {
    setMaterialForm({ nome: "AÇO CARBONO", tipo: "", preco_kg: 0, densidade: 7.86 });
    setEditingMaterialId(null);
  };

  const handleDeleteMaterial = async (id: string) => {
    if (!window.confirm("Excluir este material?")) return;
    try {
      await api.deleteMaterial(id);
      if (editingMaterialId === id) {
        handleCancelEdit();
      }
      loadData();
    } catch (err) {
      alert("Erro ao deletar material");
    }
  };

  // Parâmetros Laser CRUD
  const handleCreateLaser = async () => {
    try {
      await api.createParametroLaser(laserForm);
      loadData();
    } catch (err) {
      alert("Erro ao criar parâmetro laser");
    }
  };

  const handleDeleteLaser = async (id: string) => {
    if (!window.confirm("Excluir este parâmetro?")) return;
    try {
      await api.deleteParametroLaser(id);
      loadData();
    } catch (err) {
      alert("Erro ao deletar parâmetro");
    }
  };

  // Custo Operação CRUD
  const handleUpdateCustoHora = async (id: string, operacao: string, custo_hora: number) => {
    setCustosError(null);
    setCustosSuccess(null);
    if (!Number.isFinite(custo_hora) || custo_hora <= 0) {
      setCustosError("Informe um custo/hora maior que zero.");
      return;
    }
    try {
      const updated = await api.updateCustoOperacao(id, { operacao, custo_hora });
      setCustosOperacao((prev) => prev.map((item) => (item.id === id ? updated : item)));
      setCustosSuccess(`Custo/hora de ${updated.operacao} atualizado para R$ ${updated.custo_hora.toFixed(2)}.`);
    } catch (err: any) {
      setCustosError(err?.message || "Erro ao atualizar custo/hora.");
    }
  };

  const handleCreateCustoOperacao = async () => {
    setCustosError(null);
    setCustosSuccess(null);
    const operacao = novaOperacaoForm.operacao.trim().toUpperCase();
    const custo_hora = parseFloat(novaOperacaoForm.custo_hora);
    if (!operacao) {
      setCustosError("Informe o nome da operação (ex: SERRA, SOLDA TIG, ACABAMENTO).");
      return;
    }
    if (!Number.isFinite(custo_hora) || custo_hora <= 0) {
      setCustosError("Informe um custo/hora válido maior que zero.");
      return;
    }
    setCustosBusy(true);
    try {
      const created = await api.createCustoOperacao({ operacao, custo_hora });
      setNovaOperacaoForm({ operacao: "", custo_hora: "120" });
      const list = await api.getCustosOperacao();
      setCustosOperacao(list || []);
      setCustosSuccess(`Operação ${created.operacao} cadastrada (R$ ${created.custo_hora.toFixed(2)}/h).`);
    } catch (err: any) {
      setCustosError(err?.message || "Erro ao cadastrar operação.");
    } finally {
      setCustosBusy(false);
    }
  };

  const handleDeleteCustoOperacao = async (op: CustoOperacao) => {
    if (!window.confirm(`Excluir a operação "${op.operacao}"?`)) return;
    setCustosError(null);
    setCustosSuccess(null);
    setCustosBusy(true);
    try {
      await api.deleteCustoOperacao(op.id);
      setCustosOperacao((prev) => prev.filter((item) => item.id !== op.id));
      setCustosSuccess(`Operação ${op.operacao} removida.`);
    } catch (err: any) {
      setCustosError(err?.message || "Erro ao excluir operação.");
    } finally {
      setCustosBusy(false);
    }
  };

  const handleAplicarPresetFF = async () => {
    const ok = window.confirm(
      "Aplicar tabela de referência industrial de custos/hora?\n\n" +
        "• Corte Laser: R$ 350,00/h\n" +
        "• Serra: R$ 120,00/h\n" +
        "• Dobra: R$ 100,00/h\n" +
        "• Usinagem Interna: R$ 180,00/h\n" +
        "• Solda TIG / MIG-MAG: R$ 180,00/h\n" +
        "• Acabamento: R$ 120,00/h\n" +
        "• Preparação e Inspeção / Set-up: R$ 100,00/h\n" +
        "• Calandragem / Caldeiraria / Montagem / Embalagem / Terceirizados\n\n" +
        "Operações faltantes serão cadastradas e as existentes na tabela terão seu valor/hora atualizado."
    );
    if (!ok) return;
    setCustosError(null);
    setCustosSuccess(null);
    setCustosBusy(true);
    try {
      const list = await api.aplicarPresetFFCaldeiraria();
      setCustosOperacao(list || []);
      setCustosSuccess("Tabela de referência industrial aplicada com sucesso.");
    } catch (err: any) {
      setCustosError(err?.message || "Erro ao aplicar tabela de referência industrial.");
    } finally {
      setCustosBusy(false);
    }
  };

  // Parâmetros Calibrados de Dobra CRUD
  const handleSaveDobra = async () => {
    setDobraError(null);
    setDobraSuccess(null);
    const parsed = validarParametroDobraForm(dobraForm);
    if ("error" in parsed) {
      setDobraError(parsed.error || "Confira os campos informados.");
      return;
    }
    setDobraSaving(true);
    try {
      if (editingDobraId) {
        await api.updateParametroDobra(editingDobraId, parsed.payload);
        setDobraSuccess("Parâmetro de dobra atualizado com sucesso.");
      } else {
        await api.createParametroDobra(parsed.payload);
        setDobraSuccess("Parâmetro de dobra cadastrado com sucesso.");
      }
      setDobraForm(EMPTY_DOBRA_FORM);
      setEditingDobraId(null);
      const list = await api.getParametrosDobra();
      setParametrosDobra(list || []);
    } catch (err: any) {
      setDobraError(err?.message || "Erro ao salvar parâmetro de dobra.");
    } finally {
      setDobraSaving(false);
    }
  };

  const handleEditDobra = (item: ParametroDobra) => {
    setDobraError(null);
    setDobraSuccess(null);
    setEditingDobraId(item.id);
    setDobraForm({
      material: item.material,
      espessura_mm: String(item.espessura_mm),
      raio_interno_mm: String(item.raio_interno_mm),
      ferramenta: item.ferramenta,
      fator_k: String(item.fator_k),
      metodo: item.metodo,
      matriz_v_mm: item.matriz_v_mm !== null && item.matriz_v_mm !== undefined ? String(item.matriz_v_mm) : "",
      deducao_dobra_90_mm:
        item.deducao_dobra_90_mm !== null && item.deducao_dobra_90_mm !== undefined
          ? String(item.deducao_dobra_90_mm)
          : "",
      origem_calibracao: item.origem_calibracao,
    });
  };

  const handleCancelEditDobra = () => {
    setEditingDobraId(null);
    setDobraForm(EMPTY_DOBRA_FORM);
    setDobraError(null);
    setDobraSuccess(null);
  };

  const handleDeleteDobra = async (id: string) => {
    if (!window.confirm("Excluir este parâmetro calibrado de dobra?")) return;
    setDobraError(null);
    setDobraSuccess(null);
    try {
      await api.deleteParametroDobra(id);
      if (editingDobraId === id) {
        handleCancelEditDobra();
      }
      setDobraSuccess("Parâmetro de dobra excluído.");
      const list = await api.getParametrosDobra();
      setParametrosDobra(list || []);
    } catch (err: any) {
      setDobraError(err?.message || "Erro ao excluir parâmetro de dobra.");
    }
  };

  const parametrosDobraFiltrados = dobraFiltroMaterial.trim()
    ? parametrosDobra.filter((item) => {
        const needle = dobraFiltroMaterial.trim().toLowerCase();
        return (
          item.material.toLowerCase().includes(needle) ||
          item.ferramenta.toLowerCase().includes(needle) ||
          item.origem_calibracao.toLowerCase().includes(needle)
        );
      })
    : parametrosDobra;

  return (
    <AppLayout>
      <div className="flex flex-col gap-6">
        {/* Title */}
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Configurações da Empresa</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Cadastros e preços exclusivos da sua empresa. Revise os dados fiscais e os valores antes de emitir propostas.
          </p>
        </div>

        {/* Tab Selector */}
        <div className="flex flex-wrap border border-slate-200 gap-1 bg-white rounded-xl p-1.5 shadow-2xs">
          <button
            onClick={() => setActiveTab("ia")}
            className={`flex-1 min-w-[130px] flex items-center justify-center gap-2 py-2 px-2.5 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "ia"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            <Sparkles className="h-4 w-4" /> IA & Prompt
          </button>
          <button
            onClick={() => setActiveTab("impostos")}
            className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2 px-2.5 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "impostos"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            <FileText className="h-4 w-4" /> Impostos / UFs
          </button>
          <button
            onClick={() => setActiveTab("empresa")}
            className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2 px-2.5 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "empresa"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            <Building className="h-4 w-4" /> Empresa
          </button>
          <button
            onClick={() => setActiveTab("materiais")}
            className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2 px-2.5 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "materiais"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            <DollarSign className="h-4 w-4" /> Materiais
          </button>
          <button
            onClick={() => setActiveTab("laser")}
            className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2 px-2.5 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "laser"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            <Zap className="h-4 w-4" /> Laser / Peck
          </button>
          <button
            onClick={() => setActiveTab("dobras")}
            className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2 px-2.5 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "dobras"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            <Wrench className="h-4 w-4" /> Dobras / Fator K
          </button>
          <button
            onClick={() => setActiveTab("custos")}
            className={`flex-1 min-w-[120px] flex items-center justify-center gap-2 py-2 px-2.5 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "custos"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            <Clock className="h-4 w-4" /> Custos / Hora
          </button>
        </div>

        {/* Tab 0: IA & Prompt FF */}
        {activeTab === "ia" && <ConfiguracaoIATab />}

        {/* Tab 1: Impostos */}
        {activeTab === "impostos" && !loading && (
          <div className="flex flex-col gap-6">
            <Card
              header="Impostos Globais Federais/Administrativos"
              footer={
                <div className="flex justify-end">
                  <Button onClick={handleSaveImpostos} loading={saveLoading} className="flex items-center gap-1.5">
                    <Save className="h-4.5 w-4.5" /> Salvar Configurações
                  </Button>
                </div>
              }
            >
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <Input
                  label="PIS (%)"
                  type="number"
                  step="0.0001"
                  value={configsGlobais.pis_padrao * 100}
                  onChange={(e) =>
                    setConfigsGlobais({
                      ...configsGlobais,
                      pis_padrao: parseFloat(e.target.value) / 100,
                    })
                  }
                />
                <Input
                  label="COFINS (%)"
                  type="number"
                  step="0.01"
                  value={configsGlobais.cofins_padrao * 100}
                  onChange={(e) =>
                    setConfigsGlobais({
                      ...configsGlobais,
                      cofins_padrao: parseFloat(e.target.value) / 100,
                    })
                  }
                />
                <Input
                  label="CSLL (%)"
                  type="number"
                  step="0.01"
                  value={configsGlobais.csll_padrao * 100}
                  onChange={(e) =>
                    setConfigsGlobais({
                      ...configsGlobais,
                      csll_padrao: parseFloat(e.target.value) / 100,
                    })
                  }
                />
                <Input
                  label="IRPJ (%)"
                  type="number"
                  step="0.01"
                  value={configsGlobais.irpj_padrao * 100}
                  onChange={(e) =>
                    setConfigsGlobais({
                      ...configsGlobais,
                      irpj_padrao: parseFloat(e.target.value) / 100,
                    })
                  }
                />
              </div>
            </Card>

            <Card header="Alíquotas e Base de Cálculo ICMS por Estado">
              <Table headers={["UF", "Estado", "ICMS Equipamento (%)", "BC Equipamento (%)", "ICMS Peças (%)", "BC Peças (%)"]}>
                {impostosEstados.map((est) => (
                  <TableRow key={est.uf}>
                    <TableCell className="font-bold text-slate-800">{est.uf}</TableCell>
                    <TableCell>{est.nome}</TableCell>
                    <TableCell>
                      <input
                        type="number"
                        step="0.1"
                        className="bg-transparent border-b border-gray-200 focus:border-blue-500 w-16 text-center focus:outline-none"
                        defaultValue={est.icms_equipamento * 100}
                        onBlur={(e) =>
                          handleUpdateEstado(est.uf, "icms_equipamento", parseFloat(e.target.value) / 100)
                        }
                      />
                    </TableCell>
                    <TableCell>
                      <input
                        type="number"
                        step="0.1"
                        className="bg-transparent border-b border-gray-200 focus:border-blue-500 w-16 text-center focus:outline-none"
                        defaultValue={est.base_calc_equipamento * 100}
                        onBlur={(e) =>
                          handleUpdateEstado(est.uf, "base_calc_equipamento", parseFloat(e.target.value) / 100)
                        }
                      />
                    </TableCell>
                    <TableCell>
                      <input
                        type="number"
                        step="0.1"
                        className="bg-transparent border-b border-gray-200 focus:border-blue-500 w-16 text-center focus:outline-none"
                        defaultValue={est.icms_pecas * 100}
                        onBlur={(e) =>
                          handleUpdateEstado(est.uf, "icms_pecas", parseFloat(e.target.value) / 100)
                        }
                      />
                    </TableCell>
                    <TableCell>
                      <input
                        type="number"
                        step="0.1"
                        className="bg-transparent border-b border-gray-200 focus:border-blue-500 w-16 text-center focus:outline-none"
                        defaultValue={est.base_calc_pecas * 100}
                        onBlur={(e) =>
                          handleUpdateEstado(est.uf, "base_calc_pecas", parseFloat(e.target.value) / 100)
                        }
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </Table>
            </Card>
          </div>
        )}

        {/* Tab 2: Materiais */}
        {activeTab === "materiais" && !loading && (
          <div className="flex flex-col gap-6">
            {/* Adicionar / Editar Material Form */}
            <Card header={editingMaterialId ? "Editar Material" : "Cadastrar Novo Material"}>
              <div className="grid grid-cols-1 md:grid-cols-5 gap-4 items-end">
                <Select
                  label="Nome do Material"
                  value={materialForm.nome}
                  onChange={(e) => {
                    const nome = e.target.value;
                    let densidade = 7.86;
                    if (nome === "ALUMÍNIO") {
                      densidade = 2.71;
                    }
                    setMaterialForm({ ...materialForm, nome, densidade });
                  }}
                  options={[
                    { value: "AÇO CARBONO", label: "AÇO CARBONO" },
                    { value: "INOX", label: "INOX" },
                    { value: "ALUMÍNIO", label: "ALUMÍNIO" },
                    { value: "OUTROS", label: "OUTROS" },
                  ]}
                />
                <Input
                  label="Especificação/Tipo"
                  placeholder="Ex: A 304, S 1020"
                  value={materialForm.tipo}
                  onChange={(e) => setMaterialForm({ ...materialForm, tipo: e.target.value })}
                />
                <Input
                  label="Preço por KG (R$)"
                  type="number"
                  step="0.01"
                  value={materialForm.preco_kg}
                  onChange={(e) => setMaterialForm({ ...materialForm, preco_kg: parseFloat(e.target.value) || 0 })}
                />
                <Input
                  label="Densidade (kg/m²·mm)"
                  type="number"
                  step="0.001"
                  value={materialForm.densidade}
                  onChange={(e) => setMaterialForm({ ...materialForm, densidade: parseFloat(e.target.value) || 0 })}
                />
                <div className="flex gap-2">
                  {editingMaterialId ? (
                    <>
                      <Button onClick={handleUpdateMaterial} className="flex-1 flex items-center justify-center gap-1 h-10">
                        <Save className="h-4 w-4" /> Salvar
                      </Button>
                      <Button onClick={handleCancelEdit} variant="secondary" className="flex-1 h-10">
                        Cancelar
                      </Button>
                    </>
                  ) : (
                    <Button onClick={handleCreateMaterial} className="w-full flex items-center justify-center gap-1 h-10">
                      <Plus className="h-4 w-4" /> Cadastrar
                    </Button>
                  )}
                </div>
              </div>
            </Card>

            {/* List of Materials */}
            <Card header="Tabela de Preços e Materiais">
              <Table headers={["Material", "Tipo / Especificação", "Preço por KG (R$)", "Densidade (kg/m²·mm)", "Ações"]}>
                {materiais.map((mat) => (
                  <TableRow key={mat.id} className={editingMaterialId === mat.id ? "bg-blue-950/10 border-l-2 border-blue-500" : ""}>
                    <TableCell className="font-bold text-slate-800">{mat.nome}</TableCell>
                    <TableCell>{mat.tipo}</TableCell>
                    <TableCell>R$ {mat.preco_kg.toFixed(2)}</TableCell>
                    <TableCell>{mat.densidade.toFixed(3)}</TableCell>
                    <TableCell>
                      <div className="flex gap-1.5">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => handleEditMaterial(mat)}
                          className="p-1.5 text-teal-600 hover:bg-blue-950/20"
                          title="Editar Material"
                        >
                          <Edit className="h-4 w-4" />
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => handleDuplicateMaterial(mat)}
                          className="p-1.5 text-amber-400 hover:bg-amber-950/20"
                          title="Duplicar Material"
                        >
                          <Copy className="h-4 w-4" />
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => handleDeleteMaterial(mat.id)}
                          className="p-1.5 text-red-400 hover:bg-red-950/20"
                          title="Excluir Material"
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </Table>
            </Card>
          </div>
        )}

        {/* Tab 3: Parâmetros Laser */}
        {activeTab === "laser" && !loading && (
          <div className="flex flex-col gap-6">
            <Card header="Cadastrar Parâmetros por Espessura">
              <div className="grid grid-cols-1 md:grid-cols-5 gap-4 items-end">
                <Select
                  label="Material"
                  value={laserForm.material}
                  onChange={(e) => setLaserForm({ ...laserForm, material: e.target.value })}
                  options={[
                    { value: "AÇO CARBONO", label: "AÇO CARBONO" },
                    { value: "INOX", label: "INOX" },
                    { value: "ALUMÍNIO", label: "ALUMÍNIO" },
                  ]}
                />
                <Input
                  label="Espessura (mm)"
                  type="number"
                  step="0.01"
                  value={laserForm.espessura}
                  onChange={(e) => setLaserForm({ ...laserForm, espessura: parseFloat(e.target.value) || 0.0 })}
                />
                <Input
                  label="Avanço (mm/min)"
                  type="number"
                  value={laserForm.avanco}
                  onChange={(e) => setLaserForm({ ...laserForm, avanco: parseInt(e.target.value) || 0 })}
                />
                <Input
                  label="Peck (segundos)"
                  type="number"
                  step="0.1"
                  value={laserForm.peck}
                  onChange={(e) => setLaserForm({ ...laserForm, peck: parseFloat(e.target.value) || 0.0 })}
                />
                <Button onClick={handleCreateLaser} className="flex items-center justify-center gap-1 h-10">
                  <Plus className="h-4 w-4" /> Adicionar
                </Button>
              </div>
            </Card>

            <Card header="Tabela de Avanços do Corte Laser">
              <Table headers={["Material", "Espessura (mm)", "Velocidade Avanço (mm/min)", "Tempo Peck (s)", "Ações"]}>
                {parametrosLaser.map((param) => (
                  <TableRow key={param.id}>
                    <TableCell className="font-bold text-slate-800">{param.material}</TableCell>
                    <TableCell>{param.espessura.toFixed(2)} mm</TableCell>
                    <TableCell>{param.avanco} mm/min</TableCell>
                    <TableCell>{param.peck} s</TableCell>
                    <TableCell>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => handleDeleteLaser(param.id)}
                        className="p-1.5 text-red-400 hover:bg-red-950/20"
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </Table>
            </Card>
          </div>
        )}

        {/* Tab 4: Parâmetros Calibrados de Dobra */}
        {activeTab === "dobras" && !loading && (
          <div className="flex flex-col gap-6">
            <div className="rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3 text-xs text-amber-900 flex items-start gap-2.5">
              <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Tabela Calibrada de Planificação (sem estimativa nem interpolação)</p>
                <p className="mt-0.5 text-amber-800">
                  O motor de planificação consulta exclusivamente os parâmetros calibrados deste usuário.
                  Valores ausentes nunca são presumidos ou interpolados; quando houver mais de uma ferramenta
                  para o mesmo material, espessura e raio interno, a correspondência ambígua é bloqueada até
                  que a ferramenta exata seja informada.
                </p>
              </div>
            </div>

            {dobraError && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-700">
                {dobraError}
              </div>
            )}
            {dobraSuccess && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-700 flex items-center gap-2">
                <CheckCircle className="h-4 w-4 shrink-0" />
                <span>{dobraSuccess}</span>
              </div>
            )}

            <Card
              header={
                editingDobraId
                  ? "Editar Parâmetro Calibrado de Dobra"
                  : "Cadastrar Parâmetro Calibrado de Dobra"
              }
            >
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <Input
                    label="Material"
                    list="materiais-dobra-sugestoes"
                    placeholder="Ex: AÇO CARBONO SAE 1020"
                    value={dobraForm.material}
                    onChange={(e) => setDobraForm({ ...dobraForm, material: e.target.value })}
                  />
                  <datalist id="materiais-dobra-sugestoes">
                    <option value="AÇO CARBONO SAE 1020" />
                    <option value="AÇO CARBONO" />
                    <option value="INOX 304" />
                    <option value="INOX 316L" />
                    <option value="ALUMÍNIO 5052" />
                    <option value="AÇO GALVANIZADO" />
                  </datalist>
                </div>
                <Input
                  label="Espessura (mm)"
                  type="number"
                  step="0.0001"
                  min="0.0001"
                  max="100"
                  placeholder="Ex: 2.0"
                  value={dobraForm.espessura_mm}
                  onChange={(e) => setDobraForm({ ...dobraForm, espessura_mm: e.target.value })}
                />
                <Input
                  label="Raio Interno (mm)"
                  type="number"
                  step="0.0001"
                  min="0"
                  max="500"
                  placeholder="Ex: 3.0"
                  value={dobraForm.raio_interno_mm}
                  onChange={(e) => setDobraForm({ ...dobraForm, raio_interno_mm: e.target.value })}
                />
                <Input
                  label="Ferramenta (Punção / Matriz)"
                  placeholder="Ex: V16-P3"
                  value={dobraForm.ferramenta}
                  onChange={(e) => setDobraForm({ ...dobraForm, ferramenta: e.target.value })}
                />
                <Input
                  label="Fator K (0 a 0,5)"
                  type="number"
                  step="0.0001"
                  min="0"
                  max="0.5"
                  placeholder="Ex: 0.38"
                  value={dobraForm.fator_k}
                  onChange={(e) => setDobraForm({ ...dobraForm, fator_k: e.target.value })}
                />
                <Select
                  label="Método de Dobra"
                  value={dobraForm.metodo}
                  onChange={(e) =>
                    setDobraForm({ ...dobraForm, metodo: e.target.value as MetodoDobra })
                  }
                  options={[
                    { value: "air_bending", label: METODO_DOBRA_LABELS.air_bending },
                    { value: "bottoming", label: METODO_DOBRA_LABELS.bottoming },
                    { value: "coining", label: METODO_DOBRA_LABELS.coining },
                  ]}
                />
                <Input
                  label="Abertura Matriz V (mm) — opcional"
                  type="number"
                  step="0.0001"
                  min="0.0001"
                  max="500"
                  placeholder="Ex: 16.0"
                  value={dobraForm.matriz_v_mm}
                  onChange={(e) => setDobraForm({ ...dobraForm, matriz_v_mm: e.target.value })}
                />
                <Input
                  label="Dedução Dobra 90° (mm) — opcional"
                  type="number"
                  step="0.0001"
                  min="0"
                  max="500"
                  placeholder="Ex: 3.60"
                  value={dobraForm.deducao_dobra_90_mm}
                  onChange={(e) =>
                    setDobraForm({ ...dobraForm, deducao_dobra_90_mm: e.target.value })
                  }
                />
                <Input
                  label="Origem da Calibração (obrigatório)"
                  placeholder="Ex: Ensaio dobradeira Trumpf 2026-04"
                  value={dobraForm.origem_calibracao}
                  onChange={(e) =>
                    setDobraForm({ ...dobraForm, origem_calibracao: e.target.value })
                  }
                />
              </div>
              <div className="mt-4 flex justify-end gap-2">
                {editingDobraId && (
                  <Button variant="secondary" onClick={handleCancelEditDobra}>
                    Cancelar Edição
                  </Button>
                )}
                <Button
                  onClick={handleSaveDobra}
                  loading={dobraSaving}
                  className="flex items-center gap-1.5"
                >
                  {editingDobraId ? (
                    <>
                      <Save className="h-4 w-4" /> Salvar Alterações
                    </>
                  ) : (
                    <>
                      <Plus className="h-4 w-4" /> Cadastrar Parâmetro
                    </>
                  )}
                </Button>
              </div>
            </Card>

            <Card header="Parâmetros Calibrados de Dobra Cadastrados">
              <div className="mb-4 max-w-sm">
                <Input
                  label="Filtrar por material, ferramenta ou origem"
                  placeholder="Ex: 1020, V16-P3, Trumpf..."
                  value={dobraFiltroMaterial}
                  onChange={(e) => setDobraFiltroMaterial(e.target.value)}
                />
              </div>
              {parametrosDobraFiltrados.length === 0 ? (
                <p className="text-xs text-slate-500 py-6 text-center">
                  Nenhum parâmetro calibrado de dobra cadastrado.
                </p>
              ) : (
                <Table
                  headers={[
                    "Material",
                    "Esp. (mm)",
                    "Raio Int. (mm)",
                    "Ferramenta",
                    "Fator K",
                    "Método",
                    "Matriz V (mm)",
                    "Dedução 90° (mm)",
                    "Origem da Calibração",
                    "Ações",
                  ]}
                >
                  {parametrosDobraFiltrados.map((item) => (
                    <TableRow
                      key={item.id}
                      className={
                        editingDobraId === item.id
                          ? "bg-blue-950/10 border-l-2 border-blue-500"
                          : ""
                      }
                    >
                      <TableCell className="font-bold text-slate-800">{item.material}</TableCell>
                      <TableCell>{formatarNumeroCalibrado(item.espessura_mm)}</TableCell>
                      <TableCell>{formatarNumeroCalibrado(item.raio_interno_mm)}</TableCell>
                      <TableCell className="font-medium">{item.ferramenta}</TableCell>
                      <TableCell className="font-mono font-semibold">
                        {formatarNumeroCalibrado(item.fator_k, 4)}
                      </TableCell>
                      <TableCell>{METODO_DOBRA_LABELS[item.metodo] || item.metodo}</TableCell>
                      <TableCell>
                        {item.matriz_v_mm !== null && item.matriz_v_mm !== undefined
                          ? formatarNumeroCalibrado(item.matriz_v_mm)
                          : "—"}
                      </TableCell>
                      <TableCell>
                        {item.deducao_dobra_90_mm !== null && item.deducao_dobra_90_mm !== undefined
                          ? formatarNumeroCalibrado(item.deducao_dobra_90_mm)
                          : "—"}
                      </TableCell>
                      <TableCell className="max-w-xs truncate" title={item.origem_calibracao}>
                        {item.origem_calibracao}
                      </TableCell>
                      <TableCell>
                        <div className="flex gap-1.5">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => handleEditDobra(item)}
                            className="p-1.5 text-teal-600 hover:bg-blue-950/20"
                            title="Editar Parâmetro de Dobra"
                          >
                            <Edit className="h-4 w-4" />
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => handleDeleteDobra(item.id)}
                            className="p-1.5 text-red-400 hover:bg-red-950/20"
                            title="Excluir Parâmetro de Dobra"
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </Table>
              )}
            </Card>
          </div>
        )}

        {/* Tab 5: Custos/Hora */}
        {activeTab === "custos" && !loading && (
          <div className="flex flex-col gap-6">
            {custosError && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-700">
                {custosError}
              </div>
            )}
            {custosSuccess && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-700 flex items-center gap-2">
                <CheckCircle className="h-4 w-4 shrink-0" />
                <span>{custosSuccess}</span>
              </div>
            )}

            <Card header="Cadastrar Nova Operação de Fabricação">
              <div className="grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
                <div className="md:col-span-2">
                  <Input
                    label="Nome da Operação"
                    list="operacoes-ff-sugestoes"
                    placeholder="Ex: SERRA, SOLDA TIG, ACABAMENTO, EMBALAGEM..."
                    value={novaOperacaoForm.operacao}
                    onChange={(e) => setNovaOperacaoForm({ ...novaOperacaoForm, operacao: e.target.value })}
                  />
                  <datalist id="operacoes-ff-sugestoes">
                    <option value="SERRA" />
                    <option value="SOLDA TIG" />
                    <option value="SOLDA MIG/MAG" />
                    <option value="CALANDRAGEM" />
                    <option value="ACABAMENTO" />
                    <option value="PREPARAÇÃO E INSPEÇÃO" />
                    <option value="POLIMENTO E ESCOVAMENTO" />
                    <option value="DECAPAGEM E PASSIVAÇÃO" />
                    <option value="JATEAMENTO" />
                    <option value="PINTURA" />
                    <option value="GALVANIZAÇÃO" />
                    <option value="EMBALAGEM" />
                    <option value="SERVIÇOS TERCEIRIZADOS" />
                  </datalist>
                </div>
                <Input
                  label="Custo por Hora (R$)"
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={novaOperacaoForm.custo_hora}
                  onChange={(e) => setNovaOperacaoForm({ ...novaOperacaoForm, custo_hora: e.target.value })}
                />
                <Button
                  onClick={handleCreateCustoOperacao}
                  loading={custosBusy}
                  className="flex items-center justify-center gap-1.5 h-10"
                >
                  <Plus className="h-4 w-4" /> Adicionar Operação
                </Button>
              </div>
            </Card>

            <Card
              header={
                <div className="flex flex-wrap items-center justify-between gap-2 w-full">
                  <span>Custo / Hora Cobrado por Operação de Fabricação</span>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={handleAplicarPresetFF}
                    loading={custosBusy}
                    className="text-xs"
                  >
                    Aplicar Tabela Referência Industrial
                  </Button>
                </div>
              }
            >
              <Table headers={["Operação de Fabricação", "Custo por Hora (R$)", "Ações"]}>
                {custosOperacao.map((op) => {
                  const protegida = op.operacao === "CORTE LASER" || op.operacao === "SET-UP";
                  return (
                    <TableRow key={`${op.id}-${op.custo_hora}`}>
                      <TableCell className="font-semibold text-slate-800">{op.operacao}</TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <span className="text-slate-500 font-bold">R$</span>
                          <input
                            type="number"
                            step="0.01"
                            min="0.01"
                            className="bg-transparent border-b border-gray-200 focus:border-blue-500 w-24 px-1 focus:outline-none font-semibold text-slate-700"
                            defaultValue={op.custo_hora}
                            onBlur={(e) => {
                              const parsed = parseFloat(e.target.value);
                              if (Number.isFinite(parsed) && parsed > 0 && parsed !== op.custo_hora) {
                                handleUpdateCustoHora(op.id, op.operacao, parsed);
                              }
                            }}
                          />
                        </div>
                      </TableCell>
                      <TableCell>
                        {protegida ? (
                          <span className="text-[11px] text-slate-400">Obrigatória</span>
                        ) : (
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={custosBusy}
                            onClick={() => handleDeleteCustoOperacao(op)}
                            className="p-1.5 text-red-400 hover:bg-red-950/20"
                            title="Excluir Operação"
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </Table>
            </Card>
          </div>
        )}

        {/* Tab 5: Empresa */}
        {activeTab === "empresa" && !loading && (
          <div className="flex flex-col gap-6">
            <Card
              header="Dados Corporativos & Logo da Empresa"
              footer={
                <div className="flex justify-end">
                  <Button onClick={handleSaveEmpresa} loading={saveLoading} className="flex items-center gap-1.5">
                    <Save className="h-4.5 w-4.5" /> Salvar Informações
                  </Button>
                </div>
              }
            >
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
                {/* Inputs de dados */}
                <div className="lg:col-span-2 flex flex-col gap-4">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <Input
                      label="Nome da Empresa (Razão Social / Nome Fantasia)"
                      placeholder="Ex: Metal Cut Indústria Metalúrgica"
                      value={configsGlobais.empresa_nome || ""}
                      onChange={(e) =>
                        setConfigsGlobais({
                          ...configsGlobais,
                          empresa_nome: e.target.value,
                        })
                      }
                    />
                    <Input
                      label="CNPJ"
                      placeholder="Ex: 00.000.000/0000-00"
                      value={configsGlobais.empresa_cnpj || ""}
                      onChange={(e) =>
                        setConfigsGlobais({
                          ...configsGlobais,
                          empresa_cnpj: e.target.value,
                        })
                      }
                    />
                  </div>
                  <Input
                    label="Endereço da Empresa (Faturamento/Produção)"
                    placeholder="Ex: Av. Principal, 1000 - Distrito Industrial - Sorocaba/SP"
                    value={configsGlobais.empresa_endereco || ""}
                    onChange={(e) =>
                      setConfigsGlobais({
                        ...configsGlobais,
                        empresa_endereco: e.target.value,
                      })
                    }
                  />
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <Input
                      label="E-mail Comercial"
                      placeholder="Ex: comercial@suaempresa.com.br"
                      value={configsGlobais.empresa_email || ""}
                      onChange={(e) =>
                        setConfigsGlobais({
                          ...configsGlobais,
                          empresa_email: e.target.value,
                        })
                      }
                    />
                    <Input
                      label="Telefone / WhatsApp"
                      placeholder="Ex: (15) 3222-2222"
                      value={configsGlobais.empresa_telefone || ""}
                      onChange={(e) =>
                        setConfigsGlobais({
                          ...configsGlobais,
                          empresa_telefone: e.target.value,
                        })
                      }
                    />
                  </div>
                </div>

                {/* Bloco de Upload da Logo */}
                <div className="flex flex-col items-center justify-center border border-gray-200 bg-white rounded-xl p-6 gap-4">
                  <span className="text-xs font-bold text-slate-600 self-start">LOGO DA EMPRESA (PDF / HTML)</span>
                  
                  {configsGlobais.logo_base64 ? (
                    <div className="relative w-full h-44 border border-gray-200 rounded-xl bg-gray-50 flex items-center justify-center p-4">
                      <img
                        src={configsGlobais.logo_base64}
                        alt="Logo da Empresa"
                        className="max-h-full max-w-full object-contain"
                      />
                      <Button
                        size="sm"
                        variant="danger"
                        className="absolute bottom-2 right-2 p-1.5 h-auto text-xs"
                        onClick={() =>
                          setConfigsGlobais({
                            ...configsGlobais,
                            logo_base64: "",
                          })
                        }
                      >
                        Remover Logo
                      </Button>
                    </div>
                  ) : (
                    <label className="w-full h-44 border-2 border-dashed border-gray-200 hover:border-blue-500 rounded-xl bg-white flex flex-col items-center justify-center gap-2 cursor-pointer transition-colors">
                      <Image className="h-10 w-10 text-slate-500" />
                      <span className="text-xs font-bold text-slate-600">Selecionar Imagem</span>
                      <span className="text-[10px] text-slate-600">Recomendado: PNG ou JPG até 1MB</span>
                      <input
                        type="file"
                        accept="image/png, image/jpeg, image/jpg"
                        className="hidden"
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          if (file) {
                            if (file.size > 1024 * 1024) {
                              alert("A imagem da logo deve ter no máximo 1MB.");
                              return;
                            }
                            const reader = new FileReader();
                            reader.onloadend = () => {
                              setConfigsGlobais({
                                ...configsGlobais,
                                logo_base64: reader.result as string,
                              });
                            };
                            reader.readAsDataURL(file);
                          }
                        }}
                      />
                    </label>
                  )}
                </div>
              </div>
            </Card>
          </div>
        )}

        {/* Loader generic fallback */}
        {loading && activeTab !== "ia" && (
          <div className="h-64 flex items-center justify-center">
            <div className="animate-spin rounded-full h-8 w-8 border-2 border-teal-700 border-t-transparent" />
          </div>
        )}
      </div>
    </AppLayout>
  );
}

export default function ConfiguracoesPage() {
  return (
    <Suspense
      fallback={
        <AppLayout>
          <div className="h-64 flex items-center justify-center">
            <div className="animate-spin rounded-full h-8 w-8 border-2 border-teal-700 border-t-transparent" />
          </div>
        </AppLayout>
      }
    >
      <ConfiguracoesContent />
    </Suspense>
  );
}
