import {
  User,
  Orcamento,
  ConfigGlobais,
  ImpostoEstado,
  Material,
  ParametroLaser,
  ParametroDobra,
  ParametroDobraInput,
  PlanificacaoRequestPayload,
  PlanificacaoResultado,
  CustoOperacao,
  MedidaChapa,
  DashboardResumo,
  DXFResult,
  NestingResult,
  SimulacaoComparacaoResponse,
} from "@/types";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

class ApiClient {
  private refreshPromise: Promise<string | null> | null = null;

  private getHeaders(contentType: string | null = "application/json"): HeadersInit {
    const headers: HeadersInit = {};
    if (contentType) {
      headers["Content-Type"] = contentType;
    }
    const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    return headers;
  }

  private async handleResponse<T>(response: Response): Promise<T> {
    if (response.status === 204) {
      return {} as T;
    }
    if (!response.ok) {
      let errorMessage = `Erro na requisição (Status: ${response.status})`;
      try {
        const errData = await response.json();
        if (typeof errData.detail === "string") {
          errorMessage = errData.detail;
        } else if (Array.isArray(errData.detail) && errData.detail.length > 0) {
          errorMessage = errData.detail
            .map((e: any) => (typeof e?.msg === "string" ? e.msg : JSON.stringify(e)))
            .join("; ");
        }
      } catch {
        // Ignorar se não for JSON
      }
      const error: any = new Error(errorMessage);
      error.status = response.status;
      throw error;
    }
    return response.json();
  }

  // -------------------------------------------------------------------------
  // Simulação Comparativa
  // -------------------------------------------------------------------------

