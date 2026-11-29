# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from helper import manage, server
from helper.platform_profile import profile_for_id
from tests.test_helper import request


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "private"
        self.args = manage.parser().parse_args([
            "--state-dir", str(self.directory), "--context", "host-test", "--namespace", "platform-test",
            "prepare", "--platform-host", "platform.example.test", "--provider-name", "lima-test",
            "--template-name", "lima-test-template", "--cpus", "2", "--memory-gib", "4",
            "--disk-gib", "40", "--max-nodes", "12", "--pool-nodes", "3"])
        self.which = patch.object(manage.shutil, "which", return_value="/usr/bin/true")
        self.which.start()
        self.addCleanup(self.which.stop)
        self.certificate = patch.object(manage, "certificate", return_value="PUBLIC TEST CERTIFICATE\n")
        self.certificate.start()
        self.addCleanup(self.certificate.stop)
        self.runner = patch.object(manage, "run", return_value=SimpleNamespace(stdout=b"Hostname does match certificate"))
        self.run = self.runner.start()
        self.addCleanup(self.runner.stop)
        profile_patch = patch.object(manage, "resolve_profile", return_value=profile_for_id("macos-arm64-vz"))
        self.resolve_profile = profile_patch.start()
        self.addCleanup(profile_patch.stop)
        self.systemd_dir = self.directory / "systemd-user"
        systemd_dir_patch = patch.object(manage, "systemd_user_directory", return_value=self.systemd_dir)
        systemd_dir_patch.start()
        self.addCleanup(systemd_dir_patch.stop)

    def prepare(self):
        with patch("builtins.print"):
            manage.prepare(self.args)
        return server.load_config(self.directory / "config.json")

    def test_preparation_renders_consistent_worker_and_pool_budgets(self):
        config = self.prepare()
        self.assertEqual(config["worker_size"], {"cpus": 2, "memory_gib": 4, "disk_gib": 40})
        self.assertEqual(config["platform_profile"], "macos-arm64-vz")
        provider = (self.directory / "node-provider.yaml").read_text()
        tenant = (self.directory / "tenant-template.yaml").read_text()
        self.assertEqual(config["platform"]["chart_version"], "0.37.4")
        self.assertIn("version: 0.37.4", tenant)
        self.assertIn("maxCapacity: 12", provider)
        self.assertIn('cpu: "2"', provider)
        self.assertIn("memory: 4Gi", provider)
        self.assertIn("lima-test-2cpu-4gi", provider)
        self.assertIn("kubernetes.io/arch: arm64", provider)
        self.assertIn("displayName: Lima (macOS Apple Silicon)", provider)
        self.assertIn("lima-test-2cpu-4gi", tenant)
        self.assertIn("values: [lima-test.lima-test-2cpu-4gi]", tenant)
        self.assertNotIn("values: [lima-test-2cpu-4gi]", tenant)
        self.assertNotIn("instance-type:", provider)
        self.assertIn('nodes: "3"', tenant)
        self.assertIn('cpu: "6"', tenant)
        self.assertIn("memory: 12Gi", tenant)
        self.assertNotIn("@@", provider + tenant)
        self.assertNotIn("__WORKER_", (self.directory / "node.tf").read_text())

    def test_explicit_chart_version_is_preserved_in_configuration_and_template(self):
        self.args.chart_version = "0.37.5"
        config = self.prepare()
        self.assertEqual(config["platform"]["chart_version"], "0.37.5")
        tenant = (self.directory / "tenant-template.yaml").read_text()
        self.assertIn("version: 0.37.5", tenant)
        self.assertNotIn("version: 0.37.4", tenant)

    def test_linux_profile_renders_qemu_architecture_and_requires_explicit_endpoint(self):
        self.resolve_profile.return_value = profile_for_id("linux-x86_64-qemu")
        self.args.api_url = "https://192.168.178.121:18443"
        config = self.prepare()
        provider = (self.directory / "node-provider.yaml").read_text()
        self.assertEqual(config["platform_profile"], "linux-x86_64-qemu")
        self.assertIn("displayName: Lima (Linux x86_64)", provider)
        self.assertIn("kubernetes.io/arch: amd64", provider)
        self.assertNotIn("kubernetes.io/arch: arm64", provider)
        self.assertFalse((self.directory / "launchagent.plist").exists())
        unit = Path(config["systemd_unit_path"])
        self.assertTrue(unit.is_file())
        self.assertEqual(stat.S_IMODE(unit.stat().st_mode), 0o600)
        contents = unit.read_text()
        self.assertIn("# vcluster-lima-helper-id: " + manage.helper_id(self.directory), contents)
        self.assertIn('"-m" "helper.server" "--config"', contents)
        self.assertIn('Environment="PATH=', contents)
        self.assertIn("UMask=0077", contents)
        self.assertIn("StandardOutput=append:", contents)

    def test_linux_profile_rejects_docker_desktop_default_endpoint(self):
        self.resolve_profile.return_value = profile_for_id("linux-x86_64-qemu")
        with self.assertRaisesRegex(ValueError, "requires --api-url"):
            self.prepare()

    def test_private_artifacts_and_credentials_survive_repeated_prepare(self):
        config = self.prepare()
        token = Path(config["token_file"]).read_text()
        self.prepare()
        self.assertEqual(Path(config["token_file"]).read_text(), token)
        for filename in ("api-token", "config.json", "credentials.json", "node-provider.yaml", "launchagent.plist"):
            self.assertEqual(stat.S_IMODE((self.directory / filename).stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        secret = json.loads((self.directory / "credentials.json").read_text())
        self.assertEqual(secret["metadata"]["namespace"], "platform-test")
        self.assertEqual(secret["metadata"]["labels"]["terraform.vcluster.com/provider"], "lima-test")
        self.assertNotIn(token.strip(), (self.directory / "node-provider.yaml").read_text())

    def test_preparation_rejects_changes_with_managed_workers(self):
        config = self.prepare()
        state = Path(config["state_dir"])
        state.mkdir()
        (state / "record.json").write_text(json.dumps(request()))
        self.args.memory_gib = 8
        with self.assertRaisesRegex(ValueError, "Managed workers exist"):
            self.prepare()

    def test_existing_resources_cannot_be_overwritten(self):
        with self.assertRaisesRegex(ValueError, "Refusing to overwrite"):
            manage.ensure_owner({"metadata": {"name": "existing"}}, self.directory)
        manage.ensure_owner({"metadata": {"labels": {"app.kubernetes.io/managed-by": manage.MANAGER},
                                          "annotations": {manage.OWNER: manage.helper_id(self.directory)}}}, self.directory)

    def test_installation_identity_resolves_directory_aliases(self):
        self.directory.mkdir()
        alias = Path(self.temp.name) / "alias"
        alias.symlink_to(self.directory, target_is_directory=True)
        self.assertEqual(manage.helper_id(alias), manage.helper_id(self.directory))

    def test_systemd_unit_removal_is_scoped_to_its_installation(self):
        unit_dir = self.directory / "systemd-user"
        unit = "vcluster-lima-nodeprovider-test.service"
        path = unit_dir / unit
        state = self.directory / "nodes"
        config = {"platform_profile": "linux-x86_64-qemu", "systemd_unit": unit,
                  "systemd_unit_path": str(path), "state_dir": str(state)}
        unit_dir.mkdir(parents=True)
        path.write_text("# vcluster-lima-helper-id: " + manage.helper_id(self.directory) + "\n")
        with patch.object(manage, "systemd_user_directory", return_value=unit_dir), \
             patch.object(manage, "run") as command:
            manage.remove_systemd_service(config)
        self.assertFalse(path.exists())
        self.assertEqual(command.call_args_list[0].args[0],
                         ["systemctl", "--user", "disable", "--now", unit])
        self.assertEqual(command.call_args_list[1].args[0], ["systemctl", "--user", "daemon-reload"])

    def test_systemd_unit_removal_refuses_unowned_file(self):
        unit_dir = self.directory / "systemd-user"
        unit = "vcluster-lima-nodeprovider-test.service"
        path = unit_dir / unit
        unit_dir.mkdir(parents=True)
        path.write_text("# another installation\n")
        config = {"platform_profile": "linux-x86_64-qemu", "systemd_unit": unit,
                  "systemd_unit_path": str(path), "state_dir": str(self.directory / "nodes")}
        with patch.object(manage, "systemd_user_directory", return_value=unit_dir), \
             patch.object(manage, "run") as command, \
             self.assertRaisesRegex(ValueError, "not owned by this installation"):
            manage.remove_systemd_service(config)
        self.assertTrue(path.exists())
        command.assert_not_called()

    def test_systemd_path_escapes_spaces_and_unit_specifiers(self):
        self.assertEqual(manage.systemd_path("/home/juan/lab files/100% ready"),
                         "/home/juan/lab\\x20files/100%%\\x20ready")

    def test_endpoint_rejects_credentials_paths_and_http(self):
        for value in ("http://helper.test", "https://user:password@helper.test", "https://helper.test/path", "https://helper.test?token=secret"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                manage.endpoint(value)

    def test_pool_limit_cannot_exceed_shared_limit(self):
        self.args.pool_nodes = 13
        with self.assertRaisesRegex(ValueError, "pool node limit"):
            self.prepare()

    def test_hostname_discovery_rejects_ambiguous_cli_configuration(self):
        path = Path(self.temp.name) / "cli.json"
        path.write_text(json.dumps({"platform": {"one": {"host": "https://first.example"}}}))
        self.assertEqual(manage.platform_hostname(path), "first.example")
        path.write_text(json.dumps({"platform": {"one": {"host": "first.example"}, "two": {"host": "second.example"}}}))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            manage.platform_hostname(path)

    def test_terraform_identity_uses_exposed_fields_and_safe_string_rendering(self):
        module = manage.render_terraform("https://localhost:18443", 'a "quoted" certificate\n', {"cpus": 1, "memory_gib": 2, "disk_gib": 30})
        self.assertNotIn("metadata.uid)", module)
        self.assertIn('${var.vcluster.namespace}/${var.vcluster.nodeClaim.metadata.name}', module)
        self.assertIn('a \\"quoted\\" certificate\\n', module)
        self.assertIn('ignore_changes_to = ["user_data"]', module)

    def test_failed_kubectl_lookup_is_not_treated_as_missing_resource(self):
        self.run.side_effect = RuntimeError("kubectl failed")
        with self.assertRaises(RuntimeError):
            manage.get_resource({"platform": {"context": "host-test"}}, "nodeprovider", "lima-test")

    def test_health_configuration_id_changes_with_worker_settings(self):
        config = self.prepare()
        previous = server.configuration_id(config)
        config["worker_size"]["cpus"] = 4
        self.assertNotEqual(previous, server.configuration_id(config))
