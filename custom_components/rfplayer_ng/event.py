"""Télécommandes et interrupteurs muraux Chacon/DIO reçus par le RFPlayer."""

from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RfplayerConfigEntry
from .const import CONF_REMOTE_ID, SIGNAL_FRAME, SUBENTRY_CHACON_REMOTE
from .entity import RfplayerSubentryEntity
from .protocol import RfplayerFrame

EVENT_TYPES = ["on", "off", "all_on", "all_off"]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RfplayerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée une entité événement par télécommande déclarée."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_CHACON_REMOTE:
            async_add_entities(
                [ChaconRemoteEvent(entry, subentry)],
                config_subentry_id=subentry.subentry_id,
            )


class ChaconRemoteEvent(RfplayerSubentryEntity, EventEntity):
    """Appuis reçus d'une télécommande Chacon/DIO."""

    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = EVENT_TYPES
    _attr_translation_key = "remote"

    def __init__(self, entry: RfplayerConfigEntry, subentry) -> None:
        remote_id: int = subentry.data[CONF_REMOTE_ID]
        super().__init__(entry, subentry, "event", model=f"Identifiant {remote_id}")
        self._remote_id = remote_id

    async def async_added_to_hass(self) -> None:
        """S'abonne aux trames reçues."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_FRAME.format(self._entry.entry_id), self._on_frame
            )
        )

    @callback
    def _on_frame(self, frame: RfplayerFrame) -> None:
        if (
            frame.protocol_name == "CHACON"
            and frame.device_id == self._remote_id
            and frame.action in EVENT_TYPES
        ):
            self._trigger_event(frame.action, {"rf_level": frame.rf_level})
            self.async_write_ha_state()
