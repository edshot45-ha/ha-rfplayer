"""Classes communes aux entités RFPlayer NG."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import RfplayerConfigEntry
from .const import (
    CONF_ADDRESS,
    CONF_OREGON_ID,
    CONF_PROTOCOL,
    DOMAIN,
    PROTOCOL_EDISIO,
    SUBENTRY_PARROT_DEVICE,
)
from .protocol import format_address


def manufacturer_for(subentry: ConfigSubentry) -> str:
    """Fabricant affiché selon le protocole de l'appareil."""
    if subentry.subentry_type == SUBENTRY_PARROT_DEVICE:
        return "Appris par le RFPlayer (Parrot)"
    if subentry.data.get(CONF_PROTOCOL) == PROTOCOL_EDISIO:
        return "Chacon (Edisio)"
    return "Chacon / DIO"


def oregon_device_kwargs(subentry: ConfigSubentry) -> dict[str, Any]:
    """Fabricant et modèle affichés pour une sonde Oregon."""
    oregon_id: int = subentry.data[CONF_OREGON_ID]
    return {
        "manufacturer": "Oregon Scientific",
        "model": f"Canal {oregon_id & 0xFF}, adresse {oregon_id >> 8}",
    }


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
