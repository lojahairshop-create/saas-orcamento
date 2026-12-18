"use client";
import {useEffect,useState,useRef} from "react";
import SalvarRascunhoAgente from "./SalvarRascunhoAgente";
import ChatAgente,{type ContextoChat,type PropostaChat} from "./ChatAgente";

type Sugestao={nome:string;evidencia:string;tempo_min:number|null;base:'unitario'|'lote'|null;justificativa:string};
type Op={nome:string;tempo:string;base:'unitario'|'lote'|'';sugestao?:Sugestao};
export type ItemSimulacaoAgente={blank?:{status:string;largura_mm?:number;comprimento_mm?:number;origem?:string}|null;codigo:string;quantidade:number|null;status:string;arquivo?:string|null;desenho:{material:string|null;espessura_mm:number|null;largura_mm:number|null;comprimento_mm:number|null;descricao?:string|null;revisao?:string|null;roteiro?:Sugestao[]}|null};
type Material={id:string;nome:string;tipo:string;preco_kg:number;densidade:number};
type Chapa={id:string;descricao:string;largura:number;comprimento:number};
type Catalogo={materiais:Material[];chapas:Chapa[];custos:{operacao:string;custo_hora:number}[]};
type Linha={quantidade:number;material_id:string;chapa_id:string;perimetro:string;entradas:string;setup:string;cliente:boolean;ops:Op[]};
export type ArranjoComercial={chapa_id:string;formato:[number,number];gap:number;rotacoes:number[]|null;itens:{id:string;outer:[number,number][];holes:[number,number][][];area_liquida_mm2:number;perimetro?:number;num_entradas?:number}[];chapas:{placements:{part_id:string;x:number;y:number;rotation:number;mirror_x?:boolean;mirror_y?:boolean}[]}[]};
type Resultado={completo:boolean;total_peso?:number;total_peso_cobrado_kg?:number;items_calculados?:{peso_total:number;custo_mp:number;total_fabricacao:number;tempo_corte_laser:number;total_nf:number}[];fingerprint?:string;total_custo_mp?:number;total_fabricacao?:number;total_preco?:number;total_nf?:number;bins_utilizados?:{analise_cobranca?:{decisao:string;percentual_cobrado:number;custo_mp_chapa:number;motivo:string}}[]};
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
export default function SimulacaoAgente({itens,arranjo}:{itens:ItemSimulacaoAgente[];arranjo?:ArranjoComercial}){
  const [cat,setCat]=useState<Catalogo|null>(null);
  const [linhas,setLinhas]=useState<Linha[]>([]);
  const [estado,setEstado]=useState("SP");
  const [materialLote,setMaterialLote]=useState(""),[espessuraLote,setEspessuraLote]=useState("");
  const [clienteLote,setClienteLote]=useState(false);
  const [margem,setMargem]=useState(""),[ipi,setIpi]=useState(""),[comissao,setComissao]=useState("");
  const [confirmado,setConfirmado]=useState(false);
  const [busy,setBusy]=useState(false),[erro,setErro]=useState("");
  const [resultado,setResultado]=useState<Resultado|null>(null);
  const lock=useRef(false);
  const [simulacaoConfirmada,setSimulacaoConfirmada]=useState<unknown>(null);
  const [salvamentoBloqueia,setSalvamentoBloqueia]=useState(false);
  useEffect(()=>{
    let ativo=true;
    req<Catalogo>("catalogo").then(c=>{
      if(!ativo)return;
      setCat(c);
      setLinhas(itens.map(i=>{const ms=candidatos(i,c);return {quantidade:i.quantidade??0,material_id:ms.length===1?ms[0].id:"",chapa_id:"",perimetro:"",entradas:"",setup:"",cliente:false,ops:(i.desenho?.roteiro||[]).filter(s=>!separado(s.nome)).map(s=>({nome:nomeOp(s.nome),tempo:s.tempo_min!=null&&s.tempo_min>0?String(s.tempo_min):"",base:s.base||"",sugestao:s}))}}));
    }).catch(e=>{if(ativo)setErro(e.message)});
    return()=>{ativo=false};
  },[itens]);
  function editar(i:number,patch:Partial<Linha>){setLinhas(a=>a.map((l,j)=>j===i?{...l,...patch}:l));setResultado(null);setConfirmado(false)}
  function editarOp(i:number,j:number,patch:Partial<Op>){editar(i,{ops:linhas[i].ops.map((op,k)=>j===k?{...op,...patch}:op)})}
  const nomesCatalogo=cat?.custos.filter(c=>!separado(c.operacao)&&Number(c.custo_hora)>0).map(c=>nomeOp(c.operacao))||[];
  const materialSelecionado=cat?.materiais.find(m=>String(m.id)===materialLote);
  const chapaSelecionada=arranjo&&cat?.chapas.find(c=>String(c.id)===arranjo.chapa_id&&Number(c.largura)===arranjo.formato[0]&&Number(c.comprimento)===arranjo.formato[1]);
  function invalidar(){setConfirmado(false);setResultado(null);setSimulacaoConfirmada(null)}
  const loteValido=!arranjo||!!materialSelecionado&&!!chapaSelecionada&&espessuraLote.trim()!==""&&Number.isFinite(Number(espessuraLote))&&Number(espessuraLote)>0&&Number(espessuraLote)<=100;
  const valido=loteValido&&itens.every(i=>i.blank?.status==="conferir"&&Number(i.blank.largura_mm)>0&&Number(i.blank.comprimento_mm)>0)&&!!cat&&linhas.length===itens.length&&itens.length>0&&confirmado&&[margem,ipi,comissao].every(v=>v.trim()!==""&&Number.isFinite(Number(v))&&Number(v)>=0)&&linhas.reduce((s,l)=>s+l.quantidade,0)<=500&&linhas.every(l=>Number.isInteger(l.quantidade)&&l.quantidade>0&&l.quantidade<=500&&(!!arranjo||(l.material_id&&l.chapa_id&&l.perimetro.trim()!==""&&Number(l.perimetro)>0&&l.entradas.trim()!==""&&Number.isInteger(Number(l.entradas))&&Number(l.entradas)>0))&&l.setup.trim()!==""&&Number(l.setup)>=0&&l.ops.every(op=>nomesCatalogo.includes(op.nome)&&op.tempo.trim()!==""&&Number.isFinite(Number(op.tempo))&&Number(op.tempo)>0&&!!op.base)&&new Set(l.ops.map(op=>op.nome)).size===l.ops.length);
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
    setConfirmado(false);setResultado(null);
  }
  async function simular(){
    if(!valido||lock.current)return;
    lock.current=true;setBusy(true);setErro("");setResultado(null);
    try{
      const comum={estado,margem:Number(margem)/100,ipi:Number(ipi)/100,comissao:Number(comissao)/100};
      const pecas=itens.map((i,j)=>{
        const l=linhas[j],d=i.desenho!;
        const basePeca={codigo:i.codigo,descricao:arranjo?(d.descricao||i.codigo).slice(0,250):d.descricao||i.codigo,revisao:d.revisao??null,arquivo:arranjo?i.arquivo?.slice(0,180)??null:i.arquivo??null,
          quantidade:l.quantidade,setup_lote_min:Number(l.setup),desenho_conferido:true,
          operacoes:l.ops.map(op=>({nome:op.nome,tempo_min:Number(op.tempo),base:op.base})),preco_chapa_conferido:true};
        if(arranjo){
          const g=arranjo.itens.find(p=>p.id===i.codigo)!;
          return {...basePeca,material_desenho:materialSelecionado!.nome+" "+materialSelecionado!.tipo,
            material_id:String(materialSelecionado!.id),chapa_id:arranjo.chapa_id,espessura:Number(espessuraLote),
            material_cliente:clienteLote,contorno_conferido:true,outer:g.outer,holes:g.holes};
        }
        return {...basePeca,material_desenho:d.material,material_id:l.material_id,chapa_id:l.chapa_id,
          espessura:d.espessura_mm,largura:i.blank?.largura_mm,comprimento:i.blank?.comprimento_mm,
          perimetro:Number(l.perimetro),entradas:Number(l.entradas),material_cliente:l.cliente,blank_retangular_conferido:true};
      });
      const payload={...comum,itens:pecas,...(arranjo?{chapas:arranjo.chapas,gap:arranjo.gap,rotacoes:arranjo.rotacoes}:{})};
      const r=await req<Resultado>(arranjo?"simular-contorno":"simular",payload);
      setSimulacaoConfirmada(!arranjo&&r.completo&&r.fingerprint?payload:null);
      setResultado(r);
    }catch(e){setErro(e instanceof Error?e.message:"Falha na simulação.")}
    finally{lock.current=false;setBusy(false)}
  }
  return <section className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
    <h2 className="text-lg font-semibold">Prévia de custos</h2>
    <p className="text-sm text-slate-500">{arranjo?"Prévia do cenário geométrico selecionado: peso líquido, perímetro e entradas vêm dos contornos. A cobrança considera as chapas reais e apenas as sobras externas reaproveitáveis.":"Chapas com blank retangular confirmado: corte laser, preparação e demais operações cadastradas. Sugestões de tempo precisam de conferência. Calcule a prévia antes de gerar o rascunho."}</p>
    {erro&&<p role="alert" className="text-sm text-red-700">{erro}</p>}
    {!arranjo&&process.env.NEXT_PUBLIC_AGENTE_IA_CHAT_HABILITADO==="true" && cat && linhas.length===itens.length && linhas.every(l=>Number.isInteger(l.quantidade)&&l.quantidade>0&&l.quantidade<=500) && <ChatAgente contexto={contextoChat} aplicar={aplicarChat} disabled={busy||salvamentoBloqueia}/>}
    {cat&&linhas.length===itens.length&&<fieldset disabled={busy||salvamentoBloqueia} className="space-y-4">
      {arranjo&&<div className="rounded-xl border p-4 space-y-3">
        <h3 className="font-medium">Dados do lote de contornos</h3>
        <div className="grid sm:grid-cols-2 gap-3">
          <label className="text-xs">Material e liga<select className={field} value={materialLote} onChange={e=>{setMaterialLote(e.target.value);invalidar()}}><option value="">Selecione o material confirmado</option>{cat.materiais.map(m=><option key={m.id} value={m.id}>{m.nome} {m.tipo} · {brl(m.preco_kg)}/kg</option>)}</select></label>
          <label className="text-xs">Espessura (mm)<input className={field} type="number" min="0.01" max="100" step="any" value={espessuraLote} onChange={e=>{setEspessuraLote(e.target.value);invalidar()}}/></label>
        </div>
        <p className="text-xs text-slate-600">Formato do cenário: {arranjo.formato.join(" × ")} mm · {arranjo.chapas.length} chapa(s){materialSelecionado?" · densidade cadastrada: "+materialSelecionado.densidade+" kg/dm³":""}</p>
        {!chapaSelecionada&&<p className="text-xs text-amber-800">O formato comercial mudou ou não está cadastrado. Refaça o arranjo.</p>}
        <label className="flex gap-2 text-xs"><input type="checkbox" checked={clienteLote} onChange={e=>{setClienteLote(e.target.checked);invalidar()}}/>Todo o material é fornecido pelo cliente</label>
      </div>}
      {itens.map((i,j)=>{const l=linhas[j],ms=candidatos(i,cat),g=arranjo?.itens.find(p=>p.id===i.codigo);return <article key={j} className="rounded-xl border border-slate-200 p-4 space-y-3">
        <h3 className="font-medium">{arranjo?(i.desenho?.descricao||i.codigo):i.codigo} · {l.quantidade>0?l.quantidade+" un.":"Quantidade a informar"}</h3><p className="text-xs text-slate-600">Blank para corte: {i.blank?.largura_mm?.toFixed(2)} × {i.blank?.comprimento_mm?.toFixed(2)} mm — conferir.</p>{i.quantidade!=null&&l.quantidade!==i.quantidade&&<p className="text-xs text-amber-800">Quantidade comercial alterada: solicitação original {i.quantidade} un.</p>}
        <div className="grid sm:grid-cols-2 gap-3">
          {arranjo?<p className="text-xs text-slate-600 sm:col-span-2">Contorno: {g?.area_liquida_mm2.toFixed(2)} mm² de área líquida · {g?.perimetro?.toFixed(2)??"calculado no servidor"} mm de perímetro · {g?.num_entradas??"calculadas"} entradas. Quantidade e formato vêm do cenário.</p>:<>
          <label className="text-xs">Quantidade comercial<input type="number" min="1" max="500" step="1" className={field} value={l.quantidade||""} onChange={e=>editar(j,{quantidade:Number(e.target.value)})}/></label>
          <label className="text-xs">Material correspondente<select className={field} value={l.material_id} onChange={e=>editar(j,{material_id:e.target.value})}><option value="">Selecione</option>{ms.map(m=><option key={m.id} value={m.id}>{m.nome} {m.tipo} · {brl(m.preco_kg)}/kg</option>)}</select></label>
          <label className="text-xs">Chapa comercial<select className={field} value={l.chapa_id} onChange={e=>editar(j,{chapa_id:e.target.value})}><option value="">Selecione</option>{cat.chapas.map(c=><option key={c.id} value={c.id}>{c.largura} × {c.comprimento} mm</option>)}</select></label>
          {!ms.length&&<p className="text-xs text-amber-800">Nenhuma correspondência exata no cadastro de materiais.</p>}
          </>}
          {(arranjo?([["setup","Preparação do lote (min)"]] as const):([["perimetro","Perímetro total por peça (mm)"],["entradas","Entradas laser por peça"],["setup","Preparação do lote (min)"]] as const)).map(([k,label])=><label key={k} className="text-xs">{label}<input className={field} type="number" min={k==="setup"?0:1} step={k==="entradas"?1:"any"} value={l[k]} onChange={e=>editar(j,{[k]:e.target.value})}/></label>)}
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
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <label className="text-xs">UF<select className={field} value={estado} onChange={e=>{setEstado(e.target.value);invalidar()}}>{["AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT","MS","MG","PA","PB","PR","PE","PI","RJ","RN","RS","RO","RR","SC","SP","SE","TO"].map(v=><option key={v}>{v}</option>)}</select></label>
        {([{label:"Margem sobre custo (%)",v:margem,set:setMargem},{label:"IPI (%)",v:ipi,set:setIpi},{label:"Comissão (%)",v:comissao,set:setComissao}]).map(x=><label key={x.label} className="text-xs">{x.label}<input type="number" min="0" step="0.1" className={field} value={x.v} onChange={e=>{x.set(e.target.value);invalidar()}}/></label>)}
      </div>
      <p className="text-xs text-slate-500">A prévia segue a fórmula comercial vigente do SaaS, não a fórmula provisória 5% / 35% / 32% do prompt.</p>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={confirmado} onChange={e=>{setConfirmado(e.target.checked);setResultado(null)}}/>Conferi as quantidades comerciais, desenhos, dimensões do blank planificado, perímetros, roteiro, tempos (por peça ou lote) e preço de chapa. Confirmo que não faltam processos nem custos nesta prévia.</label>
      <button type="button" disabled={!valido||busy} onClick={simular} className="rounded-lg bg-teal-700 text-white px-4 py-2 disabled:opacity-40">{busy?"Calculando...":"Simular custos"}</button>
    </fieldset>}
    {resultado&&(!resultado.completo?<p className="text-sm text-amber-800">Arranjo incompleto. Confira dimensões e formatos de chapa; não há preço final.</p>:<div className="border-t pt-4 space-y-2 text-sm">
      <p>Matéria-prima: {brl(resultado.total_custo_mp??0)}</p><p>Fabricação: {brl(resultado.total_fabricacao??0)}</p><p>Venda estimada: {brl(resultado.total_preco??0)}</p><p className="text-xl font-semibold">Total NF estimado: {brl(resultado.total_nf??0)}</p>
      {arranjo&&<><p>Peso líquido das peças: {resultado.total_peso?.toFixed(3)} kg · peso de matéria-prima cobrado: {resultado.total_peso_cobrado_kg?.toFixed(3)} kg</p><div className="overflow-x-auto"><table className="w-full text-xs text-left"><thead><tr><th>Peça</th><th>Peso líquido</th><th>Matéria-prima</th><th>Fabricação</th><th>Total NF</th></tr></thead><tbody>{resultado.items_calculados?.map((it,j)=><tr key={itens[j]?.codigo||j} className="border-t"><td className="py-2">{itens[j]?.desenho?.descricao}</td><td>{it.peso_total.toFixed(3)} kg</td><td>{brl(it.custo_mp)}</td><td>{brl(it.total_fabricacao)}</td><td>{brl(it.total_nf)}</td></tr>)}</tbody></table></div><p className="text-xs text-amber-800">Simulação de contornos: não salva orçamento e exige homologação antes do uso comercial.</p></>}
      {resultado.bins_utilizados?.map((b,j)=>b.analise_cobranca&&<p key={j} className="text-xs text-slate-600">Chapa {j+1}: {b.analise_cobranca.percentual_cobrado.toFixed(2)}% · {b.analise_cobranca.motivo}</p>)}
    </div>)}
    {!arranjo&&process.env.NEXT_PUBLIC_AGENTE_IA_RASCUNHO_HABILITADO==="true" && resultado?.completo && resultado.fingerprint && simulacaoConfirmada!=null && valido && <SalvarRascunhoAgente key={resultado.fingerprint} fingerprint={resultado.fingerprint} simulacao={simulacaoConfirmada} bloqueio={setSalvamentoBloqueia} desatualizar={()=>{setResultado(null);setSimulacaoConfirmada(null);setConfirmado(false);setSalvamentoBloqueia(false)}}/>}
  </section>
}

