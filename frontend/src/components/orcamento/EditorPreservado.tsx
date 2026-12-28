"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import AppLayout from "@/components/layout/AppLayout";
import { alteracoesOrcamento } from "@/lib/edicaoPreservada";
import { api } from "@/lib/api";
import type { Orcamento } from "@/types";

export default function EditorPreservado({ original }: { original: Orcamento }) {
  const [atual, setAtual] = useState(() => structuredClone(original));
  const [ocupado, setOcupado] = useState(false); const [erro, setErro] = useState("");
  const [revisoes,setRevisoes]=useState<{id:string;created_at:string}[]|null>(null);
  const [historicoOcupado,setHistoricoOcupado]=useState(false);
  async function abrirHistorico(){
    if(historicoOcupado)return;
    setHistoricoOcupado(true);setErro('');
    try{setRevisoes(await api.listarRevisoes(original.id));}
    catch(e){setErro(e instanceof Error?e.message:'Não foi possível carregar o histórico.');}
    finally{setHistoricoOcupado(false);}
  }
  async function baixarRevisao(id:string){
    setHistoricoOcupado(true);setErro('');
    try{
      const dados=await api.obterRevisao(original.id,id);
      const url=URL.createObjectURL(new Blob([JSON.stringify(dados,null,2)],{type:'application/json'}));
      const link=document.createElement('a');link.href=url;link.download='revisao-'+id+'.json';
      document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setErro(e instanceof Error?e.message:'Não foi possível baixar a revisão.');}
    finally{setHistoricoOcupado(false);}
  }
  const trava = useRef(false); const router = useRouter();
  const dinheiro = (v:number) => v.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
  function itemCampo(idx:number,campo:string,valor:unknown) {
    setAtual(prev=>({...prev,itens:prev.itens.map((i,n)=>n===idx?{...i,[campo]:valor}:i)}));
  }
  const temAlteracoes=Object.keys(alteracoesOrcamento(original,atual)).length>0;
  async function salvar() {
    if(trava.current)return;
    if(atual.itens.some(i=>!Number.isInteger(i.quantidade)||i.quantidade<1)){setErro('Informe quantidades inteiras maiores que zero.');return;}
    const payload=alteracoesOrcamento(original,atual);
    if(!Object.keys(payload).length){router.push(`/orcamentos/${original.id}`);return;}
    trava.current=true;setOcupado(true);setErro('');
    try{await api.updateOrcamento(original.id,payload);router.push(`/orcamentos/${original.id}`);}
    catch(e){setErro(e instanceof Error?e.message:'Não foi possível salvar.');}
    finally{trava.current=false;setOcupado(false);}
  }
  return <AppLayout><div className="mx-auto max-w-5xl space-y-5 p-4 sm:p-6">
    <h1 className="text-2xl font-bold">Editar orçamento {original.numero}</h1>
    <p className="text-sm text-slate-600">Composição e cálculos originais preservados. Somente as alterações salvas atualizam o orçamento.</p>
    {temAlteracoes&&<p role="status" className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">Há alterações ainda não salvas. Descrições e observações preservam os preços; mudanças técnicas atualizam os itens afetados.</p>}
    <div className="rounded-xl border bg-white p-4"><strong>Total salvo: {dinheiro(original.total_preco)}</strong><p className="text-xs text-slate-500">Os novos valores aparecem após salvar uma alteração. Abrir esta tela não recalcula o orçamento.</p></div>
    <fieldset disabled={ocupado} className="grid gap-3 rounded-xl border bg-white p-4 sm:grid-cols-2">
      {(['numero','condicao_pagamento','prazo_entrega','frete'] as const).map(c=><label key={c} className="text-sm">{{numero:'Número',condicao_pagamento:'Pagamento',prazo_entrega:'Prazo de entrega',frete:'Frete'}[c]}<input className="mt-1 w-full rounded border p-2" value={atual[c]??''} onChange={e=>setAtual({...atual,[c]:e.target.value})}/></label>)}
      <label className="text-sm sm:col-span-2">Observações<textarea className="mt-1 w-full rounded border p-2" rows={4} value={atual.observacoes??''} onChange={e=>setAtual({...atual,observacoes:e.target.value})}/></label>
    </fieldset>
    {atual.itens.map((i,idx)=><section key={idx} className="space-y-3 rounded-xl border bg-white p-4"><div className="flex flex-wrap justify-between gap-2"><h2 className="font-semibold">Item {idx+1} · {String(i.source_metadata?.codigo??'')}</h2><span>{dinheiro(original.itens[idx].preco_total??0)}</span></div>
      <fieldset disabled={ocupado} className="grid gap-3 sm:grid-cols-3">
        <label className="text-sm sm:col-span-2">Descrição<input className="mt-1 w-full rounded border p-2" value={i.descricao} onChange={e=>itemCampo(idx,'descricao',e.target.value)}/></label>
        <label className="text-sm">Quantidade<input className="mt-1 w-full rounded border p-2" type="number" min={1} step={1} value={i.quantidade} onChange={e=>itemCampo(idx,'quantidade',Number(e.target.value))}/></label>
      </fieldset>
      <details><summary className="cursor-pointer text-sm font-medium text-teal-800">Materiais, processos e memória preservados</summary><div className="mt-3 space-y-3 text-sm">
        <fieldset disabled={ocupado} className="grid gap-3 sm:grid-cols-3">
          <label>Família do material<input className="mt-1 w-full rounded border p-2" value={i.material} onChange={e=>itemCampo(idx,'material',e.target.value)}/></label>
          <label>Especificação do material<input className="mt-1 w-full rounded border p-2" value={i.tipo_material??i.material} onChange={e=>itemCampo(idx,'tipo_material',e.target.value)}/></label>
          {([['Espessura (mm)','espessura'],['Largura (mm)','largura'],['Comprimento (mm)','comprimento'],['Perímetro (mm)','perimetro'],['Tempo laser (min/un.)','tempo_corte'],['Extras (R$/un.)','custo_extra'],['Preço final fixado (R$/un.)','valor_final']] as const).map(([label,campo])=><label key={campo}>{label}<input className="mt-1 w-full rounded border p-2" type="number" min={0} step="any" value={i[campo]??0} onChange={e=>itemCampo(idx,campo,Number(e.target.value))}/></label>)}
        </fieldset>
        <p>{i.tipo_material||i.material} · Espessura: {i.espessura} mm · {i.largura} × {i.comprimento} mm</p>
        {Array.isArray(i.source_metadata?.componentes_mp)&&<ul className="list-disc pl-5">{(i.source_metadata.componentes_mp as Record<string,any>[]).map((c,n)=><li key={n}>{c.especificacao} · {c.consumo_bruto} · {dinheiro(Number(c.custo_lote??0))} · {c.fonte_preco}</li>)}</ul>}
        <table className="w-full text-left"><thead><tr><th>Processo</th><th>Min/un.</th><th>Custo/hora</th></tr></thead><tbody>{(i.operacoes??[]).map((op,n)=><tr key={n}><td>{op.nome}</td><td><input aria-label={`Tempo ${op.nome}`} disabled={ocupado} className="w-24 rounded border p-2" type="number" min={0} step="any" value={op.tempo_min} onChange={e=>itemCampo(idx,'operacoes',i.operacoes.map((p,k)=>k===n?{...p,tempo_min:Number(e.target.value)}:p))}/></td><td><input aria-label={`Custo hora ${op.nome}`} disabled={ocupado} className="w-24 rounded border p-2" type="number" min={0} step="any" value={op.custo_hora??''} onChange={e=>itemCampo(idx,'operacoes',i.operacoes.map((p,k)=>k===n?{...p,custo_hora:Number(e.target.value)}:p))}/></td></tr>)}</tbody></table>
        <p>Matéria-prima: {dinheiro(i.custo_mp??0)} · Fabricação: {dinheiro(i.total_fabricacao??0)} · Extras por unidade: {dinheiro(i.custo_extra??0)}</p>
      </div></details>
    </section>)}
    <section className="rounded-xl border bg-white p-4">
      <button type="button" disabled={historicoOcupado} onClick={abrirHistorico} className="font-medium text-teal-800">{historicoOcupado?'Carregando histórico…':'Consultar revisões anteriores'}</button>
      {revisoes&&<><p className="mt-2 text-sm text-slate-600">Cada edição salva guarda uma cópia anterior. Baixar uma cópia preserva o orçamento atual.</p>{revisoes.length===0?<p className="mt-2 text-sm text-slate-500">Este orçamento ainda não tem revisões registradas.</p>:<ul className="mt-2 divide-y">{revisoes.map(r=><li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"><span>{new Date(r.created_at).toLocaleString('pt-BR')}</span><button type="button" disabled={historicoOcupado} onClick={()=>baixarRevisao(r.id)} className="rounded border px-3 py-2">Baixar cópia da revisão</button></li>)}</ul>}</>}
    </section>
    {erro&&<p role="alert" className="text-red-700">{erro}</p>}
    <div className="flex gap-3"><button disabled={ocupado} onClick={salvar} className="rounded-lg bg-teal-700 px-5 py-3 text-white">{ocupado?'Salvando…':temAlteracoes?'Salvar alterações':'Concluir sem alterações'}</button><button disabled={ocupado} onClick={()=>router.push(`/orcamentos/${original.id}`)} className="rounded-lg border px-5 py-3">Voltar sem salvar</button></div>
  </div></AppLayout>;
}
