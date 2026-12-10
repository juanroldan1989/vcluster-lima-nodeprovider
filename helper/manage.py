# SPDX-License-Identifier: Apache-2.0
"""Prepare and deploy the local Lima NodeProvider without printing credentials."""
import argparse
import base64
from datetime import datetime, timezone
import errno
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import textwrap
import time
import urllib.error
from urllib.parse import urlparse

from helper.server import APIError, Lima, configuration_id, load_config
from helper.platform_profile import resolve_profile, profile_for_id

ROOT = Path(__file__).resolve().parents[1]
MANAGER = "vcluster-lima-nodeprovider"
OWNER = "lima.automatalife.com/helper-id"
# Platform must reach the TLS/authenticated helper from the host cluster.
DEFAULT_LISTEN_HOST = "0.0.0.0"  # nosec B104
WILDCARD_HOSTS = (DEFAULT_LISTEN_HOST, "::")
STARTUP_TIMEOUT = 30
MACOS_LIMA_SOCKET_PATH_LIMIT = 104


def run(command, **kwargs):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
    if result.returncode:
        # A subprocess or Kubernetes error can contain a credential-bearing body.
        raise RuntimeError(f"{Path(command[0]).name} failed (exit {result.returncode}); inspect the operation privately")
    return result


def write_private(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(content)


def systemd_user_directory():
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")).expanduser()
    return config_home / "systemd" / "user"


def systemd_quote(value):
    value = str(value)
    if "\n" in value or "\r" in value:
        raise ValueError("Systemd unit arguments cannot contain newlines")
    value = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return '"' + value + '"'


def systemd_path(value):
    value = str(value)
    if "\n" in value or "\r" in value:
        raise ValueError("Systemd unit paths cannot contain newlines")
    return (value.replace("%", "%%").replace("\\", "\\x5c").replace(" ", "\\x20")
            .replace("\t", "\\x09").replace('"', "\\x22").replace("'", "\\x27"))


def systemd_unit_contents(config, directory):
    marker = "# vcluster-lima-helper-id: " + helper_id(directory)
    command = [sys.executable, "-m", "helper.server", "--config", str(directory / "config.json")]
    return "\n".join((
        marker,
        "[Unit]",
        "Description=vCluster Lima NodeProvider helper",
        "After=network.target",
        "",
        "[Service]",
        "Type=simple",
        "WorkingDirectory=" + systemd_path(ROOT),
        "Environment=" + systemd_quote("PATH=" + os.environ.get("PATH", "")),
        "ExecStart=" + " ".join(systemd_quote(part) for part in command),
        "Restart=on-failure",
        "RestartSec=2",
        # Lima starts its own long-lived hostagent/QEMU children. A service
        # restart must restart only the API process, not stop owned workers.
        "KillMode=process",
        "UMask=0077",
        "StandardOutput=append:" + systemd_path(directory / "helper.log"),
        "StandardError=append:" + systemd_path(directory / "helper.err"),
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ))


def write_systemd_unit(config, directory):
    path = Path(config["systemd_unit_path"])
    marker = "# vcluster-lima-helper-id: " + helper_id(directory)
    if path.is_symlink():
        raise ValueError("Refusing to overwrite a symlink at the generated systemd unit path")
    if path.exists() and marker not in path.read_text():
        raise ValueError("Refusing to overwrite an existing systemd unit not owned by this installation")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private(path, systemd_unit_contents(config, directory))


def write_launchagent(config, directory):
    plist = {
        "Label": config["service_label"],
        "ProgramArguments": [sys.executable, "-m", "helper.server", "--config", str(directory / "config.json")],
        "WorkingDirectory": str(ROOT), "RunAtLoad": True, "KeepAlive": True,
        "StandardOutPath": str(directory / "helper.log"),
        "StandardErrorPath": str(directory / "helper.err"),
    }
    write_private(directory / "launchagent.plist", plistlib.dumps(plist).decode())


def platform_hostname(path=None):
    path = path or Path.home() / ".vcluster/config.json"
    if not path.exists():
        raise ValueError("Log the vCluster CLI into Platform or pass --platform-host")
    hosts = set()

    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "host" and isinstance(item, str):
                    hostname = urlparse(item if "://" in item else "https://" + item).hostname
                    if hostname:
                        hosts.add(hostname)
                else:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(json.loads(path.read_text()).get("platform", {}))
    if len(hosts) != 1:
        raise ValueError("Platform hostname is missing or ambiguous; pass --platform-host")
    return hosts.pop()


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Value must be a positive integer")
    return number


def name(value, maximum=63):
    if len(value) > maximum or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", value):
        raise ValueError("Resource names must be lowercase DNS labels within the supported length")
    return value


def endpoint(value):
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("--api-url must be an HTTPS origin without credentials or a path")
    # Accessing port also rejects malformed/out-of-range values.
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("Invalid helper API port")
    return value.rstrip("/")


def discover_api_url(context, port):
    """Use a single Kubernetes node's InternalIP as this host's helper address."""
    try:
        result = run(["kubectl", "--context", context, "get", "nodes", "-o", "json"])
    except RuntimeError:
        raise ValueError(
            "Could not discover the Linux helper address from Kubernetes context " + context +
            "; verify kubectl access or provide --api-url explicitly"
        ) from None
    try:
        nodes = json.loads(result.stdout).get("items", [])
        addresses = set()
        for node in nodes:
            for address in node.get("status", {}).get("addresses", []):
                if address.get("type") != "InternalIP":
                    continue
                parsed = ipaddress.ip_address(address["address"])
                if parsed.version != 4:
                    continue
                if not any((parsed.is_loopback, parsed.is_link_local, parsed.is_unspecified,
                            parsed.is_multicast, parsed.is_reserved)):
                    addresses.add(str(parsed))
    except (ValueError, TypeError, AttributeError, KeyError):
        raise ValueError(
            "Kubernetes returned invalid node addresses for context " + context +
            "; provide --api-url explicitly"
        ) from None
    if not addresses:
        raise ValueError(
            "No routable IPv4 Kubernetes node InternalIP was found in context " + context +
            "; provide --api-url explicitly"
        )
    if len(addresses) != 1:
        raise ValueError(
            "Kubernetes context " + context + " has multiple node InternalIP addresses; "
            "automatic Linux helper discovery requires one local host address. Provide --api-url explicitly."
        )
    return endpoint("https://" + next(iter(addresses)) + ":" + str(port))


def kubernetes_current_context():
    """Return kubectl's selected context without changing the user's kubeconfig."""
    try:
        result = run(["kubectl", "config", "current-context"])
    except RuntimeError:
        raise ValueError("Could not determine the current kubectl context; pass --context explicitly") from None
    context = result.stdout.decode().strip()
    if not context:
        raise ValueError("kubectl has no current context; select one or pass --context explicitly")
    return context


def local_directory(args):
    directory = args.state_dir.expanduser().resolve()
    if directory == ROOT or (ROOT in directory.parents and ROOT / ".local" not in (directory, *directory.parents)):
        raise ValueError("Use .local/ for generated files inside the repository, or choose a directory outside it")
    return directory


def validate_lima_home(path, profile):
    if path is None:
        return None
    resolved = Path(path).expanduser().resolve()
    if profile["host_os"] == "macos":
        # Lima puts a PID-suffixed SSH Unix socket under <LIMA_HOME>/<VM name>.
        # The provider's longest VM name is `vclima-` plus a 24-character ID.
        socket_path = resolved / ("vclima-" + "0" * 24) / ("ssh.sock." + "0" * 15)
        if len(os.fsencode(socket_path)) >= MACOS_LIMA_SOCKET_PATH_LIMIT:
            raise ValueError(
                "--lima-home is too long for Lima's macOS Unix-domain socket path; "
                "choose a shorter directory"
            )
    return resolved


def default_state_dir():
    configured = os.environ.get("VCLUSTER_LIMA_STATE_DIR")
    return Path(configured).expanduser() if configured else ROOT / ".local"


def helper_id(directory):
    return hashlib.sha256(str(Path(directory).resolve()).encode()).hexdigest()[:16]


def render_terraform(api_url, certificate, worker_size):
    source = (ROOT / "terraform/node/main.tf.tmpl").read_text()
    replacements = {
        '"__LIMA_API_URL__"': json.dumps(endpoint(api_url)),
        '"__LIMA_CA_PEM__"': json.dumps(certificate),
        "__WORKER_CPUS__": str(worker_size["cpus"]),
        "__WORKER_MEMORY_GIB__": str(worker_size["memory_gib"]),
        "__WORKER_DISK_GIB__": str(worker_size["disk_gib"]),
    }
    for old, new in replacements.items():
        source = source.replace(old, new)
    return source


def render_manifests(config, directory, certificate):
    platform = config["platform"]
    worker = config["worker_size"]
    profile = profile_for_id(config.get("platform_profile"))
    pool_nodes = config["pool_nodes"]
    node_type = name(f'{platform["provider"]}-{worker["cpus"]}cpu-{worker["memory_gib"]}gi')
    module = render_terraform(config["api_url"], certificate, worker)
    replacements = {
        "PROVIDER_NAME": platform["provider"], "TEMPLATE_NAME": platform["template"],
        "NODE_TYPE": node_type, "NODE_TYPE_REFERENCE": platform["provider"] + "." + node_type,
        "PLATFORM_LABEL": profile["platform_label"], "NODE_DISPLAY_NAME": profile["node_display_name"],
        "KUBERNETES_ARCH": profile["kubernetes_arch"],
        "HELPER_ID": helper_id(directory),
        "CPUS": worker["cpus"], "MEMORY_GIB": worker["memory_gib"],
        "MAX_NODES": config["max_nodes"], "POOL_NODES": pool_nodes,
        "POOL_CPUS": pool_nodes * worker["cpus"], "POOL_MEMORY_GIB": pool_nodes * worker["memory_gib"],
        "CHART_VERSION": platform["chart_version"], "POD_CIDR": config["pod_cidr"],
        "SERVICE_CIDR": config["service_cidr"], "TERRAFORM_INLINE": textwrap.indent(module.rstrip(), " " * 8),
    }
    rendered = {}
    for filename in ("node-provider.yaml", "tenant-template.yaml"):
        source = (ROOT / "platform" / (filename + ".tmpl")).read_text()
        for key, value in replacements.items():
            source = source.replace("@@" + key + "@@", str(value))
        if re.search(r"@@[A-Z_]+@@", source):
            raise ValueError("Unresolved manifest placeholder")
        rendered[filename] = source
    return module, rendered


def certificate(directory, api_url, listen_host):
    cert, key = directory / "server.crt", directory / "server.key"
    if cert.exists() != key.exists():
        raise ValueError("Certificate/key pair is incomplete; reconcile it before preparation")
    if cert.exists():
        run(["openssl", "x509", "-in", str(cert), "-checkend", "0", "-noout"])
        return cert.read_text()
    names = {"localhost", "host.docker.internal", "127.0.0.1", urlparse(api_url).hostname}
    if listen_host not in WILDCARD_HOSTS:
        names.add(listen_host)
    entries = []
    for host in sorted(names):
        try:
            ipaddress.ip_address(host)
            entries.append("IP:" + host)
        except ValueError:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
                raise ValueError("Invalid certificate hostname") from None
            entries.append("DNS:" + host)
    openssl = """[req]
distinguished_name = subject
x509_extensions = extensions
prompt = no
[subject]
CN = vcluster-lima-nodeprovider
[extensions]
basicConstraints = critical,CA:TRUE
keyUsage = critical,digitalSignature,keyEncipherment,keyCertSign
extendedKeyUsage = serverAuth
subjectAltName = """ + ",".join(entries) + "\n"
    write_private(directory / "openssl.cnf", openssl)
    run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-days", "365", "-nodes",
         "-keyout", str(key), "-out", str(cert), "-config", str(directory / "openssl.cnf")])
    os.chmod(key, 0o600)
    return cert.read_text()


