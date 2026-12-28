export type OrdemResumo = {
  id: string; orcamento_id: string; numero: string; orcamento_numero: string;
  cliente_nome: string; prazo_entrega: string|null; status: string; created_at: string;
};
export type ItemOP = {
  item_id: string; descricao: string; codigo: string|null; revisao: string|null; arquivo: string|null;
  dimensao_exibicao?: string|null; observacoes?: string|null;
  quantidade: number; material: string; tipo_material: string|null; espessura_mm: number;
  largura_mm: number; comprimento_mm: number; perimetro_mm: number; entradas_laser: number;
  peso_origem?: "estimativa_fisica_cadastro" | "legado_nao_conferido";
  peso_unitario_kg: number; peso_total_kg: number; chapa_l_mm: number; chapa_c_mm: number;
  qtd_chapas: number; origem_material: string|null; tempo_corte_laser_min_registrado: number;
  operacoes: {nome:string|null; tempo_min_registrado:number|null}[];
};
export type Ordem = OrdemResumo & {itens:ItemOP[]; pendencias:{item_id:string;mensagem:string}[]};
const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export const producaoHabilitada = process.env.NEXT_PUBLIC_ORDENS_PRODUCAO_HABILITADAS === "true";
async function get<T>(path:string):Promise<T> {
  const token=localStorage.getItem("token");
  if(!token) throw new Error("Sua sessão expirou.");
  const res=await fetch(base+"/producao"+path,{headers:{Authorization:"Bearer "+token},cache:"no-store"});
  if(!res.ok) throw new Error("Não foi possível consultar a ordem de produção.");
  return res.json();
}
export const producao={
  listar:(offset=0)=>get<OrdemResumo[]>("/?offset="+offset),
  obter:(id:string)=>get<Ordem>("/"+encodeURIComponent(id)),
  porOrcamento:(id:string)=>get<Ordem|null>("/orcamento/"+encodeURIComponent(id))
};
