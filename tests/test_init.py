"""Tests de bout en bout : démarrage, appareils Chacon, télécommandes."""
# Les noms des entités sont vérifiés en anglais : langue par défaut des tests.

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
                subentry_type="chacon_device",
                title="Eclairage cuisine",
                data={"protocol": "EDISIO", "address": 10, "device_kind": "switch"},
                unique_id=None,
            ),
            ConfigSubentryData(
                subentry_type="chacon_sensor",
                title="Porte cave",
                data={"sensor_id": 1544005257, "sensor_class": "door"},
                unique_id=None,
            ),
            ConfigSubentryData(
                subentry_type="oregon_sensor",
                title="Sonde bureau",
                data={"oregon_id": 49153},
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


def _eid(hass: HomeAssistant, domain: str, friendly: str) -> str:
    """Retrouve une entité par son nom affiché."""
    for state in hass.states.async_all(domain):
        if state.attributes.get("friendly_name") == friendly:
            return state.entity_id
    raise AssertionError(f"{domain} « {friendly} » introuvable : "
                         f"{[s.attributes.get('friendly_name') for s in hass.states.async_all(domain)]}")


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
    entity_id = _eid(hass, "switch", "Prise salon")
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == STATE_ON
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == STATE_OFF
    assert fake_serial.transport.orders == ["ON CHACON ID 2", "OFF CHACON ID 2"]
    assert hass.states.get(entity_id).attributes.get("assumed_state") is True


async def test_dimmer_sends_dim(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    entity_id = _eid(hass, "light", "Lampe bureau")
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

    event_entity = _eid(hass, "event", "Télécommande entrée Press")
    state = hass.states.get(event_entity)
    assert state.attributes["event_type"] == "on"

    sensor = _eid(hass, "sensor", "RFPlayer Last received frame")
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


OREGON_FRAME = (
    'ZIA33{ "frame" :{"header": {"frameType": "0", "dataFlag": "0", "rfLevel": "-71", '
    '"floorNoise": "-98", "rfQuality": "5", "protocol": "5", "protocolMeaning": "OREGON", '
    '"infoType": "4", "frequency": "433920"},"infos": {"subType": "0", "id_PHY": "0x1A2D", '
    '"id_PHYMeaning": "THGR122", "adr_channel": "49153", "adr": "192", "channel": "1", '
    '"qualifier": "33", "lowBatt": "1", "measures" : [{"type" : "temperature", "value" : '
    '"+21.4", "unit" : "Celsius"}, {"type" : "hygrometry", "value" : "48", "unit" : "%"}]}}}'
)


def _chacon(sensor_id: int, sub_type: int) -> str:
    return (
        'ZIA33{ "frame" :{"header": {"frameType": "0", "dataFlag": "0", "rfLevel": "-60", '
        '"protocol": "4", "protocolMeaning": "CHACON", "infoType": "1", "frequency": "433920"},'
        f'"infos": {{"subType": "{sub_type}", "id": "{sensor_id}"}}}}}}'
    )


async def test_edisio_device(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    entity_id = _eid(hass, "switch", "Eclairage cuisine")
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert fake_serial.transport.orders == ["ON EDISIO ID 10"]


async def test_chacon_detector(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    entity_id = _eid(hass, "binary_sensor", "Porte cave")
    assert hass.states.get(entity_id).state == "unknown"
    assert hass.states.get(entity_id).attributes["device_class"] == "door"
    fake_serial.transport.receive(_chacon(1544005257, 1))
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON
    fake_serial.transport.receive(_chacon(999, 0))  # autre détecteur : ignoré
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON
    fake_serial.transport.receive(_chacon(1544005257, 0))
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_OFF


async def test_oregon_probe(hass: HomeAssistant, fake_serial) -> None:
    await _setup(hass)
    fake_serial.transport.receive(OREGON_FRAME)
    await hass.async_block_till_done()
    temp = hass.states.get(_eid(hass, "sensor", "Sonde bureau Temperature"))
    assert float(temp.state) == 21.4
    assert temp.attributes["unit_of_measurement"] == "°C"
    assert float(hass.states.get(_eid(hass, "sensor", "Sonde bureau Humidity")).state) == 48
    assert hass.states.get(_eid(hass, "binary_sensor", "Sonde bureau Battery")).state == STATE_ON
    last = hass.states.get(_eid(hass, "sensor", "RFPlayer Last received frame"))
    assert last.state == "OREGON 49153 +21.4°C"


def _parrot(address: int, sub_type: int) -> str:
    return (
        'ZIA33{ "frame" :{"header": {"frameType": "0", "dataFlag": "0", "rfLevel": "-55", '
        '"protocol": "11", "protocolMeaning": "PARROT", "infoType": "0", "frequency": "433920"},'
        f'"infos": {{"subType": "{sub_type}", "id": "{address}"}}}}}}'
    )


def _parrot_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="RFPlayer",
        data={"port": "/dev/ttyUSB0"},
        subentries_data=[
            ConfigSubentryData(
                subentry_type="parrot_device", title="Store salon",
                data={"parrot_kind": "switch", "address": 1}, unique_id=None,
            ),
            ConfigSubentryData(
                subentry_type="parrot_device", title="Portail",
                data={"parrot_kind": "button", "address": 40}, unique_id=None,
            ),
            ConfigSubentryData(
                subentry_type="parrot_device", title="Détecteur fumée",
                data={"parrot_kind": "sensor", "address": 2, "sensor_class": "smoke"},
                unique_id=None,
            ),
        ],
    )


async def _setup_parrot(hass: HomeAssistant):
    entry = _parrot_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_parrot_switch(hass: HomeAssistant, fake_serial) -> None:
    await _setup_parrot(hass)
    entity_id = _eid(hass, "switch", "Store salon")
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: entity_id}, blocking=True)
    assert fake_serial.transport.orders == ["ON PARROT ID 1", "OFF PARROT ID 1"]
    # La télécommande d'origine, reconnue par le dongle, met l'état à jour.
    fake_serial.transport.receive(_parrot(1, 1))
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON
    fake_serial.transport.receive(_parrot(5, 0))  # autre adresse : ignorée
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON


async def test_parrot_buttons(hass: HomeAssistant, fake_serial) -> None:
    await _setup_parrot(hass)
    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: _eid(hass, "button", "Portail")}, blocking=True
    )
    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: _eid(hass, "button", "Portail Learn")}, blocking=True
    )
    await hass.services.async_call(
        "button", "press",
        {ATTR_ENTITY_ID: _eid(hass, "button", "Store salon Learn OFF")}, blocking=True,
    )
    assert fake_serial.transport.orders == [
        "ON PARROT ID 40",
        "PARROTLEARN ID 40 ON [Portail]",
        "PARROTLEARN ID 1 OFF [Store salon OFF]",
    ]
    names = {s.attributes.get("friendly_name") for s in hass.states.async_all("button")}
    assert "Portail Learn OFF" not in names
    assert "Store salon Learn ON" in names


async def test_parrot_detector(hass: HomeAssistant, fake_serial) -> None:
    await _setup_parrot(hass)
    entity_id = _eid(hass, "binary_sensor", "Détecteur fumée")
    assert hass.states.get(entity_id).attributes["device_class"] == "smoke"
    fake_serial.transport.receive(_parrot(2, 1))
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON
    fake_serial.transport.receive(_parrot(2, 0))
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_OFF


async def test_parrot_learn_action(hass: HomeAssistant, fake_serial) -> None:
    await _setup_parrot(hass)
    await hass.services.async_call(
        DOMAIN, "parrot_learn",
        {"address": "C3", "action": "off", "reminder": "Prise test"}, blocking=True,
    )
    assert fake_serial.transport.orders == ["PARROTLEARN ID 34 OFF [Prise test]"]