def prepare(args):
    directory = local_directory(args)
    profile = resolve_profile()
    lima_home = validate_lima_home(args.lima_home, profile)
    if not 1 <= args.port <= 65535:
        raise ValueError("Invalid listen port")
    provider = name(args.provider_name, maximum=40)
    namespace = name(args.namespace or "vcluster-platform")
    hostname = args.platform_host or platform_hostname()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", hostname):
        raise ValueError("Platform hostname must not contain a scheme or path")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?", args.chart_version):
        raise ValueError("Chart version must be an explicit version")
    networks = [ipaddress.ip_network(value) for value in (args.pod_cidr, args.service_cidr)]
    if any(net.version != 4 for net in networks) or networks[0].overlaps(networks[1]):
        raise ValueError("Pod and service CIDRs must be distinct IPv4 networks")
    pool_nodes = args.pool_nodes or min(4, args.max_nodes)
    if pool_nodes > args.max_nodes:
        raise ValueError("Tenant pool node limit must not exceed the shared node limit")
    limactl = shutil.which(args.limactl or "limactl")
    if not limactl or not shutil.which("openssl"):
        raise ValueError("Preparation requires limactl and openssl")
    if profile["host_os"] == "linux" and not shutil.which("systemctl"):
        raise ValueError("Linux helper service management requires systemctl")
    context_name = args.context or (
        kubernetes_current_context() if profile["host_os"] == "linux" else "k3d-host-cluster"
    )
    if args.api_url:
        api_url = endpoint(args.api_url)
    elif profile["host_os"] == "linux":
        api_url = discover_api_url(context_name, args.port)
    else:
        api_url = endpoint(f"https://host.docker.internal:{args.port}")
    config = {
        "listen_host": args.listen_host, "port": args.port, "max_nodes": args.max_nodes,
        "worker_size": {"cpus": args.cpus, "memory_gib": args.memory_gib, "disk_gib": args.disk_gib},
        "state_dir": str(directory / "nodes"), "limactl": str(Path(limactl).resolve()),
        "token_file": str(directory / "api-token"), "cert_file": str(directory / "server.crt"),
        "key_file": str(directory / "server.key"), "platform_hosts": [hostname],
        "api_url": api_url,
        "platform_profile": profile["id"],
        "pool_nodes": pool_nodes, "pod_cidr": args.pod_cidr, "service_cidr": args.service_cidr,
        "platform": {"context": context_name, "namespace": namespace,
                     "deployment": name(args.deployment), "provider": provider,
                     "template": name(args.template_name), "chart_version": args.chart_version},
        "service_label": "com.github.juanroldan1989." + provider,
    }
    if profile["host_os"] == "linux":
        config["systemd_unit"] = "vcluster-lima-nodeprovider-" + helper_id(directory) + ".service"
        config["systemd_unit_path"] = str(systemd_user_directory() / config["systemd_unit"])
    if lima_home:
        config["lima_home"] = str(lima_home)
    if list((directory / "nodes").glob("*.json")) and (directory / "config.json").exists():
        previous = json.loads((directory / "config.json").read_text())
        if previous != config:
            raise ValueError("Managed workers exist; deprovision them before changing prepared settings")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    cert = certificate(directory, config["api_url"], args.listen_host)
    # A reused certificate must cover the Platform-facing hostname.
    api_host = urlparse(config["api_url"]).hostname
    try:
        ipaddress.ip_address(api_host)
        check_option = "-checkip"
    except ValueError:
        check_option = "-checkhost"
    checked = run(["openssl", "x509", "-in", config["cert_file"], check_option, api_host, "-noout"])
    if b"does NOT match" in checked.stdout:
        raise ValueError("Existing certificate does not cover --api-url; reconcile certificates before preparation")
    token = Path(config["token_file"])
    if not token.exists():
        write_private(token, secrets.token_urlsafe(48) + "\n")
    if len(token.read_text().strip().encode()) < 32:
        raise ValueError("Existing helper token is too short")
    os.chmod(token, 0o600)
    module, manifests = render_manifests(config, directory, cert)
    write_private(directory / "config.json", json.dumps(config, indent=2) + "\n")
    write_private(directory / "node.tf", module)
    for filename, source in manifests.items():
        write_private(directory / filename, source)
    secret = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
              "metadata": {"name": provider + "-credentials", "namespace": namespace,
                           "labels": {"terraform.vcluster.com/provider": provider, "app.kubernetes.io/managed-by": MANAGER},
                           "annotations": {OWNER: helper_id(directory)}},
              "stringData": {"REST_API_PASSWORD": token.read_text().strip()}}
    write_private(directory / "credentials.json", json.dumps(secret, indent=2) + "\n")
    if profile["host_os"] == "macos":
        write_launchagent(config, directory)
    else:
        write_systemd_unit(config, directory)
    print("Prepared private files under", directory)
    print(f"Provider: {provider}; host profile: {profile['id']}; worker: {args.cpus} CPU / {args.memory_gib}Gi; shared cap: {args.max_nodes}; pool cap: {pool_nodes}")


