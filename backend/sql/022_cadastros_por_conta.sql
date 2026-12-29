begin;
create table public.cadastros_empresas (
 user_id uuid primary key references auth.users(id) on delete cascade,
 created_at timestamptz not null default now()
);
alter table public.cadastros_empresas enable row level security;
revoke all on public.cadastros_empresas from public,anon,authenticated;
grant select on public.cadastros_empresas to authenticated;
grant all on public.cadastros_empresas to service_role;
create policy conta_propria on public.cadastros_empresas for select to authenticated using(user_id=(select auth.uid()));
alter table public.configuracoes
 add column if not exists empresa_nome text, add column if not exists empresa_cnpj text,
 add column if not exists empresa_endereco text, add column if not exists empresa_telefone text,
 add column if not exists empresa_email text, add column if not exists logo_base64 text;
alter table public.configuracoes add column usar_logo_legado boolean not null default false;

-- Somente o único dono existente é inferido. Em bases com várias contas, indicar
-- explicitamente SET LOCAL metalcut.legacy_owner='UUID' antes desta migração.
do $m$
declare nome text; dono uuid; total integer; informado text;
begin
 select count(*),min(id::text)::uuid into total,dono from auth.users;
 informado:=nullif(current_setting('metalcut.legacy_owner',true),'');
 if informado is not null then
   dono:=informado::uuid;
   if not exists(select 1 from auth.users where id=dono) then raise exception 'Responsável legado inexistente.'; end if;
 elsif total>1 then raise exception 'Informe o responsável pelos cadastros legados; nenhum dado foi migrado.';
 end if;
 if total=0 and exists(select 1 from public.orcamentos) then raise exception 'Base com orçamentos sem responsável; conferir antes de migrar.'; end if;
 if total=1 and (exists(select 1 from public.orcamentos where created_by is distinct from dono)
    or exists(select 1 from public.estoque_chapas where created_by is distinct from dono)) then
   raise exception 'Base com registros de outros responsáveis; conferir antes de migrar.';
 end if;
 if (select count(*) from public.configuracoes)>1 then raise exception 'Há várias configurações legadas; conferir antes de migrar.'; end if;
 foreach nome in array array['configuracoes','materiais','impostos_estados','parametros_laser','custos_operacao','medidas_chapas'] loop
   execute format('alter table public.%I add column user_id uuid references auth.users(id) on delete cascade',nome);
   if dono is not null then execute format('update public.%I set user_id=$1',nome) using dono; end if;
   -- Preserva seeds sem dono de instalações vazias, sempre inacessíveis ao cliente.
   execute format('alter table public.%I add constraint %I check(user_id is not null) not valid',nome,nome||'_dono_obrigatorio');
 end loop;
 if dono is not null then
   insert into public.cadastros_empresas(user_id) values(dono);
   update public.configuracoes set usar_logo_legado=true where user_id=dono;
 end if;
end $m$;

alter table public.impostos_estados drop constraint impostos_estados_uf_key;
alter table public.custos_operacao drop constraint custos_operacao_operacao_key;
alter table public.parametros_laser drop constraint parametros_laser_material_espessura_key;
create unique index configuracoes_por_conta on public.configuracoes(user_id);
create unique index impostos_por_conta on public.impostos_estados(user_id,uf);
create unique index custos_por_conta on public.custos_operacao(user_id,operacao);
create unique index laser_por_conta on public.parametros_laser(user_id,material,espessura);
create index materiais_por_conta on public.materiais(user_id);
create index chapas_por_conta on public.medidas_chapas(user_id);

create function public.proteger_dono_cadastro() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if new.user_id is distinct from old.user_id then raise exception 'Não é permitido transferir cadastros entre contas.' using errcode='42501'; end if;
 return new;
end $$;
revoke all on function public.proteger_dono_cadastro() from public,anon,authenticated;
grant execute on function public.proteger_dono_cadastro() to service_role;
do $m$
declare nome text; pol record;
begin
 foreach nome in array array['configuracoes','materiais','impostos_estados','parametros_laser','custos_operacao','medidas_chapas'] loop
   for pol in select policyname from pg_policies where schemaname='public' and tablename=nome loop
     execute format('drop policy %I on public.%I',pol.policyname,nome);
   end loop;
   execute format('alter table public.%I enable row level security',nome);
   execute format('revoke all on public.%I from public,anon,authenticated',nome);
   execute format('grant select on public.%I to authenticated',nome);
   execute format('grant all on public.%I to service_role',nome);
   execute format('create policy cadastro_proprio on public.%I for select to authenticated using(user_id=(select auth.uid()))',nome);
   execute format('create trigger proteger_dono before update on public.%I for each row execute function public.proteger_dono_cadastro()',nome);
 end loop;
