"""Capteur « Dernière trame reçue », utile pour trouver l'identifiant d'une télécommande."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RfplayerConfigEntry
from .const import DOMAIN, SIGNAL_FRAME
from .protocol import RfplayerFrame


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée le capteur de diagnostic du RFPlayer."""
    async_add_entities([LastFrameSensor(entry)])


class LastFrameSensor(SensorEntity):
    """Résumé de la dernière trame radio décodée."""

    _attr_has_entity_name = True
    _attr_translation_key = "last_frame"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: RfplayerConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_last_frame"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_native_value: str | None = None
        self._attributes: dict[str, Any] = {}

    @property
    def available(self) -> bool:
        """Disponible tant que le RFPlayer est connecté."""
        return self._entry.runtime_data.connected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Détails de la trame."""
        return self._attributes

    async def async_added_to_hass(self) -> None:
        """S'abonne aux trames reçues."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_FRAME.format(self._entry.entry_id), self._on_frame
            )
        )

    @callback
    def _on_frame(self, frame: RfplayerFrame) -> None:
        summary = f"{frame.protocol_name} {frame.device_id}"
        if frame.action:
            summary += f" {frame.action.upper()}"
        self._attr_native_value = summary[:255]
        self._attributes = {
            "protocol": frame.protocol_name,
            "id": frame.device_id,
            "action": frame.action,
            "rf_level": frame.rf_level,
            "rf_quality": frame.rf_quality,
            "frequency": frame.frequency,
        }
        self.async_write_ha_state()
