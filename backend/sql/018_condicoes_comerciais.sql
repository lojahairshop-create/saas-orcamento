begin;

alter table public.orcamentos add column comercial_json jsonb;

create function public.salvar_condicoes_comerciais(
    p_orcamento uuid, p_user uuid, p_versao timestamptz,
    p_base_itens jsonb, p_itens jsonb, p_memoria jsonb
) returns boolean language plpgsql security invoker set search_path=public,pg_temp as $$
declare orc public.orcamentos; base_atual jsonb; item jsonb; n integer;
begin
    if current_user <> 'service_role' then raise exception 'Operação exclusiva do serviço.'; end if;
    select * into orc from public.orcamentos where id=p_orcamento and created_by=p_user for update;
    if not found then raise exception 'Orçamento indisponível.'; end if;
    if orc.status <> 'rascunho' or orc.ipi_rate <> 0 or orc.taxa_comissao <> 0 then
        raise exception 'Condições incompatíveis.' using errcode='40001';
    end if;
    if orc.updated_at is distinct from p_versao then
        raise exception 'Versão alterada.' using errcode='40001';
    end if;
    perform id from public.orcamento_itens where orcamento_id=p_orcamento order by id for update;
    select jsonb_agg(to_jsonb(i)-'created_at' order by i.created_at,i.id) into base_atual
      from public.orcamento_itens i where orcamento_id=p_orcamento;
    if base_atual is distinct from p_base_itens then
        raise exception 'Itens alterados.' using errcode='40001';
    end if;
    if jsonb_array_length(p_itens) <> jsonb_array_length(base_atual)
       or jsonb_array_length(p_itens)=0
       or (select count(distinct x->>'id') from jsonb_array_elements(p_itens) x) <> jsonb_array_length(p_itens) then
        raise exception 'Itens inconsistentes.';
    end if;
    for item in select value from jsonb_array_elements(p_itens) loop
        update public.orcamento_itens set
            custo_basico=(item->>'custo_basico')::numeric,
            valor_venda_sem_imp=(item->>'valor_venda_sem_imp')::numeric,
            preco_unitario_com_imp=(item->>'preco_unitario_com_imp')::numeric,
            preco_total=(item->>'preco_total')::numeric,
            total_nf=(item->>'total_nf')::numeric,
            total_tributos=(item->>'total_tributos')::numeric,
            comissao=0, icms_valor=0, ipi_valor=0, pis_valor=0, cofins_valor=0
        where id=(item->>'id')::uuid and orcamento_id=p_orcamento;
        get diagnostics n = row_count;
        if n <> 1 then raise exception 'Item indisponível.'; end if;
    end loop;
    update public.orcamentos set comercial_json=p_memoria,
        total_preco=(p_memoria->'totais'->>'preco_final')::numeric,
        total_nf=(p_memoria->'totais'->>'preco_final')::numeric,
        total_tributos=(p_memoria->'totais'->>'impostos')::numeric,
        total_comissao=0, updated_at=clock_timestamp()
    where id=p_orcamento;
    return true;
end $$;
revoke all on function public.salvar_condicoes_comerciais(uuid,uuid,timestamptz,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.salvar_condicoes_comerciais(uuid,uuid,timestamptz,jsonb,jsonb,jsonb) to service_role;

commit;