end $m$;

create function public.preparar_cadastros_da_conta(p_user uuid) returns boolean
language plpgsql security invoker set search_path=public,pg_temp as $$
begin
 if current_user<>'service_role' then raise exception 'Operação exclusiva do serviço.' using errcode='42501'; end if;
 if exists(select 1 from public.cadastros_empresas where user_id=p_user) then return true; end if;
 if p_user is null then raise exception 'Conta indisponível.' using errcode='42501'; end if;
 perform pg_advisory_xact_lock(hashtextextended(p_user::text,0));
 if exists(select 1 from public.cadastros_empresas where user_id=p_user) then return true; end if;
 insert into public.cadastros_empresas(user_id) values(p_user);
 insert into public.configuracoes(user_id) values(p_user);
insert into public.custos_operacao(user_id,operacao, custo_hora) values
(p_user, 'CORTE LASER', 10.00),
(p_user, 'SET-UP', 10.00),
(p_user, 'DOBRA', 10.00),
(p_user, 'CALDEIRARIA', 10.00),
(p_user, 'SOLDA', 10.00),
(p_user, 'GUILHOTINA', 10.00),
(p_user, 'USINAGEM INTERNA', 10.00),
(p_user, 'MONTAGEM', 10.00) on conflict do nothing;
insert into public.medidas_chapas(user_id,descricao, largura, comprimento) values
(p_user, '1000 x 1200', 1000.00, 1200.00),
(p_user, '1200 x 1500', 1200.00, 1500.00),
(p_user, '1500 x 2000', 1500.00, 2000.00),
(p_user, '2000 x 2500', 2000.00, 2500.00),
(p_user, '2000 x 3000', 2000.00, 3000.00),
(p_user, '1200 x 2400', 1200.00, 2400.00) on conflict do nothing;
insert into public.materiais(user_id,nome, tipo, preco_kg, densidade) values
(p_user, 'INOX', 'A 304', 20.00, 7.860),
(p_user, 'INOX', 'A 304 L', 21.00, 7.860),
(p_user, 'INOX', 'A316', 25.00, 7.860),
(p_user, 'INOX', 'A 430', 18.00, 7.860),
(p_user, 'AÇO CARBONO', 'S 1020', 2.00, 7.860),
(p_user, 'AÇO CARBONO', 'S 1045', 2.50, 7.860),
(p_user, 'ALUMÍNIO', 'Padrão', 15.00, 2.710),
(p_user, 'OUTROS', 'Padrão', 10.00, 7.860) on conflict do nothing;
insert into public.parametros_laser(user_id,material, espessura, avanco, peck) values
(p_user, 'INOX', 1.00, 7800.00, 1.00),
(p_user, 'INOX', 1.50, 6300.00, 1.10),
(p_user, 'INOX', 2.00, 5300.00, 1.10),
(p_user, 'INOX', 2.50, 4500.00, 1.20),
(p_user, 'INOX', 3.00, 3800.00, 1.20),
(p_user, 'INOX', 3.18, 3528.00, 1.30),
(p_user, 'INOX', 4.00, 2450.00, 1.40),
(p_user, 'INOX', 4.75, 2000.00, 1.50),
(p_user, 'INOX', 5.00, 1600.00, 1.80),
(p_user, 'INOX', 6.35, 1200.00, 2.00),
(p_user, 'INOX', 8.00, 500.00, 2.50),
(p_user, 'INOX', 10.00, 350.00, 3.00),
(p_user, 'INOX', 12.70, 225.00, 4.00),
(p_user, 'INOX', 15.87, 0.01, 0.00),
(p_user, 'INOX', 19.00, 0.01, 0.00),
(p_user, 'AÇO CARBONO', 1.00, 6500.00, 1.00),
(p_user, 'AÇO CARBONO', 1.50, 5800.00, 1.00),
(p_user, 'AÇO CARBONO', 2.00, 4900.00, 1.00),
(p_user, 'AÇO CARBONO', 2.50, 3724.00, 1.00),
(p_user, 'AÇO CARBONO', 3.00, 3600.00, 1.00),
(p_user, 'AÇO CARBONO', 3.18, 3528.00, 1.00),
(p_user, 'AÇO CARBONO', 4.00, 2646.00, 1.00),
(p_user, 'AÇO CARBONO', 4.75, 2352.00, 1.50),
(p_user, 'AÇO CARBONO', 6.35, 2058.00, 2.00),
(p_user, 'AÇO CARBONO', 8.00, 1666.00, 2.50),
(p_user, 'AÇO CARBONO', 10.00, 1200.00, 3.00),
(p_user, 'AÇO CARBONO', 12.70, 1078.00, 3.00),
(p_user, 'AÇO CARBONO', 15.87, 780.00, 6.00),
(p_user, 'AÇO CARBONO', 19.00, 600.00, 10.00),
(p_user, 'ALUMÍNIO', 1.00, 8750.00, 1.00),
(p_user, 'ALUMÍNIO', 1.50, 6600.00, 1.00),
(p_user, 'ALUMÍNIO', 2.00, 5390.00, 1.00),
(p_user, 'ALUMÍNIO', 2.50, 3724.00, 1.00),
(p_user, 'ALUMÍNIO', 3.18, 2450.00, 1.00),
(p_user, 'ALUMÍNIO', 4.00, 1764.00, 1.20),
(p_user, 'ALUMÍNIO', 4.75, 1274.00, 1.20),
(p_user, 'ALUMÍNIO', 6.35, 882.00, 1.50),
(p_user, 'ALUMÍNIO', 8.00, 300.00, 1.50),
(p_user, 'ALUMÍNIO', 10.00, 0.01, 0.00),
(p_user, 'ALUMÍNIO', 12.70, 0.01, 0.00),
(p_user, 'ALUMÍNIO', 15.87, 0.01, 0.00),
(p_user, 'ALUMÍNIO', 19.00, 0.01, 0.00) on conflict do nothing;
insert into public.impostos_estados(user_id,uf, nome, icms_equipamento, base_calc_equipamento, icms_pecas, base_calc_pecas, ipi_padrao, csll) values
(p_user, 'AC', 'Acre', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'AL', 'Alagoas', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'AP', 'Amapá', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'AM', 'Amazonas', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'BA', 'Bahia', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'CE', 'Ceará', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'ES', 'Espírito Santo', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'GO', 'Goiás', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'MA', 'Maranhão', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'MT', 'Mato Grosso', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'MS', 'Mato Grosso do Sul', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'PA', 'Pará', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'PB', 'Paraíba', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'PE', 'Pernambuco', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'PI', 'Piauí', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'RN', 'Rio Grande do Norte', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'RO', 'Rondônia', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'RR', 'Roraima', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'SE', 'Sergipe', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'TO', 'Tocantins', 0.0700, 0.7343, 0.0700, 0.7343, 0.05, 0.0108),
(p_user, 'ZFM', 'Zona Franca de Manaus', 0.0700, 0.7343, 0.0700, 0.7343, 0.00, 0.0108),
(p_user, 'MG', 'Minas Gerais', 0.1200, 0.7333, 0.1200, 0.7333, 0.05, 0.0108),
(p_user, 'PR', 'Paraná', 0.1200, 0.7333, 0.1200, 0.7333, 0.05, 0.0108),
(p_user, 'RJ', 'Rio de Janeiro', 0.1200, 0.7333, 0.1200, 0.7333, 0.05, 0.0108),
(p_user, 'RS', 'Rio Grande do Sul', 0.1200, 0.7333, 0.1200, 0.7333, 0.05, 0.0108),
(p_user, 'SC', 'Santa Catarina', 0.1200, 0.7333, 0.1200, 0.7333, 0.05, 0.0108),
(p_user, 'SP', 'São Paulo', 0.1200, 0.7333, 0.1800, 1.0000, 0.05, 0.0108),
(p_user, 'DF', 'Distrito Federal', 0.1200, 0.7333, 0.1800, 1.0000, 0.05, 0.0108) on conflict do nothing;
 return true;
end $$;
revoke all on function public.preparar_cadastros_da_conta(uuid) from public,anon,authenticated;
grant execute on function public.preparar_cadastros_da_conta(uuid) to service_role;
notify pgrst,'reload schema';
commit;
