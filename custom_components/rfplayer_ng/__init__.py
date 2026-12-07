"""Intégration RFPlayer NG pour Home Assistant."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_DEVICE_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_ACTION,
    ATTR_ADDRESS,
    ATTR_COMMAND,
    ATTR_REMINDER,
    CONF_PORT,
    DOMAIN,
    EVENT_FRAME_RECEIVED,
    MANUFACTURER,
    SERVICE_PARROT_LEARN,
    SERVICE_SEND_COMMAND,
    SIGNAL_FRAME,
)
from .protocol import RfplayerClient, RfplayerError, RfplayerFrame, parse_address

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
    Platform.LIGHT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type RfplayerConfigEntry = ConfigEntry[RfplayerClient]

SEND_COMMAND_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_COMMAND): cv.string,
        vol.Optional(CONF_DEVICE_ID): cv.string,
    }
)

PARROT_LEARN_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ADDRESS): cv.string,
        vol.Optional(ATTR_ACTION, default="on"): vol.In(["on", "off"]),
        vol.Optional(ATTR_REMINDER): cv.string,
    }
)


def _connected_client(hass: HomeAssistant) -> RfplayerClient:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        if entry.runtime_data.connected:
            return entry.runtime_data
    raise HomeAssistantError("Aucun RFPlayer connecté")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Déclare les actions : commande brute et apprentissage Parrot."""

    async def _send_command(call: ServiceCall) -> None:
        client = _connected_client(hass)
        command: str = call.data[ATTR_COMMAND].strip()
        if command.upper().startswith("ZIA++"):
            command = command[5:]
        try:
            await client.send(command)
        except RfplayerError as err:
            raise HomeAssistantError(str(err)) from err

    async def _parrot_learn(call: ServiceCall) -> None:
        client = _connected_client(hass)
        try:
            await client.parrot_learn(
                parse_address(call.data[ATTR_ADDRESS]),
                call.data[ATTR_ACTION],
                call.data.get(ATTR_REMINDER),
            )
        except (RfplayerError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err

    hass.services.async_register(
        DOMAIN, SERVICE_SEND_COMMAND, _send_command, schema=SEND_COMMAND_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_PARROT_LEARN, _parrot_learn, schema=PARROT_LEARN_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RfplayerConfigEntry) -> bool:
    """Connecte le RFPlayer et crée les entités."""
    client = RfplayerClient(entry.data[CONF_PORT])
    try:
        info = await client.connect()
    except RfplayerError as err:
        raise ConfigEntryNotReady(str(err)) from err

    entry.runtime_data = client

    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        manufacturer=MANUFACTURER,
        model="RFPlayer RFP1000",
        name="RFPlayer",
        sw_version=info.firmware,
        serial_number=info.mac,
    )

    @callback
    def _on_frame(frame: RfplayerFrame) -> None:
        hass.bus.async_fire(
            EVENT_FRAME_RECEIVED,
            {
                "protocol": frame.protocol_name,
                "id": frame.device_id
                if frame.device_id is not None
                else frame.adr_channel,
                "action": frame.action,
                "measures": frame.measures,
                "info_type": frame.info_type,
                "sub_type": frame.sub_type,
                "rf_level": frame.rf_level,
                "infos": frame.infos,
            },
        )
        async_dispatcher_send(hass, SIGNAL_FRAME.format(entry.entry_id), frame)

    @callback
    def _on_disconnect() -> None:
        _LOGGER.warning("RFPlayer déconnecté, nouvelle tentative de connexion")
        hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(client.add_frame_listener(_on_frame))
    entry.async_on_unload(client.add_disconnect_listener(_on_disconnect))
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_update))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_on_update(
    hass: HomeAssistant, entry: RfplayerConfigEntry
) -> None:
    """Recharge l'intégration quand un appareil est ajouté ou retiré."""
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: RfplayerConfigEntry) -> bool:
    """Décharge l'intégration et ferme le port série."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.disconnect()
    return unloaded