def configuration(args):
    path = local_directory(args) / "config.json"
    if not path.exists():
        raise ValueError("Run ./setup.sh prepare first")
    config = load_config(path)
    for option, key in ((args.context, "context"), (args.namespace, "namespace")):
        if option is not None and option != config["platform"][key]:
            raise ValueError("Platform settings differ from preparation; re-prepare with the intended settings")
    return config


def health(config):
    context = ssl.create_default_context(cafile=config["cert_file"])
    password = Path(config["token_file"]).read_text().strip()
    auth = base64.b64encode(("platform:" + password).encode()).decode()
    host = config["listen_host"] if config["listen_host"] not in WILDCARD_HOSTS else "localhost"
    connection = http.client.HTTPSConnection(host, config["port"], context=context, timeout=10)
    try:
        connection.request("GET", "/healthz", headers={"Authorization": "Basic " + auth})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Helper health request failed; check private credentials and configuration")
        data = json.load(response)
    finally:
        connection.close()
    if data.get("config_id") != configuration_id(config):
        raise ValueError("Helper is running different settings; stop it before re-preparing configuration")
    return data


def service_domain(config):
    profile = profile_for_id(config.get("platform_profile"))
    if profile["host_os"] == "macos":
        return "gui/" + str(os.getuid()) + "/" + config["service_label"]
    if profile["host_os"] == "linux" and config.get("systemd_unit"):
        return config["systemd_unit"]
    raise ValueError("No helper service is configured for this host profile")


