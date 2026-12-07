"""Détecteurs Chacon/DIO et pile faible des sondes Oregon."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RfplayerConfigEntry
from .const import (
    CONF_ADDRESS,
    CONF_OREGON_ID,
    CONF_PARROT_KIND,
    CONF_SENSOR_CLASS,
    CONF_SENSOR_ID,
    PARROT_KIND_SENSOR,
    PROTOCOL_PARROT,
    SIGNAL_FRAME,
    SUBENTRY_CHACON_SENSOR,
    SUBENTRY_OREGON_SENSOR,
    SUBENTRY_PARROT_DEVICE,
)
from .entity import RfplayerSubentryEntity, manufacturer_for, oregon_device_kwargs
from .protocol import RfplayerFrame


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée les capteurs binaires des détecteurs et des sondes."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_CHACON_SENSOR:
            async_add_entities(
                [ChaconDetector(entry, subentry)],
                config_subentry_id=subentry.subentry_id,
            )
        elif (
            subentry.subentry_type == SUBENTRY_PARROT_DEVICE
            and subentry.data[CONF_PARROT_KIND] == PARROT_KIND_SENSOR
        ):
            async_add_entities(
                [ParrotDetector(entry, subentry)],
                config_subentry_id=subentry.subentry_id,
            )
        elif subentry.subentry_type == SUBENTRY_OREGON_SENSOR:
            async_add_entities(
                [OregonLowBattery(entry, subentry)],
                config_subentry_id=subentry.subentry_id,
            )


class _FrameBinarySensor(RfplayerSubentryEntity, BinarySensorEntity, RestoreEntity):
    """Capteur binaire mis à jour par les trames reçues, état restauré au démarrage."""

    async def async_added_to_hass(self) -> None:
        """Restaure l'état et s'abonne aux trames."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state in (
            STATE_ON,
            "off",
        ):
            self._attr_is_on = last.state == STATE_ON
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_FRAME.format(self._entry.entry_id), self._on_frame
            )
        )

    @callback
    def _on_frame(self, frame: RfplayerFrame) -> None:
        raise NotImplementedError


class ChaconDetector(_FrameBinarySensor):
    """Détecteur Chacon/DIO : la trame ON signale l'ouverture (ou le mouvement)."""

    _attr_name = None

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        sensor_id: int = subentry.data[CONF_SENSOR_ID]
        super().__init__(entry, subentry, "detector", model=f"Identifiant {sensor_id}")
        self._sensor_id = sensor_id
        self._attr_device_class = BinarySensorDeviceClass(
            subentry.data[CONF_SENSOR_CLASS]
        )
        self._attr_is_on = None

    @callback
    def _on_frame(self, frame: RfplayerFrame) -> None:
        if frame.protocol_name != "CHACON" or frame.device_id != self._sensor_id:
            return
        if frame.action == "on":
            self._attr_is_on = True
        elif frame.action == "off":
            self._attr_is_on = False
        else:
            return
        self.async_write_ha_state()


class ParrotDetector(_FrameBinarySensor):
    """Détecteur appris (A1 à B16) : la trame apprise en ON l'active, OFF le désactive."""

    _attr_name = None

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        super().__init__(entry, subentry, "detector", manufacturer=manufacturer_for(subentry))
        self._address: int = subentry.data[CONF_ADDRESS]
        self._attr_device_class = BinarySensorDeviceClass(
            subentry.data[CONF_SENSOR_CLASS]
        )
        self._attr_is_on = None

    @callback
    def _on_frame(self, frame: RfplayerFrame) -> None:
        if frame.protocol_name != PROTOCOL_PARROT or frame.device_id != self._address:
            return
        if frame.action not in ("on", "off"):
            return
        self._attr_is_on = frame.action == "on"
        self.async_write_ha_state()


class OregonLowBattery(_FrameBinarySensor):
    """Pile faible d'une sonde Oregon."""

    _attr_device_class = BinarySensorDeviceClass.BATTERY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        super().__init__(entry, subentry, "low_battery", **oregon_device_kwargs(subentry))
        self._oregon_id: int = subentry.data[CONF_OREGON_ID]
        self._attr_is_on = None

    @callback
    def _on_frame(self, frame: RfplayerFrame) -> None:
        if frame.protocol_name != "OREGON" or frame.adr_channel != self._oregon_id:
            return
        if frame.low_battery is not None:
            self._attr_is_on = frame.low_battery
            self.async_write_ha_state()
