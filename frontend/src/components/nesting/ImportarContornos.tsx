"use client";
import {useEffect,useState,useRef,useMemo,type PointerEvent} from "react";
import {api} from "@/lib/api";
import NestingViewerAdapter from "./NestingViewerAdapter";
import ContornoPorCotas from "./ContornoPorCotas";
import type {ContornoCotasPayload,ContornoCotasResultado} from "@/utils/contornoCotas";
import type {FonteSugestao} from "@/utils/sugestaoContorno";
import SimulacaoAgente,{type ItemSimulacaoAgente,type ArranjoComercial} from "@/components/orcamento/SimulacaoAgente";
import {
  converterChapasEstoqueComercial,
  formatoDoCenario,
  montarCenariosEstoqueEconomicos,
  nomePoliticaEstoque,
} from "../../utils/simulacaoComercial";
import type {Material} from "@/types";
import type {CanonicalNestingDocument} from "@/types/nestingCanonical";

type XY=[number,number];
type Contorno={filename:string;outer:XY[];holes:XY[][];largura:number;comprimento:number;area_liquida_mm2:number;tolerancia_mm:number;origem?:string;pagina?:number;divergencia_cotas_mm?:number;perimetro?:number;num_entradas?:number;cotas_confirmadas?:ContornoCotasPayload};
type Linha=Contorno&{id:string;quantidade:number;fonte?:FonteSugestao};
type Geometria={id:string;outer:XY[];holes:XY[][];bounds:[number,number,number,number];source_metadata:{codigo:string}};
type Pos={part_id:string;x:number;y:number;rotation:number;mirror_x?:boolean;mirror_y?:boolean};
type Cenario={formato:XY;chapas:{id:string;dimensao:XY;placements:Pos[];aproveitamento_percentual:number}[];completo:boolean;faltantes:string[];quantidade_chapas:number;area_comprada_mm2:number;area_cobrada_mm2?:number;area_credito_retalho_mm2?:number;aproveitamento_percentual:number;aproveitamento_efetivo_percentual?:number;retalhos_aproveitaveis_count?:number};
type Resultado={resultado:{melhor_indice:number;melhor_indice_area_bruta?:number;cenarios:Cenario[];completo:boolean;criterio:string};geometrias:Geometria[]};
type Formato={id:string;largura:number;comprimento:number};
type FormatoEditavel={key:string;largura:string;comprimento:string};
type EstoqueItem=Formato&{material:string;tipo_material:string|null;espessura:number;quantidade:number;tipo_registro:string};
type Valorizacao={peso_cobrado_kg:number;custo_reposicao_estoque:number;custo_reposicao_compra:number;custo_reposicao_total:number;desembolso_compra_bruto:number};
type CenarioEstoque={valorizacao?:Valorizacao|null;politica:string;completo:boolean;faltantes:string[];quantidade_chapas:number;area_compra_mm2:number;area_estoque_mm2:number;area_bruta_total_mm2:number;area_cobrada_mm2:number;aproveitamento_percentual:number;chapas:(Cenario["chapas"][number]&{origem:"estoque"|"compra";tipo_registro:string;estoque_id:string|null;chapa_id?:string|null})[];consumo_previsto:{estoque_id:string;quantidade:number;disponivel_na_consulta:number;tipo_registro:string;dimensao:XY}[]};
type ResultadoEstoque={fonte_reposicao?:{preco_kg:number;densidade:number;coeficiente_comercial_kg_dm3?:number;material:string;tipo:string}|null;resultado:{melhor_indice:number;melhor_indice_compra?:number|null;cenarios:CenarioEstoque[];completo:boolean;criterio:string};geometrias:Geometria[];registros_pequenos_ignorados:number};
const estoqueHabilitado=process.env.NEXT_PUBLIC_TRUE_SHAPE_ESTOQUE_PREVIEW_HABILITADO==="true";
const grupoEstoque=(e:EstoqueItem)=>JSON.stringify([e.material,e.tipo_material,e.espessura]);
const moeda=(v:number)=>v.toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const normMaterial=(v:string)=>v.trim().toUpperCase().normalize("NFKD").replace(/\p{M}/gu,"");
const m2=(mm2:number)=>(mm2/1e6).toFixed(3)+" m²";
const base=process.env.NEXT_PUBLIC_API_URL||"http://localhost:8000";
function gerarCodigoPeca(filename:string,existentes:Iterable<string>):string{
  const usados=new Set(existentes);
  const semExt=filename.replace(/\.(dxf|pdf)(?=\s|·|$)/gi,"").replace(/·\s*p\.\s*(\d+)/i,"_P$1");
  const limpo=semExt.normalize("NFKD").replace(/\p{M}/gu,"").replace(/[^A-Za-z0-9]+/g,"-").replace(/^-+|-+$/g,"").toUpperCase().slice(0,32)||"PECA";
  let candidato=limpo,n=2;
  while(usados.has(candidato)){candidato=`${limpo.slice(0,28)}-${n++}`;}
  return candidato;
}
async function request<T>(path:string,body:FormData|string,prefixo="engenharia"):Promise<T>{
  const res=await api.fetchAuth(base+"/"+prefixo+"/"+path,{
    method:"POST",
    headers:typeof body==="string"?{"Content-Type":"application/json"}:undefined,
    body,
    signal:AbortSignal.timeout(90000),
  });
  const data=await res.json().catch(()=>null);
  if(!res.ok){
    const det=data?.detail;
    const msg=typeof det==="string"
      ? det
      : Array.isArray(det)&&det.length>0
      ? det.map((d:{msg?:string})=>d?.msg||JSON.stringify(d)).join("; ")
      : `Erro ao processar requisição (HTTP ${res.status}).`;
    throw new Error(msg);
  }
  return data as T;
}
export default function ImportarContornos({sugestoes,onBloqueioExterno}:{sugestoes?:FonteSugestao[];onBloqueioExterno?:(v:boolean)=>void}={}){
  const [linhas,setLinhas]=useState<Linha[]>([]);
  const [formatosCadastrados,setFormatosCadastrados]=useState<Formato[]>([]);
  const [formatosEditaveis,setFormatosEditaveis]=useState<FormatoEditavel[]>([{key:"fmt-1",largura:"1200",comprimento:"3000"}]);
  const [formatosAplicados,setFormatosAplicados]=useState<Formato[]>([]);
  const [gap,setGap]=useState("5");
  const [rotacao,setRotacao]=useState(sugestoes?"0":"livre");
  const [mm,setMm]=useState(false),[homogeneo,setHomogeneo]=useState(false);
  const [busy,setBusy]=useState(false),[erro,setErro]=useState("");
  const [resultado,setResultado]=useState<Resultado|null>(null);
  const [modoEstoque,setModoEstoque]=useState(false);
  const [estoque,setEstoque]=useState<EstoqueItem[]>([]);
  const [grupo,setGrupo]=useState("");
  const [materiais,setMateriais]=useState<Material[]>([]);
  const [materialReposicao,setMaterialReposicao]=useState("");
  const [idsEstoque,setIdsEstoque]=useState<string[]>([]);
  const [estoqueCarregando,setEstoqueCarregando]=useState(false);
  const [resultadoEstoque,setResultadoEstoque]=useState<ResultadoEstoque|null>(null);
  const [cenario,setCenario]=useState(0);
  const [bloqueioComercial,setBloqueioComercial]=useState(false);
  const bloqueado=busy||bloqueioComercial;
  const lock=useRef(false);
  useEffect(()=>{onBloqueioExterno?.(bloqueado);return()=>onBloqueioExterno?.(false)},[bloqueado,onBloqueioExterno]);
  useEffect(()=>{let ativo=true;api.getMedidasChapas().then(r=>{if(ativo)setFormatosCadastrados(r.map(f=>({id:String(f.id),largura:Number(f.largura),comprimento:Number(f.comprimento)})))}).catch(()=>{/* fallback silencioso: formato pode ser cadastrado sob demanda */});return()=>{ativo=false}},[]);
  function invalidar(){setResultado(null);setResultadoEstoque(null);setFormatosAplicados([])}
  function adicionarContorno(c:Contorno,fonte?:FonteSugestao){
    setLinhas(a=>{
      if(a.length>=20||fonte&&a.some(l=>l.fonte?.chave===fonte.chave||l.id===fonte.codigo))return a;
      return [...a,{...c,id:fonte?.codigo??gerarCodigoPeca(c.filename,a.map(x=>x.id)),
        quantidade:fonte?(Number.isInteger(fonte.quantidade)&&Number(fonte.quantidade)>0?Number(fonte.quantidade):0):1,
        ...(fonte?{fonte}:{})}];
    });
    setHomogeneo(false);invalidar();
  }
  useEffect(()=>{
    if(!modoEstoque)return;
    let ativo=true;
    setEstoqueCarregando(true);
    setMateriais([]);
    Promise.all([api.getEstoque(),api.getMateriais()]).then(([r,m])=>{
      if(!ativo)return;
      setMateriais(m);
      setEstoque(r.map(e=>({...e,id:String(e.id),espessura:Number(e.espessura),largura:Number(e.largura),comprimento:Number(e.comprimento),quantidade:Number(e.quantidade)}))
        .filter(e=>e.quantidade>0&&e.espessura>0&&e.material?.trim()&&e.tipo_material?.trim()&&["retalho","inteira"].includes(e.tipo_registro)));
    }).catch(()=>{if(ativo)setErro("Não foi possível consultar o estoque e o cadastro de materiais.")})
      .finally(()=>{if(ativo)setEstoqueCarregando(false)});
    return()=>{ativo=false};
  },[modoEstoque]);
  const gruposEstoque=useMemo(()=>Array.from(new Map(estoque.map(e=>[grupoEstoque(e),e])).values()),[estoque]);
  const grupoSelecionado=gruposEstoque.find(e=>grupoEstoque(e)===grupo);
  const materiaisCompativeis=materiais.filter(m=>grupoSelecionado&&normMaterial(m.nome)===normMaterial(grupoSelecionado.material)&&normMaterial(m.tipo)===normMaterial(grupoSelecionado.tipo_material||""));
  const materialConfirmado=materiaisCompativeis.find(m=>m.id===materialReposicao&&Number.isFinite(Number(m.preco_kg))&&Number(m.preco_kg)>0&&Number.isFinite(Number(m.densidade))&&Number(m.densidade)>0);
  const estoqueCompativel=estoque.filter(e=>grupoEstoque(e)===grupo);
  async function importar(arquivos:File[]){
    if(lock.current||bloqueioComercial||!arquivos.length)return;
    if(arquivos.length+linhas.length>20){setErro("Até 20 desenhos por lote de prévia.");return}
    lock.current=true;setBusy(true);setErro("");invalidar();setHomogeneo(false);
    try{
      const novas:Linha[]=[];
      const usados=new Set(linhas.map(l=>l.id));
      for(const f of arquivos){
        if(f.size>2*1024*1024||!f.name.toLowerCase().endsWith(".dxf"))throw new Error(f.name+": envie DXF de até 2 MiB.");
        const form=new FormData();form.append("file",f);
        const c=await request<Contorno>("processar-dxf?contorno=true&confirmar_mm="+mm,form);
        const id=gerarCodigoPeca(c.filename||f.name,usados);
        usados.add(id);
        novas.push({...c,id,quantidade:1});
      }
      setLinhas(l=>[...l,...novas]);
    }catch(e){setErro(e instanceof Error?e.message:"Falha na leitura do DXF.")}
    finally{lock.current=false;setBusy(false)}
  }
  const fontes=linhas.flatMap(l=>l.fonte?[l.fonte]:[]);
  const materiaisFonte=new Set(fontes.map(f=>normMaterial(f.material||"")).filter(Boolean));
  const espessurasFonte=new Set(fontes.map(f=>f.espessura_mm).filter(t=>t!=null));
  const loteFonteCompativel=materiaisFonte.size<=1&&espessurasFonte.size<=1&&(!modoEstoque||!grupoSelecionado||fontes.every(f=>
    (!f.material||[normMaterial(grupoSelecionado.material+" "+grupoSelecionado.tipo_material),normMaterial(grupoSelecionado.tipo_material||"")].includes(normMaterial(f.material)))&&
    (f.espessura_mm==null||f.espessura_mm===grupoSelecionado.espessura)));
  const pendenciasComerciais=fontes.flatMap(f=>f.pendenciasComerciais.map(p=>f.codigo+": "+p));
  const gapNum=Number(gap);
  const gapValido=gap.trim()!==""&&Number.isFinite(gapNum)&&gapNum>=0&&gapNum<=99.9;
  const formatosAtivos=useMemo(()=>formatosEditaveis.filter(f=>f.largura.trim()!==""||f.comprimento.trim()!==""),[formatosEditaveis]);
  const formatosParseados=useMemo(()=>{
    const out:{largura:number;comprimento:number}[]=[];
    const vistos=new Set<string>();
    for(const f of formatosAtivos){
      const l=Number(f.largura.replace(",","."));
      const c=Number(f.comprimento.replace(",","."));
      if(!Number.isFinite(l)||!Number.isFinite(c)||l<=0||c<=0||l>20000||c>20000)return null;
      if(gapValido&&(l<=2*(gapNum+0.1)||c<=2*(gapNum+0.1)))return null;
      const chave=`${l}x${c}`;
      if(vistos.has(chave))return null;
      vistos.add(chave);
      out.push({largura:l,comprimento:c});
    }
    return out;
  },[formatosAtivos,gapNum,gapValido]);
  const formatosValidos=formatosParseados!==null&&formatosParseados.length<=4&&(modoEstoque||formatosParseados.length>0);
  const MAX_VERTICES_EXPANDIDOS=25000;
  const qtd=linhas.reduce((s,l)=>s+l.quantidade,0);
  const vertices=linhas.reduce((s,l)=>s+l.quantidade*(l.outer.length+l.holes.reduce((n,h)=>n+h.length,0)),0);
  const qtdValida=linhas.every(l=>Number.isInteger(l.quantidade)&&l.quantidade>0);
  const estoqueOk=!modoEstoque||(!!grupoSelecionado&&!!materialConfirmado&&idsEstoque.length>0&&idsEstoque.length<=12);
  const valido=loteFonteCompativel&&homogeneo&&linhas.length>0&&qtdValida&&qtd<=60&&vertices<=MAX_VERTICES_EXPANDIDOS&&estoqueOk&&formatosValidos&&gapValido;
  const motivosBloqueio:string[]=[];
  if(linhas.length===0)motivosBloqueio.push("Adicione ao menos uma peça (DXF, PDF vetorial ou contorno por cotas) acima.");
  else{
    if(!qtdValida)motivosBloqueio.push("Informe uma quantidade inteira maior que zero em todas as peças.");
    if(qtd>60)motivosBloqueio.push(`Quantidade total (${qtd}) excede o limite de 60 peças por lote.`);
    if(vertices>MAX_VERTICES_EXPANDIDOS)motivosBloqueio.push(`Total de vértices expandidos (${vertices.toLocaleString("pt-BR")}) excede o limite de ${MAX_VERTICES_EXPANDIDOS.toLocaleString("pt-BR")}.`);
  }
  if(!loteFonteCompativel)motivosBloqueio.push("O lote contém materiais ou espessuras incompatíveis.");
  if(!formatosValidos)motivosBloqueio.push("Informe dimensões válidas de chapa (maiores que o dobro da folga e sem repetição).");
  if(!gapValido)motivosBloqueio.push("Informe uma folga válida entre 0 e 99,9 mm.");
  if(modoEstoque){
    if(!grupoSelecionado)motivosBloqueio.push("Selecione o material, liga e espessura disponíveis no estoque.");
    else if(!materialConfirmado)motivosBloqueio.push("Selecione o cadastro de material para custo de reposição.");
    else if(idsEstoque.length===0)motivosBloqueio.push("Marque ao menos um registro de chapa ou retalho no estoque.");
    else if(idsEstoque.length>12)motivosBloqueio.push("Selecione no máximo 12 registros de estoque por lote.");
  }
  if(!homogeneo)motivosBloqueio.push("Marque a caixa de confirmação de material e orientação acima.");
  async function garantirFormatosComerciais(lista:{largura:number;comprimento:number}[]):Promise<Formato[]>{
    let atuais=[...formatosCadastrados];
    const resolvidos:Formato[]=[];
    for(const dim of lista){
      const existente=atuais.find(f=>Math.abs(f.largura-dim.largura)<1e-6&&Math.abs(f.comprimento-dim.comprimento)<1e-6);
      if(existente){
        resolvidos.push(existente);
      }else{
        try{
          const criado=await api.createMedidaChapa({descricao:`${dim.largura} × ${dim.comprimento} mm`,largura:dim.largura,comprimento:dim.comprimento});
          const novo:Formato={id:String(criado.id),largura:Number(criado.largura),comprimento:Number(criado.comprimento)};
          atuais=[...atuais,novo];
          resolvidos.push(novo);
        }catch{
          resolvidos.push({id:`custom-${dim.largura}x${dim.comprimento}`,largura:dim.largura,comprimento:dim.comprimento});
        }
      }
    }
    setFormatosCadastrados(atuais);
    return resolvidos;
  }
  async function otimizar(){
    if(!valido||!formatosParseados||lock.current||bloqueioComercial)return;
    lock.current=true;setBusy(true);setErro("");invalidar();
    try{
      const fsSelecionados=await garantirFormatosComerciais(formatosParseados);
      const fs=fsSelecionados.map(f=>[f.largura,f.comprimento]);
      const comum={itens:linhas.map(l=>({id:l.id,outer:l.outer,holes:l.holes,quantidade:l.quantidade,...(l.cotas_confirmadas?{cotas_confirmadas:l.cotas_confirmadas}:{})})),
        gap:Number(gap)+.1,tolerancia_mm:.05,rotacoes:rotacao==="livre"?null:rotacao==="180"?[0,180]:[0]};
      if(modoEstoque&&grupoSelecionado){
        const formatosUnicos=Array.from(new Map(fsSelecionados.map(f=>[`${f.largura}x${f.comprimento}`,f])).values());
        const r=await request<ResultadoEstoque>("arranjo-contornos",JSON.stringify({...comum,
          material:grupoSelecionado.material,tipo_material:grupoSelecionado.tipo_material,espessura:grupoSelecionado.espessura,
          confirmar_lote:true,material_id:materialReposicao,confirmar_material_proprio:true,estoque_ids:idsEstoque,
          formatos_compra:formatosUnicos.map(f=>[f.largura,f.comprimento]),
          formatos_compra_ids:formatosUnicos.map(f=>f.id)}),"estoque");
        setFormatosAplicados(formatosUnicos);setResultadoEstoque(r);setCenario(r.resultado.melhor_indice);
      }else if(!modoEstoque){
        const r=await request<Resultado>("nesting-contorno",JSON.stringify({...comum,chapa_l:fs[0][0],chapa_c:fs[0][1],formatos:fs}));
        setFormatosAplicados(fsSelecionados);setResultado(r);setCenario(r.resultado.melhor_indice);
      }
    }catch(e){setErro(e instanceof Error?e.message:"Falha na otimização.")}
    finally{lock.current=false;setBusy(false)}
  }
  const c=resultado?.resultado.cenarios[cenario];
  const ce=resultadoEstoque?.resultado.cenarios[cenario];
  const itensComerciais=useMemo<ItemSimulacaoAgente[]>(()=>linhas.map(l=>({
    codigo:l.id,quantidade:l.quantidade,status:"revisar_extracao",arquivo:l.fonte?.arquivo??l.filename,
    blank:{status:"conferir",largura_mm:l.largura,comprimento_mm:l.comprimento,origem:l.origem},
    desenho:{material:l.fonte?.material??null,espessura_mm:l.fonte?.espessura_mm??null,largura_mm:l.largura,comprimento_mm:l.comprimento,descricao:l.fonte?.descricao??l.filename,revisao:l.fonte?.revisao??null,roteiro:l.fonte?.roteiro??[]}
  })),[linhas]);
  const formatosSelecionados=formatosAplicados;
  const formatoComercial=c&&formatoDoCenario(formatosSelecionados,cenario,c.formato);
  const cenariosEconomicos=useMemo(()=>(resultado?.resultado.cenarios||[]).map((s,idx)=>{
    const fmt=formatoDoCenario(formatosSelecionados,idx,s.formato);
    if(!s.completo||!fmt)return null;
    return {indice:idx,chapa_id:fmt.id,formato:s.formato,chapas:s.chapas.map(ch=>({placements:ch.placements.map(p=>({part_id:p.part_id,x:p.x,y:p.y,rotation:p.rotation,mirror_x:p.mirror_x??false,mirror_y:p.mirror_y??false}))}))};
  }).filter((x):x is NonNullable<typeof x>=>x!==null),[resultado,formatosSelecionados]);
  const arranjoComercial:ArranjoComercial|undefined=c&&formatoComercial?{
    indice:cenario,completo:c.completo,chapa_id:formatoComercial.id,formato:c.formato,gap:Number(gap)+.1,
    rotacoes:rotacao==="livre"?null:rotacao==="180"?[0,180]:[0],itens:linhas,
    chapas:c.chapas.map(ch=>({placements:ch.placements.map(p=>({part_id:p.part_id,x:p.x,y:p.y,rotation:p.rotation,mirror_x:p.mirror_x??false,mirror_y:p.mirror_y??false}))}))
  }:undefined;
  const cenariosEstoqueEconomicos=useMemo(
    ()=>montarCenariosEstoqueEconomicos(resultadoEstoque?.resultado.cenarios||[],formatosSelecionados),
    [resultadoEstoque,formatosSelecionados]
  );
  const arranjoEstoqueComercial:ArranjoComercial|undefined=useMemo(()=>{
    if(!ce||!grupoSelecionado||!materialReposicao)return undefined;
    const chapasConvertidas=ce.chapas.length>0?converterChapasEstoqueComercial(ce.chapas,formatosSelecionados):[];
    if(chapasConvertidas===null)return undefined;
    const primeiroCompra=chapasConvertidas.find(ch=>ch.origem==="compra"&&ch.chapa_id);
    return {
      indice:cenario,
      completo:ce.completo,
      chapa_id:primeiroCompra?.chapa_id??null,
      formato:ce.chapas[0]?.dimensao||[0,0],
      gap:Number(gap)+.1,
      rotacoes:rotacao==="livre"?null:rotacao==="180"?[0,180]:[0],
      modoEstoque:true,
      politica:ce.politica,
      nomeCenario:nomePoliticaEstoque(ce.politica),
      materialIdTravado:materialReposicao,
      espessuraTravada:grupoSelecionado.espessura,
      itens:linhas,
      chapas:chapasConvertidas,
    };
  },[ce,cenario,formatosSelecionados,gap,grupoSelecionado,linhas,materialReposicao,rotacao]);
  const doc:CanonicalNestingDocument={sheets:(c?.chapas||ce?.chapas||[]).map(ch=>({id:ch.id,width:ch.dimensao[0],height:ch.dimensao[1],utilization:ch.aproveitamento_percentual,placements:ch.placements.map(p=>{
    const g=(resultado??resultadoEstoque)!.geometrias.find(g=>g.id===p.part_id)!;
    const nome=linhas.find(l=>l.id===g.source_metadata.codigo)?.filename||g.id;
    return {id:p.part_id,name:nome,x:p.x,y:p.y,rotation:p.rotation,width:g.bounds[2]-g.bounds[0],height:g.bounds[3]-g.bounds[1],polygon:{points:g.outer.flat(),holes:g.holes.map(h=>h.flat()),closed:true}};
  })}))};
  return <section className="rounded-xl border bg-white p-4 space-y-4">
    <header><h2 className="font-semibold text-slate-900">Arranjo por contorno real</h2><p className="text-xs text-slate-500">Prévia de homologação · DXF, PDF vetorial ou cotas planificadas confirmadas · contornos fechados · sem baixa de estoque.</p></header>
    <fieldset disabled={bloqueado} className="space-y-3">
      {!sugestoes&&<>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={mm} onChange={e=>setMm(e.target.checked)}/>Confirmo milímetros quando o DXF não informa unidade.</label>
      <label className="block rounded-lg border border-dashed p-3 text-sm">Adicionar desenhos DXF<input type="file" accept=".dxf" multiple className="block mt-2 max-w-full" onChange={e=>{const fs=Array.from(e.target.files||[]);e.target.value="";importar(fs)}}/></label>
      <ImportarPdf onBusy={v=>{lock.current=v;setBusy(v)}} onAdicionar={adicionarContorno} limite={linhas.length>=20}/>
      </>}
      {sugestoes&&<p className="text-xs text-slate-600">Lote separado da solicitação: somente as referências adicionadas e quantidades conferidas serão arranjadas. Confira material, espessura, orientação e fabricação; alterações na análise invalidam este lote.</p>}
      <ContornoPorCotas sugestoes={sugestoes?.filter(f=>!linhas.some(l=>l.fonte?.chave===f.chave||l.id===f.codigo))} onBusy={v=>{lock.current=v;setBusy(v)}} onAdicionar={adicionarContorno} onGerar={c=>request<ContornoCotasResultado>("contorno-por-cotas",JSON.stringify(c))} limite={linhas.length>=20}/>
      {linhas.map(l=><div key={l.id} className="flex flex-wrap gap-3 items-center border-b pb-2 text-sm"><div className="flex-1 min-w-40"><strong>{l.filename}</strong><p className="text-xs text-slate-500">{l.largura.toFixed(2)} × {l.comprimento.toFixed(2)} mm · {l.holes.length} recortes internos</p>{l.fonte&&<p className="text-xs text-slate-600">{l.fonte.arquivo} · {l.fonte.material??"Material pendente"} · {l.fonte.espessura_mm??"?"} mm · pedido: {l.fonte.quantidade??"quantidade a informar"}</p>}{l.cotas_confirmadas&&<p className="text-xs text-teal-800">Cotas confirmadas · {l.cotas_confirmadas.evidencia}</p>}{l.origem==="pdf_vetorial_calibrado"&&<p className="text-xs text-teal-800">PDF calibrado · divergência das cotas {l.divergencia_cotas_mm?.toFixed(3)} mm · perímetro {l.perimetro?.toFixed(2)} mm</p>}</div><label className="text-xs">Qtd.<input type="number" min="1" max="60" step="1" value={l.quantidade||""} className="block border rounded p-1 w-20" onChange={e=>{setLinhas(a=>a.map(i=>i.id===l.id?{...i,quantidade:Number(e.target.value)}:i));invalidar()}}/></label><button type="button" className="text-xs text-red-700" onClick={()=>{setLinhas(a=>a.filter(i=>i.id!==l.id));invalidar()}}>Remover</button></div>)}
      {!loteFonteCompativel&&<p role="alert" className="text-xs text-amber-800">O lote contém materiais/espessuras diferentes ou incompatíveis com o estoque selecionado. Separe os lotes.</p>}
      {pendenciasComerciais.length>0&&<div className="rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900"><strong>Prévia geométrica somente — orçamento bloqueado</strong>{pendenciasComerciais.map((p,i)=><p key={i}>{p}</p>)}</div>}
      <p className="text-xs text-slate-500">{qtd} peças · {vertices.toLocaleString("pt-BR")} vértices expandidos (limites: 60 peças e {MAX_VERTICES_EXPANDIDOS.toLocaleString("pt-BR")} vértices).</p>
      {estoqueHabilitado&&<div className="rounded-lg border p-3 space-y-3">
        <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={modoEstoque} onChange={e=>{const checked=e.target.checked;setModoEstoque(checked);if(!checked&&formatosEditaveis.length===0){setFormatosEditaveis([{key:`fmt-${Date.now()}`,largura:"1200",comprimento:"3000"}])}setGrupo("");setMaterialReposicao("");setIdsEstoque([]);setEstoque([]);setHomogeneo(false);invalidar()}}/>Usar estoque de chapas e retalhos</label>
        {modoEstoque&&<>
          <label className="text-sm block">Material, liga e espessura disponíveis<select className="block border rounded p-2 w-full mt-1" disabled={estoqueCarregando} value={grupo} onChange={e=>{const g=e.target.value;setGrupo(g);setMaterialReposicao("");const ids=estoque.filter(i=>grupoEstoque(i)===g).map(i=>i.id);setIdsEstoque(ids.length<=12?ids:[]);setHomogeneo(false);invalidar()}}><option value="">{estoqueCarregando?"Carregando estoque…":"Selecione o material confirmado"}</option>{gruposEstoque.map(e=><option key={grupoEstoque(e)} value={grupoEstoque(e)}>{e.material} · {e.tipo_material} · {e.espessura} mm</option>)}</select></label>
          {grupo&&<label className="text-sm block">Cadastro para custo de reposição<select className="block border rounded p-2 w-full mt-1" value={materialReposicao} onChange={e=>{setMaterialReposicao(e.target.value);setHomogeneo(false);invalidar()}}><option value="">Selecione o cadastro exato</option>{materiaisCompativeis.map(m=><option key={m.id} value={m.id}>{m.nome} · {m.tipo} · {moeda(Number(m.preco_kg))}/kg</option>)}</select>{!materiaisCompativeis.length&&<span className="text-xs text-amber-800">Cadastre material e liga correspondentes em Configurações, com preço atual e densidade.</span>}{materialReposicao&&!materialConfirmado&&<span className="text-xs text-amber-800">Preço/kg ou densidade inválidos no cadastro.</span>}</label>}
          {grupo&&<div className="space-y-2"><p className="text-xs text-slate-600">Registros candidatos ({idsEstoque.length}/12). Quantidade será conferida no servidor.</p>
            <div className="max-h-56 overflow-y-auto space-y-1">{estoqueCompativel.map(e=><label key={e.id} className="flex items-center gap-2 text-sm border rounded p-2"><input type="checkbox" checked={idsEstoque.includes(e.id)} disabled={!idsEstoque.includes(e.id)&&idsEstoque.length>=12} onChange={v=>{setIdsEstoque(a=>v.target.checked?[...a,e.id]:a.filter(id=>id!==e.id));invalidar()}}/><span className="flex-1">{e.tipo_registro==="retalho"?"Retalho":"Chapa inteira"} · {e.largura} × {e.comprimento} mm</span><span>{e.quantidade} un.</span></label>)}</div></div>}
          {!estoqueCarregando&&!gruposEstoque.length&&<p className="text-sm text-amber-800">Nenhum registro com liga, espessura e saldo positivo confirmado no estoque.</p>}
          <p className="text-xs text-slate-600">Apenas material próprio. Para material fornecido pelo cliente, desmarque esta opção e use a simulação comercial de serviços. Confira o preço de reposição no cadastro.</p>
        </>}
      </div>}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">
            {modoEstoque?"Dimensões da chapa para compra nova (opcional, até 4)":"Dimensões da chapa (mm)"}
          </p>
          {formatosEditaveis.length<4&&(
            <button
              type="button"
              onClick={()=>{setFormatosEditaveis(a=>[...a,{key:`fmt-${Date.now()}-${a.length}`,largura:"",comprimento:""}]);invalidar()}}
              className="text-xs font-medium text-teal-700 hover:text-teal-800 underline cursor-pointer"
            >
              + Adicionar formato
            </button>
          )}
        </div>
        <div className="space-y-2">
          {formatosEditaveis.map((f,idx)=>(
            <div key={f.key} className="flex flex-wrap items-center gap-2">
              <label className="text-xs text-slate-600 flex items-center gap-1.5">
                <span>Largura</span>
                <input
                  type="number"
                  min="1"
                  max="20000"
                  step="any"
                  placeholder="1200"
                  value={f.largura}
                  onChange={e=>{const v=e.target.value;setFormatosEditaveis(a=>a.map(x=>x.key===f.key?{...x,largura:v}:x));invalidar()}}
                  className="w-28 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm text-slate-900"
                />
              </label>
              <span className="text-sm text-slate-400">×</span>
              <label className="text-xs text-slate-600 flex items-center gap-1.5">
                <span>Comprimento</span>
                <input
                  type="number"
                  min="1"
                  max="20000"
                  step="any"
                  placeholder="3000"
                  value={f.comprimento}
                  onChange={e=>{const v=e.target.value;setFormatosEditaveis(a=>a.map(x=>x.key===f.key?{...x,comprimento:v}:x));invalidar()}}
                  className="w-28 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm text-slate-900"
                />
              </label>
              <span className="text-xs text-slate-500">mm</span>
              {(formatosEditaveis.length>1||modoEstoque)&&(
                <button
                  type="button"
                  onClick={()=>{setFormatosEditaveis(a=>a.filter(x=>x.key!==f.key));invalidar()}}
                  className="text-xs text-red-600 hover:text-red-700 ml-1 cursor-pointer"
                  aria-label={`Remover formato ${idx+1}`}
                >
                  Remover
                </button>
              )}
            </div>
          ))}
        </div>
        {!formatosValidos&&(
          <p className="text-xs text-amber-800">
            Informe medidas válidas e sem repetição (maiores que o dobro da folga e até 20.000 mm).
          </p>
        )}
      </div>
      <div className="grid sm:grid-cols-2 gap-3"><label className="text-sm">Folga (mm)<input className="block border rounded p-2 w-full" type="number" min="0" max="99.9" step=".1" value={gap} onChange={e=>{setGap(e.target.value);invalidar()}}/></label><label className="text-sm">Rotação permitida<select className="block border rounded p-2 w-full" value={rotacao} onChange={e=>{setRotacao(e.target.value);setHomogeneo(false);invalidar()}}><option value="livre">Livre — sem restrição de sentido</option><option value="180">0° e 180° — direção preservada</option><option value="0">Sem rotação</option></select></label></div>
      <p className="text-xs text-slate-500">Aproximação de curvas: tolerância nominal 0,05 mm; folga adicional de 0,1 mm. Confirme as restrições de fabricação.</p>
      <p className="text-xs text-amber-800">Atenção ao escovamento, fibra e sentido de laminação: alinhe o desenho e a chapa. Use 0°/180° para preservar um eixo, ou 0° quando o sentido não puder ser invertido. Se houver restrições diferentes, separe os lotes.</p>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={homogeneo} onChange={e=>{setHomogeneo(e.target.checked);invalidar()}}/>{modoEstoque?"Confirmo estoque próprio, preço/kg atual, mesmo material, liga e espessura das peças e chapas; contornos representam blanks para corte e respeitam a orientação selecionada.":"Confirmo mesmo material, liga, espessura e preço/kg entre formatos e peças; contornos representam blanks para corte e respeitam a orientação selecionada."}</label>
      <div className="space-y-2">
        <button type="button" disabled={!valido||bloqueado} onClick={otimizar} className="rounded-lg bg-teal-700 hover:bg-teal-800 text-white px-4 py-2 text-sm font-medium disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed">{busy?"Processando…":modoEstoque?"Otimizar com estoque":"Comparar arranjos"}</button>
        {!valido&&!busy&&motivosBloqueio.length>0&&(
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 space-y-0.5">
            <p className="font-semibold">Para calcular o arranjo, verifique:</p>
            {motivosBloqueio.map((m,i)=><p key={i}>• {m}</p>)}
          </div>
        )}
      </div>
    </fieldset>
    {erro&&<p role="alert" className="text-sm text-red-700">{erro}</p>}
    {resultadoEstoque&&ce&&<div className="space-y-3 border-t pt-3">
      <p className="text-sm font-medium">{resultadoEstoque.resultado.completo?"Solução completa de estoque/compra encontrada":"Nenhuma solução completa dentro do saldo e limite de busca"}</p>
      <p className="text-xs text-slate-600">{resultadoEstoque.resultado.criterio}</p>
      {resultadoEstoque.registros_pequenos_ignorados>0&&<p className="text-xs text-amber-800">{resultadoEstoque.registros_pequenos_ignorados} registro(s) sem dimensões suficientes para a folga selecionada.</p>}
      <div className="flex flex-wrap gap-2">{resultadoEstoque.resultado.cenarios.map((s,i)=><button type="button" key={s.politica} disabled={bloqueado} onClick={()=>setCenario(i)} className={"rounded-lg border p-3 text-left text-sm "+(i===cenario?"border-teal-600 bg-teal-50":"")}>
        <strong>{s.politica==="compra"?"Somente compra":s.politica==="compacto"?"Arranjo compacto":"Priorizar estoque"}</strong>
        {i===resultadoEstoque.resultado.melhor_indice&&s.completo&&<span className="block text-teal-800">{s.valorizacao?"Menor custo de reposição":"Melhor cenário encontrado"}</span>}
        <p>{s.completo?"Completo":s.faltantes.length+" faltantes"} · {s.quantidade_chapas} chapas</p><p>Compra nova: {m2(s.area_compra_mm2)}</p>{s.valorizacao&&<><p className="font-semibold">{moeda(s.valorizacao.custo_reposicao_total)} em matéria-prima</p><p>Compra bruta: {moeda(s.valorizacao.desembolso_compra_bruto)}</p>{i===resultadoEstoque.resultado.melhor_indice_compra&&<p className="text-xs text-slate-600">Menor compra nova</p>}</>}<p>Estoque: {m2(s.area_estoque_mm2)} · {s.aproveitamento_percentual.toFixed(1)}%</p></button>)}</div>
      {ce.valorizacao&&resultadoEstoque.fonte_reposicao&&<div className="rounded-lg bg-slate-50 p-3 text-sm space-y-1"><strong>Matéria-prima a custo de reposição</strong><p>{resultadoEstoque.fonte_reposicao.material} · {resultadoEstoque.fonte_reposicao.tipo} · {moeda(resultadoEstoque.fonte_reposicao.preco_kg)}/kg</p><p>Peso equivalente de cobrança: {ce.valorizacao.peso_cobrado_kg.toFixed(3)} kg</p>{resultadoEstoque.fonte_reposicao.coeficiente_comercial_kg_dm3!=null&&<p className="text-xs text-slate-600">Densidade física: {resultadoEstoque.fonte_reposicao.densidade} kg/dm³ · coeficiente comercial: {resultadoEstoque.fonte_reposicao.coeficiente_comercial_kg_dm3} kg/dm³</p>}<p>Estoque próprio: {moeda(ce.valorizacao.custo_reposicao_estoque)} · Material novo consumido: {moeda(ce.valorizacao.custo_reposicao_compra)}</p><p>Compra bruta: {moeda(ce.valorizacao.desembolso_compra_bruto)} (desembolso estimado, não somar novamente ao custo do material)</p><p className="text-xs text-slate-600">Sem impostos, serviços e margem. O custo de material desconta apenas sobras externas aproveitáveis estimadas.</p></div>}
      {ce.chapas.length>0&&<>
        <NestingViewerAdapter key={"estoque-"+cenario} nesting={[]} contornos={doc} isPreviewMode readOnly/>
        <div className="overflow-x-auto"><table className="text-sm w-full text-left"><thead><tr><th>Chapa</th><th>Origem</th><th>Formato</th><th>Aproveitamento</th></tr></thead><tbody>{ce.chapas.map((ch,i)=><tr key={ch.id} className="border-t"><td className="py-2">{i+1}</td><td>{ch.origem==="compra"?"Compra nova":ch.tipo_registro==="retalho"?"Retalho de estoque":"Chapa inteira de estoque"}</td><td>{ch.dimensao.join(" × ")} mm</td><td>{ch.aproveitamento_percentual.toFixed(1)}%</td></tr>)}</tbody></table></div>
      </>}
      {ce.consumo_previsto.length>0&&<div className="rounded-lg bg-slate-50 p-3 text-sm"><strong>Consumo previsto (sem reserva)</strong>{ce.consumo_previsto.map(r=><p key={r.estoque_id}>{r.tipo_registro==="retalho"?"Retalho":"Inteira"} {r.dimensao.join(" × ")} mm: {r.quantidade} de {r.disponivel_na_consulta} un. · registro {r.estoque_id.slice(0,8)}</p>)}</div>}
      {!ce.completo&&<p className="text-sm text-amber-800">Não posicionadas: {ce.faltantes.length}. Avalie saldo e compra de novos formatos. Não utilizar para produção.</p>}
      {process.env.NEXT_PUBLIC_AGENTE_IA_HABILITADO==="true"&&process.env.NEXT_PUBLIC_AGENTE_IA_SIMULACAO_HABILITADA==="true"&&pendenciasComerciais.length===0&&arranjoEstoqueComercial&&cenariosEstoqueEconomicos.length>0&&
        <SimulacaoAgente itens={itensComerciais} arranjo={arranjoEstoqueComercial} cenariosEconomicos={cenariosEstoqueEconomicos} onSelecionarCenario={setCenario} onBloqueio={setBloqueioComercial}/>}
      <p className="text-xs text-slate-500">O estoque não foi reservado nem baixado; o saldo e os preços são revalidados no servidor e precisam ser reconferidos antes da aprovação ou liberação para produção.</p>
    </div>}
    {resultado&&<div className="space-y-3 border-t pt-3">
      <p className="text-sm font-medium">{resultado.resultado.completo?"Melhor cenário completo encontrado":"Nenhuma solução completa no limite de busca"}</p><p className="text-xs text-slate-500">{resultado.resultado.criterio}</p>
      <div className="flex flex-wrap gap-2">{resultado.resultado.cenarios.map((s,i)=><button type="button" key={i} disabled={bloqueado} onClick={()=>{if(!bloqueado)setCenario(i)}} className={"rounded-lg border p-3 text-left text-sm "+(i===cenario?"border-teal-600 bg-teal-50":"")}><strong>{s.formato.join(" × ")} mm</strong><p>{s.quantidade_chapas} chapas · {s.aproveitamento_percentual.toFixed(1)}%</p><p>{(s.area_comprada_mm2/1e6).toFixed(3)} m² bruta{s.area_cobrada_mm2!=null?` · ${(s.area_cobrada_mm2/1e6).toFixed(3)} m² cobrada`:""} · {s.completo?"Completo":s.faltantes.length+" faltantes"}</p>{i===resultado.resultado.melhor_indice&&s.completo&&<p className="text-teal-800">{s.area_cobrada_mm2!=null?"Menor área cobrada":"Menor área comprada"}</p>}{resultado.resultado.melhor_indice_area_bruta!=null&&i===resultado.resultado.melhor_indice_area_bruta&&i!==resultado.resultado.melhor_indice&&s.completo&&<p className="text-slate-600 text-xs">Menor área bruta</p>}</button>)}</div>
      {c?.chapas.length? <NestingViewerAdapter key={cenario} nesting={[]} contornos={doc} isPreviewMode readOnly/>:null}
      {c&&!c.completo&&<p className="text-sm text-amber-800">Peças não posicionadas: {c.faltantes.length}. Não utilizar como orçamento ou arranjo final.</p>}
      {process.env.NEXT_PUBLIC_AGENTE_IA_HABILITADO==="true"&&process.env.NEXT_PUBLIC_AGENTE_IA_SIMULACAO_HABILITADA==="true"&&pendenciasComerciais.length===0&&arranjoComercial&&cenariosEconomicos.length>0&&
        <SimulacaoAgente itens={itensComerciais} arranjo={arranjoComercial} cenariosEconomicos={cenariosEconomicos} onSelecionarCenario={setCenario} onBloqueio={setBloqueioComercial}/>}
      <p className="text-xs text-slate-500">Prévia de homologação; não libera fabricação, não gera CNC nem movimenta estoque. A geração de rascunho exige uma prévia comercial confirmada.</p>
    </div>}
  </section>
}

