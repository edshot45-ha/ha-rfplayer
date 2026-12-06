"""Classes communes aux entités RFPlayer NG."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import RfplayerConfigEntry
from .const import CONF_ADDRESS, DOMAIN
from .protocol import format_address


class RfplayerSubentryEntity(Entity):
    """Entité rattachée à un appareil ajouté sous le RFPlayer."""

    _attr_has_entity_name = True

    def __init__(
        self,
        entry: RfplayerConfigEntry,
        subentry: ConfigSubentry,
        key: str,
        manufacturer: str = "Chacon / DIO",
        model: str | None = None,
    ) -> None:
        self._entry = entry
        self._subentry = subentry
        self._client = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{subentry.subentry_id}_{key}"
        if model is None and CONF_ADDRESS in subentry.data:
            model = f"Adresse {format_address(subentry.data[CONF_ADDRESS])}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{subentry.subentry_id}")},
            name=subentry.title,
            manufacturer=manufacturer,
            model=model,
            via_device=(DOMAIN, entry.entry_id),
        )

    @property
    def available(self) -> bool:
        """L'entité est disponible tant que le RFPlayer est connecté."""
        return self._client.connected
