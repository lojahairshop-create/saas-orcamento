export const reservaHabilitada = process.env.NEXT_PUBLIC_ESTOQUE_RESERVA_HABILITADA === "true";
export type Origem = "estoque" | "compra" | "cliente";
export type Escolha = {indice:number; origem:Origem; estoque_id:string|null};
export type PlanoReserva = {fingerprint:string; chapas:Escolha[]};
export type RetalhoMedido = {x:number;y:number;largura:number;comprimento:number};
export type ChapaPlano = {indice:number; material:string;tipo_material:string|null;espessura:number;largura:number;comprimento:number;
  candidatos:RetalhoMedido[]; origem_fixa:Origem|null; estoque_id_fixo:string|null;
  opcoes:{id:string;tipo_registro:string;quantidade:number}[]};
export type PreviaReserva = {fingerprint:string;chapas:ChapaPlano[];sem_arranjo?:boolean;mensagem?:string};
export type ChapaOP = Omit<ChapaPlano,"origem_fixa"|"estoque_id_fixo"|"opcoes"> & {id:string;origem:Origem;estoque_id:string|null;estado:string;confirmacao?:Confirmacao|null};
export type Confirmacao = {acao:"corte"|"liberar";confirmado:true;compra_recebida:boolean;retalhos:RetalhoMedido[]};
const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
async function request<T>(path:string,body?:Confirmacao):Promise<T>{
  const token=localStorage.getItem("token");
  if(!token)throw new Error("Sua sessão expirou.");
  const r=await fetch(base+path,{method:body?"POST":"GET",headers:{"Authorization":"Bearer "+token,"Content-Type":"application/json"},
    cache:"no-store",...(body?{body:JSON.stringify(body)}:{})});
  const j=await r.json().catch(()=>null);
  if(!r.ok)throw new Error(typeof j?.detail==="string"?j.detail:"Não foi possível movimentar o estoque.");
  return j as T;
}
export const reservas={
  plano:(id:string)=>request<PreviaReserva>("/orcamentos/"+encodeURIComponent(id)+"/plano-reserva"),
  chapas:(id:string)=>request<ChapaOP[]>("/producao/"+encodeURIComponent(id)+"/chapas"),
  confirmar:(id:string,chapa:string,body:Confirmacao)=>request<ChapaOP>("/producao/"+encodeURIComponent(id)+"/chapas/"+encodeURIComponent(chapa)+"/confirmar",body),
};

// A coluna quantidade é saldo livre no fluxo novo; o fluxo legado marcava
// a linha inteira como reservada/consumida ou vinculava um orçamento.
export function saldoDisponivel(item:{quantidade:number;status?:string;orcamento_id?:string|null}):number {
  return (item.status===undefined||item.status==="disponivel")&&!item.orcamento_id
    ? Math.max(0,item.quantidade) : 0;
}
