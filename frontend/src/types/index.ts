export enum OrcamentoStatus {
  RASCUNHO = "rascunho",
  PENDENTE = "pendente",
  APROVADO = "aprovado",
  REPROVADO = "reprovado",
  CANCELADO = "cancelado",
}

export enum TipoVenda {
  PECAS = "pecas",
  EQUIPAMENTO = "equipamento",
}

export interface User {
  id: string;
  email: string;
  nome: string;
}

export interface OperacaoItem {
  nome: string;
  tempo_min: number;
  custo_hora: number;
}

export interface PesosConferidos {
  versao: number;
  metodo_area: string;
  area_fisica_mm2: number;
  densidade_fisica_kg_dm3: number;
  coeficiente_comercial_kg_dm3: number;
  peso_fisico_unitario_kg: number;
  peso_fisico_total_kg: number;
  peso_cobrado_kg: number;
}

export interface OrcamentoItem {
  tempo_corte?: number;
  custo_extra?: number;
  id?: string;
  origem_material?: string;
  descricao: string;
  material: string;
  tipo_material?: string | null;
  espessura: number;
  largura: number;
  comprimento: number;
  perimetro: number;
  num_entradas: number;
  quantidade: number;
  chapa_l: number;
  chapa_c: number;
  preco_kg: number;
  margem_lucro: number;
  beneficiamento?: boolean;
  chapa_arranjada?: boolean;
  preco_pintura_kg?: number;
  valor_pintura?: number;
  valor_final?: number;
  operacoes: OperacaoItem[];
  observacoes?: string | null;

  source_metadata?: { pesos?: PesosConferidos; [key: string]: unknown } | null;

  // Calculados
  velocidade?: number;
  peck?: number;
  tempo_corte_laser?: number;
  area?: number;
  peso_unitario?: number;
  peso_chapa?: number;
  pecas_por_chapa?: number;
  qtd_chapas?: number;
  sobra?: number;
  retalho?: number;
  peso_total?: number;
  custo_mp?: number;
  total_fabricacao?: number;
  custo_basico?: number;
  valor_venda_sem_imp?: number;
  preco_unitario_com_imp?: number;
  preco_total?: number;
  icms?: number;
  ipi?: number;
  pis?: number;
  cofins?: number;
  total_tributos?: number;
  total_nf?: number;
  comissao?: number;
}

export interface ClienteInfo {
  nome: string;
  email?: string;
  telefone?: string;
  cnpj?: string;
  endereco?: string;
  cidade?: string;
  estado: string;
}

export interface Orcamento {
  id: string;
  numero: string;
  status: OrcamentoStatus;
  cliente: ClienteInfo;
  itens: OrcamentoItem[];
  tipo_venda: TipoVenda;
  ipi_rate: number;
  taxa_comissao: number;
  reserva_tecnica_pct?: number;
  condicao_pagamento?: string;
  prazo_entrega?: string;
  frete?: string;
  validade: number;
  observacoes?: string;
  usar_nesting_2d?: boolean;
  nesting_json?: any[];
  
  // Totais
  total_preco: number;
  total_nf: number;
  total_tributos: number;
  total_comissao: number;
  total_peso: number;
  total_peso_fisico_kg?: number | null;
  total_peso_cobrado_kg?: number | null;
  total_custo_mp: number;
  total_fabricacao: number;

  created_at?: string;
  updated_at?: string;
  created_by?: string;
}

export interface ConfigGlobais {
  id?: string;
  icms_padrao: number;
  ipi_padrao: number;
  pis_padrao: number;
  cofins_padrao: number;
  csll_padrao: number;
  irpj_padrao: number;
  comissao_padrao: number;
  base_calculo_padrao: number;
  empresa_nome?: string;
  empresa_cnpj?: string;
  empresa_endereco?: string;
  empresa_telefone?: string;
  empresa_email?: string;
  logo_base64?: string;
}

export interface ImpostoEstado {
  id?: string;
  uf: string;
  nome: string;
  icms_equipamento: number;
  base_calc_equipamento: number;
  icms_pecas: number;
  base_calc_pecas: number;
  ipi_padrao: number;
  csll: number;
}

export interface Material {
  id: string;
  nome: string;
  tipo: string;
  preco_kg: number;
  densidade: number;
}

export interface ParametroLaser {
  id: string;
  material: string;
  espessura: number;
  avanco: number;
  peck: number;
}

export type MetodoDobra = "air_bending" | "bottoming" | "coining";

export interface ParametroDobraInput {
  material: string;
  espessura_mm: number;
  raio_interno_mm: number;
  ferramenta: string;
  fator_k: number;
  metodo: MetodoDobra;
  matriz_v_mm?: number | null;
  deducao_dobra_90_mm?: number | null;
  origem_calibracao: string;
}

