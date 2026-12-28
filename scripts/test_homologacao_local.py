"""Testes do iniciador sem Docker, sem rede e sem credenciais reais."""
import json
import os
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch, Mock

import homologacao_local as h


class HomologacaoLocalTests(unittest.TestCase):
    def test_inicializador_reconhece_credencial_protegida(self):
        with tempfile.TemporaryDirectory() as pasta:
            work = Path(pasta)
            self.assertFalse(h.credencial_local_configurada(work))
            arquivo = work / 'openai_provider.json'
            arquivo.write_text(json.dumps({'api_key_dpapi':'blob-sintetico','modelo':'gpt-6.2-sol'}),encoding='utf-8')
            self.assertTrue(h.credencial_local_configurada(work))
            arquivo.write_text('{}',encoding='utf-8')
            self.assertFalse(h.credencial_local_configurada(work))

    def test_config_and_ports(self):
        cfg = tomllib.loads(h.CONFIG)
        self.assertEqual(cfg["project_id"], h.PROJECT)
        self.assertEqual(cfg["api"]["port"], 55321)
        self.assertFalse(cfg["auth"]["enable_signup"])
        self.assertFalse(cfg["db"]["seed"]["enabled"])
        self.assertEqual(cfg["auth"]["site_url"], h.FRONT_URL)

    def test_env_never_inherits_credentials(self):
        with patch.dict(os.environ, {
            "SUPABASE_URL": "https://production.example",
            "SUPABASE_SERVICE_KEY": "private", "OPENAI_API_KEY": "private",
            "NEXT_PUBLIC_API_URL": "https://production.example",
            "AGENTE_IA_CHAT_HABILITADO": "true", "DATABASE_URL": "remote",
            "PATH": "tools",
        }, clear=True):
            env = h.clean_env()
            self.assertEqual(env["PATH"], "tools")
            self.assertEqual(env["NO_PROXY"], "127.0.0.1,localhost")
            for k in ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "OPENAI_API_KEY",
                      "NEXT_PUBLIC_API_URL", "AGENTE_IA_CHAT_HABILITADO", "DATABASE_URL"]:
                self.assertNotIn(k, env)

    def test_rejects_production_dotenv(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for folder in ["backend", "frontend", "backend/sql"]:
                (root / folder).mkdir(exist_ok=True)
            (root / "backend/sql/001_initial_schema.sql").touch()
            (root / "backend/.env.example").touch()
            h.ensure_clean_checkout(root)
            (root / "frontend/.env.local").touch()
            with self.assertRaisesRegex(RuntimeError, "arquivo de ambiente"):
                h.ensure_clean_checkout(root)

    def test_exact_migrations_no_reset_or_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            h.sync_migrations(h.ROOT / "backend/sql", dest)
            files = sorted(dest.glob("*.sql"))
            self.assertGreaterEqual(len(files), 16)
            self.assertTrue(files[0].name.startswith("20260622000001_"))
            self.assertTrue(files[15].name.startswith("20260622000016_"))
            source = sorted((h.ROOT / "backend/sql").glob("[0-9][0-9][0-9]_*.sql"))
            for src, dst in zip(source, files, strict=True):
                self.assertEqual(src.read_bytes().replace(b"\r\n", b"\n"), dst.read_bytes())
            h.sync_migrations(h.ROOT / "backend/sql", dest)
            files[0].write_text("do not overwrite")
            with self.assertRaisesRegex(RuntimeError, "mudou"):
                h.sync_migrations(h.ROOT / "backend/sql", dest)
            self.assertEqual(files[0].read_text(), "do not overwrite")

    def test_refuses_incomplete_migrations(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "001_initial.sql").touch()
            with self.assertRaisesRegex(RuntimeError, "incompletas"):
                h.sync_migrations(root, root / "out")

    def test_status_must_be_local_and_keys_present(self):
        status = 'ANON_KEY="anon"\nAPI_URL="http://127.0.0.1:55321"\nSERVICE_ROLE_KEY="service"\n'
        self.assertEqual(h.parse_status(status), ("anon", "service"))
        with self.assertRaisesRegex(RuntimeError, "diferente"):
            h.parse_status(status.replace(h.SUPABASE_URL, "https://production.example"))
        with self.assertRaisesRegex(RuntimeError, "chaves"):
            h.parse_status(status.split("SERVICE_ROLE_KEY")[0])

    def test_request_never_contacts_remote(self):
        with patch.object(h.HTTP, "open") as op:
            with self.assertRaisesRegex(RuntimeError, "externa"):
                h.request("https://production.example/auth/v1/admin/users", token="secret")
            op.assert_not_called()
        self.assertIsNone(h.NoRedirect().redirect_request(None, None, 302, None, {}, "https://external.example"))

    def test_creates_user_only_if_not_existing(self):
        with patch.object(h.getpass, "getpass", side_effect=["local-password", "local-password"]), \
                patch.object(h, "request", side_effect=[{"users": []}, {"id": "local-user"}]) as req:
            self.assertEqual(h.prepare_user("local-service"), "local-password")
            self.assertEqual(req.call_args.kwargs["data"]["email"], h.EMAIL)
            self.assertTrue(req.call_args.kwargs["data"]["email_confirm"])
            self.assertTrue(req.call_args.args[0].startswith(h.SUPABASE_URL))
        with patch.object(h.getpass, "getpass", return_value="local-password"), \
                patch.object(h, "request", return_value={"users": [{"email": h.EMAIL}]}) as req:
            h.prepare_user("local-service")
            req.assert_called_once()

    def test_docker_remote_is_rejected_before_action(self):
        with patch.object(h, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "remoto"):
                h.check_local_docker("docker", Path("."), {"DOCKER_HOST": "tcp://Remote:2375"})
            run.assert_not_called()

    def test_docker_bindings_require_loopback(self):
        network = json.dumps([{"Containers": {"one": {}, "two": {}}}])
        kong = {"Name": "/supabase_kong_" + h.PROJECT, "NetworkSettings": {"Ports": {
            "8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "55321"}]}}}
        db = {"Name": "/supabase_db_" + h.PROJECT, "NetworkSettings": {"Ports": {
            "5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "55322"}]}}}
        with patch.object(h, "run", side_effect=[network, json.dumps([kong, db])]):
            h.verify_bindings("docker", Path("."), {})
        kong["NetworkSettings"]["Ports"]["8000/tcp"][0]["HostIp"] = "0.0.0.0"
        with patch.object(h, "run", side_effect=[network, json.dumps([kong, db])]):
            with self.assertRaisesRegex(RuntimeError, "fora de localhost"):
                h.verify_bindings("docker", Path("."), {})

    def test_docker_desktop_windows_wildcard_fallback(self):
        network = json.dumps([{"Containers": {"one": {}, "two": {}}}])
        kong = {
            "Name": "/supabase_kong_" + h.PROJECT,
            "HostConfig": {"PortBindings": {"8000/tcp": [{"HostIp": "", "HostPort": "55321"}]}},
            "NetworkSettings": {"Ports": {"8000/tcp": [
                {"HostIp": "0.0.0.0", "HostPort": "55321"},
                {"HostIp": "::", "HostPort": "55321"},
            ]}},
        }
        db = {
            "Name": "/supabase_db_" + h.PROJECT,
            "HostConfig": {"PortBindings": {"5432/tcp": [{"HostIp": "", "HostPort": "55322"}]}},
            "NetworkSettings": {"Ports": {"5432/tcp": [{"HostIp": "0.0.0.0", "HostPort": "55322"}]}},
        }
        with patch.object(h.os, "name", "nt"), patch.object(h, "run", side_effect=[network, json.dumps([kong, db])]):
            h.verify_bindings("docker", Path("."), {})
        with patch.object(h.os, "name", "posix"), patch.object(h, "run", side_effect=[network, json.dumps([kong, db])]):
            with self.assertRaisesRegex(RuntimeError, "fora de localhost"):
                h.verify_bindings("docker", Path("."), {})
        kong_bad_port = json.loads(json.dumps(kong))
        kong_bad_port["NetworkSettings"]["Ports"]["8000/tcp"][0]["HostPort"] = "9999"
        with patch.object(h.os, "name", "nt"), patch.object(h, "run", side_effect=[network, json.dumps([kong_bad_port, db])]):
            with self.assertRaisesRegex(RuntimeError, "fora de localhost"):
                h.verify_bindings("docker", Path("."), {})

    def test_install_manifest_hash_skips_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            marker, manifest = root / "marker", root / "manifest"
            manifest.write_text("v1")
            with patch.object(h, "run") as run:
                h.install_if_changed(marker, manifest, ["install"], root, {})
                h.install_if_changed(marker, manifest, ["install"], root, {})
                self.assertEqual(run.call_count, 1)
                manifest.write_text("v2")
                h.install_if_changed(marker, manifest, ["install"], root, {})
                self.assertEqual(run.call_count, 2)


if __name__ == "__main__":
    unittest.main()
