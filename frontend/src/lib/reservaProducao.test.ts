import { describe, it, expect } from "vitest";
import { saldoDisponivel } from "./reservaProducao";
describe("saldo disponível na integração comercial",()=>{
  it("não soma unidades fisicamente reservadas ao saldo livre",()=>{
    const registro={quantidade:2,quantidade_reservada:1,status:"disponivel",orcamento_id:null};
    expect(saldoDisponivel(registro)).toBe(2);
  });
  it("não oferece linhas indisponíveis do fluxo legado",()=>{
    expect(saldoDisponivel({quantidade:2,status:"reservado"})).toBe(0);
    expect(saldoDisponivel({quantidade:2,status:"consumido"})).toBe(0);
    expect(saldoDisponivel({quantidade:2,status:"disponivel",orcamento_id:"orc-id"})).toBe(0);
  });
});
