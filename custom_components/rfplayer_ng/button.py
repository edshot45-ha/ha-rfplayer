"""Boutons : appairage Chacon/Edisio, apprentissage et envoi Parrot."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RfplayerConfigEntry
from .const import (
    CONF_ADDRESS,
    CONF_PARROT_KIND,
    CONF_PROTOCOL,
    PARROT_KIND_BUTTON,
    PARROT_KIND_SWITCH,
    PROTOCOL_CHACON,
    PROTOCOL_PARROT,
    SUBENTRY_CHACON_DEVICE,
    SUBENTRY_PARROT_DEVICE,
)
from .entity import RfplayerSubentryEntity
from .entity import manufacturer_for as _maker
from .protocol import RfplayerError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée les boutons de chaque appareil."""
    for subentry in entry.subentries.values():
        entities: list[ButtonEntity] = []
        if subentry.subentry_type == SUBENTRY_CHACON_DEVICE:
            entities.append(ChaconPairButton(entry, subentry))
        elif subentry.subentry_type == SUBENTRY_PARROT_DEVICE:
            kind = subentry.data[CONF_PARROT_KIND]
            if kind == PARROT_KIND_BUTTON:
                entities.append(ParrotSendButton(entry, subentry))
            entities.append(ParrotLearnButton(entry, subentry, "ON"))
            # Un bouton ne rejoue qu'une trame : pas d'entrée OFF à apprendre.
            if kind != PARROT_KIND_BUTTON:
                entities.append(ParrotLearnButton(entry, subentry, "OFF"))
        if entities:
            async_add_entities(entities, config_subentry_id=subentry.subentry_id)


async def _guarded(coro) -> None:
    try:
        await coro
    except (RfplayerError, ValueError) as err:
        raise HomeAssistantError(f"Envoi impossible : {err}") from err


class ChaconPairButton(RfplayerSubentryEntity, ButtonEntity):
    """Envoie l'ordre d'association : mettre d'abord le module en mode appairage."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "pair"

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        super().__init__(entry, subentry, "pair", manufacturer=_maker(subentry))
        self._address: int = subentry.data[CONF_ADDRESS]
        self._protocol: str = subentry.data.get(CONF_PROTOCOL, PROTOCOL_CHACON)

    async def async_press(self) -> None:
        """Envoie ASSOC <protocole> ID x."""
        await _guarded(self._client.send_order("ASSOC", self._protocol, self._address))


class ParrotSendButton(RfplayerSubentryEntity, ButtonEntity):
    """Rejoue la trame apprise (télécommande de portail, sonnette…)."""

    _attr_name = None

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        super().__init__(entry, subentry, "send", manufacturer=_maker(subentry))
        self._address: int = subentry.data[CONF_ADDRESS]

    async def async_press(self) -> None:
        """Envoie ON PARROT ID x."""
        await _guarded(self._client.send_order("ON", PROTOCOL_PARROT, self._address))


class ParrotLearnButton(RfplayerSubentryEntity, ButtonEntity):
    """Lance la capture de la trame ON ou OFF de la télécommande d'origine."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: RfplayerConfigEntry, subentry, action: str) -> None:
        key = f"learn_{action.lower()}"
        super().__init__(entry, subentry, key, manufacturer=_maker(subentry))
        self._address: int = subentry.data[CONF_ADDRESS]
        self._action = action
        # Pour un simple bouton, il n'y a qu'une trame : « Apprendre ».
        self._attr_translation_key = (
            "learn" if subentry.data[CONF_PARROT_KIND] == PARROT_KIND_BUTTON else key
        )
        self._reminder = subentry.title
        if subentry.data[CONF_PARROT_KIND] == PARROT_KIND_SWITCH:
            self._reminder = f"{subentry.title} {action}"

    async def async_press(self) -> None:
        """Envoie PARROTLEARN ID x ON|OFF [nom]."""
        await _guarded(
            self._client.parrot_learn(self._address, self._action, self._reminder)
        )
