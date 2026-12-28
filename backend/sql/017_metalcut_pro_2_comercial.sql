-- Gerada a partir de `supabase migration new metalcut_pro_2_comercial`.
-- Convenção sequencial do iniciador local preservada. Somente homologação.
begin;
create schema if not exists extensions;
create extension if not exists unaccent with schema extensions;

create table public.clientes (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    nome text not null check (length(trim(nome)) between 2 and 200),
    nome_fantasia text not null default '',
    cnpj text not null default '',
    email text not null default '', telefone text not null default '',
    endereco text not null default '', cidade text not null default '',
    estado text not null check (length(estado)=2), contato text not null default '',
    condicao_pagamento text not null default '', prazo_entrega text not null default '',
    frete text not null default '',
    busca text not null default '', nome_normalizado text not null default '',
    cnpj_normalizado text not null default '',
    created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
    unique(user_id,id)
);
create function public.normalizar_cadastro_cliente() returns trigger
language plpgsql set search_path=public,extensions,pg_temp as $$
begin
    new.nome := trim(new.nome);
    new.nome_normalizado := lower(unaccent(new.nome));
    new.cnpj_normalizado := upper(regexp_replace(coalesce(new.cnpj,''),'[^[:alnum:]]','','g'));
    new.busca := lower(unaccent(concat_ws(' ',new.nome,new.nome_fantasia,new.cnpj,new.cnpj_normalizado)));
    new.updated_at := now();
    return new;
end $$;
create trigger normalizar_cliente before insert or update on public.clientes
for each row execute function public.normalizar_cadastro_cliente();
create unique index cliente_cnpj_dono on public.clientes(user_id,cnpj_normalizado) where cnpj_normalizado<>'';
create unique index cliente_nome_sem_cnpj on public.clientes(user_id,nome_normalizado) where cnpj_normalizado='';
alter table public.clientes enable row level security;
create policy clientes_leitura on public.clientes for select to authenticated using ((select auth.uid())=user_id);
create policy clientes_insercao on public.clientes for insert to authenticated with check ((select auth.uid())=user_id);
create policy clientes_edicao on public.clientes for update to authenticated using ((select auth.uid())=user_id) with check ((select auth.uid())=user_id);
grant select,insert,update on public.clientes to authenticated;
grant all on public.clientes to service_role;
revoke all on public.clientes from anon;

alter table public.orcamentos add column cliente_id uuid;
alter table public.orcamentos add constraint orcamento_cliente_dono
foreign key(created_by,cliente_id) references public.clientes(user_id,id);
alter table public.orcamentos add column emitido_em timestamptz;
alter table public.orcamentos add column aprovado_em timestamptz;
create index orcamentos_emissao_dono on public.orcamentos(created_by,emitido_em);
create index orcamentos_aprovacao_dono on public.orcamentos(created_by,aprovado_em);
-- Não inventar datas de emissão/aprovação para dados legados.
create function public.registrar_datas_comerciais() returns trigger
language plpgsql set search_path=public,pg_temp as $$
begin
    if tg_op='UPDATE' then
        new.emitido_em := old.emitido_em;
        new.aprovado_em := old.aprovado_em;
    else
        new.emitido_em := null;
        new.aprovado_em := null;
    end if;
    if new.status in ('pendente','aprovado','reprovado') and new.emitido_em is null then
        new.emitido_em := now();
    end if;
    if new.status='aprovado' and new.aprovado_em is null then
        new.aprovado_em := now();
    end if;
    return new;
end $$;
create trigger registrar_datas_comerciais before insert or update on public.orcamentos
for each row execute function public.registrar_datas_comerciais();

create table public.agente_ia_configuracoes (
    user_id uuid primary key references auth.users(id) on delete cascade,
    prompt text not null default '' check(length(prompt)<=30000),
    updated_at timestamptz not null default now()
);
alter table public.agente_ia_configuracoes enable row level security;
create policy agente_config_leitura on public.agente_ia_configuracoes for select to authenticated using ((select auth.uid())=user_id);
create policy agente_config_insercao on public.agente_ia_configuracoes for insert to authenticated with check ((select auth.uid())=user_id);
create policy agente_config_edicao on public.agente_ia_configuracoes for update to authenticated using ((select auth.uid())=user_id) with check ((select auth.uid())=user_id);
grant select,insert,update on public.agente_ia_configuracoes to authenticated;
grant all on public.agente_ia_configuracoes to service_role;
revoke all on public.agente_ia_configuracoes from anon;

create table public.agente_ia_requisicoes (
    user_id uuid not null references auth.users(id) on delete cascade,
    request_id uuid not null,
    fingerprint text not null check(length(fingerprint)=64),
    status text not null check(status in ('em_andamento','concluido','falhou')),
    resposta jsonb, orcamento_id uuid references public.orcamentos(id) on delete set null,
    created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
    primary key(user_id,request_id)
);
alter table public.agente_ia_requisicoes enable row level security;
-- Apenas backend grava estados/resultado do provedor. Nunca aceitar resultado fabricado do cliente.
create policy agente_requisicoes_leitura on public.agente_ia_requisicoes for select to authenticated using ((select auth.uid())=user_id);
grant select on public.agente_ia_requisicoes to authenticated;
grant all on public.agente_ia_requisicoes to service_role;
revoke all on public.agente_ia_requisicoes from anon;

alter table public.ordens_producao add column referencia text;
create function public.referencia_ordem_producao() returns trigger
language plpgsql set search_path=public,pg_temp as $$
begin
    if new.referencia is null or trim(new.referencia)='' then
        new.referencia := new.orcamento_numero;
    end if;
    if length(new.referencia)>120 then raise exception 'Referência da OP muito longa.'; end if;
    return new;
end $$;
create trigger referencia_ordem before insert or update on public.ordens_producao
for each row execute function public.referencia_ordem_producao();
-- Wrapper transacional: referência, aprovação, OP e reservas confirmadas juntas.
create function public.aprovar_reserva_op_referencia(p_orcamento uuid,p_user uuid,p_prazo date,p_snapshot jsonb,p_chapas jsonb,p_referencia text)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare resultado jsonb;
begin
    if current_user <> 'service_role' then raise exception 'Aprovação exige o serviço de orçamento.'; end if;
    if p_referencia is null or length(trim(p_referencia)) not between 1 and 120 then
        raise exception 'Informe uma referência válida para a OP.';
    end if;
    resultado := public.aprovar_reserva_op(p_orcamento,p_user,p_prazo,p_snapshot,p_chapas);
    update public.ordens_producao set referencia=trim(p_referencia)
      where orcamento_id=p_orcamento and user_id=p_user;
    if not found then raise exception 'Ordem de produção não confirmada.'; end if;
    return resultado;
end $$;
revoke all on function public.aprovar_reserva_op_referencia(uuid,uuid,date,jsonb,jsonb,text) from public,anon,authenticated;
grant execute on function public.aprovar_reserva_op_referencia(uuid,uuid,date,jsonb,jsonb,text) to service_role;
commit;
