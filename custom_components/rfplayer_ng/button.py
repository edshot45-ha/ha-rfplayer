"""Bouton d'appairage des modules Chacon/DIO."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RfplayerConfigEntry
from .const import CONF_ADDRESS, PROTOCOL_CHACON, SUBENTRY_CHACON_DEVICE
from .entity import RfplayerSubentryEntity
from .protocol import RfplayerError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée un bouton « Appairer » par appareil Chacon/DIO piloté."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_CHACON_DEVICE:
            async_add_entities(
                [ChaconPairButton(entry, subentry)],
                config_subentry_id=subentry.subentry_id,
            )


class ChaconPairButton(RfplayerSubentryEntity, ButtonEntity):
    """Envoie l'ordre d'association : mettre d'abord le module en mode appairage."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "pair"

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        super().__init__(entry, subentry, "pair")
        self._address: int = subentry.data[CONF_ADDRESS]

    async def async_press(self) -> None:
        """Envoie ASSOC CHACON ID x."""
        try:
            await self._client.send_order("ASSOC", PROTOCOL_CHACON, self._address)
        except RfplayerError as err:
            raise HomeAssistantError(f"Envoi impossible : {err}") from err
