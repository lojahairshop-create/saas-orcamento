-- Aplicar somente após 013 e 015, em homologação. Quantidade = saldo disponível.
begin;
alter table public.estoque_chapas add column quantidade_reservada integer not null default 0
  check (quantidade_reservada >= 0);
alter table public.estoque_chapas add constraint estoque_chapas_quantidade_nao_negativa
  check (quantidade >= 0);
-- Estoque próprio não pode ser consultado ou editado por outro usuário.
drop policy if exists "Permitir leitura de estoque para autenticados" on public.estoque_chapas;
drop policy if exists "Permitir escrita de estoque para autenticados" on public.estoque_chapas;
create policy estoque_chapas_proprio on public.estoque_chapas for all to authenticated
  using (created_by=auth.uid()) with check (created_by=auth.uid());
-- RPCs legadas continuam disponíveis ao backend, mas não diretamente a clientes.
do $$
declare f record;
begin
  for f in select p.oid::regprocedure as assinatura from pg_proc p join pg_namespace n on n.oid=p.pronamespace
    where n.nspname='public' and p.proname in ('reservar_retalhos','sync_retalhos_orcamento')
  loop
    execute format('revoke all on function %s from public, anon, authenticated',f.assinatura);
    execute format('grant execute on function %s to service_role',f.assinatura);
  end loop;
end $$;


create table public.op_reserva_chapas (
  id uuid primary key default gen_random_uuid(),
  op_id uuid not null references public.ordens_producao(id) on delete restrict,
  user_id uuid not null references auth.users(id) on delete restrict,
  indice integer not null check (indice >= 0),
  origem text not null check (origem in ('estoque','compra','cliente')),
  estoque_id uuid,
  tipo_registro_estoque text check (tipo_registro_estoque in ('inteira','retalho')),
  material text not null, tipo_material text,
  espessura numeric not null check (espessura > 0),
  largura numeric not null check (largura > 0),
  comprimento numeric not null check (comprimento > 0),
  candidatos jsonb not null default '[]',
  estado text not null check (estado in ('reservada','compra_pendente','cliente','consumida','liberada')),
  confirmacao jsonb,
  atualizado_em timestamptz not null default now(),
  unique(op_id,indice),
  check ((origem = 'estoque') = (estoque_id is not null)),
  check (origem='estoque' or tipo_registro_estoque is null)
);
alter table public.op_reserva_chapas enable row level security;
revoke all on public.op_reserva_chapas from public, anon, authenticated, service_role;
grant select,insert,update on public.op_reserva_chapas to service_role;
create index op_reserva_chapas_usuario_op on public.op_reserva_chapas(user_id,op_id);

-- Bloqueia edições/baixas antigas enquanto existirem unidades comprometidas.
-- O marcador não concede autorização: só o service_role pode executar a movimentação.
create function public.proteger_estoque_reservado() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if TG_OP = 'INSERT' then
    if new.quantidade_reservada <> 0 then raise exception 'Reserva exige fluxo de produção'; end if;
    return new;
  end if;
  if current_user = 'service_role' and current_setting('metalcut.movimento_op',true) = 'on' then
    if TG_OP = 'DELETE' then return old; end if;
    return new;
  end if;
  if old.quantidade_reservada > 0 then raise exception 'Estoque com reserva ativa de produção'; end if;
  if TG_OP = 'DELETE' then return old; end if;
  if new.quantidade_reservada <> old.quantidade_reservada then raise exception 'Reserva exige fluxo de produção'; end if;
  return new;
end;
$$;
create trigger proteger_estoque_reservado before insert or update or delete on public.estoque_chapas
for each row execute function public.proteger_estoque_reservado();

-- Todas as mutações de itens disputam o mesmo lock da aprovação. Não alterar
-- itens de uma OP cuja matéria-prima já foi comprometida.
create function public.proteger_itens_op_reservada() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_id uuid;
begin
  if TG_OP='UPDATE' and old.orcamento_id <> new.orcamento_id then
    raise exception 'Não é permitido mover itens entre orçamentos';
  end if;
  v_id := case when TG_OP='DELETE' then old.orcamento_id else new.orcamento_id end;
  perform 1 from public.orcamentos where id=v_id for update;
  if exists(select 1 from public.ordens_producao o join public.op_reserva_chapas r on r.op_id=o.id where o.orcamento_id=v_id) then
    raise exception 'OP com plano de material: revisão exige fluxo próprio';
  end if;
  if TG_OP='DELETE' then return old; end if;
  return new;
