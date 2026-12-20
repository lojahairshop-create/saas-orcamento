-- Aditiva; aplicar em homologação, após 013.
begin;
alter table public.orcamento_itens
  add column if not exists chapa_arranjada boolean not null default false,
  add column if not exists valor_pintura numeric(12,4) not null default 0,
  add column if not exists valor_final numeric(12,4) not null default 0,
  add column if not exists source_metadata jsonb;
create table public.agente_ia_criacoes (
  user_id uuid not null references auth.users(id) on delete cascade,
  chave uuid not null,
  payload_hash text not null check(length(payload_hash)=64),
  orcamento_id uuid references public.orcamentos(id) on delete set null,
  created_at timestamptz not null default now(),
  primary key(user_id,chave)
);
alter table public.agente_ia_criacoes enable row level security;
revoke all on public.agente_ia_criacoes from public,anon,authenticated,service_role;
grant select,insert on public.agente_ia_criacoes to service_role;

create function public.salvar_rascunho_agente(p_user_id uuid,p_chave uuid,p_hash text,p_cabecalho jsonb,p_itens jsonb)
returns uuid language plpgsql security invoker set search_path='' as $$
declare
  v_id uuid := (p_cabecalho->>'id')::uuid;
  v_anterior public.agente_ia_criacoes%rowtype;
begin
  if p_user_id is null or p_chave is null or p_hash is null or length(p_hash)<>64
     or v_id is null or (p_cabecalho->>'created_by')::uuid is distinct from p_user_id
     or p_cabecalho->>'status' is distinct from 'rascunho'
     or jsonb_typeof(p_itens) is distinct from 'array' then
    raise exception 'Solicitação inválida.';
  end if;
  if jsonb_array_length(p_itens) not between 1 and 50 then raise exception 'Itens inválidos.'; end if;
  if exists(select 1 from jsonb_array_elements(p_itens) j where (j->>'orcamento_id')::uuid is distinct from v_id
     or coalesce((j->>'quantidade')::int,0)<=0) then raise exception 'Itens inválidos.'; end if;
  perform pg_advisory_xact_lock(hashtextextended(p_user_id::text||':'||p_chave::text,0));
  select * into v_anterior from public.agente_ia_criacoes where user_id=p_user_id and chave=p_chave;
  if found then
    if v_anterior.payload_hash<>p_hash or v_anterior.orcamento_id is null then raise exception 'Solicitação já utilizada.'; end if;
    return v_anterior.orcamento_id;
  end if;
  insert into public.orcamentos (numero,status,nesting_json,cliente_nome,cliente_email,cliente_telefone,cliente_cnpj,cliente_endereco,cliente_cidade,cliente_estado,tipo_venda,ipi_rate,taxa_comissao,condicao_pagamento,prazo_entrega,frete,validade,observacoes,total_preco,total_nf,total_tributos,total_comissao,total_peso,total_custo_mp,total_fabricacao,created_by,id)
    select r.numero,r.status,r.nesting_json,r.cliente_nome,r.cliente_email,r.cliente_telefone,r.cliente_cnpj,r.cliente_endereco,r.cliente_cidade,r.cliente_estado,r.tipo_venda,r.ipi_rate,r.taxa_comissao,r.condicao_pagamento,r.prazo_entrega,r.frete,r.validade,r.observacoes,r.total_preco,r.total_nf,r.total_tributos,r.total_comissao,r.total_peso,r.total_custo_mp,r.total_fabricacao,r.created_by,r.id from jsonb_populate_record(null::public.orcamentos,p_cabecalho) r;
  insert into public.orcamento_itens (id,orcamento_id,descricao,material,tipo_material,espessura,largura,comprimento,perimetro,num_entradas,quantidade,chapa_l,chapa_c,preco_kg,margem_lucro,beneficiamento,chapa_arranjada,origem_material,vetor_svg,velocidade,peck,tempo_corte_laser,area,peso_unitario,peso_chapa,pecas_por_chapa,qtd_chapas,sobra,retalho,peso_total,custo_mp,total_fabricacao,custo_basico,valor_venda_sem_imp,preco_unitario_com_imp,preco_total,icms_valor,ipi_valor,pis_valor,cofins_valor,total_tributos,total_nf,comissao,operacoes,custo_extra,tempo_corte,preco_pintura_kg,valor_pintura,valor_final,observacoes,source_metadata)
    select r.id,r.orcamento_id,r.descricao,r.material,r.tipo_material,r.espessura,r.largura,r.comprimento,r.perimetro,r.num_entradas,r.quantidade,r.chapa_l,r.chapa_c,r.preco_kg,r.margem_lucro,r.beneficiamento,r.chapa_arranjada,r.origem_material,r.vetor_svg,r.velocidade,r.peck,r.tempo_corte_laser,r.area,r.peso_unitario,r.peso_chapa,r.pecas_por_chapa,r.qtd_chapas,r.sobra,r.retalho,r.peso_total,r.custo_mp,r.total_fabricacao,r.custo_basico,r.valor_venda_sem_imp,r.preco_unitario_com_imp,r.preco_total,r.icms_valor,r.ipi_valor,r.pis_valor,r.cofins_valor,r.total_tributos,r.total_nf,r.comissao,r.operacoes,r.custo_extra,r.tempo_corte,r.preco_pintura_kg,r.valor_pintura,r.valor_final,r.observacoes,r.source_metadata from jsonb_populate_recordset(null::public.orcamento_itens,p_itens) r;
  insert into public.agente_ia_criacoes(user_id,chave,payload_hash,orcamento_id) values(p_user_id,p_chave,p_hash,v_id);
  return v_id;
end;
$$;
revoke all on function public.salvar_rascunho_agente(uuid,uuid,text,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.salvar_rascunho_agente(uuid,uuid,text,jsonb,jsonb) to service_role;
commit;
