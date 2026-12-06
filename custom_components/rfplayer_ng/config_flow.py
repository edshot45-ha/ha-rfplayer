"""Assistant de configuration du RFPlayer NG."""

from __future__ import annotations

import logging
import os
from typing import Any

import serial.tools.list_ports
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_ADDRESS,
    CONF_DEVICE_KIND,
    CONF_PORT,
    CONF_REMOTE_ID,
    DEVICE_KINDS,
    DOMAIN,
    KIND_SWITCH,
    SUBENTRY_CHACON_DEVICE,
    SUBENTRY_CHACON_REMOTE,
)
from .protocol import RfplayerClient, RfplayerError, format_address, parse_address

_LOGGER = logging.getLogger(__name__)

CONF_MANUAL_PATH = "manual"


BY_ID_DIR = "/dev/serial/by-id"


def _serial_by_id(device: str) -> str:
    """Renvoie le chemin stable /dev/serial/by-id d'un port, s'il existe."""
    if not os.path.isdir(BY_ID_DIR):
        return device
    for name in os.listdir(BY_ID_DIR):
        link = os.path.join(BY_ID_DIR, name)
        if os.path.realpath(link) == os.path.realpath(device):
            return link
    return device


def _list_serial_ports() -> dict[str, str]:
    """Liste les ports série, en privilégiant les chemins stables /dev/serial/by-id."""
    ports: dict[str, str] = {}
    for port in serial.tools.list_ports.comports():
        path = _serial_by_id(port.device)
        label = f"{port.device} - {port.description or 'Port série'}"
        if port.manufacturer:
            label += f" ({port.manufacturer})"
        ports[path] = label
    return ports


async def _async_test_port(port: str) -> str | None:
    """Vérifie qu'un RFPlayer répond sur le port ; renvoie son adresse MAC."""
    client = RfplayerClient(port)
    try:
        info = await client.connect()
    finally:
        await client.disconnect()
    return info.mac


class RfplayerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ajout du RFPlayer."""

    VERSION = 1

    def __init__(self) -> None:
        self._ports: dict[str, str] = {}

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Types d'appareils que l'on peut ajouter sous le RFPlayer."""
        return {
            SUBENTRY_CHACON_DEVICE: ChaconDeviceSubentryFlow,
            SUBENTRY_CHACON_REMOTE: ChaconRemoteSubentryFlow,
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choix du port série."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_PORT] == CONF_MANUAL_PATH:
                return await self.async_step_manual()
            return await self._async_create(user_input[CONF_PORT], errors, "user")

        self._ports = await self.hass.async_add_executor_job(_list_serial_ports)
        if not self._ports:
            return await self.async_step_manual()
        options = {**self._ports, CONF_MANUAL_PATH: "Saisir le chemin à la main"}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_PORT): vol.In(options)}),
            errors=errors,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Saisie manuelle du chemin du port série."""
        errors: dict[str, str] = {}
        if user_input is not None:
            return await self._async_create(user_input[CONF_PORT], errors, "manual")
        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {vol.Required(CONF_PORT, default="/dev/ttyUSB0"): str}
            ),
            errors=errors,
        )

    async def _async_create(
        self, port: str, errors: dict[str, str], step_id: str
    ) -> ConfigFlowResult:
        try:
            mac = await _async_test_port(port)
        except RfplayerError as err:
            _LOGGER.debug("Test du port %s en échec : %s", port, err)
            errors["base"] = "cannot_connect"
        else:
            if mac:
                await self.async_set_unique_id(mac)
                self._abort_if_unique_id_configured(updates={CONF_PORT: port})
            return self.async_create_entry(title="RFPlayer", data={CONF_PORT: port})

        if step_id == "manual":
            return self.async_show_form(
                step_id="manual",
                data_schema=vol.Schema({vol.Required(CONF_PORT, default=port): str}),
                errors=errors,
            )
        options = {**self._ports, CONF_MANUAL_PATH: "Saisir le chemin à la main"}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_PORT, default=port): vol.In(options)}
            ),
            errors=errors,
        )


def _used_addresses(entry: ConfigEntry, exclude: str | None = None) -> set[int]:
    return {
        sub.data[CONF_ADDRESS]
        for sub_id, sub in entry.subentries.items()
        if sub.subentry_type == SUBENTRY_CHACON_DEVICE and sub_id != exclude
    }


class ChaconDeviceSubentryFlow(ConfigSubentryFlow):
    """Ajout d'une prise, d'un module ou d'un variateur Chacon/DIO piloté."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(),
                vol.Required(
                    CONF_ADDRESS, default=defaults.get(CONF_ADDRESS, "")
                ): TextSelector(),
                vol.Required(
                    CONF_DEVICE_KIND, default=defaults.get(CONF_DEVICE_KIND, KIND_SWITCH)
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=DEVICE_KINDS,
                        mode=SelectSelectorMode.LIST,
                        translation_key=CONF_DEVICE_KIND,
                    )
                ),
            }
        )

    def _validate(
        self, user_input: dict[str, Any], exclude: str | None = None
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        errors: dict[str, str] = {}
        try:
            address = parse_address(user_input[CONF_ADDRESS])
        except ValueError:
            errors[CONF_ADDRESS] = "invalid_address"
            return None, errors
        if address in _used_addresses(self._get_entry(), exclude):
            errors[CONF_ADDRESS] = "address_in_use"
            return None, errors
        return {
            CONF_ADDRESS: address,
            CONF_DEVICE_KIND: user_input[CONF_DEVICE_KIND],
        }, errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Formulaire d'ajout."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = self._validate(user_input)
            if data is not None:
                return self.async_create_entry(
                    title=user_input[CONF_NAME].strip()
                    or f"Chacon {format_address(data[CONF_ADDRESS])}",
                    data=data,
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self._schema(user_input or {}),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Modification d'un appareil existant."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = self._validate(user_input, exclude=subentry.subentry_id)
            if data is not None:
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    title=user_input[CONF_NAME].strip() or subentry.title,
                    data=data,
                )
        defaults = user_input or {
            CONF_NAME: subentry.title,
            CONF_ADDRESS: format_address(subentry.data[CONF_ADDRESS]),
            CONF_DEVICE_KIND: subentry.data[CONF_DEVICE_KIND],
        }
        return self.async_show_form(
            step_id="reconfigure", data_schema=self._schema(defaults), errors=errors
        )


class ChaconRemoteSubentryFlow(ConfigSubentryFlow):
    """Ajout d'une télécommande ou d'un interrupteur mural Chacon/DIO reçu."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(),
                vol.Required(
                    CONF_REMOTE_ID, default=str(defaults.get(CONF_REMOTE_ID, ""))
                ): TextSelector(),
            }
        )

    @staticmethod
    def _parse(value: str) -> int | None:
        try:
            number = int(value.strip(), 0)
        except ValueError:
            return None
        return number if 0 <= number <= 0xFFFFFFFF else None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Formulaire d'ajout."""
        errors: dict[str, str] = {}
        if user_input is not None:
            remote_id = self._parse(user_input[CONF_REMOTE_ID])
            if remote_id is None:
                errors[CONF_REMOTE_ID] = "invalid_remote_id"
            else:
                return self.async_create_entry(
                    title=user_input[CONF_NAME].strip() or f"Télécommande {remote_id}",
                    data={CONF_REMOTE_ID: remote_id},
                )
        return self.async_show_form(
            step_id="user", data_schema=self._schema(user_input or {}), errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Modification d'une télécommande existante."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            remote_id = self._parse(user_input[CONF_REMOTE_ID])
            if remote_id is None:
                errors[CONF_REMOTE_ID] = "invalid_remote_id"
            else:
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    title=user_input[CONF_NAME].strip() or subentry.title,
                    data={CONF_REMOTE_ID: remote_id},
                )
        defaults = user_input or {
            CONF_NAME: subentry.title,
            CONF_REMOTE_ID: subentry.data[CONF_REMOTE_ID],
        }
        return self.async_show_form(
            step_id="reconfigure", data_schema=self._schema(defaults), errors=errors
        )
