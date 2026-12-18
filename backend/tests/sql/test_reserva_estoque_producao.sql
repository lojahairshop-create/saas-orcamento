-- Teste transacional em banco descartável/homologação com migrações aplicadas.
-- Requer um usuário de teste existente: psql -v usuario_id=UUID -f test_reserva_estoque_producao.sql
\set ON_ERROR_STOP on
begin;
select set_config('test.usuario_id', :'usuario_id', true);
set local role service_role;
do $$
declare
  u uuid := current_setting('test.usuario_id')::uuid;
  a uuid:=gen_random_uuid(); b uuid:=gen_random_uuid(); e uuid:=gen_random_uuid();
  d uuid:=gen_random_uuid(); f uuid:=gen_random_uuid(); e2 uuid:=gen_random_uuid();
  op uuid; c uuid; snapshot jsonb; plano jsonb; corte jsonb; prazo date:=(now() at time zone 'America/Sao_Paulo')::date+2;
begin
  insert into public.estoque_chapas(id,created_by,material,tipo_material,espessura,largura,comprimento,quantidade)
  values(e,u,'INOX','304',2,1000,2000,1),(e2,u,'INOX','304',2,1000,2000,1);
  insert into public.orcamentos(id,numero,created_by,cliente_nome,cliente_estado,nesting_json)
  values(a,'TESTE-'||a,u,'Teste','SP','[{}]'::jsonb),(b,'TESTE-'||b,u,'Teste','SP','[{}]'::jsonb),
    (d,'TESTE-'||d,u,'Teste','SP','[{}]'::jsonb),(f,'TESTE-'||f,u,'Teste','SP','[{}]'::jsonb);
  insert into public.orcamento_itens(orcamento_id,descricao,material,tipo_material,espessura,largura,comprimento,perimetro,
    preco_kg,margem_lucro,velocidade,peck,tempo_corte_laser,area,peso_unitario,peso_chapa,pecas_por_chapa,qtd_chapas,
    sobra,retalho,peso_total,custo_mp,total_fabricacao,custo_basico,valor_venda_sem_imp,preco_unitario_com_imp,preco_total,
    icms_valor,ipi_valor,pis_valor,cofins_valor,total_tributos,total_nf,comissao)
  select id,'Teste','INOX','304',2,100,100,400,1,0.3,1,1,1,0.01,1,1,1,1,0,0,1,1,1,1,1,1,1,0,0,0,0,0,1,0
  from public.orcamentos where id in(a,b,d,f);
  plano:=jsonb_build_array(jsonb_build_object('indice',0,'origem','estoque','estoque_id',e,'material','INOX',
    'tipo_material','304','espessura',2,'largura',1000,'comprimento',2000,
    'candidatos','[{"x":200,"y":0,"largura":800,"comprimento":2000}]'::jsonb));
  snapshot:=public.snapshot_reserva_op(a,u);
  op:=public.aprovar_reserva_op(a,u,prazo,snapshot,plano);
  if (select quantidade from public.estoque_chapas where id=e)<>0 or
     (select quantidade_reservada from public.estoque_chapas where id=e)<>1 then raise exception 'TESTE: reserva inválida'; end if;
  if public.aprovar_reserva_op(a,u,prazo,snapshot,plano)<>op then raise exception 'TESTE: OP duplicada'; end if;
  begin
    perform public.aprovar_reserva_op(b,u,prazo,public.snapshot_reserva_op(b,u),plano);
    raise exception 'TESTE: aceitou saldo insuficiente';
  exception when raise_exception then
    if SQLERRM not like 'Chapa indisponível%' then raise; end if;
  end;
  if (select status from public.orcamentos where id=b)<>'rascunho' or exists(select 1 from public.ordens_producao where orcamento_id=b) then
    raise exception 'TESTE: rollback incompleto'; end if;
  begin
    update public.estoque_chapas set quantidade=5 where id=e;
    raise exception 'TESTE: edição direta aceita';
  exception when raise_exception then
    if SQLERRM<>'Estoque com reserva ativa de produção' then raise; end if;
  end;
  select id into strict c from public.op_reserva_chapas where op_id=op;
  begin
    perform public.finalizar_chapa_op(op,c,gen_random_uuid(),'{"acao":"corte","confirmado":true,"retalhos":[]}'::jsonb);
    raise exception 'TESTE: acesso cruzado';
  exception when raise_exception then
    if SQLERRM<>'Chapa da OP não encontrada' then raise; end if;
  end;
  begin
    perform public.finalizar_chapa_op(op,c,u,'{"acao":"corte","confirmado":true,"retalhos":[{"x":0,"y":0,"largura":300,"comprimento":400}]}'::jsonb);
    raise exception 'TESTE: retalho fora da faixa foi aceito';
  exception when raise_exception then
    if SQLERRM not like 'Retalho fora%' then raise; end if;
  end;
  corte:='{"acao":"corte","confirmado":true,"compra_recebida":false,"retalhos":[{"x":200,"y":0,"largura":300,"comprimento":400}]}'::jsonb;
  perform public.finalizar_chapa_op(op,c,u,corte);
  perform public.finalizar_chapa_op(op,c,u,corte);
  if (select quantidade from public.estoque_chapas where id=e)<>0 or
     (select quantidade_reservada from public.estoque_chapas where id=e)<>0 or
     (select count(*) from public.estoque_chapas where gerado_por_orcamento_id=a and tipo_registro='retalho')<>1 then
    raise exception 'TESTE: baixa ou retalho duplicados'; end if;
  -- Compra não diminui estoque.
  -- Usa o mesmo serviço de teste com origem compra para confirmar recebimento.
  plano:=jsonb_set(jsonb_set(plano,'{0,origem}','"compra"'),'{0,estoque_id}','null');
  op:=public.aprovar_reserva_op(b,u,prazo,public.snapshot_reserva_op(b,u),plano);
  select id into strict c from public.op_reserva_chapas where op_id=op;
  begin
    perform public.finalizar_chapa_op(op,c,u,'{"acao":"corte","confirmado":true,"retalhos":[]}'::jsonb);
    raise exception 'TESTE: compra sem recebimento';
  exception when raise_exception then
    if SQLERRM<>'Confirme o recebimento da chapa comprada' then raise; end if;
  end;
  perform public.finalizar_chapa_op(op,c,u,'{"acao":"corte","confirmado":true,"compra_recebida":true,"retalhos":[]}'::jsonb);
  -- Liberação só devolve uma unidade; repetição não infla estoque.
  plano:=jsonb_set(jsonb_set(plano,'{0,origem}','"estoque"'),'{0,estoque_id}',to_jsonb(e2));
  op:=public.aprovar_reserva_op(d,u,prazo,public.snapshot_reserva_op(d,u),plano);
  select id into strict c from public.op_reserva_chapas where op_id=op;
  corte:='{"acao":"liberar","confirmado":true,"retalhos":[]}'::jsonb;
  perform public.finalizar_chapa_op(op,c,u,corte);
  perform public.finalizar_chapa_op(op,c,u,corte);
  if (select quantidade from public.estoque_chapas where id=e2)<>1 or
     (select quantidade_reservada from public.estoque_chapas where id=e2)<>0 then raise exception 'TESTE: liberação incorreta'; end if;
  plano:=jsonb_set(jsonb_set(plano,'{0,origem}','"cliente"'),'{0,estoque_id}','null');
  op:=public.aprovar_reserva_op(f,u,prazo,public.snapshot_reserva_op(f,u),plano);
  select id into strict c from public.op_reserva_chapas where op_id=op;
  begin
    perform public.finalizar_chapa_op(op,c,u,'{"acao":"corte","confirmado":true,"retalhos":[{"x":200,"y":0,"largura":300,"comprimento":400}]}'::jsonb);
    raise exception 'TESTE: sobras de cliente adicionadas ao estoque próprio';
  exception when raise_exception then
    if SQLERRM<>'Sobras do cliente não integram estoque próprio' then raise; end if;
  end;
  perform public.finalizar_chapa_op(op,c,u,'{"acao":"corte","confirmado":true,"retalhos":[]}'::jsonb);
  if exists(select 1 from public.estoque_chapas where gerado_por_orcamento_id=f) then raise exception 'TESTE: crédito indevido'; end if;
  raise notice 'RESERVA_ESTOQUE_TESTES_OK';
end
$$;
select 'RESERVA_ESTOQUE_TESTES_OK' as resultado;
rollback;
