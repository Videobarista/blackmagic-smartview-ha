"""Base entities for the Blackmagic SmartView, SmartScope and Audio Monitor integration."""

from __future__ import annotations

from collections.abc import Awaitable
import logging

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import SmartViewConfigEntry
from .client import (
    MONITOR_IDS,
    SmartViewClient,
    SmartViewCommandError,
    SmartViewError,
    SmartViewValueError,
)
from .const import (
    COMMON_FIELDS,
    DEFAULT_NAME,
    DOMAIN,
    MANUFACTURER,
    MODEL_FIELDS,
    NAME_MAX_LENGTH,
)

_LOGGER = logging.getLogger(__name__)


def monitor_ids(client: SmartViewClient) -> list[str]:
    """Return the monitor letters of the device (A, B, ... at most H; none for audio)."""
    if client.state.is_audio_monitor:
        return []
    reported = [monitor for monitor in MONITOR_IDS if monitor in client.state.monitors]
    if reported:
        return reported
    count = client.state.monitor_count or 1
    return list(MONITOR_IDS[:count])


def monitor_supports(client: SmartViewClient, monitor: str, field: str) -> bool:
    """Return True if a monitor supports a field.

    A field is supported when the device reports it in its state dump, when
    every model supports it, or when the model is known to support it.
    """
    if field in client.state.monitors.get(monitor, {}):
        return True
    if field in COMMON_FIELDS:
        return True
    model = client.state.model or ""
    return any(name in model and field in fields for name, fields in MODEL_FIELDS.items())


class SmartViewEntity(Entity):
    """Base class for all SmartView entities."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: SmartViewConfigEntry, key: str) -> None:
        """Initialise the entity."""
        self._client = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        state = self._client.state
        model = state.model
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=model,
            name=(state.name or "")[:NAME_MAX_LENGTH] or model or DEFAULT_NAME,
            sw_version=(f"Protocol {state.protocol_version}" if state.protocol_version else None),
        )

    @property
    def available(self) -> bool:
        """Return True when the device is connected."""
        return self._client.connected

    async def async_added_to_hass(self) -> None:
        """Subscribe to client updates."""
        self.async_on_remove(self._client.add_listener(self._handle_client_update))

    @callback
    def _handle_client_update(self) -> None:
        """Write the new state."""
        self.async_write_ha_state()


class SmartViewMonitorEntity(SmartViewEntity):
    """Base class for entities that belong to one monitor (A, B)."""

    # The setting a control shows and changes; None for entities without a value
    _value_field: str | None = None

    def __init__(self, entry: SmartViewConfigEntry, monitor: str, key: str) -> None:
        """Initialise the entity."""
        super().__init__(entry, f"monitor_{monitor.lower()}_{key}")
        self._monitor = monitor
        self._attr_translation_placeholders = {"monitor": monitor}

    @property
    def available(self) -> bool:
        """Return True when connected and the device has reported this setting.

        A control whose value the device never reported stays unavailable, so it
        cannot be used while Home Assistant does not know the setting.
        """
        if not super().available:
            return False
        return self._value_field is None or self._value_field in self.monitor_state

    @property
    def monitor_state(self) -> dict[str, str]:
        """Return the reported fields of this monitor."""
        return self._client.state.monitors.get(self._monitor, {})

    async def _async_set(self, fields: dict[str, str]) -> None:
        """Send settings to this monitor."""
        await async_send(self, self._client.set_monitor(self._monitor, fields), fields)


class AudioMonitorEntity(SmartViewEntity):
    """Base class for entities of an Audio Monitor setting (one field in one block)."""

    def __init__(self, entry: SmartViewConfigEntry, key: str, block: str, field: str) -> None:
        """Initialise the entity."""
        super().__init__(entry, key)
        self._block = block
        self._field = field

    @property
    def available(self) -> bool:
        """Return True when connected and the device has reported this setting.

        A control whose value the device never reported stays unavailable, so it
        cannot be used while Home Assistant does not know the setting.
        """
        return super().available and self.reported is not None

    @property
    def reported(self) -> str | None:
        """Return the value the device reports for this setting."""
        return self._client.state.block(self._block).get(self._field)

    async def _async_send(self, fields: dict[str, str]) -> None:
        """Send fields of this entity's block to the device."""
        await async_send(self, self._client.send_block(self._block, fields), fields)


async def async_send(entity: SmartViewEntity, command: Awaitable[None], fields: object) -> None:
    """Await a client command and turn failures into a readable error in Home Assistant."""
    try:
        await command
    except SmartViewValueError as err:
        _LOGGER.debug("Refused to send to %s: %s", entity._client.host, err)
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_value"
        ) from err
    except SmartViewCommandError as err:
        _LOGGER.debug("Rejected by %s: %s", entity._client.host, err)
        entity.async_write_ha_state()
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="rejected",
            translation_placeholders={"fields": _describe(fields)},
        ) from err
    except SmartViewError as err:
        _LOGGER.debug("Command to %s failed: %s", entity._client.host, err)
        entity.async_write_ha_state()
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="no_response",
            translation_placeholders={"host": entity._client.host},
        ) from err


def _describe(fields: object) -> str:
    """Return the fields of a command as readable text, e.g. ``Border: Red``."""
    if isinstance(fields, dict):
        return ", ".join(f"{key}: {value}" for key, value in fields.items())
    return str(fields)
