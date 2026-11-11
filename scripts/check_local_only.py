"""Check that a Home Assistant integration only talks to its own device.

Runs with the Python standard library only (no installs), on Python 3.10+.
It reads the integration's manifest and source code and fails when it finds
anything that could send data elsewhere:

1. Manifest: the IoT class is local, no dependencies, no discovery other than
   the allowed kinds, and no Python requirements other than the allowed ones.
2. No listeners: nothing opens a server, webhook, HTTP view or UDP socket.
3. No other network libraries: only asyncio streams are used, only in the
   files allowed below, and always with an address from the configuration.
   HTTP is not used at all. No external programs, no dynamic imports.
4. No hard-coded internet addresses: no URLs with a host, public host names
   or IP addresses in the code; every address comes from the configuration.

What it does not cover: Home Assistant itself. The runtime side (all traffic
goes to the configured host and port) is checked by tests/test_local_only.py.

Usage: python3 scripts/check_local_only.py [path/to/custom_components/<domain>]
"""

from __future__ import annotations

import ast
import ipaddress
import json
from pathlib import Path
import re
import sys

# ---------------------------------------------------------------------------
# Settings per integration
# ---------------------------------------------------------------------------
# This integration speaks a plain-text TCP protocol (SmartView Ethernet
# Protocol on TCP 9992, Audio Monitor Ethernet Protocol on TCP 9996). The only
# connection is asyncio.open_connection() to the configured host and port, in
# client.py.
CONNECTION_FILES = {"client.py"}
# Files that may create Home Assistant HTTP client sessions: none, there is no
# HTTP in this protocol.
SESSION_FILES: set[str] = set()
# Names of the integration's own client object whose methods may open
# connections from other files (as in self.api.ws_connect()): none needed.
CLIENT_NAMES: set[str] = set()
# Python requirements that are allowed: none, the protocol is implemented here.
ALLOWED_REQUIREMENTS: set[str] = set()
# Home Assistant integrations this one may depend on: none.
ALLOWED_DEPENDENCIES: set[str] = set()
# Discovery kinds that are allowed in the manifest. Zeroconf only: Home
# Assistant's own mDNS listener reports a SmartView (_blackmagic._tcp) and the
# config flow then connects to the address it announced. The integration opens
# no socket for this.
ALLOWED_DISCOVERY = {"zeroconf"}
# Literal addresses that are allowed in the code (none needed here).
ALLOWED_ADDRESSES: set[str] = set()
# No HTTP at all: on top of the general rules below, aiohttp and Home
# Assistant's HTTP client helpers are forbidden in this integration.
EXTRA_FORBIDDEN_MODULES = {"aiohttp", "homeassistant.helpers.aiohttp_client"}

# The one exception: the socket module, which the rules below forbid.
# client.py turns on TCP keepalive on its open connection, so a monitor that
# is switched off is noticed (setsockopt() on the stream's own socket). That
# needs option constants from the socket module. So:
# - "import socket" is allowed in these files only,
# - only these names may be read from it (socket.socket(), create_connection(),
#   getaddrinfo() and everything else still fail), including through
#   getattr(socket, "<name>", ...) with the name written out,
# - the stream's socket (writer.get_extra_info("socket")) may only be used for
#   the methods listed here.
SOCKET_FILES = {"client.py"}
SOCKET_NAMES = {
    "IPPROTO_TCP",
    "SOL_SOCKET",
    "SO_KEEPALIVE",
    "TCP_KEEPCNT",
    "TCP_KEEPIDLE",
    "TCP_KEEPINTVL",
    "TCP_USER_TIMEOUT",
}
STREAM_SOCKET_METHODS = {"setsockopt"}

# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------
FORBIDDEN_DEPENDENCIES = {"cloud", "webhook"}
DISCOVERY_KEYS = {"bluetooth", "dhcp", "homekit", "mqtt", "ssdp", "usb", "zeroconf"}
# Modules that talk to the network on their own, serve, or run other programs.
FORBIDDEN_MODULES = {
    "aiohttp.web",
    "ftplib",
    "http.client",
    "http.server",
    "httpx",
    "importlib",
    "paho",
    "requests",
    "smtplib",
    "socket",
    "socketserver",
    "subprocess",
    "telnetlib",
    "urllib.request",
    "websockets",
    "xmlrpc",
    "homeassistant.components.cloud",
    "homeassistant.components.http",
    "homeassistant.components.mqtt",
    "homeassistant.components.webhook",
    "homeassistant.helpers.httpx_client",
} | EXTRA_FORBIDDEN_MODULES
# Calls that listen for incoming connections.
LISTEN_CALLS = {
    "accept",
    "bind",
    "create_datagram_endpoint",
    "create_server",
    "create_unix_server",
    "listen",
    "register_view",
    "start_server",
    "start_unix_server",
}
# Calls that open outgoing connections.
CONNECT_CALLS = {"create_connection", "open_connection", "open_unix_connection", "ws_connect"}
SESSION_METHODS = {"delete", "get", "head", "options", "patch", "post", "put", "request"}
SESSION_FACTORIES = {"async_create_clientsession", "async_get_clientsession"}
# Calls that run other programs (curl, ping, ...) or hide code from this check.
PROCESS_CALLS = {"create_subprocess_exec", "create_subprocess_shell"}
OS_PROCESS_CALLS = {"execv", "execve", "execvp", "popen", "posix_spawn", "spawnv", "system"}
DYNAMIC_CALLS = {"__import__", "eval", "exec", "import_module"}