def port_in_use(config):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            # Match HTTPServer's reuse behavior so TIME_WAIT is not a conflict.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((config["listen_host"], config["port"]))
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            return True
        raise RuntimeError("Cannot bind the helper listen address: " + str(error.strerror)) from None
    return False


def start(args):
    config = configuration(args)
    profile = profile_for_id(config.get("platform_profile"))
    domain = service_domain(config)
    if profile["host_os"] == "macos":
        existing = subprocess.run(["launchctl", "print", domain], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        existing = subprocess.run(["systemctl", "--user", "is-active", "--quiet", domain],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    conflict = (
        f"TCP port {config['port']} is already in use; its listener does not match this helper's "
        "prepared TLS, credentials or configuration. "
        f"Identify it with: lsof -nP -iTCP:{config['port']} -sTCP:LISTEN. "
        "Stop the conflicting service, then run ./setup.sh stop and ./setup.sh start. "
        "Alternatively, re-prepare with a free --port and your complete worker/capacity settings."
    )
    if port_in_use(config):
        try:
            status = health(config)
        except (OSError, ValueError, http.client.HTTPException):
            raise RuntimeError(conflict) from None
        if existing.returncode:
            manager = "launchd service" if profile["host_os"] == "macos" else "systemd user service"
            raise RuntimeError(
                f"TCP port {config['port']} already serves this helper outside its {manager}; "
                "stop that foreground process before starting the service."
            )
        print("Helper health:", status)
        return
    if existing.returncode:
        if profile["host_os"] == "macos":
            run(["launchctl", "bootstrap", domain.rsplit("/", 1)[0], str(local_directory(args) / "launchagent.plist")])
        else:
            try:
                run(["systemctl", "--user", "daemon-reload"])
                run(["systemctl", "--user", "enable", "--now", domain])
            except RuntimeError:
                raise RuntimeError(
                    "Could not start the Linux systemd user service. Verify that the systemd user manager is active; "
                    "inspect it with systemctl --user status " + domain + " and journalctl --user -u " + domain + ". "
                    "For operation after logout/reboot, enable user lingering with an administrator."
                ) from None
    print(f"Waiting for helper startup (up to {STARTUP_TIMEOUT}s)...")
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while True:
        try:
            print("Helper health:", health(config))
            return
        except (OSError, urllib.error.URLError):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.5, remaining))
    if port_in_use(config):
        raise RuntimeError(conflict)
    raise RuntimeError(
        f"Helper did not become healthy within {STARTUP_TIMEOUT} seconds; "
        f"inspect the private log: {local_directory(args) / 'helper.err'}"
    )


