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

    def test_external_state_directory_environment_default_and_cli_precedence(self):
        external = Path(self.temp.name) / "persistent provider state"
        with patch.dict("os.environ", {"VCLUSTER_LIMA_STATE_DIR": str(external)}):
            args = manage.parser().parse_args(["status"])
            self.assertEqual(args.state_dir, external)
            explicit = Path(self.temp.name) / "explicit-state"
            args = manage.parser().parse_args(["--state-dir", str(explicit), "status"])
            self.assertEqual(args.state_dir, explicit)

    def test_empty_state_directory_environment_keeps_checkout_default(self):
        with patch.dict("os.environ", {"VCLUSTER_LIMA_STATE_DIR": ""}):
            args = manage.parser().parse_args(["status"])
        self.assertEqual(args.state_dir, manage.ROOT / ".local")

    def test_prerequisite_check_reports_supported_local_and_cluster_dependencies(self):
        with patch.object(manage, "resolve_profile", return_value=profile_for_id("linux-x86_64-qemu")), \
             patch.object(manage.shutil, "which", return_value="/usr/bin/tool"), \
             patch.object(manage, "kubernetes_current_context", return_value="host-cluster"), \
             patch.object(manage, "platform_hostname", return_value="platform.example.test"), \
             patch.object(manage, "run", return_value=SimpleNamespace(stdout=b"")), \
             patch("builtins.print") as output:
            manage.check_prerequisites(None)
        rendered = " ".join(str(call) for call in output.call_args_list)
        self.assertIn("linux-x86_64-qemu", rendered)
        self.assertIn("host-cluster", rendered)
        self.assertIn("platform.example.test", rendered)
        self.assertIn("during deploy", rendered)

    def test_prerequisite_check_fails_clearly_for_missing_dependencies(self):
        with patch.object(manage, "resolve_profile", side_effect=ValueError("KVM is missing")), \
             patch.object(manage.shutil, "which", return_value=None), \
             patch("builtins.print") as output, \
             self.assertRaises(SystemExit) as error:
            manage.check_prerequisites(None)
        self.assertEqual(error.exception.code, 1)
        rendered = " ".join(str(call) for call in output.call_args_list)
        self.assertIn("KVM is missing", rendered)
        self.assertIn("Lima is not available", rendered)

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

    def test_macos_rejects_lima_home_that_exceeds_socket_path_limit(self):
        self.args.lima_home = Path("/tmp") / ("l" * 90)
        with patch("builtins.print"), self.assertRaisesRegex(ValueError, "--lima-home is too long"):
            manage.prepare(self.args)
        self.assertFalse((self.directory / "config.json").exists())

    def test_macos_accepts_short_lima_home(self):
        self.args.lima_home = Path("/tmp/vcluster-lima-test")
        config = self.prepare()
        self.assertEqual(config["lima_home"], str(self.args.lima_home.resolve()))

    def test_explicit_chart_version_is_preserved_in_configuration_and_template(self):
        self.args.chart_version = "0.37.5"
        config = self.prepare()
        self.assertEqual(config["platform"]["chart_version"], "0.37.5")
        tenant = (self.directory / "tenant-template.yaml").read_text()
        self.assertIn("version: 0.37.5", tenant)
        self.assertNotIn("version: 0.37.4", tenant)

    def test_linux_profile_auto_discovers_helper_endpoint(self):
        self.resolve_profile.return_value = profile_for_id("linux-x86_64-qemu")
        with patch.object(manage, "discover_api_url", return_value="https://192.168.178.121:18443") as discover:
            config = self.prepare()
        discover.assert_called_once_with("host-test", 18443)
        self.assertEqual(config["api_url"], "https://192.168.178.121:18443")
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
        self.assertIn("KillMode=process", contents)
        self.assertIn("UMask=0077", contents)
        self.assertIn("StandardOutput=append:", contents)

    def test_linux_setup_uses_the_current_kubectl_context_by_default(self):
        self.resolve_profile.return_value = profile_for_id("linux-x86_64-qemu")
        self.args.context = None
        with patch.object(manage, "kubernetes_current_context", return_value="ubuntu-k3s") as current, \
             patch.object(manage, "discover_api_url", return_value="https://192.168.178.121:18443") as discover:
            config = self.prepare()
        current.assert_called_once_with()
        discover.assert_called_once_with("ubuntu-k3s", 18443)
        self.assertEqual(config["platform"]["context"], "ubuntu-k3s")

    def test_current_kubectl_context_requires_a_selected_context(self):
        self.run.return_value = SimpleNamespace(stdout=b"  \n")
        with self.assertRaisesRegex(ValueError, "no current context"):
            manage.kubernetes_current_context()

    def test_explicit_api_url_overrides_linux_endpoint_discovery(self):
        self.resolve_profile.return_value = profile_for_id("linux-x86_64-qemu")
        self.args.api_url = "https://helper.lab.example:19443"
        with patch.object(manage, "discover_api_url") as discover:
            config = self.prepare()
        self.assertEqual(config["api_url"], "https://helper.lab.example:19443")
        discover.assert_not_called()

    def test_endpoint_discovery_uses_the_unique_ipv4_node_internal_address(self):
        self.run.return_value = SimpleNamespace(stdout=json.dumps({"items": [
            {"status": {"addresses": [
                {"type": "Hostname", "address": "lab-host"},
                {"type": "InternalIP", "address": "2001:db8::121"},
                {"type": "InternalIP", "address": "192.168.178.121"},
            ]}},
        ]}).encode())
        self.assertEqual(manage.discover_api_url("host-test", 18443), "https://192.168.178.121:18443")
        self.assertEqual(self.run.call_args.args[0], ["kubectl", "--context", "host-test", "get", "nodes", "-o", "json"])

    def test_endpoint_discovery_rejects_ambiguous_or_missing_node_addresses(self):
        cases = (
            ([{"status": {"addresses": [{"type": "InternalIP", "address": "192.168.1.10"}]}},
              {"status": {"addresses": [{"type": "InternalIP", "address": "192.168.1.11"}]}}], "multiple node InternalIP"),
            ([{"status": {"addresses": [{"type": "Hostname", "address": "lab-host"}]}}], "No routable IPv4 Kubernetes node InternalIP"),
            ([{"status": {"addresses": [{"type": "InternalIP", "address": "127.0.0.1"}]}}], "No routable IPv4 Kubernetes node InternalIP"),
            ([{"status": {"addresses": [{"type": "InternalIP", "address": "not-an-ip"}]}}], "invalid node addresses"),
        )
        for nodes, message in cases:
            self.run.return_value = SimpleNamespace(stdout=json.dumps({"items": nodes}).encode())
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                manage.discover_api_url("host-test", 18443)

    def test_endpoint_discovery_failure_suggests_explicit_override(self):
        self.run.side_effect = RuntimeError("kubectl failed")
        with self.assertRaisesRegex(ValueError, "verify kubectl access or provide --api-url"):
            manage.discover_api_url("host-test", 18443)

    def test_linux_check_probes_the_configured_endpoint_from_platform(self):
        self.resolve_profile.return_value = profile_for_id("linux-x86_64-qemu")
        self.args.api_url = "https://192.168.178.121:18443"
        config = self.prepare()
        Path(config["cert_file"]).write_text("PUBLIC TEST CERTIFICATE\n")
        token = Path(config["token_file"]).read_text().strip()
        self.run.reset_mock()
        self.run.return_value = SimpleNamespace(
            stdout=json.dumps({"config_id": server.configuration_id(config)}).encode()
        )
        with patch.object(manage, "health", return_value={"status": "ok"}), patch("builtins.print"):
            manage.check(self.args)
        self.run.assert_called_once()
        command = self.run.call_args.args[0]
        self.assertIn("exec", command)
        self.assertIn("--cacert", command[-1])
        self.assertIn((config["api_url"] + "/healthz").encode(), self.run.call_args.kwargs["input"])
        self.assertIn(token.encode(), self.run.call_args.kwargs["input"])
        self.assertNotIn(token, " ".join(command))

    def test_linux_check_reports_remote_probe_failure_without_secrets(self):
        self.resolve_profile.return_value = profile_for_id("linux-x86_64-qemu")
        self.args.api_url = "https://192.168.178.121:18443"
        config = self.prepare()
        Path(config["cert_file"]).write_text("PUBLIC TEST CERTIFICATE\n")
        token = Path(config["token_file"]).read_text().strip()
        with patch.object(manage, "health", return_value={"status": "ok"}), \
             patch.object(manage, "run", side_effect=RuntimeError("kubectl failed")), \
             patch("builtins.print"), \
             self.assertRaisesRegex(RuntimeError, "Platform connectivity probe failed") as caught:
            manage.check(self.args)
        message = str(caught.exception)
        self.assertIn("platform-test/loft", message)
        self.assertIn("host-test", message)
        self.assertIn(config["api_url"], message)
        self.assertIn("curl/base64/mktemp", message)
        self.assertNotIn(token, message)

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

    def test_release_upgrade_rewrites_systemd_service_to_selected_version(self):
        version_root = Path(self.temp.name) / "versions" / "v0.1.0-rc.3"
        directory = Path(self.temp.name) / "persistent-state"
        unit = "vcluster-lima-nodeprovider-upgrade-test.service"
        unit_path = self.systemd_dir / unit
        config = {"platform_profile": "linux-x86_64-qemu", "systemd_unit": unit,
                  "systemd_unit_path": str(unit_path), "state_dir": str(directory / "nodes"),
                  "service_label": "com.github.test.lima"}
        version_root.mkdir(parents=True)
        directory.mkdir()
        with patch.object(manage, "ROOT", version_root.resolve()), \
             patch.object(manage, "run") as command, \
             patch.object(manage.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
            manage.activate_updated_service(config, directory)
        unit_text = unit_path.read_text()
        self.assertIn("WorkingDirectory=" + manage.systemd_path(version_root.resolve()), unit_text)
        self.assertIn(str(directory / "config.json"), unit_text)
        self.assertEqual([call.args[0] for call in command.call_args_list], [
            ["systemctl", "--user", "daemon-reload"],
            ["systemctl", "--user", "restart", unit],
        ])

    def test_launchd_upgrade_waits_for_old_agent_to_unload(self):
        directory = Path(self.temp.name) / "state"
        directory.mkdir()
        config = {"platform_profile": "macos-arm64-vz", "service_label": "com.test.lima",
                  "platform_hosts": [], "systemd_unit_path": ""}
        responses = [SimpleNamespace(returncode=0), SimpleNamespace(returncode=0),
                     SimpleNamespace(returncode=1)]
        with patch.object(manage, "subprocess") as subprocess, \
             patch.object(manage, "run") as command:
            subprocess.run.side_effect = responses
            manage.activate_updated_service(config, directory)
        self.assertEqual(subprocess.run.call_count, 3)
        self.assertEqual([call.args[0][1] for call in command.call_args_list], ["bootout", "bootstrap"])

    def test_upgrade_preserves_credentials_and_ownership_record(self):
        directory = Path(self.temp.name) / "persistent-state"
        nodes = directory / "nodes"
        nodes.mkdir(parents=True)
        config = {"state_dir": str(nodes)}
        token = directory / "api-token"
        token.write_text("private-test-token\n")
        record = nodes / ("a" * 24 + ".json")
        record.write_text(json.dumps(request()))
        install_root = Path(self.temp.name) / "installed"
        version_root = install_root / "versions" / "v0.1.0-rc.3"
        version_root.mkdir(parents=True)
        (install_root / "current").symlink_to(version_root, target_is_directory=True)
        args = manage.parser().parse_args(["--state-dir", str(directory), "upgrade"])
        with patch.object(manage, "ROOT", version_root.resolve()), \
             patch.dict("os.environ", {"VCLUSTER_LIMA_INSTALL_ROOT": str(install_root)}), \
             patch.object(manage, "configuration", return_value=config), \
             patch.object(manage, "activate_updated_service") as activate, \
             patch.object(manage, "start") as start, patch.object(manage, "check") as check, \
             patch("builtins.print"):
            manage.upgrade(args)
        activate.assert_called_once_with(config, directory.resolve())
        start.assert_called_once_with(args)
        check.assert_called_once_with(args)
        self.assertEqual(token.read_text(), "private-test-token\n")
        self.assertEqual(record.read_text(), json.dumps(request()))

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