_URL = re.compile(r"\b(?:https?|wss?|ftp|mqtts?|tcp|udp)://([^\s/'\"{}]+)", re.IGNORECASE)
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_TLDS = "com|net|org|io|dev|app|cloud|ai|co|eu|nl|de|be|uk|fr|info|biz|me|tv|us"
_HOSTNAME = re.compile(rf"(?:[a-z0-9-]+\.)+(?:{_TLDS})", re.IGNORECASE)
# Example and local addresses never leave the network.
_HARMLESS_NETWORKS = [
    ipaddress.ip_network(net)
    for net in ("0.0.0.0/8", "127.0.0.0/8", "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
]


def _harmless_ip(text: str) -> bool:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return True  # Not an address (a version number, for instance).
    return any(address in network for network in _HARMLESS_NETWORKS)


def _call_name(node: ast.Call) -> tuple[str, str]:
    """Return (attribute or function name, name of the object it is called on)."""
    func = node.func
    if isinstance(func, ast.Attribute):
        owner = func.value
        if isinstance(owner, ast.Attribute):
            return func.attr, owner.attr
        if isinstance(owner, ast.Name):
            return func.attr, owner.id
        return func.attr, ""
    if isinstance(func, ast.Name):
        return func.id, ""
    return "", ""


def _is_literal(node: ast.AST | None) -> bool:
    return isinstance(node, (ast.Constant, ast.JoinedStr))


def check_manifest(integration: Path) -> list[str]:
    """Check the manifest for cloud use, discovery and extra requirements."""
    manifest = json.loads((integration / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    iot_class = str(manifest.get("iot_class", ""))
    if not iot_class.startswith("local_"):
        problems.append(f"manifest.json: iot_class is {iot_class!r}, not local_*")
    dependencies = set(manifest.get("dependencies", [])) | set(
        manifest.get("after_dependencies", [])
    )
    for dependency in sorted(dependencies):
        if dependency in FORBIDDEN_DEPENDENCIES or dependency not in ALLOWED_DEPENDENCIES:
            problems.append(f"manifest.json: depends on {dependency!r}")
    for key in sorted((DISCOVERY_KEYS & set(manifest)) - ALLOWED_DISCOVERY):
        problems.append(f"manifest.json: discovery through {key!r} is not allowed")
    for requirement in manifest.get("requirements", []):
        name = re.split(r"[<>=!~\[; ]", requirement, maxsplit=1)[0].lower()
        if name not in {r.lower() for r in ALLOWED_REQUIREMENTS}:
            problems.append(f"manifest.json: requirement {requirement!r} is not allowed")
    return problems


def _check_import(node: ast.Import | ast.ImportFrom, path: Path, where: str) -> list[str]:
    problems = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            if alias.name == "socket" and alias.asname is None and path.name in SOCKET_FILES:
                continue  # The keepalive exception, see SOCKET_FILES.
            if any(alias.name == m or alias.name.startswith(f"{m}.") for m in FORBIDDEN_MODULES):
                problems.append(f"{where}: imports {alias.name}")
        return problems
    module = node.module or ""
    if module == "socket" and path.name in SOCKET_FILES:
        for alias in node.names:
            if alias.name not in SOCKET_NAMES:
                problems.append(f"{where}: imports socket.{alias.name}")
        return problems
    names = [module] + [f"{module}.{alias.name}" for alias in node.names if module]
    for name in names:
        if any(name == m or name.startswith(f"{m}.") for m in FORBIDDEN_MODULES):
            problems.append(f"{where}: imports {name}")
    return problems


def _check_socket_use(tree: ast.AST, relative: str) -> list[str]:
    """Check the keepalive exception: only constants, only setsockopt()."""
    problems = []
    allowed_nodes: set[int] = set()
    stream_sockets: set[str] = set()
    for node in ast.walk(tree):
        # socket.<NAME>
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "socket"
            and node.attr in SOCKET_NAMES
        ):
            allowed_nodes.add(id(node.value))
        # getattr(socket, "<NAME>", ...)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "socket"
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in SOCKET_NAMES
        ):
            allowed_nodes.add(id(node.args[0]))
        # sock = writer.get_extra_info("socket")
        elif (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and _call_name(node.value)[0] == "get_extra_info"
            and node.value.args
            and isinstance(node.value.args[0], ast.Constant)
            and node.value.args[0].value == "socket"
        ):
            stream_sockets.update(t.id for t in node.targets if isinstance(t, ast.Name))
    for node in ast.walk(tree):
        where = f"{relative}:{getattr(node, 'lineno', '?')}"
        if isinstance(node, ast.Name) and node.id == "socket" and id(node) not in allowed_nodes:
            problems.append(f"{where}: socket used for more than keepalive constants")
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in stream_sockets
            and node.attr not in STREAM_SOCKET_METHODS
        ):
            problems.append(f"{where}: stream socket used for {node.attr}")
    return problems