def kube(config, *command, namespace=None):
    args = ["kubectl", "--context", config["platform"]["context"]]
    if namespace:
        args.extend(["--namespace", namespace])
    return [*args, *command]


def get_resource(config, resource, name, namespace=None):
    result = run(kube(config, "get", resource, name, "--ignore-not-found", "-o", "json", namespace=namespace))
    return json.loads(result.stdout) if result.stdout.strip() else None


def check(args):
    config = configuration(args)
    print("Helper health:", health(config))
    ca = base64.b64encode(Path(config["cert_file"]).read_bytes()).decode()
    # Only the public certificate is embedded in the command. Password goes through stdin.
    shell = 'set -e; ca_file=$(mktemp); trap \'rm -f "$ca_file"\' EXIT; printf %s ' + ca + ' | base64 -d > "$ca_file"; curl --silent --show-error --fail --cacert "$ca_file" --config -'
    token = Path(config["token_file"]).read_text().strip()
    curl_config = 'url = ' + json.dumps(config["api_url"] + "/healthz") + '\nuser = ' + json.dumps("platform:" + token) + '\n'
    try:
        result = run(kube(config, "exec", "-i", "deploy/" + config["platform"]["deployment"], "--", "sh", "-c", shell,
                          namespace=config["platform"]["namespace"]), input=curl_config.encode())
    except RuntimeError:
        platform = config["platform"]
        raise RuntimeError(
            "Platform connectivity probe failed from deployment " + platform["namespace"] + "/" + platform["deployment"] +
            " in context " + platform["context"] + ". Verify kubectl access, the Pod's sh/curl/base64/mktemp tools, "
            "network reachability to " + config["api_url"] + ", and trust of the prepared CA certificate."
        ) from None
    if json.loads(result.stdout).get("config_id") != configuration_id(config):
        raise ValueError("Platform reached a different helper configuration")
    print("Platform-to-helper TLS and authentication passed.")


def ownership_conflict(resource, directory):
    if resource is None:
        return None
    metadata = resource.get("metadata", {})
    labels = metadata.get("labels") or {}
    annotations = metadata.get("annotations") or {}
    reasons = []
    if labels.get("app.kubernetes.io/managed-by") != MANAGER:
        reasons.append("missing or different managed-by label")
    if annotations.get(OWNER) != helper_id(directory):
        reasons.append("missing or different installation ID")
    if not reasons:
        return None
    identity = "/".join(filter(None, (resource.get("kind", "Resource"), metadata.get("namespace"), metadata.get("name", "unknown"))))
    return identity + ": " + "; ".join(reasons)


def ensure_owner(resource, directory):
    conflict = ownership_conflict(resource, directory)
    if conflict:
        raise ValueError("Refusing to overwrite " + conflict)


def setup_command(directory, action):
    command = ["./setup.sh"]
    if Path(directory).resolve() != (ROOT / ".local").resolve():
        command.extend(["--state-dir", str(Path(directory).resolve())])
    return [*command, action]


def reprepare_command(config, directory, provider, template):
    """Preserve prepared settings while suggesting different resource names."""
    defaults = parser().parse_args(["prepare"])
    platform = config["platform"]
    command = setup_command(directory, "prepare")
    global_options = []
    for flag, actual, default in (("--context", platform["context"], "k3d-host-cluster"),
                                  ("--namespace", platform["namespace"], "vcluster-platform")):
        if actual != default:
            global_options.extend([flag, actual])
    command[-1:-1] = global_options
    worker = config["worker_size"]
    for flag, value in (("--platform-host", config["platform_hosts"][0]),
                         ("--cpus", worker["cpus"]), ("--memory-gib", worker["memory_gib"]),
                         ("--disk-gib", worker["disk_gib"]), ("--max-nodes", config["max_nodes"]),
                         ("--pool-nodes", config["pool_nodes"]),
                         ("--provider-name", provider), ("--template-name", template)):
        command.extend([flag, str(value)])
    for flag, value, default in (
        ("--port", config["port"], defaults.port),
        ("--api-url", config["api_url"], f"https://host.docker.internal:{config['port']}"),
        ("--listen-host", config["listen_host"], defaults.listen_host),
        ("--deployment", platform["deployment"], defaults.deployment),
        ("--chart-version", platform["chart_version"], defaults.chart_version),
        ("--pod-cidr", config["pod_cidr"], defaults.pod_cidr),
        ("--service-cidr", config["service_cidr"], defaults.service_cidr),
    ):
        if value != default:
            command.extend([flag, str(value)])
    default_limactl = shutil.which("limactl")
    if not default_limactl or Path(config["limactl"]).resolve() != Path(default_limactl).resolve():
        command.extend(["--limactl", config["limactl"]])
    if config.get("lima_home"):
        command.extend(["--lima-home", config["lima_home"]])
    return command


def shell_command(command):
    groups = []
    index = 0
    while index < len(command):
        group = [str(command[index])]
        if group[0].startswith("--") and index + 1 < len(command):
            index += 1
            group.append(str(command[index]))
        groups.append(shlex.join(group))
        index += 1
    lines = []
    line = "  "
    for group in groups:
        if line.strip() and len(line) + len(group) + 1 > 100:
            lines.append(line + " " + chr(92))
            line = "    " + group
        else:
            line += (" " if line.strip() else "") + group
    return "\n".join([*lines, line])


