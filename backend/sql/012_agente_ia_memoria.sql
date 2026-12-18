-- Migração aditiva. Executar exclusivamente em homologação primeiro.
begin;
create table if not exists public.agente_ia_memoria (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    escopo text not null check (escopo in ('pontual','peca','referencia')),
    campo text not null check (campo in ('material','espessura','quantidade','processo','tempo','retalho','outro')),
    codigo text not null check (length(codigo) between 1 and 120),
    revisao text check (length(revisao) <= 80),
    material text check (length(material) <= 120),
    espessura_mm numeric check (espessura_mm > 0),
    anterior text not null check (length(anterior) <= 500),
    corrigido text not null check (length(corrigido) between 1 and 500),
    motivo text not null check (length(motivo) between 1 and 1000),
    chave_contexto text,
    ativo boolean not null default true,
    created_at timestamptz not null default now(),
    desativado_em timestamptz,
    check (anterior <> corrigido),
    check (escopo = 'pontual' or (campo not in ('material','espessura','quantidade')
        and material is not null and espessura_mm is not null and chave_contexto is not null)),
    check (escopo <> 'peca' or revisao is not null)
);
alter table public.agente_ia_memoria enable row level security;
-- O backend é a única via de acesso. O service role exige filtro explícito por user_id.
revoke all on table public.agente_ia_memoria from public, anon, authenticated, service_role;
grant select, insert, update on table public.agente_ia_memoria to service_role;
create index if not exists agente_ia_memoria_usuario_contexto_idx
    on public.agente_ia_memoria(user_id, chave_contexto, created_at desc) where ativo;
create index if not exists agente_ia_memoria_usuario_data_idx
    on public.agente_ia_memoria(user_id, created_at desc);
commit;
