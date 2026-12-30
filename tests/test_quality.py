"""Tests for the Silver and Gold quality scale rules.

Translated errors, logging when the device is not reachable, icon and
translation files that match the entities, and values the device reports in an
unexpected form.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re
from unittest.mock import MagicMock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.blackmagic_smartview.binary_sensor import _flag
from custom_components.blackmagic_smartview.client import SmartViewValueError
from custom_components.blackmagic_smartview.const import DOMAIN
from custom_components.blackmagic_smartview.diagnostics import _mask
from custom_components.blackmagic_smartview.entity import async_send
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_PORT,
    STATE_OFF,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from . import mock_smartview
from .conftest import HOST, PORT, FakeClient
from .test_init import _call, _entity_id, _setup, _state

INTEGRATION = Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN
INTEGRATION_LOGGER = f"custom_components.{DOMAIN}"
# translation_key="..." right after translation_domain=DOMAIN: an exception
EXCEPTION_KEY = re.compile(r'translation_domain=DOMAIN,\s*translation_key="(\w+)"')
# Entities whose device class already gives them an icon
# A reference in strings.json to a text elsewhere in the same file
REFERENCE = re.compile(rf"^\[%key:component::{DOMAIN}::([a-z0-9_:]+)%\]$")
ICON_FROM_DEVICE_CLASS = {
    ("binary_sensor", "connection"),
    ("button", "identify"),
    ("sensor", "audio_delay"),
}


def _load(name: str) -> dict:
    return json.loads((INTEGRATION / name).read_text(encoding="utf-8"))


def _resolve(data: object, strings: dict) -> object:
    """Replace each reference in strings.json by the text it points to."""
    if isinstance(data, dict):
        return {key: _resolve(value, strings) for key, value in data.items()}
    if isinstance(data, str) and (match := REFERENCE.match(data)):
        target: object = strings
        for part in match.group(1).split("::"):
            assert isinstance(target, dict), match.group(1)
            target = target[part]
        # Only one level of references, like Home Assistant's own translations
        assert isinstance(target, str), match.group(1)
        assert "[%key:" not in target, match.group(1)
        return target
    return data


def _keys(data: object, prefix: str = "") -> set[str]:
    """Return every key path in a nested dictionary, such as ``config.step.user``."""
    if not isinstance(data, dict):
        return set()
    paths: set[str] = set()
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        paths.add(path)
        paths |= _keys(value, path)
    return paths


# ------------------------------------------------------------ translated errors


@pytest.mark.parametrize(
    ("answer", "key", "placeholders"),
    [
        (False, "rejected", {"fields": "ScopeMode: Histogram"}),
        (None, "no_response", {"host": HOST}),
    ],
)
async def test_failed_commands_have_translated_errors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    answer: bool | None,
    key: str,
    placeholders: dict[str, str],
) -> None:
    """A refused or unanswered command explains itself in the user's language."""
    await _setup(hass, config_entry)
    fake_client.answer = answer
    scope = _entity_id(hass, "select", config_entry, "monitor_a_scope_mode")

    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "select", "select_option", scope, option="histogram")

    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == key
    assert err.value.translation_placeholders == placeholders


async def test_invalid_value_has_a_translated_error() -> None:
    """A value with control characters is refused before anything is sent."""
    entity = MagicMock()
    entity._client.host = HOST

    async def _refused() -> None:
        raise SmartViewValueError("line break in value")

    with pytest.raises(ServiceValidationError) as err:
        await async_send(entity, _refused(), {"Name": "x"})

    assert err.value.translation_key == "invalid_value"
    entity.async_write_ha_state.assert_not_called()


async def test_empty_name_has_a_translated_error(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A name of only spaces is refused."""
    await _setup(hass, config_entry)
    name = _entity_id(hass, "text", config_entry, "device_name")

    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "text", "set_value", name, value="   ")

    assert err.value.translation_key == "empty_name"
    assert fake_client.instances[0].sent == []


async def test_rename_cooldown_has_a_translated_error(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A second rename during the network restart says how long to wait."""
    await _setup(hass, config_entry)
    name = _entity_id(hass, "text", config_entry, "device_name")
    await _call(hass, "text", "set_value", name, value="Studio Scope")

    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "text", "set_value", name, value="Other Scope")

    assert err.value.translation_key == "rename_cooldown"
    assert 1 <= int(err.value.translation_placeholders["seconds"]) <= 30


async def test_rename_survives_the_network_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A SmartView may drop the connection before it acknowledges a rename: no error."""
    await _setup(hass, config_entry)
    fake_client.answer = None
    name = _entity_id(hass, "text", config_entry, "device_name")

    await _call(hass, "text", "set_value", name, value="Studio Scope")

    assert fake_client.instances[0].sent == ["SMARTVIEW DEVICE:\nName: Studio Scope\n\n"]


async def test_setup_retry_has_a_translated_reason(
    hass: HomeAssistant, fake_client: type[FakeClient]
) -> None:
    """A device that has never answered keeps the entry waiting, with a readable reason."""
    fake_client.online = False
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="SmartScope Duo",
        unique_id=HOST,
        data={CONF_HOST: HOST, CONF_PORT: PORT},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.error_reason_translation_key == "cannot_connect"
    assert entry.error_reason_translation_placeholders["host"] == HOST


# ---------------------------------------------------------- log when offline


async def test_offline_at_start_is_logged_once(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A switched-off device is mentioned once at info level, never as an error."""
    fake_client.online = False
    caplog.set_level(logging.INFO, logger=INTEGRATION_LOGGER)
    await _setup(hass, config_entry)

    lines = [record for record in caplog.records if "is not reachable" in record.getMessage()]
    assert len(lines) == 1
    assert lines[0].levelno == logging.INFO
    ours = [record for record in caplog.records if record.name.startswith(INTEGRATION_LOGGER)]
    assert not [record for record in ours if record.levelno >= logging.WARNING]


