"""Tests de bout en bout : démarrage, appareils Chacon, télécommandes."""

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.rfplayer_ng.const import DOMAIN, EVENT_FRAME_RECEIVED

CHACON_ON_FRAME = (
    'ZIA33{ "frame" :{"header": {"frameType": "0", "dataFlag": "0", "rfLevel": "-41", '
    '"floorNoise": "-97", "rfQuality": "10", "protocol": "4", "protocolMeaning": '
    '"CHACON", "infoType": "1", "frequency": "433920"},"infos": {"subType": "1", '
    '"id": "146139014", "subTypeMeaning": "ON"}}}'
)


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="RFPlayer",
        unique_id="0xF6C09FA1",
        data={"port": "/dev/ttyUSB0"},
        subentries_data=[
            ConfigSubentryData(
                subentry_type="chacon_device",
                title="Prise salon",
                data={"address": 2, "device_kind": "switch"},
                unique_id=None,
            ),
            ConfigSubentryData(
                subentry_type="chacon_device",
                title="Lampe bureau",
                data={"address": 12, "device_kind": "dimmer"},
                unique_id=None,
            ),
            ConfigSubentryData(
                subentry_type="chacon_remote",
                title="Télécommande entrée",
                data={"remote_id": 146139014},
                unique_id=None,
            ),
        ],
    )


async def _setup(hass: HomeAssistant):
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_setup_initialises_dongle(hass: HomeAssistant, fake_serial) -> None:
    entry = await _setup(hass)
    assert entry.runtime_data.connected
    assert fake_serial.transport.written[:2] == ["ZIA++HELLO", "ZIA++FORMAT JSON"]


async def test_setup_retries_when_absent(hass: HomeAssistant, fake_serial) -> None:
    fake_serial.fail_open = True
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state.name == "SETUP_RETRY"


async def test_switch_sends_orders(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    entity_id = er.async_get(hass).async_get_entity_id("switch", DOMAIN, next(
        e.unique_id for e in er.async_get(hass).entities.values() if e.domain == "switch"
    ))
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == STATE_ON
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == STATE_OFF
    assert fake_serial.transport.orders == ["ON CHACON ID 2", "OFF CHACON ID 2"]
    assert hass.states.get(entity_id).attributes.get("assumed_state") is True


async def test_dimmer_sends_dim(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    entity_id = next(e.entity_id for e in er.async_get(hass).entities.values() if e.domain == "light")
    await hass.services.async_call(
        "light", "turn_on", {ATTR_ENTITY_ID: entity_id, "brightness": 128}, blocking=True
    )
    await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert fake_serial.transport.orders == ["DIM CHACON ID 12 %50", "ON CHACON ID 12"]
    assert hass.states.get(entity_id).attributes["brightness"] == 128


async def test_pair_button(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    entity_id = next(
        e.entity_id
        for e in er.async_get(hass).entities.values()
        if e.domain == "button" and "lampe" in e.entity_id
    )
    await hass.services.async_call("button", "press", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert fake_serial.transport.orders == ["ASSOC CHACON ID 12"]


async def test_remote_event_and_bus_event(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    events = async_capture_events(hass, EVENT_FRAME_RECEIVED)
    fake_serial.transport.receive(CHACON_ON_FRAME)
    await hass.async_block_till_done()

    event_entity = next(e.entity_id for e in er.async_get(hass).entities.values() if e.domain == "event")
    state = hass.states.get(event_entity)
    assert state.attributes["event_type"] == "on"

    sensor = next(e.entity_id for e in er.async_get(hass).entities.values() if e.domain == "sensor")
    assert hass.states.get(sensor).state == "CHACON 146139014 ON"

    assert len(events) == 1
    assert events[0].data["id"] == 146139014
    assert events[0].data["action"] == "on"


async def test_send_command_action(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    await hass.services.async_call(
        DOMAIN, "send_command", {"command": "ZIA++ALL_OFF CHACON ID 0"}, blocking=True
    )
    assert fake_serial.transport.orders == ["ALL_OFF CHACON ID 0"]


async def test_unload_closes_port(hass: HomeAssistant, fake_serial) -> None:
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert fake_serial.transport.closed