  async simularComparacao(data: any): Promise<SimulacaoComparacaoResponse> {
    const response = await this.fetchAuth(`${API_BASE_URL}/orcamentos/simular-comparacao`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<SimulacaoComparacaoResponse>(response);
  }

  // Autenticação
  // -------------------------------------------------------------------------

  async login(email: string, password: string): Promise<{ access_token: string; refresh_token?: string; user: User }> {
    const res = await fetch(`${API_BASE_URL}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const data = await this.handleResponse<{ access_token: string; refresh_token?: string; user: User }>(res);
    if (data.access_token) {
      localStorage.setItem("token", data.access_token);
    }
    if (data.refresh_token) {
      localStorage.setItem("refresh_token", data.refresh_token);
    }
    if (data.user?.email) {
      localStorage.setItem("user_email", data.user.email);
    }
    return data;
  }

  async tryRefreshToken(): Promise<string | null> {
    if (typeof window === "undefined") return null;
    if (this.refreshPromise) return this.refreshPromise;

    const rt = localStorage.getItem("refresh_token");
    if (!rt) return null;

    this.refreshPromise = (async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: rt }),
        });
        if (!res.ok) {
          localStorage.removeItem("refresh_token");
          return null;
        }
        const data = await res.json();
        if (data?.access_token) {
          localStorage.setItem("token", data.access_token);
          if (data.refresh_token) {
            localStorage.setItem("refresh_token", data.refresh_token);
          }
          return data.access_token as string;
        }
        return null;
      } catch {
        return null;
      } finally {
        this.refreshPromise = null;
      }
    })();

    return this.refreshPromise;
  }

  async fetchAuth(url: string, init: RequestInit = {}): Promise<Response> {
    const makeHeaders = (tok: string | null): Headers => {
      const h = new Headers(init.headers || {});
      if (tok) h.set("Authorization", `Bearer ${tok}`);
      return h;
    };
    let tok = typeof window !== "undefined" ? localStorage.getItem("token") : null;
    if (!tok && typeof window !== "undefined" && localStorage.getItem("refresh_token")) {
      tok = await this.tryRefreshToken();
    }
    let res = await fetch(url, { ...init, headers: makeHeaders(tok) });
    if (res.status === 401) {
      const novoTok = await this.tryRefreshToken();
      if (novoTok) {
        res = await fetch(url, { ...init, headers: makeHeaders(novoTok) });
      }
    }
    return res;
  }

  /** Abre documentos HTML/PDF via header Authorization + Blob, sem jamais expor JWT na URL. */
  async abrirDocumentoHtml(path: string): Promise<boolean> {
    const win = typeof window !== "undefined" ? window.open("", "_blank") : null;
    if (win) {
      win.document.write(
        "<!doctype html><html><body style='font-family:system-ui,sans-serif;padding:32px;color:#334155'>Carregando documento...</body></html>"
      );
    }
    try {
      const url = path.startsWith("http") ? path : `${API_BASE_URL}${path}`;
      const res = await this.fetchAuth(url, { method: "GET" });
      if (!res.ok) {
        if (win) win.close();
        return false;
      }
      const html = await res.text();
      const blob = new Blob([html], { type: "text/html;charset=utf-8" });
      const blobUrl = URL.createObjectURL(blob);
      if (win) {
        win.location.href = blobUrl;
      } else if (typeof window !== "undefined") {
        window.open(blobUrl, "_blank");
      }
      setTimeout(() => URL.revokeObjectURL(blobUrl), 120000);
      return true;
    } catch {
      if (win) win.close();
      return false;
    }
  }

  async logout(): Promise<void> {
    localStorage.removeItem("token");
    localStorage.removeItem("refresh_token");
  }

  async getMe(): Promise<User> {
    const res = await this.fetchAuth(`${API_BASE_URL}/auth/me`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<User>(res);
  }

  // -------------------------------------------------------------------------
  // Orçamentos
  // -------------------------------------------------------------------------

  async createOrcamento(data: any): Promise<Orcamento> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<Orcamento>(res);
  }

  async getOrcamentos(status?: string, page = 1, perPage = 20, search?: string): Promise<{ items: any[]; total: number; page: number; per_page: number }> {
    const query = new URLSearchParams({
      page: page.toString(),
      per_page: perPage.toString(),
    });
    if (status) {
      query.append("status", status);
    }
    if (search) {
      query.append("search", search);
    }
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/?${query.toString()}`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse(res);
  }

  async getItensParaNesting(status?: string, orcamentos?: string): Promise<any[]> {
    const query = new URLSearchParams();
    if (status) {
      query.append("status", status);
    }
    if (orcamentos) {
      query.append("orcamentos", orcamentos);
    }
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/itens-para-nesting?${query.toString()}`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<any[]>(res);
  }

  async updateItemNesting(itemId: string, data: any): Promise<any> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/itens/${itemId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<any>(res);
  }

  async bulkUpdateItemsNesting(itemIds: string[], fields: any): Promise<{ status: string; updated_count: number }> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/itens/bulk-update`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item_ids: itemIds, fields }),
    });
    return this.handleResponse<{ status: string; updated_count: number }>(res);
  }

  async getOrcamento(id: string): Promise<Orcamento> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/${id}`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<Orcamento>(res);
  }

  async updateOrcamento(id: string, data: any): Promise<Orcamento> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<Orcamento>(res);
  }

  async listarRevisoes(id: string): Promise<{id:string;created_at:string}[]> {
    const res=await fetch(API_BASE_URL+'/orcamentos/'+id+'/revisoes',{headers:this.getHeaders()});
    return this.handleResponse(res);
  }
  async obterRevisao(id:string,revisao:string):Promise<Record<string,unknown>> {
    const res=await fetch(API_BASE_URL+'/orcamentos/'+id+'/revisoes/'+revisao,{headers:this.getHeaders()});
    return this.handleResponse(res);
  }

  async updateStatus(
    id: string,
    status: string,
    prazoOp?: string,
    plano?: import("./reservaProducao").PlanoReserva,
    numeroOrcamento?: string
  ): Promise<Orcamento> {
    const numeroLimpo = numeroOrcamento?.trim();
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/${id}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status,
        ...(prazoOp ? { prazo_op: prazoOp } : {}),
        ...(numeroLimpo ? { numero_orcamento: numeroLimpo } : {}),
        ...(plano ? { plano_estoque: plano } : {}),
      }),
    });
    return this.handleResponse<Orcamento>(res);
  }

  async deleteOrcamento(id: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/${id}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<void>(res);
  }

  async downloadPdf(id: string, filename: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/${id}/pdf`, {
      method: "GET",
    });
    if (!res.ok) {
      throw new Error("Erro ao baixar PDF");
    }
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename.endsWith(".pdf") ? filename : `${filename}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  }

  // -------------------------------------------------------------------------
  // Configurações Globais e Auxiliares
  // -------------------------------------------------------------------------

  async getConfigGlobais(): Promise<ConfigGlobais> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/globais`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<ConfigGlobais>(res);
  }

  async saveConfigGlobais(data: ConfigGlobais): Promise<ConfigGlobais> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/globais`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<ConfigGlobais>(res);
  }

  async getImpostosEstados(): Promise<ImpostoEstado[]> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/impostos-estados`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<ImpostoEstado[]>(res);
  }

  async updateImpostoEstado(uf: string, data: any): Promise<ImpostoEstado> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/impostos-estados/${uf}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<ImpostoEstado>(res);
  }

  async getMateriais(): Promise<Material[]> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/materiais`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<Material[]>(res);
  }

  async createMaterial(data: any): Promise<Material> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/materiais`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<Material>(res);
  }

  async updateMaterial(id: string, data: any): Promise<Material> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/materiais/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<Material>(res);
  }

  async deleteMaterial(id: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/materiais/${id}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<void>(res);
  }

  async getParametrosLaser(material?: string): Promise<ParametroLaser[]> {
    const url = material
      ? `${API_BASE_URL}/configuracoes/parametros-laser?material=${encodeURIComponent(material)}`
      : `${API_BASE_URL}/configuracoes/parametros-laser`;
    const res = await this.fetchAuth(url, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<ParametroLaser[]>(res);
  }

  async createParametroLaser(data: any): Promise<ParametroLaser> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/parametros-laser`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<ParametroLaser>(res);
  }

  async updateParametroLaser(id: string, data: any): Promise<ParametroLaser> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/parametros-laser/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<ParametroLaser>(res);
  }

  async deleteParametroLaser(id: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/parametros-laser/${id}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<void>(res);
  }

  async getParametrosDobra(material?: string, espessuraMm?: number): Promise<ParametroDobra[]> {
    const query = new URLSearchParams();
    if (material && material.trim()) {
      query.append("material", material.trim());
    }
    if (espessuraMm !== undefined && !Number.isNaN(espessuraMm)) {
      query.append("espessura_mm", espessuraMm.toString());
    }
    const qs = query.toString();
    const url = qs
      ? `${API_BASE_URL}/configuracoes/parametros-dobra?${qs}`
      : `${API_BASE_URL}/configuracoes/parametros-dobra`;
    const res = await this.fetchAuth(url, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<ParametroDobra[]>(res);
  }

  async createParametroDobra(data: ParametroDobraInput): Promise<ParametroDobra> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/parametros-dobra`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<ParametroDobra>(res);
  }

  async updateParametroDobra(id: string, data: ParametroDobraInput): Promise<ParametroDobra> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/parametros-dobra/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<ParametroDobra>(res);
  }

  async deleteParametroDobra(id: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/parametros-dobra/${id}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<void>(res);
  }

  async planificarPeca(payload: PlanificacaoRequestPayload): Promise<PlanificacaoResultado> {
    const res = await this.fetchAuth(`${API_BASE_URL}/agente-ia/planificar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(30000),
    });
    return this.handleResponse<PlanificacaoResultado>(res);
  }

  async getCustosOperacao(): Promise<CustoOperacao[]> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/custos-operacao`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<CustoOperacao[]>(res);
  }

  async createCustoOperacao(data: { operacao: string; custo_hora: number }): Promise<CustoOperacao> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/custos-operacao`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<CustoOperacao>(res);
  }

  async updateCustoOperacao(id: string, data: any): Promise<CustoOperacao> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/custos-operacao/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<CustoOperacao>(res);
  }

  async deleteCustoOperacao(id: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/custos-operacao/${id}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<void>(res);
  }

  async aplicarPresetFFCaldeiraria(): Promise<CustoOperacao[]> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/custos-operacao/preset-ff-caldeiraria`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<CustoOperacao[]>(res);
  }

  async getMedidasChapas(): Promise<MedidaChapa[]> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/medidas-chapas`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<MedidaChapa[]>(res);
  }

  async createMedidaChapa(data: any): Promise<MedidaChapa> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/medidas-chapas`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<MedidaChapa>(res);
  }

  async deleteMedidaChapa(id: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/configuracoes/medidas-chapas/${id}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<void>(res);
  }

  // -------------------------------------------------------------------------
  // Estoque
  // -------------------------------------------------------------------------

  async getEstoque(): Promise<any[]> {
    const res = await this.fetchAuth(`${API_BASE_URL}/estoque/`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<any[]>(res);
  }

  async createEstoque(data: any): Promise<any> {
    const res = await this.fetchAuth(`${API_BASE_URL}/estoque/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<any>(res);
  }

  async updateEstoque(id: string, data: any): Promise<any> {
    const res = await this.fetchAuth(`${API_BASE_URL}/estoque/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<any>(res);
  }

  async deleteEstoque(id: string): Promise<void> {
    const res = await this.fetchAuth(`${API_BASE_URL}/estoque/${id}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<void>(res);
  }

  async obterSugestaoEstoque(data: any): Promise<any> {
    const res = await this.fetchAuth(`${API_BASE_URL}/estoque/sugestao`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<any>(res);
  }

  // -------------------------------------------------------------------------
  // Engenharia
  // -------------------------------------------------------------------------

  async processarDxf(file: File, splitParts: boolean = false): Promise<any> {
    const formData = new FormData();
    formData.append("file", file);

    const url = splitParts
      ? `${API_BASE_URL}/engenharia/processar-dxf?split_parts=true`
      : `${API_BASE_URL}/engenharia/processar-dxf`;

    const res = await this.fetchAuth(url, {
      method: "POST",
      body: formData,
    });
    return this.handleResponse<any>(res);
  }

  async calcularNesting(data: any): Promise<NestingResult> {
    const res = await this.fetchAuth(`${API_BASE_URL}/engenharia/nesting`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<NestingResult>(res);
  }

  async darBaixaNesting(data: any): Promise<{ status: string; avisos: string[] }> {
    const res = await this.fetchAuth(`${API_BASE_URL}/engenharia/dar-baixa-nesting`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return this.handleResponse<{ status: string; avisos: string[] }>(res);
  }

  async getNestingStatus(): Promise<{ habilitado: boolean }> {
    const res = await this.fetchAuth(`${API_BASE_URL}/config/nesting-status`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<{ habilitado: boolean }>(res);
  }

  async revisarNesting(data: any): Promise<any> {
    const res = await this.fetchAuth(`${API_BASE_URL}/orcamentos/revisao-nesting`, {
      method: 'POST', headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
    });
    return this.handleResponse<any>(res);
  }

  // -------------------------------------------------------------------------
  // Dashboard
  // -------------------------------------------------------------------------

  async getDashboardResumo(): Promise<DashboardResumo> {
    const res = await this.fetchAuth(`${API_BASE_URL}/dashboard/resumo`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
    });
    return this.handleResponse<DashboardResumo>(res);
  }
}

export const api = new ApiClient();
