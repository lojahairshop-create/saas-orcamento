"use client";

import LeituraRegiaoPDF from "./LeituraRegiaoPDF";

type Pagina = {
  pagina: number;
  tipo: "vetorial" | "raster" | "misto" | "texto" | "vazio" | "ilegivel" | "indefinido";
  texto_pdf: string;
  texto_ocr: string;
  texto_pdf_limitado: boolean;
  texto_ocr_limitado: boolean;
  status_ocr: string;
};
export type ConferenciaPDFResultado = {
  idioma_ocr: string | null;
  arquivos_ignorados_zip?: string[];
  arquivos: { arquivo_id: string; nome: string; sha256?: string; total_paginas: number | null; paginas: Pagina[]; pendencias: string[] }[];
};
const tipos = {vetorial:"Contém traços vetoriais", raster:"Contém imagem raster", misto:"Imagem e traços vetoriais", texto:"Somente texto identificado", vazio:"Sem conteúdo identificado", ilegivel:"Página ilegível", indefinido:"Não classificada"};
const statusOCR: Record<string,string> = {
  ocr:"OCR concluído — conferir caracteres e cotas",
  ocr_sem_texto:"OCR não encontrou texto legível",
  ocr_indisponivel:"OCR indisponível no servidor",
  limite_ocr:"Limite de OCR do lote atingido; página sem OCR",
  ocr_falhou:"OCR não concluído; confira o original",
  ocr_desativado:"OCR não solicitado",
  pagina_ilegivel:"Não foi possível ler a página",
};
export default function ConferenciaPDF({resultado,arquivos,disabled}: {resultado: ConferenciaPDFResultado;arquivos:File[];disabled?:boolean}) {
  const zipArquivo = arquivos.find(f => f.name.toLowerCase().endsWith(".zip"));
  const resolverArquivo = (nome: string, idx: number) =>
    arquivos.find(f => f.name === nome) ||
    (arquivos[idx] && arquivos[idx].name.toLowerCase().endsWith(".pdf") ? arquivos[idx] : undefined) ||
    zipArquivo;
  return <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
    <h2 className="font-semibold">Conferência local dos PDFs</h2>
    <p className="text-xs text-slate-600">Leitura realizada no servidor do MetalCut, sem envio à OpenAI. O texto abaixo é uma referência, não uma planificação. {resultado.idioma_ocr ? "Idioma OCR: "+resultado.idioma_ocr+"." : "OCR não disponível ou não solicitado."}</p>
    {resultado.arquivos_ignorados_zip && resultado.arquivos_ignorados_zip.length > 0 && (
      <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
        {resultado.arquivos_ignorados_zip.length} arquivo(s) não-PDF ignorado(s) na pasta ZIP ({resultado.arquivos_ignorados_zip.slice(0, 6).join(", ")}{resultado.arquivos_ignorados_zip.length > 6 ? "…" : ""}). Desenhos DXF podem ser importados em <a href="/arranjo-chapas" className="underline font-medium">Arranjo de Chapas</a>.
      </p>
    )}
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
      <a href="#planificacao-direta" className="text-teal-800 underline">Conferir desenvolvimento por cotas</a>
      <a href="/arranjo-chapas" className="text-teal-800 underline">Importar contorno vetorial no arranjo</a>
    </div>
    {resultado.arquivos.map((a,i)=>{const arqRef = resolverArquivo(a.nome, i); return <div key={a.arquivo_id} className="border-t pt-3 space-y-2">
      <h3 className="text-sm font-medium break-words">{a.nome} · {a.paginas.length}/{a.total_paginas ?? "?"} páginas examinadas</h3>
      {a.pendencias.map((p,k)=><p key={k} className="text-xs text-amber-800">{p}</p>)}
      {a.paginas.map(p=><details className="rounded-lg border p-2 text-sm" key={p.pagina}>
        <summary className="cursor-pointer">Página {p.pagina} — {tipos[p.tipo]}</summary>
        <div className="mt-2 space-y-2 text-xs">
          {(p.tipo==="raster"||p.tipo==="misto")&&<p className="text-amber-800">Não use pixels para gerar contorno de corte. Confirme a planificação pelas cotas ou obtenha o DXF/PDF vetorial.</p>}
          {p.tipo==="vetorial"&&<p className="text-slate-600">Se houver vista planificada com cotas, selecione os traços reais na tela de Arranjo de Chapas.</p>}
          {statusOCR[p.status_ocr]&&<p className="text-slate-600">{statusOCR[p.status_ocr]}</p>}
          {p.texto_pdf&&<><strong>Texto do PDF</strong><pre className="whitespace-pre-wrap break-words rounded bg-slate-50 p-2 max-h-64 overflow-auto">{p.texto_pdf}</pre>{p.texto_pdf_limitado&&<p>Exibição limitada a 4.000 caracteres; consulte o PDF integral.</p>}</>}
          {p.texto_ocr&&<><strong>Texto reconhecido da imagem (OCR)</strong><pre className="whitespace-pre-wrap break-words rounded bg-slate-50 p-2 max-h-64 overflow-auto">{p.texto_ocr}</pre>{p.texto_ocr_limitado&&<p>Exibição limitada a 4.000 caracteres; consulte o PDF integral.</p>}</>}
          {!p.texto_pdf&&!p.texto_ocr&&<p>Nenhum texto disponível para conferência.</p>}
          {a.sha256&&arqRef&&p.tipo!=="ilegivel"&&<LeituraRegiaoPDF key={a.sha256+":"+p.pagina} arquivo={arqRef} sha256={a.sha256} pagina={p.pagina} disabled={disabled}/>}

        </div>
      </details>)}
    </div>})}
  </section>
}
