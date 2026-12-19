-- Homologar antes de aplicar. Não cria ordens retroativas.
begin;
-- Prazo operacional independente do prazo comercial da proposta.
alter table public.orcamentos add column if not exists prazo_op date;
create table public.ordens_producao (
  id uuid primary key default gen_random_uuid(),
  orcamento_id uuid not null unique references public.orcamentos(id) on delete restrict,
  user_id uuid not null references auth.users(id) on delete restrict,
  numero text not null unique,
  orcamento_numero text not null,
  cliente_nome text not null,
  prazo_entrega text not null,
  data_entrega date not null,
  status text not null default 'aguardando_conferencia' check (status in ('aguardando_conferencia')),
  itens jsonb not null check (jsonb_typeof(itens) = 'array' and jsonb_array_length(itens) > 0),
  pendencias jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);
alter table public.ordens_producao enable row level security;
revoke all on public.ordens_producao from public, anon, authenticated, service_role;
grant select, insert on public.ordens_producao to service_role;
create index ordens_producao_user_data_idx on public.ordens_producao(user_id, created_at desc);

create function public.gerar_op_na_aprovacao() returns trigger
language plpgsql security invoker set search_path = '' as $$
declare
  v_itens jsonb;
  v_pendencias jsonb;
begin
  if TG_OP = 'INSERT' then
    -- Uma aprovação tem de passar pela transição e pelo fluxo comercial.
    if new.status = 'aprovado' then
      raise exception 'Crie o orçamento como rascunho antes de aprovar.';
    end if;
    return new;
  end if;
  if old.status = 'aprovado' and new.status <> 'aprovado'
      and exists (select 1 from public.ordens_producao where orcamento_id = new.id) then
    raise exception 'OP existente: revisão ou cancelamento exige fluxo próprio.';
  end if;
  if new.status <> 'aprovado' or old.status = 'aprovado' then
    return new;
  end if;
  -- O backend é o único autorizado a aprovar; não usar ausência de prazo
  -- como brecha de RLS. O prazo nulo é o fluxo legado SEM OP, apenas para
  -- orçamentos que não exigem reserva comercial.
  if current_user <> 'service_role' then
    raise exception 'Aprovação exige o serviço de orçamento.';
  end if;
  if (
    exists (
      select 1 from jsonb_array_elements(
        case when jsonb_typeof(new.nesting_json)='array' then new.nesting_json else '[]'::jsonb end
      ) b
      where b->>'origem' in ('estoque','compra','cliente')
         or nullif(b->>'estoque_id','') is not null
         or b->>'origem_fluxo'='agente_ia'
         or b->>'modo_cobranca'='contorno_inteligente'
    )
    or exists (
      select 1 from public.orcamento_itens i where i.orcamento_id=new.id
        and to_jsonb(i)->'source_metadata'->>'origem'='agente_ia'
    )
  ) and current_setting('metalcut.movimento_op',true) is distinct from 'on' then
    raise exception 'Arranjo comercial exige aprovação com reserva de produção.';
  end if;
  if new.prazo_op is null and current_setting('metalcut.movimento_op',true) is distinct from 'on' then
    return new;
  end if;
  if old.status not in ('rascunho','pendente') then
    raise exception 'Somente orçamento rascunho ou pendente pode ser aprovado.';
  end if;
  if new.created_by is null then
    raise exception 'Orçamento sem responsável.';
  end if;
  if new.prazo_op is null or new.prazo_op < (now() at time zone 'America/Sao_Paulo')::date then
    raise exception 'Informe uma data de entrega válida para a OP.';
  end if;
  -- Evita aprovar orçamento vazio ou item sem quantidade válida.
  if not exists (select 1 from public.orcamento_itens where orcamento_id = new.id)
      or exists (select 1 from public.orcamento_itens where orcamento_id = new.id and quantidade <= 0) then
    raise exception 'Orçamento sem itens válidos.';
  end if;
  -- Snapshot técnico explícito: nunca copiar preços, custo/hora, margens ou impostos.
  select jsonb_agg(jsonb_build_object(
    'item_id', i.id,
    'descricao', i.descricao,
    'codigo', nullif(to_jsonb(i)->'source_metadata'->>'codigo',''),
    'revisao', nullif(to_jsonb(i)->'source_metadata'->>'revisao',''),
    'arquivo', nullif(to_jsonb(i)->'source_metadata'->>'arquivo',''),
    'quantidade', i.quantidade,
    'material', i.material,
    'tipo_material', i.tipo_material,
    'espessura_mm', i.espessura,
    'largura_mm', i.largura,
    'comprimento_mm', i.comprimento,
    'perimetro_mm', i.perimetro,
    'entradas_laser', i.num_entradas,
    'peso_unitario_kg', case when p.fisico_valido then (p.pesos->>'peso_fisico_unitario_kg')::numeric else i.peso_unitario end,
    'peso_total_kg', case when p.fisico_valido then (p.pesos->>'peso_fisico_total_kg')::numeric else i.peso_total end,
    'peso_origem', case when p.fisico_valido then 'estimativa_fisica_cadastro' else 'legado_nao_conferido' end,
    'chapa_l_mm', i.chapa_l,
    'chapa_c_mm', i.chapa_c,
    'qtd_chapas', i.qtd_chapas,
    'origem_material', to_jsonb(i)->>'origem_material',
    'tempo_corte_laser_min_registrado', i.tempo_corte_laser,
    'operacoes', coalesce((select jsonb_agg(jsonb_build_object(
      'nome', op.value->>'nome', 'tempo_min_registrado', op.value->'tempo_min'
    ) order by op.ord) from jsonb_array_elements(
      case when jsonb_typeof(i.operacoes)='array' then i.operacoes else '[]'::jsonb end
    ) with ordinality as op(value,ord)), '[]'::jsonb)
  ) order by i.created_at, i.id) into v_itens
  from public.orcamento_itens i
  cross join lateral (select to_jsonb(i)->'source_metadata'->'pesos' as pesos) m
  cross join lateral (select m.pesos,
    case when m.pesos->'versao'='1'::jsonb
      and jsonb_typeof(m.pesos->'peso_fisico_total_kg')='number'
      and jsonb_typeof(m.pesos->'peso_fisico_unitario_kg')='number'
      then (m.pesos->>'peso_fisico_unitario_kg')::numeric > 0
        and (m.pesos->>'peso_fisico_total_kg')::numeric > 0
      else false end as fisico_valido) p
  where i.orcamento_id=new.id;

  select coalesce(jsonb_agg(jsonb_build_object('item_id', j->>'item_id',
     'mensagem', 'Confirmar código, revisão ou desenho de fabricação ausente.')), '[]'::jsonb)
    into v_pendencias
  from jsonb_array_elements(v_itens) j
  where j->>'codigo' is null or j->>'revisao' is null or j->>'arquivo' is null;

  insert into public.ordens_producao (orcamento_id,user_id,numero,orcamento_numero,cliente_nome,prazo_entrega,data_entrega,itens,pendencias)
  values (new.id,new.created_by,'OP-' || new.numero,new.numero,new.cliente_nome,to_char(new.prazo_op,'DD/MM/YYYY'),new.prazo_op,v_itens,v_pendencias)
  on conflict (orcamento_id) do nothing;
  return new;
end;
$$;
revoke all on function public.gerar_op_na_aprovacao() from public, anon, authenticated;
grant execute on function public.gerar_op_na_aprovacao() to service_role;
create trigger impedir_insercao_aprovada
before insert on public.orcamentos
for each row execute function public.gerar_op_na_aprovacao();
create trigger gerar_op_na_aprovacao
after update of status on public.orcamentos
for each row when (old.status is distinct from new.status)
execute function public.gerar_op_na_aprovacao();
commit;
