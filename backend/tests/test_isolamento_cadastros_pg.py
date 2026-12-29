"""Segurança real no PostgreSQL local; toda a execução é revertida."""
import os,subprocess
from pathlib import Path
from uuid import uuid4
import pytest

@pytest.mark.skipif(os.getenv('METALCUT_ISOLAMENTO_PG_LOCAL')!='1',reason='Exige banco exclusivamente local.')
def test_dois_donos_rls_e_bootstrap_independente():
    a,b=[str(uuid4()) for _ in range(2)]
    cmd=['docker','exec','-i','supabase_db_metalcut_homologacao_local','psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1']
    status=subprocess.run(cmd+['-At','-c',"select to_regclass('public.cadastros_empresas') is not null"],capture_output=True,text=True,check=True).stdout.strip()
    migracao=''
    if status!='t':
        migracao=(Path(__file__).parents[1]/'sql/022_cadastros_por_conta.sql').read_text(encoding='utf-8').strip().removeprefix('begin;').removesuffix('commit;')
    sql=f'''begin;
    {migracao}
    insert into auth.users(id) values ('{a}'),('{b}');
    set local role service_role;
    select public.preparar_cadastros_da_conta('{a}');
    select public.preparar_cadastros_da_conta('{b}');
    do $t$
    declare n integer; id_a uuid;
    begin
      if has_function_privilege('authenticated','public.preparar_cadastros_da_conta(uuid)','EXECUTE') then raise exception 'Bootstrap exposto'; end if;
      select count(*) into n from public.custos_operacao where user_id='{a}';
      perform public.preparar_cadastros_da_conta('{a}');
      if n<>(select count(*) from public.custos_operacao where user_id='{a}') then raise exception 'Bootstrap duplicou registros'; end if;
      update public.custos_operacao set custo_hora=777 where user_id='{a}' and operacao='CORTE LASER';
      if (select custo_hora from public.custos_operacao where user_id='{b}' and operacao='CORTE LASER')=777 then raise exception 'Custos compartilhados'; end if;
      update public.configuracoes set empresa_nome='EMPRESA-A-SINTETICA',logo_base64='LOGO-A' where user_id='{a}';
      if exists(select 1 from public.configuracoes where user_id='{b}' and (empresa_nome='EMPRESA-A-SINTETICA' or logo_base64='LOGO-A' or usar_logo_legado)) then raise exception 'Marca de outra conta copiada'; end if;
      select id into id_a from public.materiais where user_id='{a}' limit 1;
      begin
        update public.materiais set user_id='{b}' where id=id_a;
        raise exception 'Transferência aceita';
      exception when insufficient_privilege then null;
      end;
    end $t$;
    reset role;
    set local role authenticated;
    select set_config('request.jwt.claim.sub','{a}',true);
    do $t$
    declare nome text; estrangeiros integer;
    begin
      foreach nome in array array['configuracoes','materiais','custos_operacao','impostos_estados','parametros_laser','medidas_chapas'] loop
        execute format('select count(*) from public.%I where user_id<>$1',nome) into estrangeiros using '{a}'::uuid;
        if estrangeiros<>0 then raise exception 'RLS expôs outra conta'; end if;
      end loop;
      if not exists(select 1 from public.configuracoes where empresa_nome='EMPRESA-A-SINTETICA') then raise exception 'Conta sem acesso próprio'; end if;
      begin
        update public.materiais set preco_kg=1 where user_id='{b}';
        raise exception 'Escrita direta aceita';
      exception when insufficient_privilege then null;
      end;
    end $t$;
    rollback;'''
    r=subprocess.run(cmd,input=sql,capture_output=True,text=True,encoding='utf-8',timeout=45)
    assert r.returncode==0,r.stderr