export interface ParametroDobra extends ParametroDobraInput {
  id: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export type DirecaoDobra = "cima" | "baixo";
export type TipoGeometriaChapa = "plana" | "dobrada" | "conjunto" | "outra" | "desconhecida";
export type TipoRecorteBlank = "furo_circular" | "recorte_retangular" | "oblongo";

export interface DobraParametrizadaInput {
  angulo_dobra_graus: number | null;
  raio_interno_mm: number | null;
  evidencia: string;
  direcao: DirecaoDobra | null;
  fator_k: number | null;
  ferramenta: string | null;
  evidencia_fator_k: string;
}

export interface GeometriaPlanificacaoInput {
  tipo: TipoGeometriaChapa;
  blank_retangular: boolean | null;
  largura_blank_mm: number | null;
  comprimento_blank_mm: number | null;
  evidencia_blank: string;
  perfil_simples: boolean | null;
  largura_constante_mm: number | null;
  trechos_tangentes_mm: number[];
  dobras: DobraParametrizadaInput[];
  fator_k: number | null;
  evidencia_fator_k: string;
  abas_externas_mm: number[];
  evidencia_abas_externas: string;
}

export interface RecorteFuroBlankInput {
  tipo: TipoRecorteBlank;
  quantidade: number;
  diametro_mm?: number | null;
  largura_mm?: number | null;
  comprimento_mm?: number | null;
  distancia_linha_dobra_mm?: number | null;
  evidencia: string;
}

export interface PlanificacaoRequestPayload {
  geometria: GeometriaPlanificacaoInput;
  espessura_mm: number;
  material: string | null;
  ferramenta: string | null;
  usar_tabela_cadastrada: boolean;
  cotagem_dobras_opostas_confirmada: boolean;
  recortes_furos: RecorteFuroBlankInput[];
}

export interface RevisaoPlanificacaoComercialPayload {
  pedido: PlanificacaoRequestPayload;
  recortes_completos: boolean;
  fingerprint_planificacao: string;
  confirmado: true;
}

export interface DobraResolvida {
  indice: number;
  angulo_dobra_graus: number;
  raio_interno_mm: number;
  direcao?: DirecaoDobra | null;
  fator_k: number;
  origem_k: "tabela_calibrada" | "perfil_explicito" | "dobra_explicita" | string;
  evidencia_fator_k: string;
  recuo_externo_mm: number;
  arco_neutro_mm: number;
  deducao_dobra_mm: number;
  ferramenta?: string | null;
  metodo?: MetodoDobra | null;
  matriz_v_mm?: number | null;
}

export interface PlanificacaoResultado {
  fingerprint_planificacao?: string;
  status: "conferir" | "pendente" | string;
  motivo?: string;
  origem?: string;
  largura_mm?: number;
  comprimento_mm?: number;
  fator_k?: number;
  arcos_neutros_mm?: number[];
  trechos_retos_mm?: number[];
  linhas_dobra_mm?: number[];
  dobras_resolvidas?: DobraResolvida[];
  recuo_externo_mm?: number;
  deducao_dobra_mm?: number;
  recuos_externos_mm?: number[];
  deducoes_dobra_mm?: number[];
  evidencia?: string;
  evidencia_fator_k?: string;
  evidencia_abas_externas?: string;
  area_bruta_blank_mm2?: number;
  area_recortes_mm2?: number;
  area_liquida_blank_mm2?: number;
  perimetro_blank_mm?: number;
  entradas_laser?: number;
  alertas_fabricacao?: string[];
}

export interface CustoOperacao {
  id: string;
  operacao: string;
  custo_hora: number;
}

export interface MedidaChapa {
  id: string;
  descricao: string;
  largura: number;
  comprimento: number;
}

export interface DashboardResumo {
  faturamento_cotado: number;
  faturamento_aprovado: number;
  taxa_aprovacao: number;
  total_orcamentos: number;
  total_aprovados: number;
  total_reprovados: number;
  total_pendentes: number;
  faturamento_por_mes: Array<{
    mes: string;
    cotado: number;
    aprovado: number;
  }>;
}

export interface DXFResult {
  perimetro: number;
  num_entradas: number;
  largura: number;
  comprimento: number;
  area: number;
  furos: number;
  filename?: string;
}

export interface NestingPecaPosicionada {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  rotacionado: boolean;
}

export interface NestingChapaResult {
  pecas: NestingPecaPosicionada[];
  aproveitamento: number;
}

export interface NestingResult {
  chapas: NestingChapaResult[];
  total_chapas: number;
  aproveitamento_medio: number;
}


export interface SimulacaoCenarioResponse {
  fingerprint?: string;
  total_custo_mp: number;
  total_fabricacao: number;
  total_preco: number;
  total_nf: number;
  total_tributos: number;
  total_peso: number;
  total_comissao: number;
  nesting_json?: any[];
  chapas_novas?: number;
  retalhos_utilizados?: number;
  aproveitamento_medio?: number;
  total_bins?: number;
  novos_retalhos_gerados?: number;
  completo: boolean;
  total_pecas_nao_suportadas: number;
  pecas_nao_suportadas: any[];
}

export interface SimulacaoComparacaoResponse {
  classico: SimulacaoCenarioResponse;
  nesting: SimulacaoCenarioResponse;
  comparacao: {
    economia_material: number;
    economia_total: number;
    percentual_economia_material: number;
    percentual_economia_total: number;
  };
}