def deployment_conflict(config, directory, conflicts):
    platform = config["platform"]
    suffix = secrets.token_hex(3)
    provider = platform["provider"][:33].rstrip("-") + "-" + suffix
    template = platform["template"][:56].rstrip("-") + "-" + suffix
    lines = [
        f"Deployment blocked by {len(conflicts)} existing Platform " + ("resource." if len(conflicts) == 1 else "resources."),
        f"Host context: {platform['context']}",
        f"Installation directory: {Path(directory).resolve()}",
        *["- " + conflict for conflict in conflicts],
        "",
        "These resources lack ownership metadata matching this installation.",
        "Deployment stopped before changing any Platform resources.",
        "",
        "To remove your earlier setup and reuse the original names:",
        shell_command([*setup_command(directory, "teardown"), "--dry-run"]),
        shell_command(setup_command(directory, "teardown")),
        "Cleanup deletes this installation's tenants and their data. Repeat prepare/start/check/deploy afterward.",
        "For inactive older resources without ownership metadata, add --include-unmanaged to both commands.",
        "Resources owned by another installation require its original private directory.",
        "",
        "To keep the existing resources, choose different names instead:",
        "Run the following from the repository root; your current settings are preserved:",
    ]
    if list(Path(config["state_dir"]).glob("*.json")):
        lines.append("First remove this installation's managed tenants and wait for worker cleanup.")
    lines.extend([
        shell_command(setup_command(directory, "stop")),
        shell_command(reprepare_command(config, directory, provider, template)),
        shell_command(setup_command(directory, "start")),
        shell_command(setup_command(directory, "check")),
        shell_command(setup_command(directory, "deploy")),
        "",
        f"When creating tenants, use --template {template} and allow that ID in your project.",
        "",
        "Guide: docs/troubleshooting.md#resolve-existing-resource-conflicts",
    ])
    return "\n".join(lines)


def deploy(args):
    config = configuration(args)
    directory = local_directory(args)
    check(args)
    platform = config["platform"]
    conflicts = []
    for resource, name, namespace in (("nodeproviders.storage.loft.sh", platform["provider"], None),
                                       ("virtualclustertemplates.storage.loft.sh", platform["template"], None),
                                       ("secret", platform["provider"] + "-credentials", platform["namespace"])):
        conflict = ownership_conflict(get_resource(config, resource, name, namespace), directory)
        if conflict:
            conflicts.append(conflict)
    if conflicts:
        raise ValueError(deployment_conflict(config, directory, conflicts))
    for filename in ("node-provider.yaml", "tenant-template.yaml", "credentials.json"):
        run(kube(config, "apply", "--dry-run=server", "-f", str(directory / filename)))
    secret = json.loads((directory / "credentials.json").read_text())
    existing = get_resource(config, "secret", secret["metadata"]["name"], platform["namespace"])
    operation = "create"
    if existing:
        secret["metadata"]["resourceVersion"] = existing["metadata"]["resourceVersion"]
        operation = "replace"
    run(kube(config, operation, "-f", "-"), input=json.dumps(secret).encode())
    for filename in ("node-provider.yaml", "tenant-template.yaml"):
        run(kube(config, "apply", "-f", str(directory / filename)))
    print("Installed provider and tenant template. No tenant or VM was created by this command.")


PROVISIONING_PHASE_LABELS = {
    "reserved": "ownership reserved",
    "checking_vm": "checking existing VM",
    "starting_vm": "starting or resuming VM",
    "updating_guest_packages": "updating guest packages",
    "installing_guest_dependencies": "installing guest dependencies",
    "bootstrapping_guest": "running guest bootstrap",
    "bootstrap_complete": "helper bootstrap complete",
    "failed": "provisioning failed",
    "retry_pending": "retry pending (legacy record)",
}
PROVISIONING_FAILURE_ACTIONS = {
    "vm_inventory_failed": "Check Lima availability and the private helper error log, then retry the managed Platform claim.",
    "vm_start_failed": "Check the private helper error log and Lima host logs; verify host resources and the configured Lima inventory.",
    "vm_resume_failed": "Inspect the owned VM with limactl, then retry through Platform; preserve its ownership record.",
    "guest_package_update_failed": "Check guest network/package-repository access, then retry through Platform.",
    "guest_dependencies_failed": "Check guest package installation and disk capacity, then retry through Platform.",
    "guest_bootstrap_failed": "Inspect the guest bootstrap log privately for registration details, then retry through Platform.",
}


def elapsed_phase(data, now=None):
    started = data.get("phase_started_at")
    if not isinstance(started, str):
        return "unknown"
    try:
        timestamp = datetime.fromisoformat(started.replace("Z", "+00:00"))
        current = now or datetime.now(timezone.utc)
        return f"{max(0, int((current - timestamp).total_seconds()))}s"
    except (TypeError, ValueError):
        return "unknown"