# ------------------------------------------------- icon and translation files


def test_icons_match_the_entities() -> None:
    """Every entity has an icon (or a device class that gives one); no stray icons."""
    entities = _load("strings.json")["entity"]
    icons = _load("icons.json")["entity"]
    expected = {
        (platform, key) for platform, keys in entities.items() for key in keys
    } - ICON_FROM_DEVICE_CLASS
    found = {(platform, key) for platform, keys in icons.items() for key in keys}
    assert found == expected
    for keys in icons.values():
        for icon in keys.values():
            assert icon["default"].startswith("mdi:")
            assert all(value.startswith("mdi:") for value in icon.get("state", {}).values())


def test_translations_are_complete() -> None:
    """English equals strings.json with its references filled in; Dutch has the same texts.

    Home Assistant reads a custom integration's translation files as they are,
    so only strings.json may point to another text; the files in translations/
    hold every text in full.
    """
    strings = _load("strings.json")
    assert _load("translations/en.json") == _resolve(strings, strings)
    assert _keys(_load("translations/nl.json")) == _keys(strings)
    for name in ("translations/en.json", "translations/nl.json"):
        assert "[%key:" not in (INTEGRATION / name).read_text(encoding="utf-8"), name


def test_every_exception_has_a_translation() -> None:
    """Every translation key raised in the code exists in strings.json."""
    exceptions = set(_load("strings.json")["exceptions"])
    used = {
        key
        for path in INTEGRATION.glob("*.py")
        for key in EXCEPTION_KEY.findall(path.read_text(encoding="utf-8"))
    }
    assert used == exceptions


# --------------------------------------------- unexpected values from the device


async def test_unreported_tally_border_is_unavailable(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A tally border the device does not report is not shown as off, and cannot be used."""
    await _setup(hass, config_entry)
    client = fake_client.instances[0]
    client.state.monitors["A"].pop("Border")
    client.push("MONITOR A:\nBrightness: 100\n\n")
    await hass.async_block_till_done()

    assert _state(hass, "switch", config_entry, "monitor_a_tally") == STATE_UNAVAILABLE
    assert _state(hass, "switch", config_entry, "monitor_b_tally") == STATE_OFF


async def test_setting_is_usable_once_reported(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A setting the model supports but the device did not report waits for the device."""
    monkeypatch.delitem(mock_smartview.DUMP_BLOCKS["MONITOR B"], "Saturation")
    await _setup(hass, config_entry)
    client = fake_client.instances[0]
    saturation = _entity_id(hass, "number", config_entry, "monitor_b_saturation")

    assert _state(hass, "number", config_entry, "monitor_b_saturation") == STATE_UNAVAILABLE
    assert _state(hass, "number", config_entry, "monitor_a_saturation") == "128"

    # Nothing reaches the device while the setting is unknown
    await _call(hass, "number", "set_value", saturation, value=200)
    assert client.sent == []

    client.push("MONITOR B:\nSaturation: 90\n\n")
    await hass.async_block_till_done()

    assert _state(hass, "number", config_entry, "monitor_b_saturation") == "90"


async def test_audio_monitor_odd_values_show_as_unknown(
    hass: HomeAssistant,
    audio_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unexpected Audio Monitor values are unknown; ST 2110 models get extra sources."""
    blocks = mock_smartview.AUDIO_MONITOR_BLOCKS
    monkeypatch.setitem(blocks["AUDIO OUTPUT"], "Audio delay in ms", "40")
    monkeypatch.setitem(blocks, "ST2110", {"SDI Output Level": "A"})
    fake_client.kind = "audio_monitor"
    await _setup(hass, audio_entry)

    assert _state(hass, "sensor", audio_entry, "audio_delay") == "40"
    assert _state(hass, "sensor", audio_entry, "sdi_output_level") == "A"
    audio_input = hass.states.get(_entity_id(hass, "select", audio_entry, "audio_input"))
    assert audio_input is not None
    assert len(audio_input.attributes["options"]) > 34

    client = fake_client.instances[-1]
    client.state.block("AUDIO OUTPUT").pop("Mute")
    client.push("AUDIO OUTPUT:\nAudio delay in ms: soon\n\n")
    await hass.async_block_till_done()

    assert _state(hass, "sensor", audio_entry, "audio_delay") == STATE_UNKNOWN
    assert _state(hass, "switch", audio_entry, "mute") == STATE_UNAVAILABLE

    client.push("AUDIO OUTPUT:\nMute: maybe\n\n")
    await hass.async_block_till_done()

    # Reported again: usable, but a value the integration cannot read is unknown
    assert _state(hass, "switch", audio_entry, "mute") == STATE_UNKNOWN

    client.push("AUDIO OUTPUT:\nMute: false\n\n")
    await hass.async_block_till_done()

    assert _state(hass, "switch", audio_entry, "mute") == STATE_OFF


def test_helpers_handle_missing_values() -> None:
    """Missing or unreadable flags stay unknown; MAC addresses in lists are masked too."""
    assert _flag(None) is None
    assert _flag("maybe") is None
    assert _flag(" 1 ") is True
    assert _flag("OFF") is False
    assert _mask(["SmartScopeDuo-7c2e0d000001", 5]) == ["SmartScopeDuo-xxxxxxxxxxxx", 5]
