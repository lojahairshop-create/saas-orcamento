begin;
create table public.agente_ia_analises (
    user_id uuid not null references auth.users(id) on delete cascade,
    fingerprint text not null check(length(fingerprint)=64),
    versao text not null,
    resultado jsonb not null, fontes jsonb not null default '[]',
    expira_em timestamptz not null,
    primary key(user_id,fingerprint,versao)
);
alter table public.agente_ia_analises enable row level security;
create policy analises_proprias on public.agente_ia_analises for select to authenticated using ((select auth.uid())=user_id);
revoke all on public.agente_ia_analises from public,anon,authenticated;
grant select on public.agente_ia_analises to authenticated;
grant all on public.agente_ia_analises to service_role;
create index analises_validade on public.agente_ia_analises(user_id,expira_em);

create function public.salvar_rascunho_chat(p_user_id uuid,p_chave uuid,p_hash text,p_cabecalho jsonb,p_itens jsonb)
returns uuid language plpgsql security invoker set search_path=public,pg_temp as $$
declare oid uuid; cid uuid := (p_cabecalho->>'cliente_id')::uuid;
begin
    if current_user <> 'service_role' then raise exception 'Operação exclusiva do serviço.'; end if;
    if cid is null or not exists(select 1 from public.clientes where id=cid and user_id=p_user_id) then
        raise exception 'Cliente não encontrado.';
    end if;
    if exists(select 1 from jsonb_array_elements(p_itens) i where i->'source_metadata'->>'modo_calculo' is distinct from 'chat_ff_caldeiraria') then
        raise exception 'Origem dos itens incompatível.';
    end if;
    oid := public.salvar_rascunho_agente(p_user_id,p_chave,p_hash,p_cabecalho,p_itens);
    update public.orcamentos set cliente_id=cid where id=oid and created_by=p_user_id;
    if not found then raise exception 'Salvamento não confirmado.'; end if;
    return oid;
end $$;
revoke all on function public.salvar_rascunho_chat(uuid,uuid,text,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.salvar_rascunho_chat(uuid,uuid,text,jsonb,jsonb) to service_role;
commit;