def status_once(args):
    config = configuration(args)
    print("Helper health:", health(config))
    records = [json.loads(path.read_text()) for path in sorted(Path(config["state_dir"]).glob("*.json"))]
    print("Managed workers:")
    if not records:
        print("No managed workers found.")
    else:
        lima = Lima(config)
        for data in records:
            phase = data.get("phase")
            if not isinstance(phase, str):
                phase = "bootstrap_complete" if data.get("ready") else "retry_pending"
            phase_label = PROVISIONING_PHASE_LABELS.get(phase, "unknown phase")
            try:
                vm_state = lima.status(data["vm_name"]) or "missing"
            except APIError:
                vm_state = "unknown"
            print(
                f"  {data['vm_name']} claim={data['claim']} tenant={data.get('tenant', 'unknown')} "
                f"phase={phase_label} elapsed={elapsed_phase(data)} VM={vm_state} "
                f"bootstrap-complete={bool(data.get('ready'))} updated={data.get('updated_at', 'unknown')}"
            )
            failure_code = data.get("failure_code")
            if phase == "failed":
                action = PROVISIONING_FAILURE_ACTIONS.get(
                    failure_code,
                    "Inspect private helper diagnostics and retry through Platform; keep the ownership record.",
                )
                print(f"    failure={failure_code or 'unknown'}; next: {action}")
            elif vm_state in ("missing", "Stopped"):
                print("    next: Retry the managed claim through Platform; keep the ownership record, then verify the tenant Node is Ready.")
            elif phase == "retry_pending":
                print("    next: Retry provisioning through Platform; preserve the ownership record.")
            elif phase != "bootstrap_complete":
                print("    next: Wait for this stage; Kubernetes Node readiness is checked separately.")
            else:
                print("    next: Check the tenant Node with kubectl; bootstrap completion does not mean Node Ready.")
    for title, resource in (("NodeProviders", "nodeproviders.storage.loft.sh"),
                            ("Node types", "nodetypes.storage.loft.sh"),
                            ("NodeClaims", "nodeclaims.storage.loft.sh")):
        result = run(kube(config, "get", resource, "-A"))
        print(title + ":")
        print(result.stdout.decode().strip() or "No resources found.")


def status(args):
    while True:
        try:
            status_once(args)
            if not getattr(args, "watch", False):
                return
            interval = getattr(args, "interval", 2)
            print(f"\nRefreshing in {interval}s (Ctrl+C to stop).\n", flush=True)
            time.sleep(interval)
        except KeyboardInterrupt:
            print("Stopped watching.")
            return


