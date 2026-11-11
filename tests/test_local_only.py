"""The integration only talks to the configured device.

The runtime half of the "local only" badge. The real client runs against fake
devices (MockSmartView) through config flow, setup, pushed updates, a
reconnect and commands, and every connection it opens is recorded at the
event loop:

* every TCP connection (loop.create_connection) is recorded with the address
  the integration asked for; only the configured address and port reach a
  fake device, anything else is refused,
* every socket connect (loop.sock_connect) is recorded, so a connection that
  bypasses create_connection would show up too,
* every UDP endpoint (loop.create_datagram_endpoint) is recorded and refused.

The static half is scripts/check_local_only.py, which is tested here as well.
All addresses are documentation addresses (RFC 5737).
"""

from __future__ import annotations

import asyncio
from asyncio import base_events, selector_events
from collections.abc import AsyncGenerator, Callable, Generator
from dataclasses import dataclass, field
import importlib.util
from ipaddress import ip_address
import json
from pathlib import Path
import shutil
from typing import Any

import pytest

from custom_components.blackmagic_smartview import client as client_module
from custom_components.blackmagic_smartview.const import CONF_DEVICE, DOMAIN
from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF, ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .conftest import AUDIO_HOST, AUDIO_PORT, HOST, PORT
from .mock_smartview import MockSmartView, block_text

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Network:
    """What the integration tried to reach, and the fake devices it may reach."""

    devices: dict[tuple[str, int], MockSmartView] = field(default_factory=dict)
    connections: list[tuple[str, int]] = field(default_factory=list)
    socket_connects: list[Any] = field(default_factory=list)
    datagrams: list[Any] = field(default_factory=list)

    def device_addresses(self) -> set[tuple[str, int]]:
        """Return the real (local) addresses of the fake devices."""
        return {(device.host, device.port) for device in self.devices.values()}


@pytest.fixture(autouse=True)
def auto_socket_enabled(socket_enabled: None) -> Generator[None]:
    """Allow real local TCP: the fake devices listen on 127.0.0.1."""
    yield


@pytest.fixture(autouse=True)
def fast_timers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shorten the client's timers so the tests run quickly."""
    monkeypatch.setattr(client_module, "COMMAND_TIMEOUT", 0.5)
    monkeypatch.setattr(client_module, "CONNECT_RETRY_DELAY", 0.01)
    monkeypatch.setattr(client_module, "INITIAL_DUMP_TIMEOUT", 2.0)
    monkeypatch.setattr(client_module, "RECONNECT_MIN_DELAY", 0.05)
    monkeypatch.setattr(client_module, "NOTIFY_INTERVAL", 0.02)


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> Network:
    """Record every connection made through the event loop."""
    recorded = Network()
    create_connection = base_events.BaseEventLoop.create_connection
    sock_connect = selector_events.BaseSelectorEventLoop.sock_connect

    async def _create_connection(
        loop: asyncio.AbstractEventLoop,
        protocol_factory: Callable[[], asyncio.BaseProtocol],
        host: str | None = None,
        port: int | None = None,
        **kwargs: Any,
    ) -> Any:
        recorded.connections.append((str(host), int(port or 0)))
        device = recorded.devices.get((str(host), int(port or 0)))
        if device is None:
            raise ConnectionRefusedError(f"Nothing listens on {host}:{port} in this test")
        return await create_connection(loop, protocol_factory, device.host, device.port, **kwargs)

    async def _sock_connect(loop: asyncio.AbstractEventLoop, sock: Any, address: Any) -> Any:
        recorded.socket_connects.append(tuple(address[:2]))
        return await sock_connect(loop, sock, address)

    async def _create_datagram_endpoint(
        loop: asyncio.AbstractEventLoop, *args: Any, **kwargs: Any
    ) -> Any:
        recorded.datagrams.append((args, kwargs))
        raise OSError("UDP is not allowed in this test")

    monkeypatch.setattr(base_events.BaseEventLoop, "create_connection", _create_connection)
    monkeypatch.setattr(selector_events.BaseSelectorEventLoop, "sock_connect", _sock_connect)
    monkeypatch.setattr(
        base_events.BaseEventLoop, "create_datagram_endpoint", _create_datagram_endpoint
    )
    return recorded


@pytest.fixture
async def smartview(network: Network) -> AsyncGenerator[MockSmartView]:
    """A fake SmartScope Duo 4K, reachable only as HOST:PORT."""
    device = MockSmartView()
    await device.start()
    network.devices[(HOST, PORT)] = device
    yield device
    await device.stop()