end;
$$;
create trigger proteger_itens_op_reservada before insert or update or delete on public.orcamento_itens
for each row execute function public.proteger_itens_op_reservada();

create function public.proteger_orcamento_op_reservada() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  -- Um rollback de flags não pode levar uma aprovação legada a efetuar
  -- baixas sobre chapas comprometidas. Drenar as reservas antes de voltar
  -- ao modo antigo. A RPC de reserva usa o marcador e service_role.
  -- SECURITY DEFINER altera current_user: o papel efetivo da sessão está
  -- em current_setting('role'), definido pelo PostgREST (SET ROLE).
  if old.status <> 'aprovado' and new.status='aprovado'
     and not ((current_setting('role', true)='service_role'
               or (current_setting('role', true)='none' and session_user='service_role'))
              and current_setting('metalcut.movimento_op',true) is not distinct from 'on')
     and exists(select 1 from public.op_reserva_chapas r where r.user_id=new.created_by and r.estado='reservada') then
    raise exception 'Há reservas ativas de produção; finalize-as antes de aprovar pelo fluxo legado';
  end if;
  if exists(select 1 from public.ordens_producao o join public.op_reserva_chapas r on r.op_id=o.id where o.orcamento_id=old.id)
     and (to_jsonb(old)-'updated_at') is distinct from (to_jsonb(new)-'updated_at') then
    raise exception 'OP com plano de material: revisão exige fluxo próprio';
  end if;
  return new;
end;
$$;
create trigger proteger_orcamento_op_reservada before update on public.orcamentos
for each row execute function public.proteger_orcamento_op_reservada();
revoke all on function public.proteger_itens_op_reservada(),public.proteger_orcamento_op_reservada() from public,anon,authenticated;

-- Snapshot canônico emitido pelo banco, sem confiar em quantidades enviadas pelo navegador.
create function public.snapshot_reserva_op(p_orcamento uuid,p_user uuid) returns jsonb
language sql security invoker set search_path = '' as $$
  select jsonb_build_object('status',o.status,'nesting',o.nesting_json,
    'itens',coalesce((select jsonb_agg(to_jsonb(i) order by i.id)
      from public.orcamento_itens i where i.orcamento_id=o.id),'[]'::jsonb))
  from public.orcamentos o where o.id=p_orcamento and o.created_by=p_user
$$;

create function public.aprovar_reserva_op(p_orcamento uuid,p_user uuid,p_prazo date,p_snapshot jsonb,p_chapas jsonb)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare v_o public.orcamentos%rowtype; v_stock public.estoque_chapas%rowtype; v_op uuid;
  v_c jsonb; v_id uuid;
