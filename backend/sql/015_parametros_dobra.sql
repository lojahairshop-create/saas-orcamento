-- Migração aditiva: cadastro persistente de parâmetros calibrados de dobra.
-- Executar exclusivamente em homologação antes de produção (após 014).
begin;

create table if not exists public.parametros_dobra (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    material text not null check (length(btrim(material)) between 1 and 120),
    material_norm text not null check (length(material_norm) between 1 and 120),
    -- numeric sem escala fixa + check (val = trunc(val, 4)) impede arredondamento silencioso pelo banco
    -- e mantém alinhamento exato com CondicaoDobra (até 4 casas decimais).
    espessura_mm numeric not null check (
        espessura_mm >= 0.0001
        and espessura_mm <= 100
        and espessura_mm = trunc(espessura_mm, 4)
    ),
    raio_interno_mm numeric not null check (
        raio_interno_mm >= 0
        and raio_interno_mm <= 500
        and raio_interno_mm = trunc(raio_interno_mm, 4)
    ),
    ferramenta text not null check (length(btrim(ferramenta)) between 1 and 120),
    ferramenta_norm text not null check (length(ferramenta_norm) between 1 and 120),
    fator_k numeric not null check (
        fator_k >= 0
        and fator_k <= 0.5
        and fator_k = trunc(fator_k, 4)
    ),
    metodo text not null default 'air_bending' check (metodo in ('air_bending', 'bottoming', 'coining')),
    matriz_v_mm numeric check (
        matriz_v_mm is null
        or (
            matriz_v_mm >= 0.0001
            and matriz_v_mm <= 500
            and matriz_v_mm = trunc(matriz_v_mm, 4)
        )
    ),
    deducao_dobra_90_mm numeric check (
        deducao_dobra_90_mm is null
        or (
            deducao_dobra_90_mm >= 0
            and deducao_dobra_90_mm <= 500
            and deducao_dobra_90_mm = trunc(deducao_dobra_90_mm, 4)
            and deducao_dobra_90_mm < 2 * (raio_interno_mm + espessura_mm)
        )
    ),
    origem_calibracao text not null check (length(btrim(origem_calibracao)) between 1 and 250),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

alter table public.parametros_dobra enable row level security;

-- O backend autenticado é a única via de acesso, sempre filtrando por user_id.
-- As políticas RLS abaixo oferecem defesa em profundidade caso acesso JWT seja concedido futuramente.
revoke all on table public.parametros_dobra from public, anon, authenticated, service_role;
grant select, insert, update, delete on table public.parametros_dobra to service_role;

drop policy if exists parametros_dobra_select_own on public.parametros_dobra;
create policy parametros_dobra_select_own on public.parametros_dobra
    for select using (auth.uid() = user_id);

drop policy if exists parametros_dobra_insert_own on public.parametros_dobra;
create policy parametros_dobra_insert_own on public.parametros_dobra
    for insert with check (auth.uid() = user_id);

drop policy if exists parametros_dobra_update_own on public.parametros_dobra;
create policy parametros_dobra_update_own on public.parametros_dobra
    for update using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists parametros_dobra_delete_own on public.parametros_dobra;
create policy parametros_dobra_delete_own on public.parametros_dobra
    for delete using (auth.uid() = user_id);

-- Impede duplicidade da mesma condição calibrada para o mesmo usuário/tenant
-- (normalizando acentos/caixa de material e ferramenta e igualdade exata em numeric).
create unique index if not exists parametros_dobra_usuario_condicao_uidx
    on public.parametros_dobra (user_id, material_norm, espessura_mm, raio_interno_mm, ferramenta_norm);

create index if not exists parametros_dobra_usuario_busca_idx
    on public.parametros_dobra (user_id, material_norm, espessura_mm, raio_interno_mm);

commit;