def check_source(path: Path, relative: str) -> list[str]:
    """Check one Python file of the integration."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
    problems = []

    for node in ast.walk(tree):
        where = f"{relative}:{getattr(node, 'lineno', '?')}"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            problems += _check_import(node, path, where)
        elif isinstance(node, ast.Call):
            name, owner = _call_name(node)
            if name in LISTEN_CALLS:
                problems.append(f"{where}: {name}() listens for connections")
            elif name in CONNECT_CALLS:
                if path.name not in CONNECTION_FILES and owner not in CLIENT_NAMES:
                    problems.append(f"{where}: {name}() outside {sorted(CONNECTION_FILES)}")
                address = node.args[:2] + [
                    k.value for k in node.keywords if k.arg in {"host", "port", "url"}
                ]
                if any(_is_literal(arg) for arg in address):
                    problems.append(f"{where}: {name}() with a hard-coded address or port")
            elif (
                name in SESSION_METHODS
                and "session" in owner.lower()
                and path.name not in CONNECTION_FILES
            ):
                problems.append(f"{where}: {owner}.{name}() outside {sorted(CONNECTION_FILES)}")
            elif name in SESSION_FACTORIES and path.name not in SESSION_FILES:
                problems.append(f"{where}: {name}() outside {sorted(SESSION_FILES) or 'any file'}")
            elif name in PROCESS_CALLS or (owner == "os" and name in OS_PROCESS_CALLS):
                problems.append(f"{where}: {name}() runs another program")
            elif name in DYNAMIC_CALLS:
                problems.append(f"{where}: {name}() hides code from this check")
            elif name == "get_extra_info" and path.name not in SOCKET_FILES:
                problems.append(f"{where}: get_extra_info() outside {sorted(SOCKET_FILES)}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
            if text in ALLOWED_ADDRESSES:
                continue
            for match in _URL.finditer(text):
                problems.append(f"{where}: hard-coded address {match.group(0)!r}")
            for match in _IPV4.finditer(text):
                if not _harmless_ip(match.group(0)):
                    problems.append(f"{where}: hard-coded IP address {match.group(0)!r}")
            if _HOSTNAME.fullmatch(text.strip()):
                problems.append(f"{where}: hard-coded host name {text!r}")
    if path.name in SOCKET_FILES:
        problems += _check_socket_use(tree, relative)
    return problems


def find_integration(argv: list[str]) -> Path:
    """Return the integration folder (argument, or the only one in custom_components)."""
    if len(argv) > 1:
        return Path(argv[1])
    root = Path(__file__).resolve().parents[1] / "custom_components"
    folders = [p for p in root.iterdir() if (p / "manifest.json").is_file()]
    if len(folders) != 1:
        raise SystemExit(f"Expected one integration in {root}, found {len(folders)}")
    return folders[0]


def main(argv: list[str]) -> int:
    """Run all checks and report."""
    integration = find_integration(argv)
    problems = check_manifest(integration)
    files = sorted(integration.rglob("*.py"))
    for path in files:
        problems += check_source(path, str(path.relative_to(integration.parent)))

    print(f"Local-only check of {integration.name}: {len(files)} Python files")
    if problems:
        for problem in problems:
            print(f"  FAIL {problem}")
        return 1
    print("  OK   manifest: local IoT class, no dependencies, no extra requirements")
    print(f"  OK   discovery only through {', '.join(sorted(ALLOWED_DISCOVERY))}")
    print("  OK   no listeners, webhooks, HTTP views, external programs or dynamic imports")
    print(f"  OK   connections only from {', '.join(sorted(CONNECTION_FILES))}, no HTTP")
    print("  OK   socket module only for TCP keepalive constants")
    print("  OK   no hard-coded internet addresses")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
