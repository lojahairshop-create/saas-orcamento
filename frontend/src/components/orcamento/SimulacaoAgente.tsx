"use client";
import {useEffect,useState,useRef} from "react";
import type {ContornoCotasPayload} from "@/utils/contornoCotas";
import type {PesosConferidos,PlanificacaoResultado,RevisaoPlanificacaoComercialPayload} from "@/types";
import {cortePlanificadoConfirmado, type ConferenciaDivergencias} from "@/utils/planificacaoAgente";
import {
  contextosPrecificacao,
  valorVigente,
  type ChapaComercialPayload,
  type RespostaContextual,
} from "../../utils/simulacaoComercial";
import SalvarRascunhoAgente,{type DadosRascunho} from "./SalvarRascunhoAgente";
import ChatAgente,{type ContextoChat,type PropostaChat} from "./ChatAgente";

type Sugestao={nome:string;evidencia:string;tempo_min:number|null;base:'unitario'|'lote'|null;justificativa:string};
type Op={nome:string;tempo:string;base:'unitario'|'lote'|'';sugestao?:Sugestao};
export type ItemSimulacaoAgente={conferencia_divergencias?:ConferenciaDivergencias|null;blank?:PlanificacaoResultado|null;revisao_planificacao?:{comercial?:RevisaoPlanificacaoComercialPayload}|null;codigo:string;quantidade:number|null;status:string;arquivo?:string|null;desenho:{material:string|null;espessura_mm:number|null;largura_mm:number|null;comprimento_mm:number|null;descricao?:string|null;revisao?:string|null;roteiro?:Sugestao[]}|null};
type Material={id:string;nome:string;tipo:string;preco_kg:number;densidade:number};
type Chapa={id:string;descricao:string;largura:number;comprimento:number};
type Catalogo={materiais:Material[];chapas:Chapa[];custos:{operacao:string;custo_hora:number}[]};
type Linha={quantidade:number;material_id:string;chapa_id:string;perimetro:string;entradas:string;setup:string;custoExtra:string;custoExtraDesc:string;cliente:boolean;ops:Op[]};
export type CenarioEconomicoInput={indice:number;cenario_id?:string;nome?:string;politica?:string;chapa_id:string|null;formato:[number,number];chapas:ChapaComercialPayload[]};
type CenarioEconomicoResultado={cenario_id?:string;chapa_id:string;nome?:string|null;politica?:string|null;formato:[number,number];formatos_utilizados?:[number,number][];completo:boolean;quantidade_chapas:number;chapas_estoque_inteiras?:number;chapas_estoque_retalhos?:number;chapas_compra_nova?:number;chapas_cliente?:number;area_comprada_mm2:number;area_bruta_total_mm2?:number;area_estoque_mm2?:number;area_compra_nova_mm2?:number;area_credito_retalho_mm2:number;area_cobrada_mm2:number;aproveitamento_liquido_percentual:number;retalhos_aproveitaveis_count:number;custo_aquisicao_mp:number;custo_mp_estoque_reposicao?:number;custo_mp_compra_nova?:number;desembolso_compra_bruto?:number;custo_fabricacao?:number;total_nf:number;melhor_economico:boolean;melhor_area_bruta:boolean;melhor_aproveitamento?:boolean;diferenca_vs_melhor_nf:number};
type ComparacaoEconomica={melhor_indice_economico:number;melhor_indice_area_bruta:number;melhor_indice_aproveitamento?:number;divergencia_menor_area_bruta:boolean;divergencia_maior_aproveitamento?:boolean;economia_vs_menor_area_bruta_nf:number;economia_vs_menor_area_bruta_mp:number;economia_vs_maior_aproveitamento_nf?:number;economia_vs_maior_aproveitamento_mp?:number;cenarios:CenarioEconomicoResultado[];criterio:string;reserva_realizada?:boolean;otimo_global_garantido?:boolean};
export type ArranjoComercial={indice:number;completo:boolean;chapa_id:string|null;formato:[number,number];gap:number;rotacoes:number[]|null;modoEstoque?:boolean;politica?:string;nomeCenario?:string;materialIdTravado?:string;espessuraTravada?:number;itens:{id:string;outer:[number,number][];holes:[number,number][][];area_liquida_mm2:number;perimetro?:number;num_entradas?:number;cotas_confirmadas?:ContornoCotasPayload}[];chapas:ChapaComercialPayload[]};
type Resultado={completo:boolean;liberado_para_rascunho?:boolean;reserva_realizada?:boolean;estoque_revalidado?:boolean;total_peso?:number;total_peso_fisico_kg?:number;total_peso_cobrado_kg?:number;custo_mp_estoque_reposicao?:number;custo_mp_chapa_estoque_reposicao?:number;custo_mp_retalho_reposicao?:number;custo_mp_compra_nova?:number;desembolso_compra_bruto?:number;consumo_estoque_previsto?:{estoque_id:string;tipo_registro:string;dimensao:[number,number];quantidade:number;disponivel_na_consulta:number}[];items_calculados?:{pesos?:PesosConferidos;peso_total:number;custo_mp:number;total_fabricacao:number;custo_extra?:number;reserva_tecnica?:number;tempo_corte_laser:number;total_nf:number}[];fingerprint?:string;total_custo_mp?:number;total_fabricacao?:number;total_custo_extra?:number;total_reserva_tecnica?:number;total_preco?:number;total_tributos?:number;total_comissao?:number;total_nf?:number;bins_utilizados?:{origem?:string;tipo_registro?:string;dimensao?:[number,number];analise_cobranca?:{decisao:string;percentual_cobrado:number;custo_mp_chapa:number;motivo:string}}[]};
const base=process.env.NEXT_PUBLIC_API_URL||"http://localhost:8000";
const norm=(s:string)=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").trim().toUpperCase();
const candidatos=(i:ItemSimulacaoAgente,c:Catalogo)=>c.materiais.filter(m=>[norm(m.tipo),norm(m.nome+" "+m.tipo)].includes(norm(i.desenho?.material||"")));
const nomeOp=(s:string)=>s.trim().toUpperCase()==='USINAGEM'?'USINAGEM INTERNA':s.trim().toUpperCase();
const separado=(s:string)=>['CORTE LASER','SET-UP','SETUP'].includes(nomeOp(s));
const brl=(n:number)=>n.toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const field="block w-full mt-1 rounded-lg border border-slate-300 bg-white p-2 text-sm";

