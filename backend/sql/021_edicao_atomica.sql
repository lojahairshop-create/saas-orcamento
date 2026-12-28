begin;

create table public.orcamento_revisoes (
    id uuid primary key default gen_random_uuid(),
    orcamento_id uuid not null references public.orcamentos(id) on delete cascade,
    user_id uuid not null references auth.users(id),
    cabecalho jsonb not null,
    itens jsonb not null check (jsonb_typeof(itens)='array'),
    created_at timestamptz not null default clock_timestamp()
);
create index orcamento_revisoes_dono on public.orcamento_revisoes(user_id,orcamento_id,created_at desc);
alter table public.orcamento_revisoes enable row level security;
revoke all on public.orcamento_revisoes from public,anon,authenticated,service_role;
grant select on public.orcamento_revisoes to authenticated;
grant select,insert on public.orcamento_revisoes to service_role;
create policy revisoes_proprias on public.orcamento_revisoes for select to authenticated
using (user_id=(select auth.uid()) and exists (
    select 1 from public.orcamentos o where o.id=orcamento_id and o.created_by=(select auth.uid())
));

-- Uma única transação protege itens, totais, arranjo e a revisão anterior.
create function public.salvar_edicao_orcamento(
    p_orcamento uuid,p_user uuid,p_versao timestamptz,
    p_base_itens jsonb,p_alteracoes jsonb,p_itens jsonb
) returns boolean language plpgsql security invoker set search_path=public,pg_temp as $$
declare
    anterior public.orcamentos;
    novo public.orcamentos;
    base_atual jsonb;
    registro jsonb;
begin
    if current_user <> 'service_role' then raise exception 'Operação exclusiva do serviço.'; end if;
    select * into anterior from public.orcamentos
      where id=p_orcamento and created_by=p_user for update;
    if not found then raise exception 'Orçamento indisponível.' using errcode='42501'; end if;
    if anterior.status <> 'rascunho' then
        raise exception 'Somente rascunhos podem ser editados.' using errcode='40001';
    end if;
    if anterior.updated_at is distinct from p_versao then
        raise exception 'Versão alterada.' using errcode='40001';
    end if;
    perform id from public.orcamento_itens where orcamento_id=p_orcamento order by id for update;
    select coalesce(jsonb_agg(to_jsonb(i) order by i.created_at,i.id),'[]'::jsonb) into base_atual
      from public.orcamento_itens i where i.orcamento_id=p_orcamento;
    if base_atual is distinct from p_base_itens then
        raise exception 'Itens alterados.' using errcode='40001';
    end if;
    if jsonb_typeof(p_alteracoes) is distinct from 'object' or exists (
        select 1 from jsonb_object_keys(p_alteracoes) k where k not in (
          'numero','cliente_id','cliente_nome','cliente_email','cliente_telefone','cliente_cnpj',
          'cliente_endereco','cliente_cidade','cliente_estado','tipo_venda','ipi_rate','taxa_comissao',
          'condicao_pagamento','prazo_entrega','frete','validade','observacoes','nesting_json',
          'comercial_json','total_preco','total_nf','total_tributos','total_comissao','total_peso',
          'total_custo_mp','total_fabricacao')
    ) then raise exception 'Alterações inválidas.'; end if;
    if p_itens is not null then
        if jsonb_typeof(p_itens) is distinct from 'array' then raise exception 'Itens inválidos.'; end if;
        if jsonb_array_length(p_itens) not between 1 and 2000 or exists (
            select 1 from jsonb_array_elements(p_itens) i
            where (i->>'orcamento_id')::uuid is distinct from p_orcamento
               or coalesce((i->>'quantidade')::int,0)<1
               or i->>'id' is null
        ) or (select count(distinct i->>'id') from jsonb_array_elements(p_itens) i) <> jsonb_array_length(p_itens)
        then raise exception 'Itens inválidos.'; end if;
    end if;
    insert into public.orcamento_revisoes(orcamento_id,user_id,cabecalho,itens)
      values(p_orcamento,p_user,to_jsonb(anterior),base_atual);
    if p_itens is not null then
        delete from public.orcamento_itens where orcamento_id=p_orcamento;
        for registro in select value from jsonb_array_elements(p_itens) loop
            -- O backend fornece todos os campos técnicos. IDs/totais não vêm do formulário.
            insert into public.orcamento_itens select r.* from jsonb_populate_record(
                null::public.orcamento_itens,
                registro || jsonb_build_object('created_at',clock_timestamp())
            ) r;
        end loop;
    end if;
    novo := jsonb_populate_record(anterior,p_alteracoes);
    update public.orcamentos set
      numero=novo.numero,cliente_id=novo.cliente_id,cliente_nome=novo.cliente_nome,
      cliente_email=novo.cliente_email,cliente_telefone=novo.cliente_telefone,cliente_cnpj=novo.cliente_cnpj,
      cliente_endereco=novo.cliente_endereco,cliente_cidade=novo.cliente_cidade,cliente_estado=novo.cliente_estado,
      tipo_venda=novo.tipo_venda,ipi_rate=novo.ipi_rate,taxa_comissao=novo.taxa_comissao,
      condicao_pagamento=novo.condicao_pagamento,prazo_entrega=novo.prazo_entrega,frete=novo.frete,
      validade=novo.validade,observacoes=novo.observacoes,nesting_json=novo.nesting_json,
      comercial_json=novo.comercial_json,total_preco=novo.total_preco,total_nf=novo.total_nf,
      total_tributos=novo.total_tributos,total_comissao=novo.total_comissao,total_peso=novo.total_peso,
      total_custo_mp=novo.total_custo_mp,total_fabricacao=novo.total_fabricacao,updated_at=clock_timestamp()
      where id=p_orcamento;
    return true;
end $$;
revoke all on function public.salvar_edicao_orcamento(uuid,uuid,timestamptz,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.salvar_edicao_orcamento(uuid,uuid,timestamptz,jsonb,jsonb,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
