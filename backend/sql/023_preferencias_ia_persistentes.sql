-- Gerada por supabase migration new preferencias_ia_persistentes.
-- Numeração sequencial do iniciador local preservada.
begin;
create table public.agente_ia_preferencias (
 user_id uuid primary key references auth.users(id) on delete cascade,
 prompt_mestre text not null check (length(btrim(prompt_mestre))>0 and length(prompt_mestre)<=30000),
 updated_at timestamptz not null default now()
);
alter table public.agente_ia_preferencias enable row level security;
revoke all on public.agente_ia_preferencias from public,anon,authenticated;
grant select on public.agente_ia_preferencias to authenticated;
grant all on public.agente_ia_preferencias to service_role;
create policy preferencias_da_conta on public.agente_ia_preferencias
for select to authenticated using (user_id=(select auth.uid()));
commit;
