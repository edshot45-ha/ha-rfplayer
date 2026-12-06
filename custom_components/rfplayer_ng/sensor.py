"""Capteurs : dernière trame reçue (diagnostic) et mesures des sondes Oregon."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RfplayerConfigEntry
from .const import CONF_OREGON_ID, DOMAIN, SIGNAL_FRAME, SUBENTRY_OREGON_SENSOR
from .entity import RfplayerSubentryEntity, oregon_device_kwargs
from .protocol import RfplayerFrame


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée le capteur de diagnostic du RFPlayer et les mesures des sondes Oregon."""
    async_add_entities([LastFrameSensor(entry)])
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_OREGON_SENSOR:
            async_add_entities(
                [
                    OregonTemperature(entry, subentry),
                    OregonHumidity(entry, subentry),
                    OregonSignal(entry, subentry),
                ],
                config_subentry_id=subentry.subentry_id,
            )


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
        ident = frame.device_id if frame.device_id is not None else frame.adr_channel
        summary = f"{frame.protocol_name} {ident}"
        measures = frame.measures
        if "temperature" in measures:
            summary += f" {measures['temperature']:+.1f}°C"
        if frame.action:
            summary += f" {frame.action.upper()}"
        self._attr_native_value = summary[:255]
        self._attributes = {
            "protocol": frame.protocol_name,
            "id": ident,
            "measures": measures,
            "action": frame.action,
            "rf_level": frame.rf_level,
            "rf_quality": frame.rf_quality,
            "frequency": frame.frequency,
        }
        self.async_write_ha_state()


class _OregonSensor(RfplayerSubentryEntity, RestoreSensor):
    """Mesure d'une sonde Oregon, mise à jour à chaque trame reçue."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    measure_key: str = ""

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        super().__init__(entry, subentry, self.measure_key, **oregon_device_kwargs(subentry))
        self._oregon_id: int = subentry.data[CONF_OREGON_ID]

    async def async_added_to_hass(self) -> None:
        """Restaure la dernière valeur et s'abonne aux trames."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None:
            self._attr_native_value = last.native_value
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_FRAME.format(self._entry.entry_id), self._on_frame
            )
        )

    def _value(self, frame: RfplayerFrame) -> float | None:
        return frame.measures.get(self.measure_key)

    @callback
    def _on_frame(self, frame: RfplayerFrame) -> None:
        if frame.protocol_name != "OREGON" or frame.adr_channel != self._oregon_id:
            return
        value = self._value(frame)
        if value is None:
            return
        self._attr_native_value = value
        self.async_write_ha_state()


class OregonTemperature(_OregonSensor):
    """Température."""

    measure_key = "temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1


class OregonHumidity(_OregonSensor):
    """Humidité (les sondes sans hygromètre envoient 0 : valeur ignorée)."""

    measure_key = "hygrometry"
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_suggested_display_precision = 0

    def _value(self, frame: RfplayerFrame) -> float | None:
        value = super()._value(frame)
        return value if value else None


class OregonSignal(_OregonSensor):
    """Niveau du signal radio reçu."""

    measure_key = "rf_level"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def _value(self, frame: RfplayerFrame) -> float | None:
        return None if frame.rf_level is None else float(frame.rf_level)