begin
  select * into v_o from public.orcamentos where id=p_orcamento and created_by=p_user for update;
  if not found then raise exception 'Orçamento não encontrado'; end if;
  if v_o.status='aprovado' then
    select id into v_op from public.ordens_producao where orcamento_id=p_orcamento and user_id=p_user;
    if v_op is not null and exists(select 1 from public.op_reserva_chapas where op_id=v_op)
       and v_o.prazo_op=p_prazo
       and (select jsonb_agg(jsonb_build_object('indice',indice,'origem',origem,'estoque_id',estoque_id,
          'material',material,'tipo_material',tipo_material,'tipo_registro_estoque',tipo_registro_estoque,'espessura',espessura,'largura',largura,
          'comprimento',comprimento,'candidatos',candidatos) order by indice)
          from public.op_reserva_chapas where op_id=v_op)=p_chapas then return v_op; end if;
    raise exception 'Orçamento já aprovado com outro plano ou pelo fluxo anterior';
  end if;
  if v_o.status not in ('rascunho','pendente') or public.snapshot_reserva_op(p_orcamento,p_user) is distinct from p_snapshot then
    raise exception 'Orçamento alterado; confira novamente o plano';
  end if;
  if exists(select 1 from public.estoque_chapas where orcamento_id=p_orcamento or gerado_por_orcamento_id=p_orcamento) then
    raise exception 'Orçamento possui movimentação legada; conferir antes de aprovar';
  end if;
  if jsonb_typeof(p_chapas) is distinct from 'array' or jsonb_array_length(p_chapas)=0 or
     jsonb_typeof(v_o.nesting_json) is distinct from 'array' or
     jsonb_array_length(p_chapas)<>jsonb_array_length(v_o.nesting_json) then raise exception 'Plano de chapas incompleto'; end if;
  -- Ordem global de aquisição de locks evita deadlock entre duas OPs.
  perform 1 from public.estoque_chapas e where e.id in
    (select (c->>'estoque_id')::uuid from jsonb_array_elements(p_chapas) c where c->>'origem'='estoque')
    order by e.id for update;
  perform set_config('metalcut.movimento_op','on',true);
  for v_c in select * from jsonb_array_elements(p_chapas) loop
    if v_c->>'origem'='estoque' then
      v_id := (v_c->>'estoque_id')::uuid;
      select * into v_stock from public.estoque_chapas where id=v_id and created_by=p_user;
      if not found or v_stock.status<>'disponivel' or v_stock.quantidade<1
        or v_stock.orcamento_id is not null or v_stock.tipo_registro not in ('inteira','retalho')
        or (v_c->>'tipo_registro_estoque' is not null and v_stock.tipo_registro is distinct from v_c->>'tipo_registro_estoque')
        or v_stock.material is distinct from v_c->>'material'
        or v_stock.tipo_material is distinct from v_c->>'tipo_material'
        or v_stock.espessura is distinct from (v_c->>'espessura')::numeric
        or v_stock.largura is distinct from (v_c->>'largura')::numeric
        or v_stock.comprimento is distinct from (v_c->>'comprimento')::numeric then
        raise exception 'Chapa indisponível, incompatível ou de outro usuário; atualize o plano';
      end if;
      update public.estoque_chapas set quantidade=quantidade-1,quantidade_reservada=quantidade_reservada+1,updated_at=now()
      where id=v_id;
    end if;
  end loop;
  update public.orcamentos set status='aprovado',prazo_op=p_prazo where id=p_orcamento;
  select id into strict v_op from public.ordens_producao where orcamento_id=p_orcamento and user_id=p_user;
  insert into public.op_reserva_chapas(op_id,user_id,indice,origem,estoque_id,material,tipo_material,tipo_registro_estoque,espessura,largura,comprimento,candidatos,estado)
  select v_op,p_user,c.indice,c.origem,c.estoque_id,c.material,c.tipo_material,c.tipo_registro_estoque,c.espessura,c.largura,c.comprimento,c.candidatos,
    case c.origem when 'estoque' then 'reservada' when 'compra' then 'compra_pendente' else 'cliente' end
  from jsonb_to_recordset(p_chapas) c(indice integer,origem text,estoque_id uuid,material text,tipo_material text,tipo_registro_estoque text,espessura numeric,largura numeric,comprimento numeric,candidatos jsonb);
  perform set_config('metalcut.movimento_op','off',true);
  return v_op;
end;
$$;

