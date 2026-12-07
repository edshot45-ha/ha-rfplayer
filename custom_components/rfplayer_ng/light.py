"""Éclairages et variateurs Chacon/DIO."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RfplayerConfigEntry
from .const import (
    CONF_ADDRESS,
    CONF_DEVICE_KIND,
    CONF_PROTOCOL,
    KIND_DIMMER,
    KIND_LIGHT,
    PROTOCOL_CHACON,
    SUBENTRY_CHACON_DEVICE,
)
from .entity import RfplayerSubentryEntity
from .entity import manufacturer_for as _maker
from .protocol import RfplayerError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée une lumière par appareil Chacon/DIO de type éclairage ou variateur."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_CHACON_DEVICE:
            continue
        kind = subentry.data[CONF_DEVICE_KIND]
        if kind in (KIND_LIGHT, KIND_DIMMER):
            async_add_entities(
                [ChaconLight(entry, subentry, dimmable=kind == KIND_DIMMER)],
                config_subentry_id=subentry.subentry_id,
            )


def brightness_to_percent(brightness: int) -> int:
    """Convertit une luminosité 1-255 en pourcentage 1-100."""
    return max(1, min(100, round(brightness * 100 / 255)))


class ChaconLight(RfplayerSubentryEntity, LightEntity, RestoreEntity):
    """Lumière Chacon/DIO, avec ou sans variation. État supposé."""

    _attr_assumed_state = True
    _attr_name = None

    def __init__(self, entry: RfplayerConfigEntry, subentry, dimmable: bool) -> None:
        super().__init__(entry, subentry, "light", manufacturer=_maker(subentry))
        self._address: int = subentry.data[CONF_ADDRESS]
        self._protocol: str = subentry.data.get(CONF_PROTOCOL, PROTOCOL_CHACON)
        self._dimmable = dimmable
        mode = ColorMode.BRIGHTNESS if dimmable else ColorMode.ONOFF
        self._attr_color_mode = mode
        self._attr_supported_color_modes = {mode}
        self._attr_is_on = False
        self._attr_brightness = 255 if dimmable else None

    async def async_added_to_hass(self) -> None:
        """Reprend le dernier état connu après un redémarrage."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON
            if self._dimmable and last.attributes.get(ATTR_BRIGHTNESS):
                self._attr_brightness = int(last.attributes[ATTR_BRIGHTNESS])

    async def _send(self, action: str, **kwargs: Any) -> None:
        try:
            await self._client.send_order(action, self._protocol, self._address, **kwargs)
        except RfplayerError as err:
            raise HomeAssistantError(f"Envoi impossible : {err}") from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Allume, éventuellement à une luminosité donnée."""
        if self._dimmable and ATTR_BRIGHTNESS in kwargs:
            brightness = int(kwargs[ATTR_BRIGHTNESS])
            await self._send("DIM", dim=brightness_to_percent(brightness))
            self._attr_brightness = brightness
        else:
            await self._send("ON")
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Éteint."""
        await self._send("OFF")
        self._attr_is_on = False
        self.async_write_ha_state()
