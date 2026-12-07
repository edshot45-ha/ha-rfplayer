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
    CONF_OREGON_ID,
    CONF_PARROT_KIND,
    CONF_PORT,
    CONF_PROTOCOL,
    CONF_REMOTE_ID,
    CONF_SENSOR_CLASS,
    CONF_SENSOR_ID,
    DEVICE_KINDS,
    DEVICE_PROTOCOLS,
    DOMAIN,
    KIND_DIMMER,
    KIND_SWITCH,
    PARROT_KIND_SENSOR,
    PARROT_KIND_SWITCH,
    PARROT_KINDS,
    PARROT_SENSOR_CLASSES,
    PROTOCOL_CHACON,
    SENSOR_CLASSES,
    SUBENTRY_CHACON_DEVICE,
    SUBENTRY_CHACON_REMOTE,
    SUBENTRY_CHACON_SENSOR,
    SUBENTRY_OREGON_SENSOR,
    SUBENTRY_PARROT_DEVICE,
)
from .protocol import (
    PARROT_MAX_ADDRESS,
    PARROT_MAX_RX_ADDRESS,
    RfplayerClient,
    RfplayerError,
    format_address,
    parse_address,
)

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
            SUBENTRY_CHACON_SENSOR: ChaconSensorSubentryFlow,
            SUBENTRY_OREGON_SENSOR: OregonSensorSubentryFlow,
            SUBENTRY_PARROT_DEVICE: ParrotDeviceSubentryFlow,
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


def _used_addresses(
    entry: ConfigEntry, protocol: str, exclude: str | None = None
) -> set[int]:
    return {
        sub.data[CONF_ADDRESS]
        for sub_id, sub in entry.subentries.items()
        if sub.subentry_type == SUBENTRY_CHACON_DEVICE
        and sub.data.get(CONF_PROTOCOL, PROTOCOL_CHACON) == protocol
        and sub_id != exclude
    }


def _parse_number(value: Any, maximum: int = 0xFFFFFFFF) -> int | None:
    """Lit un nombre décimal ou hexadécimal (préfixe 0x)."""
    try:
        number = int(str(value).strip(), 0)
    except ValueError:
        return None
    return number if 0 <= number <= maximum else None


def _select(options: list[str], key: str) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options, mode=SelectSelectorMode.LIST, translation_key=key
        )
    )


