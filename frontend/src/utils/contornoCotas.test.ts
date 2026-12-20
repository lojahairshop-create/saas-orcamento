import {describe,it,expect} from "vitest";
import {montarContornoCotas,novasCotas,novoRecorte} from "./contornoCotas";

const cotas=()=>({...novasCotas(),referencia:"TESTE",evidencia:"p. 1",largura:"100,5",comprimento:"80",
  raios:["0","0","3","3"] as [string,string,string,string],blank:true,conferido:true});

describe("Contorno por cotas",()=>{
  it("não presume canto reto nem zero em campos vazios",()=>{
    const c=cotas();c.raios[0]="";
    expect(()=>montarContornoCotas(c)).toThrow("raio");
    c.raios[0]="0";c.largura="";
    expect(()=>montarContornoCotas(c)).toThrow("largura");
  });
  it("aceita vírgula decimal e ausência explicitamente conferida de recortes",()=>{
    expect(montarContornoCotas(cotas())).toMatchObject({largura_mm:100.5,raios_cantos_mm:[0,0,3,3],recortes:[]});
  });
  it("exige ambas as confirmações e evidência",()=>{
    expect(()=>montarContornoCotas({...cotas(),blank:false})).toThrow();
    expect(()=>montarContornoCotas({...cotas(),conferido:false})).toThrow();
    expect(()=>montarContornoCotas({...cotas(),evidencia:" "})).toThrow();
  });
  it("não presume posição ou ângulo dos recortes",()=>{
    const c=cotas();const r={...novoRecorte("retangulo"),x:"10",y:"10",largura:"8",altura:"5",raio:"0"};
    c.recortes=[r];
    expect(()=>montarContornoCotas(c)).toThrow("ângulo");
    r.angulo="0";r.y="";
    expect(()=>montarContornoCotas(c)).toThrow("centro Y");
    r.y="10";
    expect(montarContornoCotas(c).recortes[0]).toEqual({tipo:"retangulo",x_mm:10,y_mm:10,largura_mm:8,altura_mm:5,raio_mm:0,angulo_graus:0});
  });
  it("bloqueia raios adjacentes excessivos e oblongo impossível",()=>{
    const c=cotas();c.raios=["70","70","0","0"];
    expect(()=>montarContornoCotas(c)).toThrow("adjacentes");
    c.raios=["0","0","0","0"];
    c.recortes=[{...novoRecorte("oblongo"),x:"10",y:"10",largura:"5",altura:"5",angulo:"0"}];
    expect(()=>montarContornoCotas(c)).toThrow("comprimento total");
  });
});