-- Uma confirmação por chapa física. Somente sobras medidas e explicitamente
-- confirmadas, dentro de uma faixa externa conservadora do arranjo validado.
create function public.finalizar_chapa_op(p_op uuid,p_chapa uuid,p_user uuid,p_confirmacao jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare r public.op_reserva_chapas%rowtype; med record; o uuid; v_acao text; v_estado text;
begin
  select * into r from public.op_reserva_chapas where id=p_chapa and op_id=p_op and user_id=p_user for update;
  if not found then raise exception 'Chapa da OP não encontrada'; end if;
  if r.estado in ('consumida','liberada') then
    if r.confirmacao=p_confirmacao then return to_jsonb(r); end if;
    raise exception 'Movimento já encerrado; conferência diferente não pode sobrescrever';
  end if;
  v_acao:=p_confirmacao->>'acao';
  if v_acao is null or v_acao not in ('corte','liberar') or p_confirmacao->>'confirmado' is distinct from 'true'
     or jsonb_typeof(p_confirmacao->'retalhos') is distinct from 'array'
     or jsonb_array_length(p_confirmacao->'retalhos')>100 then raise exception 'Confirmação física obrigatória'; end if;
  if v_acao='liberar' and (r.origem<>'estoque' or jsonb_array_length(p_confirmacao->'retalhos')<>0) then
     raise exception 'Somente reserva não cortada pode ser liberada'; end if;
  if r.origem='cliente' and jsonb_array_length(p_confirmacao->'retalhos')<>0 then
     raise exception 'Sobras do cliente não integram estoque próprio'; end if;
  if r.origem='compra' and p_confirmacao->>'compra_recebida' is distinct from 'true' then
     raise exception 'Confirme o recebimento da chapa comprada'; end if;
  for med in select * from jsonb_to_recordset(p_confirmacao->'retalhos') s(x numeric,y numeric,largura numeric,comprimento numeric) loop
    if med.x is null or med.y is null or med.largura is null or med.comprimento is null
      or med.x<0 or med.y<0 or med.largura<=0 or med.comprimento<=0
      or med.largura<>trunc(med.largura,2) or med.comprimento<>trunc(med.comprimento,2)
      or med.x+med.largura>r.largura or med.y+med.comprimento>r.comprimento
      or not exists(select 1 from jsonb_to_recordset(r.candidatos) c(x numeric,y numeric,largura numeric,comprimento numeric)
        where med.x>=c.x and med.y>=c.y and med.x+med.largura<=c.x+c.largura and med.y+med.comprimento<=c.y+c.comprimento)
      then raise exception 'Retalho fora da faixa externa confirmável ou medida inválida'; end if;
  end loop;
  if exists(select 1 from jsonb_array_elements(p_confirmacao->'retalhos') with ordinality as a(j,n)
    cross join jsonb_array_elements(p_confirmacao->'retalhos') with ordinality as b(j,n)
    where a.n<b.n and (a.j->>'x')::numeric < (b.j->>'x')::numeric+(b.j->>'largura')::numeric
      and (b.j->>'x')::numeric < (a.j->>'x')::numeric+(a.j->>'largura')::numeric
      and (a.j->>'y')::numeric < (b.j->>'y')::numeric+(b.j->>'comprimento')::numeric
      and (b.j->>'y')::numeric < (a.j->>'y')::numeric+(a.j->>'comprimento')::numeric) then
    raise exception 'Retalhos sobrepostos'; end if;
  perform set_config('metalcut.movimento_op','on',true);
  if r.origem='estoque' then
    update public.estoque_chapas set quantidade_reservada=quantidade_reservada-1,
      quantidade=quantidade+case when v_acao='liberar' then 1 else 0 end,updated_at=now()
      where id=r.estoque_id and created_by=p_user and quantidade_reservada>0;
    if not found then raise exception 'Reserva de estoque divergente; nenhuma baixa efetuada'; end if;
  end if;
  select orcamento_id into strict o from public.ordens_producao where id=p_op and user_id=p_user;
  if v_acao='corte' then
    insert into public.estoque_chapas(material,tipo_material,espessura,largura,comprimento,quantidade,tipo_registro,created_by,status,gerado_por_orcamento_id,x,y)
    select r.material,r.tipo_material,r.espessura,s.largura,s.comprimento,1,'retalho',p_user,'disponivel',o,0,0
    from jsonb_to_recordset(p_confirmacao->'retalhos') s(x numeric,y numeric,largura numeric,comprimento numeric);
  end if;
  v_estado:=case when v_acao='corte' then 'consumida' else 'liberada' end;
  update public.op_reserva_chapas set estado=v_estado,confirmacao=p_confirmacao,atualizado_em=now()
    where id=r.id returning * into r;
  perform set_config('metalcut.movimento_op','off',true);
  return to_jsonb(r);
end;
$$;

revoke all on function public.snapshot_reserva_op(uuid,uuid),public.aprovar_reserva_op(uuid,uuid,date,jsonb,jsonb),
 public.finalizar_chapa_op(uuid,uuid,uuid,jsonb) from public,anon,authenticated;
grant execute on function public.snapshot_reserva_op(uuid,uuid),public.aprovar_reserva_op(uuid,uuid,date,jsonb,jsonb),
 public.finalizar_chapa_op(uuid,uuid,uuid,jsonb) to service_role;
commit;
