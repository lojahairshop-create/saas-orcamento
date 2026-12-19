-- Somente em homologação. psql -v aprovar_id=UUID -v reprovar_id=UUID -f tests/sql/test_ordens_producao.sql
-- Use dois rascunhos de teste, com itens e sem OP. Todo o teste será revertido.
\set ON_ERROR_STOP on
begin;
select set_config('test.aprovar_id', :'aprovar_id', true);
select set_config('test.reprovar_id', :'reprovar_id', true);
do $$
declare
  a uuid := current_setting('test.aprovar_id')::uuid;
  r uuid := current_setting('test.reprovar_id')::uuid;
  snapshot jsonb;
  n integer;
begin
  if a=r or (select count(*) from public.orcamentos where id in (a,r) and status='rascunho')<>2 then
    raise exception 'Prepare dois rascunhos distintos.';
  end if;
  if exists(select 1 from public.ordens_producao where orcamento_id in(a,r)) then
    raise exception 'Fixtures já possuem OP.';
  end if;
  -- Com as flags desligadas, a atualização legada sem prazo não cria OP.
  update public.orcamentos set status='aprovado', prazo_op=null where id=a;
  if exists(select 1 from public.ordens_producao where orcamento_id=a) then
    raise exception 'Aprovação legada criou OP.';
  end if;
  update public.orcamentos set status='rascunho' where id=a;
  -- No fluxo de reserva, sem prazo manual, a aprovação inteira falha.
  perform set_config('metalcut.movimento_op','on',true);
  begin
    update public.orcamentos set status='aprovado' where id=a;
    raise exception 'TESTE: aprovação sem prazo foi aceita.';
  exception when raise_exception then
    if SQLERRM <> 'Informe uma data de entrega válida para a OP.' then raise; end if;
  end;
  update public.orcamentos set status='aprovado', prazo_op=(now() at time zone 'America/Sao_Paulo')::date+10 where id=a;
  perform set_config('metalcut.movimento_op','off',true);
  if (select data_entrega from public.ordens_producao where orcamento_id=a) is distinct from (now() at time zone 'America/Sao_Paulo')::date+10 then
    raise exception 'Prazo operacional não registrado.';
  end if;
  select count(*) into n from public.ordens_producao where orcamento_id=a;
  if n<>1 then raise exception 'Aprovação não gerou exatamente uma OP.'; end if;
  select itens into snapshot from public.ordens_producao where orcamento_id=a;
  if jsonb_array_length(snapshot)<>(select count(*) from public.orcamento_itens where orcamento_id=a) then
    raise exception 'Snapshot não corresponde aos itens.';
  end if;
  if exists(select 1 from jsonb_array_elements(snapshot) j where j ?| array['preco_kg','margem_lucro','preco_total','custo_mp','total_tributos']) then
    raise exception 'Dados comerciais expostos.';
  end if;
  update public.orcamentos set status='aprovado' where id=a;
  if (select count(*) from public.ordens_producao where orcamento_id=a)<>1 then
    raise exception 'OP duplicada.';
  end if;
  update public.orcamentos set status='reprovado' where id=r;
  if exists(select 1 from public.ordens_producao where orcamento_id=r) then
    raise exception 'Reprovação gerou OP.';
  end if;
  if (select status from public.ordens_producao where orcamento_id=a)<>'aguardando_conferencia' then
    raise exception 'OP liberada sem conferência.';
  end if;
  raise notice 'Testes SQL básicos aprovados.';
end $$;
rollback;
