-- 017_op_direta_e_numero.sql
-- Permite gerar OP diretamente a partir dos itens do orçamento quando não houver
-- arranjo de chapas vinculado, permite ajustar o número do orçamento atomicamente
-- na aprovação e inclui dimensões de exibição/observações técnicas na OP (sem valores).
begin;

create or replace function public.gerar_op_na_aprovacao() returns trigger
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
    'dimensao_exibicao', nullif(btrim(coalesce(to_jsonb(i)->'source_metadata'->>'dimensao_exibicao','')),''),
    'observacoes', nullif(btrim(coalesce(i.observacoes,'')),''),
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

-- Aprovação com geração direta de OP para orçamentos sem arranjo de chapas vinculado
-- (ex.: orçamentos gerados pelo chat de IA ou modo clássico sem nesting comercial).
-- Não movimenta estoque e garante atomicidade de número + status + OP.
create or replace function public.aprovar_op_direta(
  p_orcamento uuid,
  p_user uuid,
  p_prazo date,
  p_numero text default null
) returns uuid
language plpgsql security invoker set search_path = '' as $$
declare
  v_o public.orcamentos%rowtype;
  v_op uuid;
  v_numero text;
begin
  select * into v_o from public.orcamentos where id = p_orcamento and created_by = p_user for update;
  if not found then
    raise exception 'Orçamento não encontrado';
  end if;

  v_numero := nullif(btrim(coalesce(p_numero, '')), '');
  if v_numero is not null and length(v_numero) > 80 then
    raise exception 'Número do orçamento muito longo (máximo 80 caracteres).';
  end if;

  if v_o.status = 'aprovado' then
    select id into v_op from public.ordens_producao where orcamento_id = p_orcamento and user_id = p_user;
    if v_op is not null
       and not exists (select 1 from public.op_reserva_chapas where op_id = v_op)
       and v_o.prazo_op = p_prazo
       and (v_numero is null or v_o.numero = v_numero) then
      return v_op;
    end if;
    raise exception 'Orçamento já aprovado com outro plano ou prazo';
  end if;

  if v_o.status not in ('rascunho', 'pendente') then
    raise exception 'Somente orçamento rascunho ou pendente pode ser aprovado';
  end if;

  if jsonb_typeof(v_o.nesting_json) = 'array' and jsonb_array_length(v_o.nesting_json) > 0 then
    raise exception 'Orçamento possui arranjo comercial; informe o plano de reserva de chapas.';
  end if;

  if exists (select 1 from public.estoque_chapas where orcamento_id = p_orcamento or gerado_por_orcamento_id = p_orcamento) then
    raise exception 'Orçamento possui movimentação legada; conferir antes de aprovar';
  end if;

  if v_numero is not null and v_numero is distinct from v_o.numero then
    if exists (select 1 from public.orcamentos where numero = v_numero and id <> p_orcamento)
       or exists (select 1 from public.ordens_producao where numero = 'OP-' || v_numero and orcamento_id <> p_orcamento) then
      raise exception 'Já existe um orçamento ou ordem de produção com o número %.', v_numero using errcode = '23505';
    end if;
  end if;

  perform set_config('metalcut.movimento_op', 'on', true);
  update public.orcamentos
     set status = 'aprovado',
         prazo_op = p_prazo,
         numero = coalesce(v_numero, numero),
         updated_at = now()
   where id = p_orcamento;

  select id into strict v_op from public.ordens_producao where orcamento_id = p_orcamento and user_id = p_user;
  perform set_config('metalcut.movimento_op', 'off', true);
  return v_op;
end;
$$;

-- Aprovação com reserva de chapas + alteração atômica do número do orçamento
-- (rollback integral caso a reserva de chapas falhe).
create or replace function public.aprovar_reserva_op_numero(
  p_orcamento uuid,
  p_user uuid,
  p_prazo date,
  p_snapshot jsonb,
  p_chapas jsonb,
  p_numero text
) returns uuid
language plpgsql security invoker set search_path = '' as $$
declare
  v_o public.orcamentos%rowtype;
  v_numero text;
begin
  select * into v_o from public.orcamentos where id = p_orcamento and created_by = p_user for update;
  if not found then
    raise exception 'Orçamento não encontrado';
  end if;

  v_numero := nullif(btrim(coalesce(p_numero, '')), '');
  if v_numero is not null and length(v_numero) > 80 then
    raise exception 'Número do orçamento muito longo (máximo 80 caracteres).';
  end if;

  if v_o.status = 'aprovado' and v_numero is not null and v_numero is distinct from v_o.numero then
    raise exception 'Orçamento já aprovado com outro número';
  end if;

  if v_o.status in ('rascunho', 'pendente') and v_numero is not null and v_numero is distinct from v_o.numero then
    if exists (select 1 from public.orcamentos where numero = v_numero and id <> p_orcamento)
       or exists (select 1 from public.ordens_producao where numero = 'OP-' || v_numero and orcamento_id <> p_orcamento) then
      raise exception 'Já existe um orçamento ou ordem de produção com o número %.', v_numero using errcode = '23505';
    end if;
    update public.orcamentos
       set numero = v_numero,
           updated_at = now()
     where id = p_orcamento;
  end if;

  return public.aprovar_reserva_op(p_orcamento, p_user, p_prazo, p_snapshot, p_chapas);
end;
$$;

revoke all on function public.aprovar_op_direta(uuid, uuid, date, text),
  public.aprovar_reserva_op_numero(uuid, uuid, date, jsonb, jsonb, text)
  from public, anon, authenticated;
grant execute on function public.aprovar_op_direta(uuid, uuid, date, text),
  public.aprovar_reserva_op_numero(uuid, uuid, date, jsonb, jsonb, text)
  to service_role;

commit;