class _SimpleSubentryFlow(ConfigSubentryFlow):
    """Base : un même formulaire pour l'ajout et la modification."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        raise NotImplementedError

    def _validate(
        self, user_input: dict[str, Any], exclude: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        raise NotImplementedError

    def _default_title(self, data: dict[str, Any]) -> str:
        raise NotImplementedError

    def _defaults_from(self, title: str, data: dict[str, Any]) -> dict[str, Any]:
        return {CONF_NAME: title, **data}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Formulaire d'ajout."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = self._validate(user_input, None)
            if data is not None:
                return self.async_create_entry(
                    title=user_input[CONF_NAME].strip() or self._default_title(data),
                    data=data,
                )
        return self.async_show_form(
            step_id="user", data_schema=self._schema(user_input or {}), errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Formulaire de modification."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = self._validate(user_input, subentry.subentry_id)
            if data is not None:
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    title=user_input[CONF_NAME].strip() or subentry.title,
                    data=data,
                )
        defaults = user_input or self._defaults_from(subentry.title, dict(subentry.data))
        return self.async_show_form(
            step_id="reconfigure", data_schema=self._schema(defaults), errors=errors
        )


class ChaconDeviceSubentryFlow(_SimpleSubentryFlow):
    """Appareil piloté : prise, module ou éclairage Chacon/DIO ou Edisio."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(),
                vol.Required(
                    CONF_PROTOCOL, default=defaults.get(CONF_PROTOCOL, "chacon")
                ): _select(list(DEVICE_PROTOCOLS), CONF_PROTOCOL),
                vol.Required(
                    CONF_ADDRESS, default=str(defaults.get(CONF_ADDRESS, ""))
                ): TextSelector(),
                vol.Required(
                    CONF_DEVICE_KIND, default=defaults.get(CONF_DEVICE_KIND, KIND_SWITCH)
                ): _select(DEVICE_KINDS, CONF_DEVICE_KIND),
            }
        )

    def _defaults_from(self, title: str, data: dict[str, Any]) -> dict[str, Any]:
        return {
            CONF_NAME: title,
            CONF_PROTOCOL: data.get(CONF_PROTOCOL, PROTOCOL_CHACON).lower(),
            CONF_ADDRESS: format_address(data[CONF_ADDRESS]),
            CONF_DEVICE_KIND: data[CONF_DEVICE_KIND],
        }

    def _validate(
        self, user_input: dict[str, Any], exclude: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        protocol = DEVICE_PROTOCOLS.get(
            str(user_input.get(CONF_PROTOCOL, "chacon")).lower(), PROTOCOL_CHACON
        )
        try:
            address = parse_address(user_input[CONF_ADDRESS])
        except ValueError:
            return None, {CONF_ADDRESS: "invalid_address"}
        if address in _used_addresses(self._get_entry(), protocol, exclude):
            return None, {CONF_ADDRESS: "address_in_use"}
        if protocol != PROTOCOL_CHACON and user_input[CONF_DEVICE_KIND] == KIND_DIMMER:
            return None, {CONF_DEVICE_KIND: "dimmer_not_supported"}
        return {
            CONF_PROTOCOL: protocol,
            CONF_ADDRESS: address,
            CONF_DEVICE_KIND: user_input[CONF_DEVICE_KIND],
        }, {}

    def _default_title(self, data: dict[str, Any]) -> str:
        return f"{data[CONF_PROTOCOL].capitalize()} {format_address(data[CONF_ADDRESS])}"


class ChaconRemoteSubentryFlow(_SimpleSubentryFlow):
    """Télécommande ou interrupteur mural Chacon/DIO."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(),
                vol.Required(
                    CONF_REMOTE_ID, default=str(defaults.get(CONF_REMOTE_ID, ""))
                ): TextSelector(),
            }
        )

    def _validate(
        self, user_input: dict[str, Any], exclude: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        remote_id = _parse_number(user_input[CONF_REMOTE_ID])
        if remote_id is None:
            return None, {CONF_REMOTE_ID: "invalid_remote_id"}
        return {CONF_REMOTE_ID: remote_id}, {}

    def _default_title(self, data: dict[str, Any]) -> str:
        return f"Télécommande {data[CONF_REMOTE_ID]}"


class ChaconSensorSubentryFlow(_SimpleSubentryFlow):
    """Détecteur Chacon/DIO : ouverture de porte, fenêtre, mouvement."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(),
                vol.Required(
                    CONF_SENSOR_ID, default=str(defaults.get(CONF_SENSOR_ID, ""))
                ): TextSelector(),
                vol.Required(
                    CONF_SENSOR_CLASS, default=defaults.get(CONF_SENSOR_CLASS, "door")
                ): _select(SENSOR_CLASSES, CONF_SENSOR_CLASS),
            }
        )

    def _validate(
        self, user_input: dict[str, Any], exclude: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        sensor_id = _parse_number(user_input[CONF_SENSOR_ID])
        if sensor_id is None:
            return None, {CONF_SENSOR_ID: "invalid_remote_id"}
        return {
            CONF_SENSOR_ID: sensor_id,
            CONF_SENSOR_CLASS: user_input[CONF_SENSOR_CLASS],
        }, {}

    def _default_title(self, data: dict[str, Any]) -> str:
        return f"Détecteur {data[CONF_SENSOR_ID]}"


class OregonSensorSubentryFlow(_SimpleSubentryFlow):
    """Sonde Oregon Scientific (température, humidité…)."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(),
                vol.Required(
                    CONF_OREGON_ID, default=str(defaults.get(CONF_OREGON_ID, ""))
                ): TextSelector(),
            }
        )

    def _validate(
        self, user_input: dict[str, Any], exclude: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        oregon_id = _parse_number(user_input[CONF_OREGON_ID], 0xFFFF)
        if oregon_id is None:
            return None, {CONF_OREGON_ID: "invalid_oregon_id"}
        return {CONF_OREGON_ID: oregon_id}, {}

    def _default_title(self, data: dict[str, Any]) -> str:
        oregon_id = data[CONF_OREGON_ID]
        return f"Sonde Oregon canal {oregon_id & 0xFF}"


def _used_parrot_addresses(entry: ConfigEntry, exclude: str | None = None) -> set[int]:
    return {
        sub.data[CONF_ADDRESS]
        for sub_id, sub in entry.subentries.items()
        if sub.subentry_type == SUBENTRY_PARROT_DEVICE and sub_id != exclude
    }


def _first_free_parrot_address(entry: ConfigEntry) -> str:
    used = _used_parrot_addresses(entry)
    for number in range(PARROT_MAX_ADDRESS + 1):
        if number not in used:
            return format_address(number)
    return ""


class ParrotDeviceSubentryFlow(_SimpleSubentryFlow):
    """Appareil appris en mode Parrot (copie de la trame d'une télécommande)."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        address = defaults.get(CONF_ADDRESS) or _first_free_parrot_address(
            self._get_entry()
        )
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(),
                vol.Required(
                    CONF_PARROT_KIND,
                    default=defaults.get(CONF_PARROT_KIND, PARROT_KIND_SWITCH),
                ): _select(PARROT_KINDS, CONF_PARROT_KIND),
                vol.Required(CONF_ADDRESS, default=str(address)): TextSelector(),
                vol.Required(
                    CONF_SENSOR_CLASS,
                    default=defaults.get(CONF_SENSOR_CLASS, "opening"),
                ): _select(PARROT_SENSOR_CLASSES, CONF_SENSOR_CLASS),
            }
        )

    def _defaults_from(self, title: str, data: dict[str, Any]) -> dict[str, Any]:
        return {
            CONF_NAME: title,
            CONF_PARROT_KIND: data[CONF_PARROT_KIND],
            CONF_ADDRESS: format_address(data[CONF_ADDRESS]),
            CONF_SENSOR_CLASS: data.get(CONF_SENSOR_CLASS, "opening"),
        }

    def _validate(
        self, user_input: dict[str, Any], exclude: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        kind = user_input[CONF_PARROT_KIND]
        try:
            address = parse_address(user_input[CONF_ADDRESS])
        except ValueError:
            return None, {CONF_ADDRESS: "invalid_parrot_address"}
        if address > PARROT_MAX_ADDRESS:
            return None, {CONF_ADDRESS: "invalid_parrot_address"}
        if kind == PARROT_KIND_SENSOR and address > PARROT_MAX_RX_ADDRESS:
            return None, {CONF_ADDRESS: "sensor_address"}
        if address in _used_parrot_addresses(self._get_entry(), exclude):
            return None, {CONF_ADDRESS: "address_in_use"}
        data: dict[str, Any] = {CONF_PARROT_KIND: kind, CONF_ADDRESS: address}
        if kind == PARROT_KIND_SENSOR:
            data[CONF_SENSOR_CLASS] = user_input[CONF_SENSOR_CLASS]
        return data, {}

    def _default_title(self, data: dict[str, Any]) -> str:
        return f"Parrot {format_address(data[CONF_ADDRESS])}"
