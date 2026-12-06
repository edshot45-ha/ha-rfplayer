"""Prises et modules Chacon/DIO en marche/arrêt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RfplayerConfigEntry
from .const import CONF_ADDRESS, CONF_DEVICE_KIND, KIND_SWITCH, PROTOCOL_CHACON, CONF_PROTOCOL, SUBENTRY_CHACON_DEVICE
from .entity import RfplayerSubentryEntity, manufacturer_for as _maker
from .protocol import RfplayerError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée une entité interrupteur par appareil Chacon/DIO de type « prise »."""
    for subentry in entry.subentries.values():
        if (
            subentry.subentry_type == SUBENTRY_CHACON_DEVICE
            and subentry.data[CONF_DEVICE_KIND] == KIND_SWITCH
        ):
            async_add_entities(
                [ChaconSwitch(entry, subentry)],
                config_subentry_id=subentry.subentry_id,
            )


class ChaconSwitch(RfplayerSubentryEntity, SwitchEntity, RestoreEntity):
    """Prise Chacon/DIO. L'état est supposé : le module ne renvoie rien."""

    _attr_assumed_state = True
    _attr_name = None

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        super().__init__(entry, subentry, "switch", manufacturer=_maker(subentry))
        self._address: int = subentry.data[CONF_ADDRESS]
        self._protocol: str = subentry.data.get(CONF_PROTOCOL, PROTOCOL_CHACON)
        self._attr_is_on = False

    async def async_added_to_hass(self) -> None:
        """Reprend le dernier état connu après un redémarrage."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON

    async def _send(self, action: str) -> None:
        try:
            await self._client.send_order(action, self._protocol, self._address)
        except RfplayerError as err:
            raise HomeAssistantError(f"Envoi impossible : {err}") from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Allume."""
        await self._send("ON")
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Éteint."""
        await self._send("OFF")
        self._attr_is_on = False
        self.async_write_ha_state()