type VetorPDF={id:string;d:string;bounds:[number,number,number,number]};
type PreviaPDF={pagina:number;paginas:number;largura_pt:number;altura_pt:number;sha256:string;imagem_png:string;paths:VetorPDF[]};
type Area={inicio:XY;fim:XY};

function ImportarPdf({onAdicionar,limite,onBusy}:{onAdicionar:(c:Contorno)=>void;limite:boolean;onBusy:(v:boolean)=>void}){
  const [arquivo,setArquivo]=useState<File|null>(null);
  const [previa,setPrevia]=useState<PreviaPDF|null>(null);
  const [pagina,setPagina]=useState("1");
  const [ids,setIds]=useState<string[]>([]);
  const [largura,setLargura]=useState(""),[altura,setAltura]=useState("");
  const [confirmado,setConfirmado]=useState(false);
  const [modo,setModo]=useState<"traço"|"área">("área");
  const [zoom,setZoom]=useState(100);
  const [area,setArea]=useState<Area|null>(null);
  const arrasto=useRef<XY|null>(null);
  const [busy,setBusy]=useState(false),[erro,setErro]=useState("");
  const [adicionado,setAdicionado]=useState("");
  const lock=useRef(false);
  const selectedSet=new Set(ids);
  async function carregar(f:File,n:number){
    if(lock.current)return;
    lock.current=true;setBusy(true);onBusy(true);setErro("");setPrevia(null);setIds([]);setConfirmado(false);setAdicionado("");
    setLargura("");setAltura("");setArea(null);arrasto.current=null;
    try{
      if(f.size>8*1024*1024||!f.name.toLowerCase().endsWith(".pdf"))throw new Error("Envie um PDF de até 8 MiB.");
      const form=new FormData();form.append("file",f);form.append("pagina",String(n));
      const p=await request<PreviaPDF>("pdf-previa",form);
      setPrevia(p);setPagina(String(p.pagina));
    }catch(e){setErro(e instanceof Error?e.message:"Falha ao ler o PDF.")}
    finally{setBusy(false);lock.current=false;onBusy(false)}
  }
  function selecionar(next:string[]){setIds(next);setConfirmado(false);setAdicionado("")}
  function ponto(e:PointerEvent<SVGSVGElement>):XY{
    const r=e.currentTarget.getBoundingClientRect();
    return [Math.max(0,Math.min(previa!.largura_pt,(e.clientX-r.left)*previa!.largura_pt/r.width)),
            Math.max(0,Math.min(previa!.altura_pt,(e.clientY-r.top)*previa!.altura_pt/r.height))];
  }
  function iniciar(e:PointerEvent<SVGSVGElement>){
    if(modo!=="área"||busy)return;
    const p=ponto(e);arrasto.current=p;setArea({inicio:p,fim:p});e.currentTarget.setPointerCapture(e.pointerId);
  }
  function mover(e:PointerEvent<SVGSVGElement>){
    if(arrasto.current)setArea({inicio:arrasto.current,fim:ponto(e)});
  }
  function terminar(e:PointerEvent<SVGSVGElement>){
    const inicio=arrasto.current;
    if(!inicio||!previa)return;
    const fim=ponto(e);
    const [x,y,X,Y]=[Math.min(inicio[0],fim[0]),Math.min(inicio[1],fim[1]),Math.max(inicio[0],fim[0]),Math.max(inicio[1],fim[1])];
    const contidos=previa.paths.filter(v=>v.bounds[0]>=x&&v.bounds[1]>=y&&v.bounds[2]<=X&&v.bounds[3]<=Y).map(v=>v.id);
    if(X-x>0.5&&Y-y>0.5)selecionar([...new Set([...ids,...contidos])]);
    arrasto.current=null;setArea(null);
  }
  const valido=!!arquivo&&!!previa&&ids.length>0&&confirmado&&[largura,altura].every(v=>v.trim()!==""&&Number.isFinite(Number(v))&&Number(v)>0&&Number(v)<=20000)&&!limite;
  async function converter(){
    if(!valido||!arquivo||!previa||lock.current)return;
    lock.current=true;setBusy(true);onBusy(true);setErro("");setAdicionado("");
    try{
      const form=new FormData();form.append("file",arquivo);form.append("pagina",String(previa.pagina));
      form.append("selecionados",JSON.stringify(ids));form.append("sha256",previa.sha256);
      form.append("largura_mm",largura);form.append("comprimento_mm",altura);form.append("confirmar_blank","true");
      const c=await request<Contorno>("processar-pdf",form);
      onAdicionar(c);setAdicionado(c.filename+" adicionado ao lote.");setConfirmado(false);
    }catch(e){setErro(e instanceof Error?e.message:"Falha na conversão do contorno.")}
    finally{setBusy(false);lock.current=false;onBusy(false)}
  }
  return <details className="rounded-xl border p-3">
    <summary className="cursor-pointer font-medium text-sm">Adicionar peça planificada de PDF</summary>
    <fieldset disabled={busy||limite} className="mt-3 space-y-3">
      <p className="text-xs text-slate-500">Escolha a página e selecione somente os traços de corte, inclusive todos os furos. Não selecione cotas, dobras, eixos, vista dobrada ou moldura. O PDF não é enviado a um provedor de IA.</p>
      <label className="block text-sm">PDF vetorial<input type="file" accept=".pdf,application/pdf" className="block mt-1 max-w-full" onChange={e=>{const f=e.target.files?.[0];if(f){setArquivo(f);setPagina("1");carregar(f,1)}}}/></label>
      {arquivo&&<div className="flex flex-wrap items-end gap-2">
        <label className="text-xs">Página {previa?"(até "+previa.paginas+")":""}<input type="number" min="1" max={previa?.paginas||30} step="1" className="block border rounded p-2 w-20" value={pagina} onChange={e=>setPagina(e.target.value)}/></label>
        <button type="button" className="border rounded-lg px-3 py-2 text-xs" disabled={!Number.isInteger(Number(pagina))||Number(pagina)<1||Number(pagina)>30} onClick={()=>carregar(arquivo,Number(pagina))}>Abrir página</button>
      </div>}
      {busy&&<p role="status" className="text-sm text-slate-500">Processando PDF…</p>}
      {previa&&<div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button type="button" className={"border rounded px-2 py-2 "+(modo==="área"?"bg-teal-100 border-teal-600":"")} onClick={()=>setModo("área")}>Selecionar área</button>
          <button type="button" className={"border rounded px-2 py-2 "+(modo==="traço"?"bg-teal-100 border-teal-600":"")} onClick={()=>setModo("traço")}>Marcar/desmarcar traços</button>
          <button type="button" className="border rounded px-2 py-2" disabled={!previa.paths.length} onClick={()=>selecionar(previa.paths.map(v=>v.id))}>Todos</button>
          <button type="button" className="border rounded px-2 py-2" onClick={()=>selecionar([])}>Limpar</button>
          <label className="flex gap-1 items-center">Zoom<select value={zoom} onChange={e=>setZoom(Number(e.target.value))} className="border rounded p-1"><option value={100}>100%</option><option value={150}>150%</option><option value={200}>200%</option><option value={300}>300%</option></select></label>
        </div>
        <div className="overflow-auto border rounded bg-slate-100 max-h-[65vh]">
          <svg viewBox={"0 0 "+previa.largura_pt+" "+previa.altura_pt} style={{width:zoom+"%",maxWidth:"none",height:"auto",display:"block",touchAction:modo==="área"?"none":"auto",cursor:modo==="área"?"crosshair":"pointer"}} onPointerDown={iniciar} onPointerMove={mover} onPointerUp={terminar} onPointerCancel={()=>{arrasto.current=null;setArea(null)}}>
            <image href={"data:image/png;base64,"+previa.imagem_png} width={previa.largura_pt} height={previa.altura_pt} preserveAspectRatio="none" pointerEvents="none"/>
            {previa.paths.map(v=><path key={v.id} d={v.d} fill="none" stroke={selectedSet.has(v.id)?"#0d9488":"transparent"} strokeWidth={selectedSet.has(v.id)?2.5:9} vectorEffect="non-scaling-stroke" pointerEvents={modo==="traço"?"stroke":"none"} onClick={()=>{if(modo==="traço"&&!busy)selecionar(selectedSet.has(v.id)?ids.filter(id=>id!==v.id):[...ids,v.id])}}/>)}
            {area&&<rect x={Math.min(area.inicio[0],area.fim[0])} y={Math.min(area.inicio[1],area.fim[1])} width={Math.abs(area.inicio[0]-area.fim[0])} height={Math.abs(area.inicio[1]-area.fim[1])} fill="#0d948833" stroke="#0d9488" vectorEffect="non-scaling-stroke" pointerEvents="none"/>}
          </svg>
        </div>
        <p className="text-xs text-slate-600">Página {previa.pagina} de {previa.paginas} · {ids.length} de {previa.paths.length} traços selecionados. {modo==="área"?"Arraste para acrescentar traços inteiramente contidos na área.":"Clique nos traços para alternar a seleção."}</p>
        {!previa.paths.length&&<p className="text-sm text-amber-800">Nenhum traço vetorial de corte suportado nesta página. Se for digitalização, solicite PDF vetorial ou DXF.</p>}
        <div className="grid sm:grid-cols-2 gap-3">
          <label className="text-xs">Largura total horizontal cotada (mm)<input type="number" min="0.01" max="20000" step="any" value={largura} onChange={e=>{setLargura(e.target.value);setConfirmado(false);setAdicionado("")}} className="block border rounded p-2 w-full"/></label>
          <label className="text-xs">Altura total vertical cotada (mm)<input type="number" min="0.01" max="20000" step="any" value={altura} onChange={e=>{setAltura(e.target.value);setConfirmado(false);setAdicionado("")}} className="block border rounded p-2 w-full"/></label>
        </div>
        <p className="text-xs text-slate-500">As duas cotas independentes devem corresponder às dimensões externas totais da vista selecionada. A escala é uniforme; divergência superior a 0,15 mm bloqueia a importação.</p>
        <label className="flex items-start gap-2 text-xs"><input type="checkbox" checked={confirmado} onChange={e=>setConfirmado(e.target.checked)}/>Confirmei as cotas reais e que todos e somente os traços selecionados representam o blank planificado, inclusive seus recortes internos.</label>
        <button type="button" disabled={!valido||busy} className="rounded-lg bg-teal-700 px-4 py-2 text-sm text-white disabled:opacity-40" onClick={converter}>Conferir e adicionar contorno</button>
      </div>}
    </fieldset>
    {limite&&<p className="text-xs text-amber-800 mt-2">Limite de 20 desenhos por lote atingido.</p>}
    {erro&&<p role="alert" className="text-sm text-red-700 mt-2">{erro}</p>}
    {adicionado&&<p role="status" className="text-sm text-teal-800 mt-2">{adicionado}</p>}
  </details>
}