async function req<T>(path:string,body?:unknown):Promise<T>{
  const token=localStorage.getItem("token");
  if(!token)throw new Error("Sessão expirada.");
  const res=await fetch(base+"/agente-ia/"+path,{method:body?"POST":"GET",headers:{Authorization:"Bearer "+token,...(body?{"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(120000),cache:"no-store"});
  const data=await res.json();
  if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"Confira os dados informados.");
  return data as T;
}
export default function SimulacaoAgente({itens,arranjo,cenariosEconomicos,onSelecionarCenario,onBloqueio}:{itens:ItemSimulacaoAgente[];arranjo?:ArranjoComercial;cenariosEconomicos?:CenarioEconomicoInput[];onSelecionarCenario?:(indice:number)=>void;onBloqueio?:(bloqueado:boolean)=>void}){
  const [cat,setCat]=useState<Catalogo|null>(null);
  const [linhas,setLinhas]=useState<Linha[]>([]);
  const [estado,setEstado]=useState("SP");
  const [materialLote,setMaterialLote]=useState(""),[espessuraLote,setEspessuraLote]=useState("");
  const [clienteLote,setClienteLote]=useState(false);
  const [margem,setMargem]=useState(""),[ipi,setIpi]=useState(""),[comissao,setComissao]=useState(""),[reservaTecnica,setReservaTecnica]=useState("0");
  const [confirmacao,setConfirmacao]=useState<string|null>(null);
  const [busy,setBusy]=useState(false),[erro,setErro]=useState("");
  const [previa,setPrevia]=useState<RespostaContextual<{resultado:Resultado;payload:unknown}>|null>(null);
  const [comparacao,setComparacao]=useState<RespostaContextual<ComparacaoEconomica>|null>(null);
  const lock=useRef(false);
  const [salvamentoBloqueia,setSalvamentoBloqueia]=useState(false);
  const [dadosRascunho,setDadosRascunho]=useState<DadosRascunho>({cliente:"",pagamento:"",prazo:"",frete:"FOB",validade:"30"});
  const editarDadosRascunho=(patch:Partial<DadosRascunho>)=>setDadosRascunho(d=>({...d,...patch}));
  // A chave da comparação deliberadamente não inclui o cenário visual selecionado.
  const {previa:chavePrevia,comparacao:chaveComparacao}=contextosPrecificacao(
    [itens,linhas,estado,materialLote,espessuraLote,clienteLote,margem,ipi,comissao,reservaTecnica,cat],
    arranjo,cenariosEconomicos,
  );
  const confirmado=confirmacao===chavePrevia;
  const previaAtual=confirmado?valorVigente(previa,chavePrevia):null;
  const resultado=previaAtual?.resultado??null;
  const simulacaoConfirmada=previaAtual?.payload??null;
  const comparacaoEco=valorVigente(comparacao,chaveComparacao);
  const bloqueado=busy||salvamentoBloqueia;
  useEffect(()=>{
    // Trocar de cenário exige nova conferência da chapa e nova prévia, mas não
    // descarta o cadastro comercial nem a comparação de todos os formatos.
    setConfirmacao(null);setPrevia(null);
  },[chavePrevia]);
  useEffect(()=>{onBloqueio?.(bloqueado);return()=>onBloqueio?.(false)},[onBloqueio,bloqueado]);
  useEffect(()=>{
    if(!arranjo?.modoEstoque)return;
    if(arranjo.materialIdTravado)setMaterialLote(arranjo.materialIdTravado);
    if(arranjo.espessuraTravada!=null)setEspessuraLote(String(arranjo.espessuraTravada));
    if(arranjo.chapas.some(ch=>ch.origem==="estoque"))setClienteLote(false);
  },[arranjo?.modoEstoque,arranjo?.materialIdTravado,arranjo?.espessuraTravada,arranjo?.chapas]);
  useEffect(()=>{
    let ativo=true;
    setDadosRascunho({cliente:"",pagamento:"",prazo:"",frete:"FOB",validade:"30"});
    req<Catalogo>("catalogo").then(c=>{
      if(!ativo)return;
      setCat(c);
      setLinhas(itens.map(i=>{const ms=candidatos(i,c),corte=cortePlanificadoConfirmado(i.blank,i.revisao_planificacao?.comercial);return {quantidade:i.quantidade??0,material_id:ms.length===1?ms[0].id:"",chapa_id:"",perimetro:corte?.perimetro??"",entradas:corte?.entradas??"",setup:"",custoExtra:"0",custoExtraDesc:"",cliente:false,ops:(i.desenho?.roteiro||[]).filter(s=>!separado(s.nome)).map(s=>({nome:nomeOp(s.nome),tempo:s.tempo_min!=null&&s.tempo_min>0?String(s.tempo_min):"",base:s.base||"",sugestao:s}))}}));
    }).catch(e=>{if(ativo)setErro(e.message)});
    return()=>{ativo=false};
  },[itens]);
  function editar(i:number,patch:Partial<Linha>){setLinhas(a=>a.map((l,j)=>j===i?{...l,...patch}:l));invalidar()}
  function editarOp(i:number,j:number,patch:Partial<Op>){editar(i,{ops:linhas[i].ops.map((op,k)=>j===k?{...op,...patch}:op)})}
  const nomesCatalogo=cat?.custos.filter(c=>!separado(c.operacao)&&Number(c.custo_hora)>0).map(c=>nomeOp(c.operacao))||[];
  const materialSelecionado=cat?.materiais.find(m=>String(m.id)===materialLote);
  const usaEstoqueNoArranjo=Boolean(arranjo?.modoEstoque&&arranjo.chapas.some(ch=>ch.origem==="estoque"));
  const chapaSelecionada=arranjo&&(arranjo.modoEstoque
    ? arranjo.chapas.length>0&&arranjo.chapas.every(ch=>ch.origem==="estoque"?Boolean(ch.estoque_id):Boolean(ch.chapa_id&&cat?.chapas.some(c=>String(c.id)===ch.chapa_id)))
    : Boolean(cat?.chapas.find(c=>String(c.id)===arranjo.chapa_id&&Number(c.largura)===arranjo.formato[0]&&Number(c.comprimento)===arranjo.formato[1])));
  function invalidar(){setConfirmacao(null);setPrevia(null);setComparacao(null)}
  const fonteCompativel=!arranjo||itens.every(i=>(!i.desenho?.material||!!materialSelecionado&&candidatos(i,cat!).some(m=>String(m.id)===materialLote))&&(i.desenho?.espessura_mm==null||Number(espessuraLote)===i.desenho.espessura_mm));
  const loteValido=!arranjo||fonteCompativel&&arranjo.completo&&!!materialSelecionado&&!!chapaSelecionada&&(!usaEstoqueNoArranjo||!clienteLote)&&espessuraLote.trim()!==""&&Number.isFinite(Number(espessuraLote))&&Number(espessuraLote)>0&&Number(espessuraLote)<=100;
  const reservaNum=reservaTecnica.trim()===""?0:Number(reservaTecnica);
  const reservaValida=Number.isFinite(reservaNum)&&reservaNum>=0&&reservaNum<=50;
  const valido=loteValido&&reservaValida&&itens.every(i=>(!i.revisao_planificacao?.comercial?.recortes_completos||!!cortePlanificadoConfirmado(i.blank,i.revisao_planificacao.comercial))&&i.blank?.status==="conferir"&&Number(i.blank.largura_mm)>0&&Number(i.blank.comprimento_mm)>0)&&!!cat&&linhas.length===itens.length&&itens.length>0&&confirmado&&[margem,ipi,comissao].every(v=>v.trim()!==""&&Number.isFinite(Number(v))&&Number(v)>=0)&&linhas.reduce((s,l)=>s+l.quantidade,0)<=500&&linhas.every(l=>{const extra=l.custoExtra.trim()===""?0:Number(l.custoExtra);return Number.isInteger(l.quantidade)&&l.quantidade>0&&l.quantidade<=500&&Number.isFinite(extra)&&extra>=0&&(!!arranjo||(l.material_id&&l.chapa_id&&l.perimetro.trim()!==""&&Number(l.perimetro)>0&&l.entradas.trim()!==""&&Number.isInteger(Number(l.entradas))&&Number(l.entradas)>0))&&l.setup.trim()!==""&&Number(l.setup)>=0&&l.ops.every(op=>nomesCatalogo.includes(op.nome)&&op.tempo.trim()!==""&&Number.isFinite(Number(op.tempo))&&Number(op.tempo)>0&&!!op.base)&&new Set(l.ops.map(op=>op.nome)).size===l.ops.length});
  const numOuNull=(s:string)=>s.trim()!==""&&Number.isFinite(Number(s))?Number(s):null;
  const contextoChat:ContextoChat={margem_pct:numOuNull(margem),linhas:itens.map((i,j)=>({codigo:i.codigo,quantidade:linhas[j]?.quantidade??i.quantidade??0,material:i.desenho?.material||"",espessura:i.desenho?.espessura_mm??null,cliente:linhas[j]?.cliente??false,setup:numOuNull(linhas[j]?.setup??""),operacoes:(linhas[j]?.ops||[]).map(o=>({nome:o.nome,tempo:numOuNull(o.tempo),base:o.base||null}))}))};
  function aplicarChat(propostas:PropostaChat[]){
    setLinhas(prev=>prev.map((l,j)=>{
      let atual={...l};
      for(const p of propostas.filter(p=>p.codigo===itens[j].codigo)){
        if(p.campo==="quantidade"&&p.numero!=null)atual={...atual,quantidade:p.numero};
        else if(p.campo==="material_cliente"&&p.booleano!=null)atual={...atual,cliente:p.booleano};
        else if(p.campo==="setup_lote_min"&&p.numero!=null)atual={...atual,setup:String(p.numero)};
        else if(p.campo==="tempo_operacao"&&p.numero!=null&&p.base)atual={...atual,ops:atual.ops.map(o=>o.nome===p.operacao?{...o,tempo:String(p.numero),base:p.base!}:o)};
      }
      return atual;
    }));
    const m=propostas.find(p=>p.campo==="margem_pct");
    if(m?.numero!=null)setMargem(String(m.numero));
    invalidar();
  }
  function montarPayload(){
    // Uma única montagem para simulação e comparação: não divergir custos/quantidades.
    const comum={estado,margem:Number(margem)/100,ipi:Number(ipi)/100,comissao:Number(comissao)/100,reserva_tecnica_pct:reservaNum/100};
    const pecas=itens.map((i,j)=>{
      const l=linhas[j],d=i.desenho!;
      const extraLote=l.custoExtra.trim()===""?0:Number(l.custoExtra);
      const basePeca={codigo:i.codigo,descricao:arranjo?(d.descricao||i.codigo).slice(0,250):d.descricao||i.codigo,revisao:d.revisao??null,arquivo:arranjo?i.arquivo?.slice(0,180)??null:i.arquivo??null,
        quantidade:l.quantidade,setup_lote_min:Number(l.setup),desenho_conferido:true,
        operacoes:l.ops.map(op=>({nome:op.nome,tempo_min:Number(op.tempo),base:op.base})),
        custo_extra_lote:extraLote,
        custo_extra_descricao:extraLote>0&&l.custoExtraDesc.trim()?l.custoExtraDesc.trim():null,
        preco_chapa_conferido:true};
      if(arranjo){
        const g=arranjo.itens.find(p=>p.id===i.codigo)!;
        return {...basePeca,material_desenho:d.material||materialSelecionado!.nome+" "+materialSelecionado!.tipo,
          material_id:String(materialSelecionado!.id),chapa_id:arranjo.modoEstoque?(arranjo.chapa_id||null):arranjo.chapa_id,espessura:Number(espessuraLote),
          material_cliente:usaEstoqueNoArranjo?false:clienteLote,contorno_conferido:true,outer:g.outer,holes:g.holes,...(g.cotas_confirmadas?{cotas_confirmadas:g.cotas_confirmadas}:{})};
      }
      return {...basePeca,material_desenho:d.material,material_id:l.material_id,chapa_id:l.chapa_id,
        espessura:d.espessura_mm,largura:i.blank?.largura_mm,comprimento:i.blank?.comprimento_mm,
        perimetro:Number(l.perimetro),entradas:Number(l.entradas),material_cliente:l.cliente,blank_retangular_conferido:true,...(i.conferencia_divergencias?{conferencia_divergencias:i.conferencia_divergencias}:{}),...(i.revisao_planificacao?.comercial?{planificacao_conferida:i.revisao_planificacao.comercial}:{})};
    });
    return {...comum,itens:pecas};
  }
  function serializarChapas(chapas:ChapaComercialPayload[]){
    return chapas.map(ch=>({
      placements:ch.placements.map(p=>({part_id:p.part_id,x:p.x,y:p.y,rotation:p.rotation,mirror_x:Boolean(p.mirror_x),mirror_y:Boolean(p.mirror_y)})),
      ...(ch.origem?{origem:ch.origem}:{}),
      ...(ch.estoque_id?{estoque_id:ch.estoque_id}:{}),
      ...(ch.origem==="compra"&&ch.chapa_id?{chapa_id:ch.chapa_id}:{}),
    }));
  }
  async function simular(){
    if(!valido||lock.current||salvamentoBloqueia)return;
    lock.current=true;setBusy(true);setErro("");setPrevia(null);
    try{
      const payload={...montarPayload(),...(arranjo?{chapas:serializarChapas(arranjo.chapas),gap:arranjo.gap,rotacoes:arranjo.rotacoes}:{})};
      const r=await req<Resultado>(arranjo?"simular-contorno":"simular",payload);
      setPrevia({contexto:chavePrevia,valor:{resultado:r,payload}});
    }catch(e){setErro(e instanceof Error?e.message:"Falha na simulação.")}
    finally{lock.current=false;setBusy(false)}
  }
  async function compararEconomico(){
    if(!valido||!arranjo||!cenariosEconomicos||cenariosEconomicos.length<2||lock.current||salvamentoBloqueia)return;
    lock.current=true;setBusy(true);setErro("");setComparacao(null);
    try{
      const comum=montarPayload();
      const cenariosValidos=clienteLote&&arranjo.modoEstoque
        ? cenariosEconomicos.filter(c=>!c.chapas.some(ch=>ch.origem==="estoque"))
        : cenariosEconomicos;
      if(cenariosValidos.length<2){
        throw new Error("Selecione pelo menos dois cenários compatíveis com a origem de material escolhida.");
      }
      const res=await req<ComparacaoEconomica>("comparar-formatos-contorno",{
        ...comum,
        itens:comum.itens.map(i=>({...i,chapa_id:arranjo.modoEstoque?null:cenariosValidos[0].chapa_id})),
        gap:arranjo.gap,rotacoes:arranjo.rotacoes,
        cenarios:cenariosValidos.map(c=>({
          ...(c.chapa_id&&!arranjo.modoEstoque?{chapa_id:c.chapa_id}:{}),
          ...(c.cenario_id?{cenario_id:c.cenario_id}:{}),
          ...(c.nome?{nome:c.nome}:{}),
          ...(c.politica?{politica:c.politica}:{}),
          chapas:serializarChapas(c.chapas),
        })),
      });
      setComparacao({contexto:chaveComparacao,valor:res});
    }catch(e){setErro(e instanceof Error?e.message:"Falha na comparação econômica.")}
    finally{lock.current=false;setBusy(false)}
  }
  return <section className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
    <h2 className="text-lg font-semibold">Prévia de custos</h2>
    <p className="text-sm text-slate-500">{arranjo?"Prévia do cenário geométrico selecionado: peso líquido, perímetro e entradas vêm dos contornos. A cobrança considera as chapas reais e apenas as sobras externas reaproveitáveis.":"Chapas com blank retangular confirmado: corte laser, preparação e demais operações cadastradas. Sugestões de tempo precisam de conferência. Calcule a prévia antes de gerar o rascunho."}</p>
    {erro&&<p role="alert" className="text-sm text-red-700">{erro}</p>}
    {!arranjo&&process.env.NEXT_PUBLIC_AGENTE_IA_CHAT_HABILITADO==="true" && cat && linhas.length===itens.length && linhas.every(l=>Number.isInteger(l.quantidade)&&l.quantidade>0&&l.quantidade<=500) && <ChatAgente contexto={contextoChat} aplicar={aplicarChat} disabled={busy||salvamentoBloqueia}/>}
    {cat&&linhas.length===itens.length&&<fieldset disabled={busy||salvamentoBloqueia} className="space-y-4">
      {arranjo&&<div className="rounded-xl border p-4 space-y-3">
        <h3 className="font-medium">{arranjo.modoEstoque?"Dados do lote (estoque próprio / chapas novas)":"Dados do lote de contornos"}</h3>
        <div className="grid sm:grid-cols-2 gap-3">
          <label className="text-xs">Material e liga<select className={field} disabled={Boolean(arranjo.modoEstoque&&arranjo.materialIdTravado)} value={materialLote} onChange={e=>{setMaterialLote(e.target.value);invalidar()}}><option value="">Selecione o material confirmado</option>{cat.materiais.map(m=><option key={m.id} value={m.id}>{m.nome} {m.tipo} · {brl(m.preco_kg)}/kg</option>)}</select></label>
          <label className="text-xs">Espessura (mm)<input className={field} type="number" min="0.01" max="100" step="any" readOnly={Boolean(arranjo.modoEstoque&&arranjo.espessuraTravada!=null)} value={espessuraLote} onChange={e=>{setEspessuraLote(e.target.value);invalidar()}}/></label>
        </div>
        <p className="text-xs text-slate-600">{arranjo.modoEstoque?`Cenário ${arranjo.nomeCenario||arranjo.politica||""}: ${arranjo.chapas.length} chapa(s) (${arranjo.chapas.filter(ch=>ch.origem==="estoque"&&ch.tipo_registro==="retalho").length} retalho(s), ${arranjo.chapas.filter(ch=>ch.origem==="estoque"&&ch.tipo_registro!=="retalho").length} inteira(s) em estoque, ${arranjo.chapas.filter(ch=>ch.origem!=="estoque").length} ${clienteLote?"do cliente":"nova(s)"})`:`Formato do cenário: ${arranjo.formato.join(" × ")} mm · ${arranjo.chapas.length} chapa(s)`}{materialSelecionado?" · densidade física cadastrada: "+materialSelecionado.densidade+" kg/dm³":""}</p>
        {!fonteCompativel&&<p className="text-xs text-amber-800">Material ou espessura selecionados divergem da fonte do desenho. Confira o cadastro e separe os lotes.</p>}
        {!arranjo.completo&&<p className="text-xs text-amber-800">Cenário incompleto. Selecione um formato completo para calcular ou salvar; os dados comerciais serão mantidos.</p>}
        {!chapaSelecionada&&<p className="text-xs text-amber-800">O formato comercial ou registro de estoque mudou ou não está cadastrado. Refaça o arranjo.</p>}
        <label className="flex gap-2 text-xs"><input type="checkbox" disabled={usaEstoqueNoArranjo} checked={usaEstoqueNoArranjo?false:clienteLote} onChange={e=>{setClienteLote(e.target.checked);invalidar()}}/>Todo o material é fornecido pelo cliente (cobrar somente serviços)</label>
        {usaEstoqueNoArranjo&&<p className="text-xs text-slate-500">Este cenário utiliza estoque próprio (valorizado pelo custo atual de reposição/kg). Para material fornecido pelo cliente, selecione o cenário sem estoque próprio ou desative o modo estoque.</p>}
      </div>}
      {itens.map((i,j)=>{const l=linhas[j],ms=candidatos(i,cat),corte=cortePlanificadoConfirmado(i.blank,i.revisao_planificacao?.comercial),g=arranjo?.itens.find(p=>p.id===i.codigo);return <article key={j} className="rounded-xl border border-slate-200 p-4 space-y-3">
        <h3 className="font-medium">{arranjo?(i.desenho?.descricao||i.codigo):i.codigo} · {l.quantidade>0?l.quantidade+" un.":"Quantidade a informar"}</h3><p className="text-xs text-slate-600">Blank para corte: {i.blank?.largura_mm?.toFixed(2)} × {i.blank?.comprimento_mm?.toFixed(2)} mm — conferir.</p>{i.quantidade!=null&&l.quantidade!==i.quantidade&&<p className="text-xs text-amber-800">Quantidade comercial alterada: solicitação original {i.quantidade} un.</p>}
        <div className="grid sm:grid-cols-2 gap-3">
          {arranjo?<p className="text-xs text-slate-600 sm:col-span-2">Contorno: {g?.area_liquida_mm2.toFixed(2)} mm² de área líquida · {g?.perimetro?.toFixed(2)??"calculado no servidor"} mm de perímetro · {g?.num_entradas??"calculadas"} entradas. Quantidade e formato vêm do cenário.</p>:<>
          <label className="text-xs">Quantidade comercial<input type="number" min="1" max="500" step="1" className={field} value={l.quantidade||""} onChange={e=>editar(j,{quantidade:Number(e.target.value)})}/></label>
          <label className="text-xs">Material correspondente<select className={field} value={l.material_id} onChange={e=>editar(j,{material_id:e.target.value})}><option value="">Selecione</option>{ms.map(m=><option key={m.id} value={m.id}>{m.nome} {m.tipo} · {brl(m.preco_kg)}/kg</option>)}</select></label>
          <label className="text-xs">Chapa comercial<select className={field} value={l.chapa_id} onChange={e=>editar(j,{chapa_id:e.target.value})}><option value="">Selecione</option>{cat.chapas.map(c=><option key={c.id} value={c.id}>{c.largura} × {c.comprimento} mm</option>)}</select></label>
          {!ms.length&&<p className="text-xs text-amber-800">Nenhuma correspondência exata no cadastro de materiais.</p>}
          </>}
          {(arranjo?([["setup","Preparação do lote (min)"]] as const):([["perimetro","Perímetro total por peça (mm)"],["entradas","Entradas laser por peça"],["setup","Preparação do lote (min)"]] as const)).map(([k,label])=><label key={k} className="text-xs">{label}<input className={field} type="number" min={k==="setup"?0:1} step={k==="entradas"?1:"any"} readOnly={!!corte&&k!=="setup"} value={l[k]} onChange={e=>editar(j,{[k]:e.target.value})}/></label>)}
          <label className="text-xs">Consumíveis / Terceirizados do lote (R$)<input className={field} type="number" min="0" step="0.01" placeholder="0,00" value={l.custoExtra} onChange={e=>editar(j,{custoExtra:e.target.value})}/></label>
          {Number(l.custoExtra)>0&&<label className="text-xs sm:col-span-2">Descrição dos consumíveis / terceirizados (opcional)<input className={field} type="text" maxLength={200} placeholder="Ex: Gás argônio, disco flap, zincagem, embalagem" value={l.custoExtraDesc} onChange={e=>editar(j,{custoExtraDesc:e.target.value})}/></label>}
          {!arranjo&&corte&&<p className="text-xs text-teal-800 sm:col-span-2">Perímetro e entradas importados da planificação conferida. Para alterar, revise a planificação. Peso líquido calculado; ocupação continua retangular (posições de recortes não validadas).</p>}
          {!arranjo&&i.revisao_planificacao?.comercial?.recortes_completos&&!corte&&<p className="text-xs text-amber-800 sm:col-span-2">Métricas da planificação fora dos limites comerciais; revise antes de simular.</p>}
        </div>
        <div className="border-t pt-3 space-y-3">
          <div className="flex justify-between items-center"><h4 className="text-sm font-medium">Roteiro de fabricação</h4><button type="button" className="text-sm text-teal-700" onClick={()=>editar(j,{ops:[...l.ops,{nome:"",tempo:"",base:""}]})}>+ Operação</button></div>
          <p className="text-xs text-slate-500">Laser e preparação já calculados acima. As demais operações são propostas, não tempos medidos.</p>
          {l.ops.map((op,k)=><div key={k} className="rounded-lg border p-3 space-y-2">
            {op.sugestao&&<div className="text-xs text-slate-600"><strong>Sugestão IA: {op.sugestao.nome}</strong><p>{op.sugestao.evidencia}</p><p>{op.sugestao.justificativa}</p>{op.sugestao.tempo_min==null&&<p className="text-amber-800">Tempo não determinado.</p>}</div>}
            <div className="grid sm:grid-cols-3 gap-2">
              <label className="text-xs">Operação<select className={field} value={op.nome} onChange={e=>editarOp(j,k,{nome:e.target.value})}><option value="">Selecione</option>{op.nome&&!nomesCatalogo.includes(op.nome)&&<option value={op.nome}>{op.nome} — sem cadastro</option>}{[...new Set(nomesCatalogo)].map(n=><option key={n}>{n}</option>)}</select></label>
              <label className="text-xs">Tempo (min)<input className={field} type="number" min="0.01" step="any" value={op.tempo} onChange={e=>editarOp(j,k,{tempo:e.target.value})}/></label>
              <label className="text-xs">Base<select className={field} value={op.base} onChange={e=>editarOp(j,k,{base:e.target.value as Op['base']})}><option value="">Selecione</option><option value="unitario">Por peça</option><option value="lote">Por lote</option></select></label>
            </div>
            {!nomesCatalogo.includes(op.nome)&&<p className="text-xs text-amber-800">Selecione um processo equivalente confirmado ou cadastre o custo/hora correto.</p>}
            <button type="button" className="text-xs text-red-700" onClick={()=>editar(j,{ops:l.ops.filter((_,n)=>n!==k)})}>Remover operação desnecessária</button>
          </div>)}
        </div>{!arranjo&&<label className="flex gap-2 text-xs"><input type="checkbox" checked={l.cliente} onChange={e=>editar(j,{cliente:e.target.checked})}/>Material fornecido pelo cliente</label>}
      </article>})}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        <label className="text-xs">UF<select className={field} value={estado} onChange={e=>{setEstado(e.target.value);invalidar()}}>{["AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT","MS","MG","PA","PB","PR","PE","PI","RJ","RN","RS","RO","RR","SC","SP","SE","TO"].map(v=><option key={v}>{v}</option>)}</select></label>
        {([{label:"Margem sobre custo (%)",v:margem,set:setMargem},{label:"Reserva técnica (%)",v:reservaTecnica,set:setReservaTecnica},{label:"IPI (%)",v:ipi,set:setIpi},{label:"Comissão (%)",v:comissao,set:setComissao}]).map(x=><label key={x.label} className="text-xs">{x.label}<input type="number" min="0" max={x.label.includes("Reserva")?50:undefined} step="0.1" className={field} value={x.v} onChange={e=>{x.set(e.target.value);invalidar()}}/></label>)}
      </div>
      <p className="text-xs text-slate-500">A prévia aplica a fórmula comercial, impostos e parâmetros vigentes cadastrados no sistema.</p>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={confirmado} disabled={!!arranjo&&!arranjo.completo} onChange={e=>{setConfirmacao(e.target.checked?chavePrevia:null);setPrevia(null);if(!e.target.checked)setComparacao(null)}}/>Conferi as quantidades comerciais, desenhos, dimensões do blank planificado, perímetros, roteiro, tempos (por peça ou lote) e preço de chapa. Confirmo que não faltam processos nem custos nesta prévia.</label>
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={!valido||busy} onClick={simular} className="rounded-lg bg-teal-700 text-white px-4 py-2 disabled:opacity-40">{busy?"Calculando...":"Simular custos"}</button>
        {arranjo&&cenariosEconomicos&&cenariosEconomicos.length>1&&<button type="button" disabled={!valido||busy} onClick={compararEconomico} className="rounded-lg border border-teal-700 text-teal-800 px-4 py-2 text-sm disabled:opacity-40">{busy?"Comparando...":(arranjo.modoEstoque?"Comparar custo comercial entre cenários ("+cenariosEconomicos.length+")":"Comparar custo entre formatos ("+cenariosEconomicos.length+")")}</button>}
      </div>
    </fieldset>}
    {comparacaoEco&&<div className="border-t pt-4 space-y-2 text-xs">
      <h3 className="text-sm font-semibold text-slate-900">{arranjo?.modoEstoque?"Comparação econômica comercial (estoque, retalhos e compra nova)":"Comparação econômica entre formatos"}</h3>
      <p className="text-slate-600">{comparacaoEco.criterio}</p>
      {comparacaoEco.divergencia_maior_aproveitamento&&<p className="rounded-lg bg-amber-50 border border-amber-200 p-2 text-amber-950">O cenário de menor custo comercial final (Total NF) não é o de maior aproveitamento geométrico: economia estimada de <strong>{brl(comparacaoEco.economia_vs_maior_aproveitamento_nf??0)}</strong> no Total NF ({brl(comparacaoEco.economia_vs_maior_aproveitamento_mp??0)} em matéria-prima).</p>}
      {comparacaoEco.divergencia_menor_area_bruta&&<p className="rounded-lg bg-teal-50 border border-teal-200 p-2 text-teal-900">O cenário de menor custo comercial não é o de menor área bruta total: economia estimada de <strong>{brl(comparacaoEco.economia_vs_menor_area_bruta_nf)}</strong> no Total NF ({brl(comparacaoEco.economia_vs_menor_area_bruta_mp)} em matéria-prima) devido ao crédito conservador de retalhos externos aproveitáveis.</p>}
      <div className="overflow-x-auto"><table className="w-full text-left"><thead><tr className="border-b"><th className="py-1 pr-2">Cenário / Formato</th><th className="py-1 pr-2">Chapas</th><th className="py-1 pr-2">Área bruta</th><th className="py-1 pr-2">Retalho cred.</th><th className="py-1 pr-2">Área cobrada</th><th className="py-1 pr-2">Aprov. líq.</th><th className="py-1 pr-2">Custo MP</th><th className="py-1 pr-2">Total NF</th><th className="py-1"></th></tr></thead><tbody>{comparacaoEco.cenarios.map(s=>{const chave=s.cenario_id||s.chapa_id;const alvo=cenariosEconomicos?.find(c=>(c.cenario_id||c.chapa_id)===chave);const composicao=s.chapas_cliente?`${s.chapas_cliente} do cliente`:(s.chapas_estoque_retalhos||0)+(s.chapas_estoque_inteiras||0)>0?`${s.chapas_estoque_retalhos||0} ret. · ${s.chapas_estoque_inteiras||0} est. · ${s.chapas_compra_nova||0} nova(s)`:null;return <tr key={chave} className={"border-t "+(s.melhor_economico?"bg-teal-50/60 font-medium":"")}><td className="py-2 pr-2">{s.nome||`${s.formato.join(" × ")} mm`}{s.melhor_economico&&<span className="ml-1 rounded bg-teal-700 px-1.5 py-0.5 text-[10px] text-white">Menor custo</span>}{s.melhor_aproveitamento&&!s.melhor_economico&&<span className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] text-amber-900">Maior aprov.</span>}{s.melhor_area_bruta&&!s.melhor_economico&&<span className="ml-1 rounded bg-slate-200 px-1.5 py-0.5 text-[10px] text-slate-700">Menor área bruta</span>}{composicao&&<span className="block text-[10px] text-slate-500">{composicao}</span>}</td><td className="py-2 pr-2">{s.quantidade_chapas}</td><td className="py-2 pr-2">{(s.area_comprada_mm2/1e6).toFixed(3)} m²</td><td className="py-2 pr-2">{(s.area_credito_retalho_mm2/1e6).toFixed(3)} m² ({s.retalhos_aproveitaveis_count})</td><td className="py-2 pr-2">{(s.area_cobrada_mm2/1e6).toFixed(3)} m²</td><td className="py-2 pr-2">{s.aproveitamento_liquido_percentual.toFixed(1)}%</td><td className="py-2 pr-2">{brl(s.custo_aquisicao_mp)}{s.desembolso_compra_bruto!=null&&s.desembolso_compra_bruto>0&&arranjo?.modoEstoque&&<span className="block text-[10px] text-slate-500">Compra bruta: {brl(s.desembolso_compra_bruto)}</span>}</td><td className="py-2 pr-2">{brl(s.total_nf)}{s.diferenca_vs_melhor_nf>0&&<span className="block text-[10px] text-slate-500">+{brl(s.diferenca_vs_melhor_nf)}</span>}</td><td className="py-2">{alvo&&onSelecionarCenario&&<button type="button" className="text-teal-700 underline" disabled={bloqueado||arranjo?.indice===alvo.indice} onClick={()=>{if(!bloqueado)onSelecionarCenario(alvo.indice)}}>{arranjo?.indice===alvo.indice?"Selecionado":"Abrir"}</button>}</td></tr>})}</tbody></table></div>
    </div>}
    {resultado&&(!resultado.completo?<p className="text-sm text-amber-800">Arranjo incompleto. Confira dimensões e formatos de chapa; não há preço final.</p>:<div className="border-t pt-4 space-y-2 text-sm">
      <p>Matéria-prima: {brl(resultado.total_custo_mp??0)}</p>
      {arranjo?.modoEstoque&&<p className="text-xs text-slate-600">Reposição estoque próprio: {brl(resultado.custo_mp_estoque_reposicao??0)} (retalhos: {brl(resultado.custo_mp_retalho_reposicao??0)} · chapas inteiras: {brl(resultado.custo_mp_chapa_estoque_reposicao??0)}) · Chapas novas: {brl(resultado.custo_mp_compra_nova??0)} · Compra bruta estimada: {brl(resultado.desembolso_compra_bruto??0)} (não somar ao custo de MP).</p>}
      <p>Fabricação: {brl(resultado.total_fabricacao??0)}</p>{(resultado.total_custo_extra??0)>0&&<p>Consumíveis / Terceirizados: {brl(resultado.total_custo_extra??0)}</p>}{(resultado.total_reserva_tecnica??0)>0&&<p>Reserva técnica ({reservaNum}%): {brl(resultado.total_reserva_tecnica??0)}</p>}<p>Venda estimada: {brl(resultado.total_preco??0)}</p>{resultado.total_tributos!=null&&<p className="text-xs text-slate-600">Tributos: {brl(resultado.total_tributos)} · Comissão: {brl(resultado.total_comissao??0)}</p>}<p className="text-xl font-semibold">Total NF estimado: {brl(resultado.total_nf??0)}</p>
      {resultado.total_peso_fisico_kg!=null&&resultado.total_peso_cobrado_kg!=null&&<div className="rounded-lg bg-slate-50 p-2 text-sm">
        <p>Peso físico estimado das peças: <strong>{resultado.total_peso_fisico_kg.toFixed(3)} kg</strong></p>
        <p>Peso equivalente de cobrança: <strong>{resultado.total_peso_cobrado_kg.toFixed(3)} kg</strong></p>
        <p className="text-xs text-slate-600">Peso físico pela densidade cadastrada; cobrança pelo coeficiente comercial legado sobre a área cobrada após o arranjo.</p>
      </div>}
      {arranjo&&<><div className="overflow-x-auto"><table className="w-full text-xs text-left"><thead><tr><th>Peça</th><th>Peso físico</th><th>Peso de cobrança</th><th>Matéria-prima</th><th>Fabricação</th><th>Total NF</th></tr></thead><tbody>{resultado.items_calculados?.map((it,j)=><tr key={itens[j]?.codigo||j} className="border-t"><td className="py-2">{itens[j]?.desenho?.descricao}</td><td>{(it.pesos?.peso_fisico_total_kg??it.peso_total).toFixed(3)} kg</td><td>{it.pesos?.peso_cobrado_kg!=null?it.pesos.peso_cobrado_kg.toFixed(3)+" kg":"—"}</td><td>{brl(it.custo_mp)}</td><td>{brl(it.total_fabricacao)}</td><td>{brl(it.total_nf)}</td></tr>)}</tbody></table></div>{!resultado.liberado_para_rascunho&&<p className="text-xs text-amber-800">Simulação de contornos: não salva orçamento enquanto a flag de rascunho por contorno estiver desabilitada.</p>}{resultado.estoque_revalidado&&<p className="text-xs text-slate-500">Estoque revalidado no servidor em modo somente leitura (sem reserva ou baixa nesta etapa).</p>}</>}
      {!arranjo&&itens.some(i=>cortePlanificadoConfirmado(i.blank,i.revisao_planificacao?.comercial))&&<div className="border-t pt-2 space-y-1"><h3 className="font-medium text-sm">Peças planificadas com corte conferido</h3>{resultado.items_calculados?.map((it,j)=>cortePlanificadoConfirmado(itens[j]?.blank,itens[j]?.revisao_planificacao?.comercial)&&<p key={itens[j].codigo} className="text-xs text-slate-700">{itens[j].codigo}: {(it.pesos?.peso_fisico_total_kg??it.peso_total).toFixed(3)} kg físicos estimados no lote · {it.tempo_corte_laser.toFixed(2)} min de laser.</p>)}</div>}
      {resultado.bins_utilizados?.map((b,j)=>b.analise_cobranca&&<p key={j} className="text-xs text-slate-600">Chapa {j+1}{b.origem==="estoque"?(b.tipo_registro==="retalho"?" (retalho estoque)":" (chapa estoque)"):b.origem==="compra"?" (compra nova)":b.origem==="cliente"?" (material do cliente)":""}: {b.analise_cobranca.percentual_cobrado.toFixed(2)}% · {b.analise_cobranca.motivo}</p>)}
    </div>)}
    {!arranjo&&process.env.NEXT_PUBLIC_AGENTE_IA_RASCUNHO_HABILITADO==="true" && resultado?.completo && resultado.fingerprint && simulacaoConfirmada!=null && valido && <SalvarRascunhoAgente key={resultado.fingerprint} fingerprint={resultado.fingerprint} simulacao={simulacaoConfirmada} dados={dadosRascunho} onDados={editarDadosRascunho} bloqueio={setSalvamentoBloqueia} desatualizar={()=>{invalidar();setSalvamentoBloqueia(false)}}/>}
    {arranjo&&process.env.NEXT_PUBLIC_AGENTE_IA_RASCUNHO_HABILITADO==="true" && process.env.NEXT_PUBLIC_AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO==="true" && resultado?.completo && resultado.liberado_para_rascunho && resultado.fingerprint && simulacaoConfirmada!=null && valido && <SalvarRascunhoAgente key={"contorno:"+resultado.fingerprint} endpoint="rascunho-contorno" fingerprint={resultado.fingerprint} simulacao={simulacaoConfirmada} dados={dadosRascunho} onDados={editarDadosRascunho} bloqueio={setSalvamentoBloqueia} desatualizar={()=>{invalidar();setSalvamentoBloqueia(false)}}/>}
  </section>
}