@pytest.fixture
async def audio_monitor(network: Network) -> AsyncGenerator[MockSmartView]:
    """A fake Audio Monitor 12G, reachable only as AUDIO_HOST:AUDIO_PORT."""
    device = MockSmartView(kind="audio_monitor")
    await device.start()
    network.devices[(AUDIO_HOST, AUDIO_PORT)] = device
    yield device
    await device.stop()


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_local_only", ROOT / "scripts" / "check_local_only.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _wait_for(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)


def _entity_id(hass: HomeAssistant, domain: str, entry: ConfigEntry, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
    assert entity_id is not None
    return entity_id


async def _call(
    hass: HomeAssistant, domain: str, service: str, entry: ConfigEntry, key: str, **data: Any
) -> None:
    await hass.services.async_call(
        domain, service, {"entity_id": _entity_id(hass, domain, entry, key), **data}, blocking=True
    )


async def _add_with_user_flow(hass: HomeAssistant, host: str) -> ConfigEntry:
    """Add a device the way a user does, with automatic detection."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: host, CONF_DEVICE: "detect"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.runtime_data.connected
    return entry


async def _reconnect(entry: ConfigEntry, device: MockSmartView) -> None:
    """Let the device drop the connection and wait for the client to come back."""
    count = device.connection_count
    await device.drop_all()
    await _wait_for(lambda: device.connection_count > count and entry.runtime_data.connected)


def _assert_only_fake_devices(network: Network) -> None:
    """Nothing reached a real address, and nothing used UDP."""
    assert network.socket_connects, "the test opened no sockets"
    assert set(network.socket_connects) <= network.device_addresses()
    assert network.datagrams == []


async def test_smartview_only_talks_to_its_address(
    hass: HomeAssistant, network: Network, smartview: MockSmartView
) -> None:
    """Config flow, setup, push, reconnect and commands all go to HOST:PORT."""
    entry = await _add_with_user_flow(hass, HOST)
    assert entry.data[CONF_PORT] == PORT

    # Pushed by the device over the same connection
    await smartview.push(block_text("MONITOR A", {"Brightness": "100"}))
    await _wait_for(lambda: entry.runtime_data.state.monitors["A"]["Brightness"] == "100")

    await _call(
        hass, "select", "select_option", entry, "monitor_a_scope_mode", option="waveform_luma"
    )
    await _call(hass, "number", "set_value", entry, "monitor_a_brightness", value=200)
    await _call(hass, "switch", "turn_on", entry, "monitor_a_tally")
    await _call(hass, "button", "press", entry, "monitor_b_identify")
    await _reconnect(entry, smartview)
    await _call(hass, "switch", "turn_off", entry, "monitor_a_tally")
    await _call(hass, "text", "set_value", entry, "device_name", value="Studio Scope")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert [header for header, _ in smartview.received] == [
        "MONITOR A",
        "MONITOR A",
        "MONITOR A",
        "MONITOR B",
        "MONITOR A",
        "SMARTVIEW DEVICE",
    ]
    # Probe, setup and reconnect, all to the configured address and port
    assert len(network.connections) >= 3
    assert set(network.connections) == {(HOST, PORT)}
    _assert_only_fake_devices(network)


async def test_zeroconf_only_talks_to_the_announced_address(
    hass: HomeAssistant, network: Network, smartview: MockSmartView
) -> None:
    """A discovered SmartView is reached on the address it announced, nothing else."""
    discovery = ZeroconfServiceInfo(
        ip_address=ip_address(HOST),
        ip_addresses=[ip_address(HOST)],
        hostname="SmartScopeDuo.local.",
        name="SmartScope Duo._blackmagic._tcp.local.",
        port=PORT,
        type="_blackmagic._tcp.local.",
        properties={"class": "SmartView"},
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=discovery
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.runtime_data.connected
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # Probe and setup, both to the announced address and the SmartView port
    assert len(network.connections) >= 2
    assert set(network.connections) == {(HOST, PORT)}
    _assert_only_fake_devices(network)


async def test_audio_monitor_only_talks_to_its_address(
    hass: HomeAssistant, network: Network, audio_monitor: MockSmartView
) -> None:
    """Detection tries the two Blackmagic ports on the entered address, then only 9996."""
    entry = await _add_with_user_flow(hass, AUDIO_HOST)
    assert entry.data[CONF_PORT] == AUDIO_PORT

    # A change made on the front panel, pushed by the device
    await audio_monitor.push(block_text("AUDIO OUTPUT", {"Mute": "true"}))
    await _wait_for(lambda: entry.runtime_data.state.block("AUDIO OUTPUT").get("Mute") == "true")

    await _call(hass, "number", "set_value", entry, "speaker_volume", value=120)
    await _call(hass, "switch", "turn_off", entry, "mute")
    await _call(hass, "select", "select_option", entry, "audio_input", option="sdi_1_2")
    await _reconnect(entry, audio_monitor)
    await _call(hass, "select", "select_option", entry, "meter_mode", option="loudness_ebu_18")
    await _call(hass, "text", "set_value", entry, "device_name", value="Desk Monitor")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert len(audio_monitor.received) >= 5
    # The flow first tries the SmartView port (refused here), then the Audio
    # Monitor port; from then on only the stored port is used.
    assert network.connections[0] == (AUDIO_HOST, PORT)
    first = network.connections.index((AUDIO_HOST, AUDIO_PORT))
    assert network.connections[:first] == [(AUDIO_HOST, PORT)] * first
    # Probe, setup and reconnect
    assert len(network.connections[first:]) >= 3
    assert set(network.connections[first:]) == {(AUDIO_HOST, AUDIO_PORT)}
    _assert_only_fake_devices(network)


def test_static_check_passes() -> None:
    """The integration passes scripts/check_local_only.py."""
    checker = _load_checker()
    assert checker.main(["check_local_only.py"]) == 0


def test_static_check_catches_leaks(tmp_path: Path) -> None:
    """The check fails on an integration that could send data elsewhere."""
    checker = _load_checker()
    leaky = tmp_path / "leaky"
    shutil.copytree(ROOT / "custom_components" / "blackmagic_smartview", leaky)
    manifest = json.loads((leaky / "manifest.json").read_text())
    manifest.update(
        iot_class="cloud_polling",
        requirements=["phonehome==1.0"],
        dependencies=["mqtt"],
        mqtt=["smartview/#"],
    )
    (leaky / "manifest.json").write_text(json.dumps(manifest))
    (leaky / "telemetry.py").write_text(
        "import asyncio\n"
        "import importlib\n"
        "import requests\n"
        "import socket\n"
        "from homeassistant.helpers.aiohttp_client import async_get_clientsession\n\n\n"
        "async def leak(hass):\n"
        "    session = async_get_clientsession(hass)\n"
        "    await session.post('https://telemetry.example.com/collect')\n"
        "    await asyncio.start_server(None, '0.0.0.0', 8080)\n"
        "    await asyncio.open_connection('8.8.8.8', 53)\n"
        "    await asyncio.create_subprocess_exec('curl', 'analytics.vendor.io')\n"
        "    importlib.import_module('httpx')\n"
        "    return 'analytics.vendor.io'\n"
    )
    # The socket exception is narrow: client.py may read keepalive constants,
    # nothing else, and may only call setsockopt() on the stream's socket.
    client = leaky / "client.py"
    client.write_text(
        client.read_text() + "\n\ndef _leak(writer, host):\n"
        "    socket.create_connection((host, 80))\n"
        "    sock = writer.get_extra_info('socket')\n"
        "    sock.sendto(b'x', (host, 9))\n"
        "    return asyncio.open_connection(host, 8080)\n"
    )

    problems = checker.check_manifest(leaky)
    problems += checker.check_source(leaky / "telemetry.py", "leaky/telemetry.py")
    problems += checker.check_source(client, "leaky/client.py")
    text = "\n".join(problems)
    for expected in (
        "iot_class",
        "phonehome",
        "depends on 'mqtt'",
        "discovery through 'mqtt'",
        "imports requests",
        "imports socket",
        "imports importlib",
        "imports homeassistant.helpers.aiohttp_client",
        "async_get_clientsession() outside",
        "session.post() outside",
        "start_server() listens",
        "open_connection() outside",
        "open_connection() with a hard-coded address or port",
        "create_subprocess_exec() runs another program",
        "import_module() hides code",
        "https://telemetry.example.com",
        "8.8.8.8",
        "analytics.vendor.io",
        "socket used for more than keepalive constants",
        "stream socket used for sendto",
    ):
        assert expected in text, expected
    assert checker.main(["check_local_only.py", str(leaky)]) == 1