def stop(args):
    config = configuration(args)
    if list(Path(config["state_dir"]).glob("*.json")):
        raise ValueError("Managed nodes remain; deprovision them before stopping the helper")
    profile = profile_for_id(config.get("platform_profile"))
    domain = service_domain(config)
    if profile["host_os"] == "linux":
        existing = subprocess.run(["systemctl", "--user", "is-active", "--quiet", domain],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if existing.returncode == 0:
            run(["systemctl", "--user", "stop", domain])
            deadline = time.monotonic() + STARTUP_TIMEOUT
            while True:
                active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", domain],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if active.returncode != 0:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError(
                        "Helper service stop requested, but systemd still reports it active; inspect its private logs."
                    )
                time.sleep(min(0.1, remaining))
        print("Helper stopped; private credentials and state directory preserved.")
        return
    existing = subprocess.run(["launchctl", "print", domain], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if existing.returncode == 0:
        process = re.search(rb"^\s*pid = ([0-9]+)\s*$", existing.stdout, re.M)
        run(["launchctl", "bootout", domain])
        if process:
            pid = int(process.group(1))
            deadline = time.monotonic() + STARTUP_TIMEOUT
            while True:
                try:
                    os.kill(pid, 0)  # Query this service's process; do not signal it.
                except ProcessLookupError:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError(
                        f"Helper service stop requested, but process {pid} has not exited; "
                        "inspect the private helper.err log before restarting."
                    )
                time.sleep(min(0.1, remaining))
    print("Helper stopped; private credentials and state directory preserved.")


def check_prerequisites(_args):
    """Check local tools, host virtualization and selected cluster access."""
    failures = []
    if sys.version_info < (3, 11):
        failures.append("Python 3.11 or newer is required")
    else:
        print("Python:", sys.version.split()[0], "(supported)")

    profile = None
    try:
        profile = resolve_profile()
        print("Host profile:", profile["id"])
    except ValueError as error:
        failures.append(str(error))

    for executable, label in (("limactl", "Lima"), ("openssl", "OpenSSL"), ("kubectl", "kubectl"),
                              ("vcluster", "vCluster CLI")):
        path = shutil.which(executable)
        if path:
            print(f"{label}: {path}")
        else:
            failures.append(label + " is not available in PATH")

    context = None
    if shutil.which("kubectl"):
        try:
            context = kubernetes_current_context()
            run(["kubectl", "--context", context, "get", "nodes", "--request-timeout=15s"], timeout=20)
            print("Host Kubernetes context:", context, "(API reachable)")
        except (ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
            failures.append("Host Kubernetes access failed: " + str(error))

    if shutil.which("vcluster"):
        try:
            print("Configured Platform host:", platform_hostname())
        except (ValueError, OSError, json.JSONDecodeError):
            print("Platform host: not auto-detected; pass --platform-host to prepare")

    if failures:
        print("Prerequisite check failed:")
        for failure in failures:
            print(" -", failure)
        raise SystemExit(1)
    print("Local prerequisites passed. Platform-to-helper networking is verified by check; Platform administrator permissions are exercised during deploy.")


def activate_updated_service(config, directory):
    """Point the user service at this release and restart only the helper API."""
    profile = profile_for_id(config.get("platform_profile"))
    domain = service_domain(config)
    if profile["host_os"] == "linux":
        write_systemd_unit(config, directory)
        run(["systemctl", "--user", "daemon-reload"])
        active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", domain],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if active.returncode == 0:
            run(["systemctl", "--user", "restart", domain])
        else:
            run(["systemctl", "--user", "enable", "--now", domain])
        return

    write_launchagent(config, directory)
    loaded = subprocess.run(["launchctl", "print", domain], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    if loaded.returncode == 0:
        run(["launchctl", "bootout", domain])
        deadline = time.monotonic() + STARTUP_TIMEOUT
        while True:
            loaded = subprocess.run(["launchctl", "print", domain], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            if loaded.returncode != 0:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("The existing LaunchAgent is still loaded; refusing to start a second helper instance.")
            time.sleep(min(0.1, remaining))
    run(["launchctl", "bootstrap", domain.rsplit("/", 1)[0], str(directory / "launchagent.plist")])


def upgrade(args):
    directory = local_directory(args)
    config = configuration(args)
    install_root = os.environ.get("VCLUSTER_LIMA_INSTALL_ROOT")
    if not install_root or (Path(install_root).resolve() / "current").resolve() != ROOT:
        raise ValueError("The upgrade command must be run through the installed release launcher after installing the new version")
    if ROOT == directory or ROOT in directory.parents:
        raise ValueError("Private state must be outside versioned release files")
    if helper_id(Path(config["state_dir"]).parent) != helper_id(directory):
        raise ValueError("Private state path does not match this installation's ownership identity")
    activate_updated_service(config, directory)
    start(args)
    check(args)
    print("Upgraded helper service to the selected release; private credentials and worker ownership state were preserved.")


def remove_systemd_service(config):
    profile = profile_for_id(config.get("platform_profile"))
    if profile["host_os"] != "linux":
        return
    unit = service_domain(config)
    path = Path(config.get("systemd_unit_path", ""))
    expected_directory = systemd_user_directory().resolve()
    if path.name != unit or path.parent.resolve() != expected_directory:
        raise ValueError("Refusing to remove a systemd unit outside this user's unit directory")
    if path.is_symlink():
        raise ValueError("Refusing to remove a symlink at the generated systemd unit path")
    if path.exists():
        marker = "# vcluster-lima-helper-id: " + helper_id(Path(config["state_dir"]).parent)
        if marker not in path.read_text():
            raise ValueError("Refusing to remove a systemd unit not owned by this installation")
    run(["systemctl", "--user", "disable", "--now", unit])
    path.unlink(missing_ok=True)
    run(["systemctl", "--user", "daemon-reload"])


def teardown(args):
    from helper.cleanup import run_teardown
    run_teardown(args)


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--state-dir", type=Path, default=default_state_dir(),
                        help="private configuration/state directory (default: VCLUSTER_LIMA_STATE_DIR or runtime-root .local)")
    result.add_argument("--context", help="Host context saved by prepare")
    result.add_argument("--namespace", help="Platform namespace saved by prepare")
    commands = result.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("prepare")
    teardown_parser = commands.add_parser("teardown", help="Remove this installation and its managed tenants/workers")
    teardown_parser.add_argument("--dry-run", action="store_true", help="Preview without making changes")
    teardown_parser.add_argument("--include-unmanaged", action="store_true", help="Include inactive legacy resources at the configured names")
    teardown_parser.add_argument("--timeout", type=positive, default=900, help="Cleanup timeout in seconds")
    status_parser = commands.add_parser("status")
    status_parser.add_argument("--watch", action="store_true", help="Refresh status until interrupted")
    status_parser.add_argument("--interval", type=positive, default=2, help="Watch refresh interval in seconds")
    teardown_parser.set_defaults(action=teardown)
    for flag, default in (("port", 18443), ("max-nodes", 8), ("cpus", 1), ("memory-gib", 2), ("disk-gib", 30)):
        prepare_parser.add_argument("--" + flag, type=positive, default=default)
    prepare_parser.add_argument("--pool-nodes", type=positive)
    for flag, default in (("platform-host", None), ("api-url", None), ("listen-host", WILDCARD_HOSTS[0]),
                          ("provider-name", "lima-local"), ("template-name", "private-nodes-lima-auto"),
                          ("deployment", "loft"), ("chart-version", "0.37.4"), ("pod-cidr", "10.66.0.0/16"),
                          ("service-cidr", "10.130.0.0/16"), ("limactl", None)):
        prepare_parser.add_argument("--" + flag, default=default)
    prepare_parser.add_argument("--lima-home", type=Path)
    for command, action in (("prepare", prepare), ("start", start), ("check", check), ("deploy", deploy),
                            ("stop", stop), ("upgrade", upgrade),
                            ("check-prerequisites", check_prerequisites)):
        subparser = prepare_parser if command == "prepare" else commands.add_parser(command)
        subparser.set_defaults(action=action)
    status_parser.set_defaults(action=status)
    return result


def main():
    args = parser().parse_args()
    try:
        args.action(args)
    except (ValueError, RuntimeError, OSError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
