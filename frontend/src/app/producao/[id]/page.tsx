"use client";
import {useEffect,useState} from "react";
import {useParams} from "next/navigation";
import Link from "next/link";
import AppLayout from "@/components/layout/AppLayout";
import {producao,producaoHabilitada,type Ordem} from "@/lib/producao";
import MateriaisOP from "@/components/orcamento/MateriaisOP";
import {reservaHabilitada} from "@/lib/reservaProducao";
const fmt=(n:number|null)=>n==null?"—":n.toLocaleString("pt-BR",{maximumFractionDigits:3});
export default function OrdemPage(){
  const id=useParams().id as string;
  const [ordem,setOrdem]=useState<Ordem|null>(null);
  const [erro,setErro]=useState("");
  useEffect(()=>{
    if(!producaoHabilitada)return;
    let active=true;setOrdem(null);setErro("");
    producao.obter(id).then(o=>{if(active)setOrdem(o)}).catch(e=>{if(active)setErro(e.message)});
    return()=>{active=false};
  },[id]);
  return <AppLayout><div className="max-w-5xl mx-auto space-y-4">
    {!producaoHabilitada?<p>Produção indisponível neste ambiente.</p>:erro?<p role="alert">{erro}</p>:!ordem?<p>Carregando...</p>:<>
      <div className="flex justify-between print:hidden"><Link href="/producao">Voltar às ordens</Link><button onClick={()=>window.print()} className="rounded-lg bg-teal-700 text-white px-4 py-2">Imprimir / salvar PDF</button></div>
      <article id="ordem-impressao" className="bg-white p-5 rounded-xl border border-slate-200 space-y-5">
        <header className="border-b pb-4"><h1 className="text-2xl font-semibold">Ordem de produção {ordem.numero}</h1><p>Cliente: {ordem.cliente_nome} · Orçamento: {ordem.orcamento_numero}</p><p>Prazo: {ordem.prazo_entrega||"A definir"} · Emissão: {new Date(ordem.created_at).toLocaleDateString("pt-BR")}</p><p className="font-medium">Aguardando conferência técnica — não liberada para fabricação</p></header>
        {ordem.itens.map((i,n)=>{const descLimpa=i.codigo&&i.descricao.startsWith(i.codigo+" - ")?i.descricao.slice(i.codigo.length+3):i.descricao;return <section key={i.item_id} className="border-b pb-4 space-y-2 break-inside-avoid text-sm">
          <h2 className="text-base font-semibold">{n+1}. {i.codigo||"Código a confirmar"} · {descLimpa} · {i.quantidade} un.</h2>
          <p>Revisão: {i.revisao||"A confirmar"} · Desenho: {i.arquivo||"A anexar/conferir"}</p>
          <p>Material: {i.material} {i.tipo_material||""} · {fmt(i.espessura_mm)} mm · Dimensões: {fmt(i.largura_mm)} × {fmt(i.comprimento_mm)} mm</p>
          <p>{i.peso_origem==="estimativa_fisica_cadastro"?"Peso físico estimado (unitário)":"Peso legado (unitário, conferir)"}: {fmt(i.peso_unitario_kg)} kg · Total: {fmt(i.peso_total_kg)} kg · Origem: {i.origem_material||"A confirmar"}</p>
          <p>Chapa: {fmt(i.chapa_l_mm)} × {fmt(i.chapa_c_mm)} mm · Quantidade registrada: {i.qtd_chapas}</p>
          <p>Laser: perímetro {fmt(i.perimetro_mm)} mm · Entradas {i.entradas_laser} · Tempo registrado {fmt(i.tempo_corte_laser_min_registrado)} min</p>
          <h3 className="font-medium">Operações registradas</h3>
          {i.operacoes.length===0?<p>Confirmar roteiro de fabricação.</p>:i.operacoes.map((op,j)=><p key={j}>{op.nome||"Operação a confirmar"} — {fmt(op.tempo_min_registrado)} min registrados</p>)}
          <p className="text-xs">Confirmar se os tempos registrados são unitários ou de lote antes do planejamento.</p>
          {ordem.pendencias.filter(p=>p.item_id===i.item_id).map((p,j)=><p key={j} className="font-medium text-amber-900">{p.mensagem}</p>)}
        </section>})}
        <p className="text-xs">Conferir desenhos vigentes, tolerâncias, roteiro, ferramentas e materiais antes de iniciar a fabricação.</p>
      </article>
      {reservaHabilitada&&<MateriaisOP id={id}/> }
    </>}
    <style jsx global>{`@media print { body * { visibility: hidden; } #ordem-impressao, #ordem-impressao * { visibility: visible; } #ordem-impressao { position:absolute; inset:0; width:100%; padding:0; border:0; color:#000; background:#fff; } @page { size:A4; margin:12mm; } }`}</style>
  </div></AppLayout>;
}
