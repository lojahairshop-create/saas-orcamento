"use client";

import {useRef,useState,type PointerEvent} from "react";

type Regiao = [number,number,number,number];
type Imagem = {
  pagina:number; sha256:string; regiao:Regiao|null; largura_px:number; altura_px:number;
  imagem_png:string; texto_ocr?:string; status_ocr?:string; idioma_ocr?:string|null; texto_ocr_limitado?:boolean;
};
const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const statusOCR:Record<string,string> = {
  ocr:"Texto reconhecido — confronte com a imagem.",
  ocr_sem_texto:"Nenhum texto reconhecido nesta área.",
  ocr_indisponivel:"OCR não disponível neste servidor. A imagem continua disponível para conferência.",
  ocr_falhou:"OCR não concluído. Confira a imagem ou selecione uma região menor.",
};

export default function LeituraRegiaoPDF({arquivo,sha256,pagina,disabled}:{arquivo:File;sha256:string;pagina:number;disabled?:boolean}) {
  const [previa,setPrevia]=useState<Imagem|null>(null);
  const [regiao,setRegiao]=useState<Regiao|null>(null);
  const [recorte,setRecorte]=useState<Imagem|null>(null);
  const [modo,setModo]=useState<"texto"|"linha"|"codigo">("texto");
  const [busy,setBusy]=useState(false);
  const [erro,setErro]=useState("");
  const inicio=useRef<[number,number]|null>(null);
  const lock=useRef(false);
  const valido=regiao!==null&&regiao[2]-regiao[0]>=.005&&regiao[3]-regiao[1]>=.005;
  async function carregar(area:Regiao|null) {
    if(lock.current||disabled)return;
    lock.current=true;setBusy(true);setErro("");
    if(area)setRecorte(null);
    try{
      const token=localStorage.getItem("token");
      if(!token)throw new Error("Sua sessão expirou.");
      const body=new FormData();
      body.append("arquivo",arquivo);body.append("sha256",sha256);body.append("pagina",String(pagina));
      body.append("modo",modo);
      if(area)body.append("regiao",JSON.stringify(area));
      const res=await fetch(base+"/agente-ia/conferir-pdf-regiao",{method:"POST",headers:{Authorization:"Bearer "+token},body,signal:AbortSignal.timeout(45000)});
      const data=await res.json();
      if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"Não foi possível ler esta página.");
      const r=data as Imagem;
      if(r.sha256!==sha256||r.pagina!==pagina)throw new Error("A imagem não corresponde ao arquivo e página selecionados.");
      if(area)setRecorte(r);else{setPrevia(r);setRegiao(null);setRecorte(null)}
    }catch(e){setErro(e instanceof Error?e.message:"Falha na leitura.")}
    finally{setBusy(false);lock.current=false}
  }
  function ponto(e:PointerEvent<HTMLDivElement>):[number,number] {
    const r=e.currentTarget.getBoundingClientRect();
    const clamp=(n:number)=>Math.min(1,Math.max(0,n));
    return [clamp((e.clientX-r.left)/r.width),clamp((e.clientY-r.top)/r.height)];
  }
  function atualizar(e:PointerEvent<HTMLDivElement>) {
    const a=inicio.current;if(!a)return;
    const b=ponto(e);
    setRegiao([Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[0],b[0]),Math.max(a[1],b[1])]);
  }
  function iniciar(e:PointerEvent<HTMLDivElement>) {
    if(busy||disabled||e.button!==0)return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    inicio.current=ponto(e);setRecorte(null);atualizar(e);
  }
  function terminar(e:PointerEvent<HTMLDivElement>) {
    if(!inicio.current)return;
    atualizar(e);inicio.current=null;
    if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);
  }
  return <div className="space-y-2 border-t border-slate-200 pt-2">
    {!previa&&<button type="button" onClick={()=>carregar(null)} disabled={busy||disabled} className="rounded border border-teal-700 text-teal-800 px-3 py-2 disabled:opacity-40">{busy?"Abrindo página…":"Abrir desenho e ler detalhes"}</button>}
    {previa&&<>
      <p className="text-slate-600">Arraste sobre o carimbo, uma cota ou uma linha da lista de materiais. A região é renderizada em resolução maior para leitura, sem alterar o desenho.</p>
      <div className="relative w-full overflow-hidden border bg-white cursor-crosshair touch-none select-none" onPointerDown={iniciar} onPointerMove={atualizar} onPointerUp={terminar} onPointerCancel={()=>{inicio.current=null;setRegiao(null)}}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img alt={"Página "+pagina+" do desenho"} draggable={false} className="block w-full h-auto pointer-events-none" src={"data:image/png;base64,"+previa.imagem_png} width={previa.largura_px} height={previa.altura_px}/>
        {regiao&&<div aria-hidden className="absolute pointer-events-none border-2 border-teal-600 bg-teal-400/15" style={{left:regiao[0]*100+"%",top:regiao[1]*100+"%",width:(regiao[2]-regiao[0])*100+"%",height:(regiao[3]-regiao[1])*100+"%"}}/>}
      </div>
      <div className="flex gap-2 flex-wrap items-end">
        <label className="text-xs">Tipo de leitura<select value={modo} disabled={busy||disabled} onChange={e=>{setModo(e.target.value as "texto"|"linha"|"codigo");setRecorte(null)}} className="block rounded border bg-white p-2"><option value="texto">Texto / tabela</option><option value="linha">Uma linha (cota ou texto)</option><option value="codigo">Código único (sem espaços)</option></select></label>
        <button type="button" onClick={()=>carregar(regiao)} disabled={!valido||busy||disabled} className="rounded bg-teal-700 text-white px-3 py-2 disabled:opacity-40">{busy?"Lendo região…":"Ler região selecionada"}</button>
        <button type="button" disabled={busy||disabled} onClick={()=>{setRegiao(null);setRecorte(null)}} className="text-teal-800 underline px-2 py-2">Limpar seleção</button>
      </div>
      {recorte&&<div className="space-y-2 rounded border border-slate-200 p-2">
        <strong>Região ampliada — página {pagina}</strong>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img alt="Região selecionada ampliada" className="block max-w-full h-auto border rounded bg-white" src={"data:image/png;base64,"+recorte.imagem_png}/>
        <p className="text-amber-800">{statusOCR[recorte.status_ocr??""]??"Confira o original."} {recorte.idioma_ocr?"Idioma: "+recorte.idioma_ocr+".":""}</p>
        {recorte.texto_ocr&&<pre className="whitespace-pre-wrap break-words rounded bg-slate-50 p-2 max-h-64 overflow-auto">{recorte.texto_ocr}</pre>}
        {recorte.texto_ocr_limitado&&<p>Texto limitado a 4.000 caracteres; selecione uma área menor.</p>}
        <p className="text-slate-600">A ampliação e o OCR não confirmam cotas, peças, quantidades nem dimensões de corte. Confira os caracteres no original antes de usar.</p>
      </div>}
    </>}
    {erro&&<p role="alert" className="text-red-700">{erro}</p>}
  </div>
}
