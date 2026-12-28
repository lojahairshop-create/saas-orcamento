"""Transação real local: falha intermediária, isolamento e conflito de versões."""
import json
import os
import subprocess
from uuid import uuid4
import pytest

@pytest.mark.skipif(os.getenv('METALCUT_EDICAO_PG_LOCAL')!='1', reason='Exige PostgreSQL local com migração021.')
def test_rpc_edicao_atomica_rollback_historico_e_posse():
    dono,outro,orc,id_item=[str(uuid4()) for _ in range(4)]
    sql=f'''begin;
    insert into auth.users(id) values ('{dono}'),('{outro}');
    insert into public.orcamentos(id,numero,cliente_nome,cliente_estado,created_by,ipi_rate,taxa_comissao)
      values ('{orc}','SYN-EDICAO-{orc}','Cliente sintético','SP','{dono}',0,0);
    insert into public.orcamento_itens (id,orcamento_id,descricao,material,espessura,largura,comprimento,perimetro,preco_kg,margem_lucro,velocidade,peck,tempo_corte_laser,area,peso_unitario,peso_chapa,pecas_por_chapa,qtd_chapas,sobra,retalho,peso_total,custo_mp,total_fabricacao,custo_basico,valor_venda_sem_imp,preco_unitario_com_imp,preco_total,icms_valor,ipi_valor,pis_valor,cofins_valor,total_tributos,total_nf,comissao)
      values ('{id_item}','{orc}','Peça original','AÇO CARBONO',1,100,100,400,10,0,1,1,1,1,1,1,1,1,0,0,1,100,20,120,120,120,120,0,0,0,0,0,120,0);
    set local role service_role;
    do $teste$
    declare versao timestamptz; base jsonb; itens jsonb; snapshot jsonb;
    begin
      select updated_at into versao from public.orcamentos where id='{orc}';
      select jsonb_agg(to_jsonb(i) order by created_at,id) into base from public.orcamento_itens i where orcamento_id='{orc}';
      if has_function_privilege('authenticated','public.salvar_edicao_orcamento(uuid,uuid,timestamptz,jsonb,jsonb,jsonb)','EXECUTE') then raise exception 'RPC exposta'; end if;
      begin
        perform public.salvar_edicao_orcamento('{orc}','{outro}',versao,base,'{{}}',null);
        raise exception 'Posse não validada';
      exception when insufficient_privilege then null;
      end;
      itens := jsonb_set(base,'{{0,descricao}}','"Peça alterada"');
      -- Segunda inserção falha depois de remover e reinserir o primeiro item.
      begin
        perform public.salvar_edicao_orcamento('{orc}','{dono}',versao,base,'{{"observacoes":"não gravar"}}',
          itens || jsonb_build_array(jsonb_set(jsonb_set(itens->0,'{{id}}',to_jsonb('{str(uuid4())}'::text)),'{{material}}','null')));
        raise exception 'Falha intermediária não detectada';
      exception when not_null_violation then null;
      end;
      if (select descricao from public.orcamento_itens where id='{id_item}') <> 'Peça original'
         or (select updated_at from public.orcamentos where id='{orc}') is distinct from versao
         or exists(select 1 from public.orcamento_revisoes where orcamento_id='{orc}') then
        raise exception 'Falha deixou gravação parcial';
      end if;
      perform public.salvar_edicao_orcamento('{orc}','{dono}',versao,base,'{{"observacoes":"salva"}}',itens);
      if (select descricao from public.orcamento_itens where id='{id_item}') <> 'Peça alterada' then raise exception 'Item não salvo'; end if;
      select r.itens into snapshot from public.orcamento_revisoes r where r.orcamento_id='{orc}';
      if snapshot->0->>'descricao' <> 'Peça original' then raise exception 'Revisão perdida'; end if;
      begin
        perform public.salvar_edicao_orcamento('{orc}','{dono}',versao,base,'{{"observacoes":"obsoleta"}}',null);
        raise exception 'Versão antiga aceita';
      exception when serialization_failure then null;
      end;
      if (select observacoes from public.orcamentos where id='{orc}') <> 'salva' then raise exception 'Sobrescrita indevida'; end if;
    end $teste$;
    -- Histórico também protegido quando acessado diretamente pelo cliente.
    reset role;
    set local role authenticated;
    select set_config('request.jwt.claim.sub','{outro}',true);
    do $teste$ begin
      if exists(select 1 from public.orcamento_revisoes where orcamento_id='{orc}') then raise exception 'Histórico exposto a outro dono'; end if;
    end $teste$;
    rollback;
    '''
    r=subprocess.run(['docker','exec','-i','supabase_db_metalcut_homologacao_local','psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1'],input=sql,capture_output=True,text=True,encoding='utf-8',timeout=45)
    assert r.returncode==0,r.stderr
